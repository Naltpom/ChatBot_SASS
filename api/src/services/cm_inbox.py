"""Boîte de réception centralisée : commentaires de toutes les vidéos, réponses, masquage,
réponses privées, et messages privés Instagram.

D'où viennent les commentaires :
- Instagram connecté officiellement : API (permission `instagram_business_manage_comments`, demandée
  seulement quand INSTAGRAM_EXTRA_SCOPES la liste, après la revue Meta) ;
- Instagram géré par la routine : la routine remonte les commentaires (`POST /routine/comments`) et
  exécute les actions demandées dans cm (`GET /routine/actions`) avec ses propres accès ;
- YouTube : lecture avec `youtube.readonly` (déjà accordé) ; répondre / masquer : `youtube.force-ssl` ;
- Threads : réponses sous les publications (`threads_read_replies` ; répondre / masquer : `threads_manage_replies`) ;
- Pages Facebook : commentaires des vidéos et Reels (`pages_read_engagement`, auteurs : `pages_read_user_content` ;
  répondre / masquer : `pages_manage_engagement` ; réponse privée Messenger : `pages_messaging`) ;
- TikTok : pas d'API de commentaires pour cette application.

Sans la permission, rien n'est inventé : l'action renvoie « permission en attente ».
Qui a aimé un commentaire : aucune API ne le donne (seulement le nombre).
"""
import logging
from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import IG_MODE_API, IG_MODE_ROUTINE, CmComment, CmVideo, FacebookPage, InstagramAccount, ThreadsAccount
from src.models.youtube import YouTubeAccount
from src.services import cm_service as cm
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import threads_service as th
from src.services import youtube_service as yt
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)

SYNC_EVERY = timedelta(minutes=15)
# YouTube n'a pas de webhook pour les commentaires (Instagram, si) : relu plus souvent, mais seulement les
# vidéos dont le nombre de commentaires a changé (1 unité de quota pour toutes, au lieu d'une par vidéo).
SYNC_EVERY_BY = {"instagram": SYNC_EVERY, "youtube": timedelta(minutes=5), "threads": timedelta(minutes=10),
                 "facebook": SYNC_EVERY}
# Comptes dont la boîte de réception se lit par l'API.
INBOX_MODELS = (("instagram", InstagramAccount), ("youtube", YouTubeAccount), ("threads", ThreadsAccount),
                ("facebook", FacebookPage))
_yt_counts: dict[str, int] = {}
VIDEO_WINDOW = timedelta(days=30)
VIDEOS_PER_ACCOUNT = 15
PRIVATE_REPLY_DAYS = 7
DM_WINDOW = timedelta(hours=24)
sync_lock = SingleUseTokens("rl:cminbox:", int(SYNC_EVERY.total_seconds()))

PENDING = {
    "comments_ig": "Permission en attente de validation par Meta (gérer les commentaires Instagram). "
                   "Les commentaires de ce compte s'afficheront dès qu'elle sera accordée et le compte reconnecté.",
    "messages_ig": "Permission en attente de validation par Meta (messages Instagram). "
                   "Les messages s'afficheront dès qu'elle sera accordée et le compte reconnecté.",
    "reply_yt": "Permission en attente de validation par Google (répondre et modérer sur YouTube). "
                "Vous pouvez répondre depuis YouTube Studio en attendant.",
    "read_yt": "Commentaires YouTube : en attente de validation par Google (permission « commentaires », puis "
               "reconnexion de la chaîne). Répondez depuis YouTube Studio en attendant.",
    "tiktok": "TikTok ne donne pas accès aux commentaires aux applications comme Chapote : répondez dans l'appli TikTok.",
    "reconnect_ig": "Reconnectez ce compte (page Comptes, « Activer ») pour lire et répondre aux commentaires et messages "
                    "depuis Chapote : la permission est disponible, il suffit de l'accepter.",
    "reconnect_yt": "Reconnectez cette chaîne (page Comptes, « Activer ») pour lire et répondre aux commentaires YouTube "
                    "depuis Chapote : la permission est disponible, il suffit de l'accepter.",
    "routine_dm": "Les messages de ce compte (géré par la routine) se lisent dans Instagram.",
    "reconnect_th": "Reconnectez ce profil Threads (page Comptes, « Activer ») pour lire et répondre aux réponses depuis "
                    "Chapote : la permission est disponible, il suffit de l'accepter.",
    "reconnect_fb": "Reconnectez cette Page Facebook (page Comptes, « Activer ») en acceptant toutes les autorisations pour "
                    "lire et répondre aux commentaires et messages depuis Chapote.",
    "messages_fb": "Permission Messenger (pages_messaging) pas encore accordée pour cette Page : reconnectez-la en "
                   "l'acceptant.",
    "dm_platform": "Messages privés : Instagram et Pages Facebook seulement.",
}


def pending(code: str) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, {"code": "permission_pending", "message": PENDING[code]})


def capabilities(platform: str, acc) -> dict:
    """Ce que cm peut faire pour ce compte, et pourquoi pas sinon."""
    if platform == "tiktok":
        return {"read": False, "reply": False, "hide": False, "private_reply": False, "messages": False,
                "source": None, "notice": PENDING["tiktok"]}
    if platform == "youtube":
        # Lire comme répondre demande youtube.force-ssl (en attente de validation Google).
        ok = bool(settings.YOUTUBE_COMMENTS_ENABLED) and yt.has_scope(acc, yt.SCOPE_FORCE_SSL)
        upgrade = not ok and bool(yt.missing_scopes(acc))      # permission validée : il suffit de reconnecter
        return {"read": ok, "reply": ok, "hide": ok, "private_reply": False, "messages": False, "reconnect": upgrade,
                "source": "api", "notice": None if ok else PENDING["reconnect_yt" if upgrade else "read_yt"]}
    if platform == "threads":
        r, m = th.has_scope(acc, th.SCOPE_READ_REPLIES), th.has_scope(acc, th.SCOPE_MANAGE_REPLIES)
        return {"read": r, "reply": m, "hide": m, "private_reply": False, "messages": False, "source": "api",
                "reconnect": not (r and m), "notice": None if r and m else PENDING["reconnect_th"]}
    if platform == "facebook":
        r, m = fb.has_scope(acc, fb.SCOPE_ENGAGEMENT), fb.has_scope(acc, fb.SCOPE_MANAGE_ENGAGEMENT)
        dm = fb.has_scope(acc, fb.SCOPE_MESSAGING)
        return {"read": r, "reply": m, "hide": m, "private_reply": dm, "messages": dm, "source": "api",
                "reconnect": not (r and m and dm), "notice": None if r and m and dm else PENDING["reconnect_fb"]}
    if acc.mode == IG_MODE_ROUTINE:
        return {"read": True, "reply": True, "hide": True, "private_reply": True, "messages": False,
                "source": "routine", "notice": None}
    c, m = ig.has_scope(acc, ig.SCOPE_COMMENTS), ig.has_scope(acc, ig.SCOPE_MESSAGES)
    # Permission déjà demandée par l'app (testeurs, ou après validation Meta) : il suffit de reconnecter le compte.
    upgrade = bool(ig.missing_scopes(acc)) and not (c and m)
    return {"read": c, "reply": c, "hide": c, "private_reply": m, "messages": m, "source": "api", "reconnect": upgrade,
            "notice": None if c and m else PENDING["reconnect_ig" if upgrade else "comments_ig" if not c else "messages_ig"]}


def comment_out(c: CmComment, names: dict) -> dict:
    return {"id": c.id, "platform": c.platform, "account_id": c.account_id,
            "account_name": names.get((c.platform, c.account_id)), "media_id": c.media_id,
            "video_title": c.video_title, "video_url": c.video_url, "external_id": c.external_id,
            "parent_id": c.parent_external_id, "author": c.author, "text": c.text, "like_count": c.like_count,
            "published_at": cm.iso(c.published_at), "status": c.status, "reply_text": c.reply_text,
            "replied_at": cm.iso(c.replied_at), "private_replied_at": cm.iso(c.private_replied_at),
            "pending": (c.pending_action or {}).get("type"), "error": c.action_error,
            "profile_url": (f"https://www.instagram.com/{c.author}/" if c.platform == "instagram" and c.author
                            else f"https://www.threads.com/@{c.author}" if c.platform == "threads" and c.author else None),
            "dm_url": (f"https://ig.me/m/{c.author}" if c.platform == "instagram" and c.author else None)}


# --------------------------------------------------------------------------
# Enregistrement (API ou routine)
# --------------------------------------------------------------------------

async def upsert(db: AsyncSession, acc, platform: str, item: dict, *, media_id: Optional[str], title: Optional[str],
                 url: Optional[str], parent: Optional[str] = None) -> Optional[CmComment]:
    ext = str(item.get("id") or "")[:100]
    if not ext:
        return None
    row = (await db.execute(select(CmComment).where(CmComment.platform == platform, CmComment.account_id == acc.id,
                                                    CmComment.external_id == ext))).scalar_one_or_none()
    if row is None:
        row = CmComment(organization_id=acc.organization_id, owner_user_id=acc.owner_user_id, platform=platform,
                        account_id=acc.id, external_id=ext, status="new")
        db.add(row)
    frm = item.get("from") or {}
    row.media_id = (media_id or row.media_id or "")[:100] or None
    row.video_title = (title or row.video_title or "")[:300] or None
    row.video_url = url or row.video_url
    row.parent_external_id = (parent or item.get("parent_id") or row.parent_external_id)
    row.author = (item.get("username") or frm.get("username") or row.author or "")[:150] or None
    row.author_id = (str(frm.get("id") or item.get("user_id") or "") or row.author_id or "")[:100] or None
    row.text = (item.get("text") if item.get("text") is not None else row.text)
    row.like_count = cm._num(item.get("like_count")) if item.get("like_count") is not None else row.like_count
    row.published_at = cm._parse_time(item.get("timestamp")) or row.published_at
    # Écrit par le compte lui-même (sa réponse, relue au relevé suivant) : rien à traiter.
    if row.status == "new" and _is_own(acc, platform, row):
        row.status = "ignored"
    return row


def _is_own(acc, platform: str, row: CmComment) -> bool:
    if platform == "instagram":
        mine = (getattr(acc, "username", None) or "").lstrip("@").lower()
        return bool(mine) and (row.author or "").lstrip("@").lower() == mine \
            or bool(row.author_id) and row.author_id in {str(getattr(acc, "ig_user_id", "") or ""), str(getattr(acc, "ig_app_user_id", "") or "")}
    if platform == "youtube":
        return bool(row.author_id) and row.author_id == (getattr(acc, "channel_id", None) or "")
    if platform == "threads":
        mine = (getattr(acc, "username", None) or "").lower()
        return bool(mine) and (row.author or "").lstrip("@").lower() == mine
    if platform == "facebook":
        return bool(row.author_id) and row.author_id == str(getattr(acc, "page_id", "") or "")
    return False


def _fb_item(c: dict) -> dict:
    frm = c.get("from") or {}
    return {"id": c.get("id"), "text": c.get("message"), "username": frm.get("name"), "user_id": frm.get("id"),
            "like_count": c.get("like_count"), "timestamp": c.get("created_time")}


def _th_item(c: dict) -> dict:
    return {"id": c.get("id"), "text": c.get("text"), "username": c.get("username"), "timestamp": c.get("timestamp")}


async def _video_title(db: AsyncSession, platform: str, acc_id: int, media_id: str) -> tuple[Optional[str], Optional[str]]:
    v = (await db.execute(select(CmVideo).where(CmVideo.platform == platform, CmVideo.account_id == acc_id,
                                                CmVideo.external_id == media_id))).scalar_one_or_none()
    return (v.title, v.url) if v else (None, None)


async def ingest_routine(db: AsyncSession, acc: InstagramAccount, items: list[dict]) -> int:
    n = 0
    for it in items[:1000]:
        media = str(it.get("media_id") or "")
        title, url = it.get("video_title"), it.get("video_url")
        if not title:
            title, url = await _video_title(db, "instagram", acc.id, media)
        if await upsert(db, acc, "instagram", it, media_id=media, title=title, url=url,
                        parent=it.get("parent_id")):
            n += 1
    await db.commit()
    return n


async def _seen_count(key: str, value: Optional[int] = None) -> Optional[int]:
    """Dernier nombre de commentaires vu pour une vidéo YouTube (Redis partagé, repli mémoire)."""
    from src.services.rate_limit import _get_redis, _redis_failed
    r = _get_redis()
    if r is not None:
        try:
            if value is None:
                v = await r.get("cm:ytcc:" + key)
                return int(v) if v is not None else None
            await r.set("cm:ytcc:" + key, str(value), ex=40 * 24 * 3600)
            return value
        except Exception as exc:  # pragma: no cover
            _redis_failed(exc)
    if value is None:
        return _yt_counts.get(key)
    _yt_counts[key] = value
    return value


def _yt_item(c: dict) -> dict:
    sn = c.get("snippet") or {}
    return {"id": c.get("id"), "text": sn.get("textDisplay") or sn.get("textOriginal"),
            "username": sn.get("authorDisplayName"), "user_id": (sn.get("authorChannelId") or {}).get("value"),
            "like_count": sn.get("likeCount"), "timestamp": sn.get("publishedAt")}


async def _sync_video(db: AsyncSession, platform: str, acc, v: CmVideo, token: str) -> int:
    """Commentaires (et réponses) d'UNE vidéo, par l'API. Pas de commit."""
    n = 0
    if platform == "threads":
        for c in await th.conversation(token, v.external_id):
            parent = str((c.get("replied_to") or {}).get("id") or "")
            row = await upsert(db, acc, platform, _th_item(c), media_id=v.external_id, title=v.title, url=v.url,
                               parent=parent if parent and parent != v.external_id else None)
            if row is not None:
                if c.get("hide_status") == "HIDDEN" and row.status == "new":
                    row.status = "hidden"
                n += 1
        return n
    if platform == "facebook":
        for c in await fb.object_comments(token, v.external_id):
            if await upsert(db, acc, platform, _fb_item(c), media_id=v.external_id, title=v.title, url=v.url):
                n += 1
            for r in ((c.get("comments") or {}).get("data") or []):
                if await upsert(db, acc, platform, _fb_item(r), media_id=v.external_id, title=v.title, url=v.url,
                                parent=c.get("id")):
                    n += 1
        return n
    if platform == "instagram":
        for c in await ig.media_comments(token, v.external_id):
            if await upsert(db, acc, platform, c, media_id=v.external_id, title=v.title, url=v.url):
                n += 1
            for r in ((c.get("replies") or {}).get("data") or []):
                if await upsert(db, acc, platform, r, media_id=v.external_id, title=v.title, url=v.url, parent=c.get("id")):
                    n += 1
        return n
    for thread in await yt.comment_threads(token, v.external_id):
        top = (thread.get("snippet") or {}).get("topLevelComment") or {}
        if await upsert(db, acc, platform, _yt_item(top), media_id=v.external_id, title=v.title, url=v.url):
            n += 1
        for r in ((thread.get("replies") or {}).get("comments") or []):    # réponses du fil
            if await upsert(db, acc, platform, _yt_item(r), media_id=v.external_id, title=v.title, url=v.url, parent=top.get("id")):
                n += 1
    return n


async def _token(db: AsyncSession, platform: str, acc) -> str:
    if platform in ("instagram", "threads", "facebook"):
        return await cm.service(platform).valid_token(db, acc)
    return await yt.valid_access_token(db, acc)


async def sync_account(db: AsyncSession, platform: str, acc, force: bool = False) -> int:
    """Commentaires des vidéos récentes, par l'API (si la permission le permet). `force` : toutes les vidéos
    (bouton « Relire ») ; sinon, sur YouTube, seulement celles dont le nombre de commentaires a changé."""
    caps = capabilities(platform, acc)
    if not caps["read"] or caps["source"] != "api":
        return 0
    since = utcnow() - VIDEO_WINDOW
    videos = (await db.execute(select(CmVideo).where(CmVideo.platform == platform, CmVideo.account_id == acc.id,
                                                     CmVideo.published_at >= since)
                               .order_by(CmVideo.published_at.desc()).limit(VIDEOS_PER_ACCOUNT))).scalars().all()
    n = 0
    token = await _token(db, platform, acc)
    if platform != "youtube":
        for v in videos:
            n += await _sync_video(db, platform, acc, v, token)
    else:
        counts = await yt.comment_counts(token, [v.external_id for v in videos])
        for v in videos:
            key = f"{acc.id}:{v.external_id}"
            count = counts.get(v.external_id)
            if not force and count is not None and await _seen_count(key) == count:
                continue                                   # rien de nouveau sur cette vidéo
            n += await _sync_video(db, platform, acc, v, token)
            if count is not None:
                await _seen_count(key, count)
    await db.commit()
    return n


async def sync_one_video(db: AsyncSession, platform: str, acc, v: CmVideo) -> int:
    """Relit tout de suite les commentaires d'une seule vidéo (parcours « discussion » : le commentaire écrit sous la
    publication de test). Même lecture que sync_account ; rien si le compte ne le permet pas. Committe."""
    caps = capabilities(platform, acc)
    if not caps["read"] or caps["source"] != "api":
        return 0
    n = await _sync_video(db, platform, acc, v, await _token(db, platform, acc))
    await db.commit()
    return n


async def sync_due(db: AsyncSession, batch: int = 10) -> None:
    """Tâche planifiée : relit les commentaires des comptes qui le permettent (toutes les 15 min ; 5 min pour un
    compte Instagram visé par une réponse automatique par mot-clé)."""
    done = 0
    from src.services import cm_keywords          # comptes avec une réponse automatique : relus toutes les 5 min
    fast = await cm_keywords.auto_accounts(db)
    for platform, model in INBOX_MODELS:
        ids = (await db.execute(select(model.id).where(model.revoked_at.is_(None)))).scalars().all()
        for acc_id in ids:
            if done >= batch:
                return
            # Relu un par un : l'échec d'un compte fait un rollback, qui expire les autres.
            acc = await db.get(model, acc_id)
            if acc is None or acc.revoked_at is not None:
                continue
            if not capabilities(platform, acc)["read"] or capabilities(platform, acc)["source"] != "api":
                continue
            every = SYNC_EVERY_BY.get(platform, SYNC_EVERY)
            if platform == "instagram" and acc.id in fast:
                every = min(every, cm_keywords.AUTO_SYNC_EVERY)
            if not await sync_lock.claim(f"{platform}:{acc.id}:{int(utcnow().timestamp() // every.total_seconds())}"):
                continue
            try:
                await sync_account(db, platform, acc)
            except Exception as e:                 # une erreur de compte n'arrête pas les autres
                logger.info("cm : commentaires %s %s non relus (%s)", platform, acc_id, type(e).__name__)
                await db.rollback()
            done += 1


# --------------------------------------------------------------------------
# Actions
# --------------------------------------------------------------------------

async def act(db: AsyncSession, c: CmComment, acc, kind: str, text: Optional[str], user_id: int) -> CmComment:
    """kind : reply | hide | private_reply. Par l'API, ou mis en file pour la routine."""
    caps = capabilities(c.platform, acc)
    if c.platform == "tiktok":
        raise pending("tiktok")
    if kind == "private_reply" and c.platform not in ("instagram", "facebook"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Réponse privée : Instagram et Pages Facebook seulement.")
    # Instagram officiel sans la permission : un commentaire présent ici a été remonté par la
    # routine, qui a les accès -> l'action lui est confiée (comme pour un compte « routine »).
    if c.platform == "instagram" and caps["source"] == "api" and not caps["reply" if kind != "private_reply" else "private_reply"]:
        caps = {**caps, "source": "routine", "reply": True, "hide": True, "private_reply": True}
    if not caps["reply" if kind == "reply" else "hide" if kind == "hide" else "private_reply"]:
        raise pending({"youtube": "reply_yt", "threads": "reconnect_th", "facebook": "reconnect_fb"}.get(
            c.platform, "messages_ig" if kind == "private_reply" else "comments_ig"))
    if kind == "private_reply" and c.published_at and utcnow() - c.published_at > timedelta(days=PRIVATE_REPLY_DAYS):
        where = "Facebook" if c.platform == "facebook" else "Instagram"
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"{where} n'autorise la réponse privée que 7 jours après le commentaire : écrivez-lui depuis {where}.")
    if kind == "private_reply" and c.private_replied_at:
        raise HTTPException(status.HTTP_409_CONFLICT, "Une réponse privée a déjà été envoyée pour ce commentaire.")
    now = utcnow()
    if caps["source"] == "routine":
        c.pending_action = {"type": kind, "text": text, "by": user_id, "at": now.isoformat()}
        c.action_error = None
        await db.commit()
        return c
    try:
        if c.platform == "threads":
            token = await th.valid_token(db, acc)
            if kind == "reply":
                await th.reply(token, acc.threads_user_id, c.external_id, text or "")
            else:
                await th.hide_reply(token, c.external_id, True)
        elif c.platform == "facebook":
            token = await fb.valid_token(db, acc)
            if kind == "reply":
                await fb.reply_comment(token, c.external_id, text or "")
            elif kind == "hide":
                await fb.hide_comment(token, c.external_id, True)
            else:
                await fb.private_reply(token, acc.page_id, c.external_id, text or "")
        elif c.platform == "instagram":
            token = await ig.valid_token(db, acc)
            if kind == "reply":
                await ig.reply_comment(token, c.external_id, text or "")
            elif kind == "hide":
                await ig.hide_comment(token, c.external_id, True)
            else:
                await ig.private_reply(token, acc.ig_user_id, c.external_id, text or "")
        else:
            token = await yt.valid_access_token(db, acc)
            if kind == "reply":
                await yt.reply_comment(token, c.parent_external_id or c.external_id, text or "")
            else:
                await yt.hold_comment(token, c.external_id)
    except (th.ReconnectRequired, fb.ReconnectRequired):
        raise HTTPException(status.HTTP_409_CONFLICT, "Compte à reconnecter (page Comptes).")
    except (ig.InstagramError, yt.YouTubeError, th.ThreadsError, fb.FacebookError) as e:
        code = getattr(e, "code", "")
        if code in ("scope_missing", "insufficientPermissions", "forbidden", "ACCESS_TOKEN_SCOPE_INSUFFICIENT",
                    "PERMISSION_DENIED"):
            raise pending({"youtube": "reply_yt", "threads": "reconnect_th", "facebook": "reconnect_fb"}.get(
                c.platform, "comments_ig"))
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, e.describe() if hasattr(e, "describe") else str(e))
    done(c, kind, text, user_id, now)
    await db.commit()
    return c


async def unhide(db: AsyncSession, c: CmComment, acc) -> None:
    """« Remettre à traiter » un commentaire masqué : il redevient visible sur la plateforme."""
    if c.status != "hidden" or acc is None or capabilities(c.platform, acc)["source"] != "api":
        return
    try:
        if c.platform == "instagram":
            await ig.hide_comment(await ig.valid_token(db, acc), c.external_id, False)
        elif c.platform == "youtube":
            await yt.hold_comment(await yt.valid_access_token(db, acc), c.external_id, hidden=False)
        elif c.platform == "threads":
            await th.hide_reply(await th.valid_token(db, acc), c.external_id, False)
        elif c.platform == "facebook":
            await fb.hide_comment(await fb.valid_token(db, acc), c.external_id, False)
    except (ig.InstagramError, yt.YouTubeError, th.ThreadsError, fb.FacebookError) as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, e.describe() if hasattr(e, "describe") else str(e))


def done(c: CmComment, kind: str, text: Optional[str], user_id: Optional[int], when: datetime) -> None:
    if kind == "reply":
        c.status, c.reply_text, c.replied_at, c.replied_by_user_id = "replied", text, when, user_id
    elif kind == "hide":
        c.status = "hidden"
    else:
        c.private_replied_at = when
        if c.status == "new":
            c.status = "contacted"
    c.pending_action = None
    c.action_error = None


async def account_of(db: AsyncSession, platform: str, account_id: int):
    model = dict(INBOX_MODELS).get(platform)
    return await db.get(model, account_id) if model else None


def dm_window_open(messages: list[dict], me: str) -> bool:
    """Instagram : on ne peut écrire que dans les 24 h qui suivent le dernier message de la personne."""
    for m in messages:
        if str((m.get("from") or {}).get("id")) != str(me):
            t = cm._parse_time(m.get("created_time"))
            return bool(t and utcnow() - t < DM_WINDOW)
    return False


__all__ = ["capabilities", "comment_out", "ingest_routine", "sync_due", "act", "done", "pending", "IG_MODE_API"]
