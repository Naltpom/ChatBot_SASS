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

Lecture, réponse, masquage, réponse privée et capacités de chaque plateforme : son adaptateur (services/platforms) ;
ce module garde l'enregistrement, la planification et l'ordre des contrôles des actions.
"""
import logging
from contextvars import ContextVar
from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import IG_MODE_API, CmComment, CmVideo, InstagramAccount
from src.services import cm_events
from src.services import cm_service as cm
from src.services import platforms
from src.services.platforms.base import META_DM_WINDOW, META_PRIVATE_REPLY_WINDOW
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)

SYNC_EVERY = timedelta(minutes=15)
# Fréquence de relecture par plateforme (`inbox_sync_every` de l'adaptateur) : YouTube n'a pas de webhook pour les
# commentaires (Instagram, si) : relu plus souvent, mais seulement les vidéos dont le nombre de commentaires a changé
# (1 unité de quota pour toutes, au lieu d'une par vidéo). Construits depuis le registre (ordre de la boîte :
# instagram, youtube, threads, facebook), gardés pour les appelants qui les lisent encore.
SYNC_EVERY_BY = {a.name: a.inbox_sync_every for a in platforms.INBOX}
# Comptes dont la boîte de réception se lit par l'API.
INBOX_MODELS = tuple((a.name, a.model) for a in platforms.INBOX)
_yt_counts: dict[str, int] = {}
VIDEO_WINDOW = timedelta(days=30)
VIDEOS_PER_ACCOUNT = 15
# Vidéos « en retard » (nombre de commentaires du relevé des chiffres > commentaires gardés par cm), quel que soit leur
# âge : relues par la tâche planifiée et le bouton « Relire », GAP_VIDEOS_PER_PASS au plus par compte et par passage
# (le plus grand écart d'abord) : le retard se rattrape en quelques passages sans rafale vers la plateforme.
GAP_VIDEOS_PER_PASS = 10
# Relecture complète (POST /inbox/sync?full=1) : vidéos relues au plus par appel (tous comptes), et durée au-delà de
# laquelle l'appel s'arrête (la suite au prochain appel : `remaining`).
FULL_VIDEOS_PER_CALL = 25
FULL_TIME_BUDGET = 40.0
PRIVATE_REPLY_DAYS = META_PRIVATE_REPLY_WINDOW.days
# Un commentaire plus vieux que ça, arrivé par un rattrapage, ne déclenche ni notification ni réponse automatique par
# mot-clé (cm_keywords.scan : commentaires de moins de PRIVATE_REPLY_DAYS jours ; cm_push : même borne).
FRESH_DAYS = PRIVATE_REPLY_DAYS
# Commentaires gardés 12 mois (cm_jobs : lignes créées il y a plus de 365 jours supprimées). Une relecture des vidéos
# en retard ou complète n'ajoute pas un commentaire publié avant : il reviendrait « à traiter » pour un an.
COMMENT_RETENTION = timedelta(days=365)
# Codes d'erreur des plateformes (_error_kind) :
# - limite de requêtes : le passage du compte s'arrête aussitôt, repris au suivant (Instagram 4, 17, 32, 613 =
#   rate_limited ; limites par cas d'usage 80001-80006 ; 368 : blocage temporaire) ;
# - accès du compte : l'erreur remonte (rien ne sert de lire ses autres vidéos) ;
# - vidéo disparue (média supprimé, commentaires fermés) : la vidéo est laissée jusqu'au prochain changement de son
#   nombre de commentaires, si d'autres vidéos du compte se lisent au même passage (sinon c'est le compte) ;
# - toute autre erreur (passagère, 5xx, réseau, code inconnu) : la vidéo est retentée au passage suivant ; laissée
#   après MAX_VIDEO_FAILURES passages en échec où les autres vidéos se lisent ; MAX_FAILURES_IN_ROW échecs de suite
#   arrêtent le passage du compte.
RATE_LIMIT_CODES = frozenset({"rate_limited", "quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded",
                              "dailyLimitExceeded", "ig_80001", "ig_80002", "ig_80005", "ig_80006", "ig_368",
                              "meta_368"})
ACCOUNT_ERROR_CODES = frozenset({"invalid_token", "scope_missing", "insufficientPermissions", "forbidden", "authError",
                                 "ACCESS_TOKEN_SCOPE_INSUFFICIENT", "PERMISSION_DENIED", "UNAUTHENTICATED"})
GONE_CODES = frozenset({"no_access", "commentsDisabled", "videoNotFound"})
MAX_VIDEO_FAILURES = 3
MAX_FAILURES_IN_ROW = 2
# Relecture complète, YouTube : seulement les vidéos où il manque des commentaires (quota partagé par tout chapote,
# presque entièrement pris par les envois : 1 600 unités chacun).
FULL_GAP_ONLY = frozenset({"youtube"})
# Relecture des vidéos en retard ou complète en cours (_read_videos) : upsert n'ajoute pas les commentaires publiés
# avant COMMENT_RETENTION.
_late_read: ContextVar[bool] = ContextVar("cm_inbox_late_read", default=False)
DM_WINDOW = META_DM_WINDOW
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
    # Clé = code PENDING renvoyé au site (pending("tiktok")), pas un dictionnaire par plateforme.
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
    "routine_api": "Ce compte est géré par la routine : cm n'a pas d'accès à l'API Instagram pour cette action.",
}


def pending(code: str) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, {"code": "permission_pending", "message": PENDING[code]})


def _adapter(platform: str, default: str):
    """Adaptateur de `platform` ; plateforme inconnue : celui de `default`, qui reproduit l'ancienne branche
    « sinon » de la fonction appelante (Instagram ou YouTube selon la fonction : voir chaque appel)."""
    return platforms.find(platform) or platforms.get(default)


def _reconnect_conflicts() -> tuple:
    """`ReconnectRequired` qui donnent 409 « Compte à reconnecter » dans act (Threads, Facebook)."""
    return tuple(a.reconnect_class for a in platforms.INBOX if a.inbox_reconnect_conflict)


def _inbox_errors() -> tuple:
    """Exception de base des clients des plateformes à boîte de réception (ordre : instagram, youtube, threads,
    facebook)."""
    return tuple(a.error_class for a in platforms.INBOX)


def capabilities(platform: str, acc) -> dict:
    """Ce que cm peut faire pour ce compte, et pourquoi pas sinon."""
    # Plateforme inconnue : ancienne branche « sinon » (règles Instagram).
    return _adapter(platform, "instagram").inbox_capabilities(acc)


def effective_caps(platform: str, acc, kind: Optional[str]) -> dict:
    """Capacités d'une ACTION (reply | hide | private_reply) : Instagram officiel sans la permission de cette action →
    confiée à la routine (un commentaire présent ici a été remonté par elle, qui a les accès), comme un compte
    « routine ». Sert à act et aux réponses automatiques par mot-clé (cm_keywords.auto_due)."""
    caps = capabilities(platform, acc)
    known = platforms.find(platform)
    if known is not None and known.inbox_routine_fallback and caps["source"] == "api" \
            and not caps["reply" if kind != "private_reply" else "private_reply"]:
        caps = {**caps, "source": "routine", "reply": True, "hide": True, "private_reply": True}
    return caps


# « Traité MCP » (agent_*) : posé par un client du jeton de service ou du MCP ; `status` (« Traité interface ») n'est
# changé que par une personne (cookie) ou par cm lui-même (règle de mot-clé, commentaire de l'un de mes comptes).
AGENT_ACTIONS = ("flagged", "replied", "private_replied", "hidden", "skipped")
AGENT_OF_KIND = {"reply": "replied", "hide": "hidden", "private_reply": "private_replied"}


def agent_client() -> str:
    """Nom du client du jeton de service (CM_SERVICE_CLIENT, « routine » par défaut)."""
    from src.core.config import settings
    return (settings.CM_SERVICE_CLIENT or "routine")[:48]


# Actions qui ont réellement agi sur la plateforme : un « passé » (skipped) ou une étiquette (flagged) posés ensuite
# ne les effacent pas (rejeu, second passage) ; la règle de mot-clé les exclut (cm_keywords.scan).
AGENT_STRONG = ("replied", "private_replied", "hidden")


def mark_agent(c: CmComment, action: str, by: Optional[str] = None, when: Optional[datetime] = None,
               note: Optional[str] = None, *, force: bool = False) -> None:
    """« Traité MCP » : dernière action d'un agent sur ce commentaire. Ne touche jamais `status`. Ne valide pas.
    Un skipped / flagged n'écrase pas une action plus forte déjà notée (AGENT_STRONG), sauf `force`."""
    if not force and action in ("skipped", "flagged") and c.agent_action in AGENT_STRONG:
        return
    c.agent_processed_at = when or utcnow()
    c.agent_processed_by = (by or agent_client())[:48]
    c.agent_action = action
    c.agent_note = (note or "").strip()[:200] or None


def is_chain(via: Optional[str]) -> bool:
    """Action demandée par une automatisation de Chain Maker (`via = "chain:<règle>"`)."""
    return str(via or "").startswith("chain:")


def is_named_agent(via: Optional[str]) -> bool:
    """Action notée « Traité MCP » au nom de `via` : automatisation de Chain Maker (`chain:<règle>`) ou assistant du
    MCP utilisateur (`mcp:<personne>`, cm_inbox_actions.mcp_via)."""
    return is_chain(via) or str(via or "").startswith("mcp:")


def unmark_queued_agent(c: CmComment) -> None:
    """Action du jeton de service, d'une automatisation ou d'un assistant du MCP utilisateur en file pour la routine,
    annulée ou en échec (routine
    ok=false, étiquette « never », compte déplacé) : le « Traité MCP » posé à la demande est retiré, le commentaire
    revient dans agent=todo (rien n'a été fait sur la plateforme). À appeler AVANT de vider pending_action. Ne valide
    pas."""
    act = c.pending_action or {}
    via = act.get("via")
    mine = via == "service" or (is_named_agent(via) and c.agent_processed_by == str(via)[:48])
    if mine and c.agent_action == AGENT_OF_KIND.get(act.get("type")):
        c.agent_processed_at = c.agent_processed_by = c.agent_action = c.agent_note = None


async def cancel_queued(db: AsyncSession, c: CmComment, error: str) -> None:
    """Action en file pour la routine qui ne sera jamais faite (`error` visible sur le commentaire) : « Traité MCP »
    retiré si c'était l'agent (unmark_queued_agent), envoi de la règle de mot-clé noté en échec si c'était une règle
    (état « failed », historique). Ne valide pas."""
    act = c.pending_action or {}
    via = str(act.get("via") or "")
    unmark_queued_agent(c)
    rid = via.partition(":")[2]
    if via.startswith("rule:") and rid.isdigit():
        from sqlalchemy import update
        from src.models.cm import CmKeywordSend
        await db.execute(update(CmKeywordSend).where(CmKeywordSend.rule_id == int(rid), CmKeywordSend.comment_id == c.id,
                                                     CmKeywordSend.error.is_(None))
                         .values(error=(error or "failed")[:500]).execution_options(synchronize_session=False))
    c.pending_action = None
    c.action_error = (error or "failed")[:500]


def agent_out(c: CmComment) -> Optional[dict]:
    if c.agent_processed_at is None:
        return None
    return {"processed_at": cm.iso(c.agent_processed_at), "by": c.agent_processed_by, "action": c.agent_action,
            "note": c.agent_note}


def comment_out(c: CmComment, names: dict) -> dict:
    a = platforms.find(c.platform)
    return {"id": c.id, "platform": c.platform, "account_id": c.account_id,
            "account_name": names.get((c.platform, c.account_id)), "media_id": c.media_id,
            "video_title": c.video_title, "video_url": c.video_url, "external_id": c.external_id,
            "parent_id": c.parent_external_id, "author": c.author, "author_id": c.author_id, "text": c.text, "like_count": c.like_count,
            "published_at": cm.iso(c.published_at), "status": c.status, "reply_text": c.reply_text,
            "replied_at": cm.iso(c.replied_at), "private_replied_at": cm.iso(c.private_replied_at),
            "pending": (c.pending_action or {}).get("type"), "error": c.action_error,
            "agent": agent_out(c),
            "profile_url": a.profile_url(c.author) if a is not None else None,
            "dm_url": a.dm_url(c.author) if a is not None else None}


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
    created = row is None
    if created:
        if _late_read.get():
            when = cm._parse_time(item.get("timestamp"))
            if when is not None and utcnow() - when > COMMENT_RETENTION:
                return None              # plus vieux que la durée de conservation : ni « à traiter », ni gardé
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
    if created and row.status == "new" and not _late_read.get() \
            and (row.published_at is None or utcnow() - row.published_at < timedelta(days=FRESH_DAYS)):
        cm_events.emit_sync(row, "community.comment.received", kind="comment", dedup="comment:{id}:received",
                            data={"platform": platform, "account_id": acc.id, "media_id": row.media_id,
                                  "external_id": ext})
    return row


def _is_own(acc, platform: str, row: CmComment) -> bool:
    a = platforms.find(platform)
    return a.is_own_comment(acc, row) if a is not None else False


async def _video_title(db: AsyncSession, platform: str, acc_id: int, media_id: str) -> tuple[Optional[str], Optional[str]]:
    v = (await db.execute(select(CmVideo).where(CmVideo.platform == platform, CmVideo.account_id == acc_id,
                                                CmVideo.external_id == media_id))).scalar_one_or_none()
    return (v.title, v.url) if v else (None, None)


async def ingest_routine(db: AsyncSession, acc: InstagramAccount, items: list[dict]) -> int:
    # « instagram » littéral gardé : la routine (outil de bureau) ne gère que des comptes Instagram.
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


def _have_counts(platform: str, acc_id: int):
    """Sous-requête : nombre de commentaires gardés par cm pour chaque média du compte (réponses comprises, comme
    le nombre des plateformes), sans ceux qu'il a masqués (YouTube les retire de son nombre : rejetés)."""
    hidden = or_(CmComment.status == "hidden", func.coalesce(CmComment.agent_action, "") == "hidden")
    return (select(CmComment.media_id.label("media_id"), func.count().label("n"))
            .where(CmComment.platform == platform, CmComment.account_id == acc_id, CmComment.media_id.is_not(None),
                   ~hidden)
            .group_by(CmComment.media_id).subquery())


def _gap_query(platform: str, acc_id: int):
    """Vidéos du compte à relire entièrement : jamais relues entièrement et dont le nombre de commentaires de la
    plateforme (relevé des chiffres, CmVideo.comments) dépasse ceux de cm ; ou relues entièrement mais dont ce nombre a
    changé depuis, même sans écart visible (un commentaire supprimé par son auteur, ou masqué, peut cacher un
    commentaire manquant). Plus grand écart d'abord, puis les plus récentes. Rend (requête, expression de l'écart)."""
    have = _have_counts(platform, acc_id)
    gap = CmVideo.comments - func.coalesce(have.c.n, 0)
    stmt = (select(CmVideo).outerjoin(have, have.c.media_id == CmVideo.external_id)
            .where(CmVideo.platform == platform, CmVideo.account_id == acc_id, CmVideo.comments > 0,
                   or_(and_(CmVideo.inbox_synced_count.is_(None), gap > 0),
                       and_(CmVideo.inbox_synced_count.is_not(None),
                            CmVideo.inbox_synced_count != CmVideo.comments))))
    return stmt, gap


async def gap_videos(db: AsyncSession, platform: str, acc_id: int, limit: Optional[int] = None) -> tuple[list, int]:
    """Vidéos en retard à relire à ce passage (`limit` au plus, GAP_VIDEOS_PER_PASS par défaut) et nombre de celles
    reportées au passage suivant."""
    limit = GAP_VIDEOS_PER_PASS if limit is None else limit
    stmt, gap = _gap_query(platform, acc_id)
    rows = (await db.execute(stmt.order_by(gap.desc(), CmVideo.published_at.desc().nulls_last(), CmVideo.id.desc())
                             .limit(limit))).scalars().all()
    total = len(rows)
    if total >= limit:
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    return list(rows), total - len(rows)


def _full_query(platform: str, acc_id: int):
    """Relecture complète : vidéos du compte jamais relues entièrement (sauf celles qui n'ont aucun commentaire selon le
    relevé des chiffres) ; YouTube (FULL_GAP_ONLY, quota) : seulement celles où il en manque."""
    stmt = select(CmVideo).where(CmVideo.platform == platform, CmVideo.account_id == acc_id,
                                 CmVideo.inbox_synced_at.is_(None))
    if platform in FULL_GAP_ONLY:
        have = _have_counts(platform, acc_id)
        return (stmt.outerjoin(have, have.c.media_id == CmVideo.external_id)
                .where(CmVideo.comments > func.coalesce(have.c.n, 0)))
    return stmt.where(or_(CmVideo.comments.is_(None), CmVideo.comments > 0))


def mark_synced(v: CmVideo, when: Optional[datetime] = None) -> None:
    """Vidéo relue entièrement (ou laissée après trop d'échecs) : son nombre de commentaires du moment est retenu
    (relue de nouveau s'il change), compteur d'échecs remis à zéro."""
    v.inbox_synced_count = v.comments
    v.inbox_synced_at = when or utcnow()
    v.inbox_sync_failures = 0


def _transient(e: Exception) -> bool:
    return str(getattr(e, "code", "") or "") == "network" or bool(getattr(e, "transient", False)) \
        or int(getattr(e, "http_status", 0) or 0) >= 500


def _error_kind(e: Exception) -> str:
    """« limit » (limite de requêtes : arrêter le passage du compte), « account » (accès du compte : laisser remonter),
    « gone » (vidéo supprimée, commentaires fermés) ou « retry » (passagère ou inconnue : retenter au passage suivant).
    Voir RATE_LIMIT_CODES."""
    code = str(getattr(e, "code", "") or "")
    if code in RATE_LIMIT_CODES:
        return "limit"
    if code in ACCOUNT_ERROR_CODES or isinstance(e, _reconnect_errors()):
        return "account"
    if code in GONE_CODES and not _transient(e):
        return "gone"
    return "retry"


async def all_replies(platform: str, fetch, embedded: list, comment_id: str) -> list:
    """Relecture complète (adaptateurs, `deep`) : toutes les réponses d'un commentaire (`fetch`, coroutine du client),
    ou celles incluses quand la plateforme refuse pour ce seul commentaire (supprimé entre la liste et la lecture de ses
    réponses : Instagram 100, YouTube commentNotFound…) : le reste de la vidéo est lu quand même. Limite de requêtes,
    accès du compte et erreurs passagères remontent (la vidéo est retentée au passage suivant)."""
    try:
        return await fetch
    except _inbox_errors() as e:
        if _error_kind(e) in ("limit", "account") or _transient(e):
            raise
        logger.info("cm : réponses du commentaire %s %s illisibles (%s), réponses incluses gardées", platform,
                    comment_id, getattr(e, "code", type(e).__name__))
        return embedded


def _reconnect_errors() -> tuple:
    return tuple(c for c in (a.reconnect_class for a in platforms.INBOX) if isinstance(c, type))


async def _read_videos(db: AsyncSession, a, acc, videos: list, token: str, *, deadline: Optional[float] = None,
                       account_ok: bool = False) -> tuple[int, int, Optional[str]]:
    """Relit entièrement chaque vidéo (commentaires et réponses, toutes les pages) et la note relue ; une validation par
    vidéo. Rend (éléments vus, vidéos relues ou laissées, arrêt : None, « limit » (limite de la plateforme, ou
    MAX_FAILURES_IN_ROW échecs de suite) ou « deadline » (`deadline`, time.monotonic, dépassée)).
    Une erreur de la plateforme ne perd jamais ce qui a été lu de la vidéo avant elle (lignes valides : validées).
    Vidéo disparue ou en échec : laissée (notée relue) ou comptée en échec seulement si le compte se lit à ce passage
    (`account_ok` : vidéos récentes lues, ou une autre vidéo de la liste lue), sinon c'est le compte qui ne se lit pas
    et rien n'est noté. Les erreurs d'accès du compte remontent."""
    import time
    n = done = 0
    stop: Optional[str] = None
    gone: list[int] = []
    failed: list[int] = []
    in_row = 0
    # Une erreur d'accès fait un rollback, qui expire les objets de la session : vidéos relues par leur id.
    acc_id = acc.id
    token_reset = _late_read.set(True)
    try:
        for vid, ext in [(v.id, v.external_id) for v in videos]:
            if deadline is not None and time.monotonic() > deadline:
                stop = "deadline"
                break
            v = await db.get(CmVideo, vid)
            if v is None:
                continue
            try:
                n += await a.sync_video_comments(db, acc, v, token, deep=True)
            except Exception as e:  # noqa: BLE001
                if not isinstance(e, _inbox_errors()):
                    raise
                kind = _error_kind(e)
                if kind == "account":
                    await db.rollback()
                    raise
                await db.commit()              # ce qui a été lu de la vidéo avant l'erreur est gardé
                code = getattr(e, "code", type(e).__name__)
                if kind == "limit":
                    logger.info("cm : commentaires %s %s : limite de la plateforme (%s), suite au prochain passage",
                                a.name, acc_id, code)
                    stop = "limit"
                    break
                (gone if kind == "gone" else failed).append(vid)
                logger.info("cm : commentaires %s %s, vidéo %s non relue (%s)", a.name, acc_id, ext, code)
                in_row += 1
                if in_row >= MAX_FAILURES_IN_ROW:
                    logger.info("cm : commentaires %s %s : %d échecs de suite, suite au prochain passage", a.name,
                                acc_id, in_row)
                    stop = "limit"
                    break
                continue
            mark_synced(v)
            await db.commit()
            done += 1
            in_row = 0
            account_ok = True
    finally:
        _late_read.reset(token_reset)
    if account_ok and (gone or failed):
        # Le compte se lit : ces erreurs sont bien celles des vidéos.
        for vid in gone + failed:
            v = await db.get(CmVideo, vid)
            if v is None:
                continue
            if vid in gone:
                mark_synced(v)                 # disparue : laissée jusqu'au prochain changement de son nombre
                done += 1
                continue
            v.inbox_sync_failures = (v.inbox_sync_failures or 0) + 1
            if v.inbox_sync_failures >= MAX_VIDEO_FAILURES:
                logger.warning("cm : commentaires %s %s, vidéo %s en échec %d fois : laissée jusqu'au prochain "
                               "changement de son nombre de commentaires", a.name, acc_id, v.external_id,
                               v.inbox_sync_failures)
                mark_synced(v)
                done += 1
        await db.commit()
    return n, done, stop


async def sync_account(db: AsyncSession, platform: str, acc, force: bool = False, *, gaps: bool = False,
                       deadline: Optional[float] = None) -> int:
    """Commentaires des vidéos récentes, par l'API (si la permission le permet) : première page de chaque vidéo (1 appel ;
    webhook Instagram, tâche planifiée). `force` : toutes les vidéos (bouton « Relire ») ; sinon, sur YouTube,
    seulement celles dont le nombre de commentaires a changé.
    `gaps` (tâche planifiée, bouton « Relire ») : aussi les vidéos en retard, quel que soit leur âge (gap_videos),
    relues entièrement, GAP_VIDEOS_PER_PASS au plus et jusqu'à `deadline` (time.monotonic) ; le reste au passage
    suivant (journalisé). Une erreur sur une vidéo récente n'empêche pas les vidéos en retard (sauf limite de la
    plateforme ou accès du compte)."""
    caps = capabilities(platform, acc)
    if not caps["read"] or caps["source"] != "api":
        return 0
    acc_id = acc.id
    since = utcnow() - VIDEO_WINDOW
    videos = (await db.execute(select(CmVideo).where(CmVideo.platform == platform, CmVideo.account_id == acc_id,
                                                     CmVideo.published_at >= since)
                               .order_by(CmVideo.published_at.desc()).limit(VIDEOS_PER_ACCOUNT))).scalars().all()
    a = platforms.find(platform)
    if a is None:
        # Plateforme inconnue : anciens défauts « sinon » — jeton YouTube (_token), toutes les vidéos sans filtre
        # (ancienne branche hors YouTube), lecture YouTube (_sync_video) écrite sous le nom reçu.
        n = await _sync_unknown(db, platform, acc, videos)
        await db.commit()
        return n
    late, deferred = (await gap_videos(db, platform, acc_id)) if gaps else ([], 0)
    late_ids = {v.id for v in late}
    token = await a.valid_token(db, acc)
    # Toutes les vidéos ; YouTube sans `force` : seulement celles dont le nombre de commentaires a changé. Une vidéo
    # récente en retard est relue avec les autres en retard (lecture forcée, notée relue).
    recent = [v for v in videos if v.id not in late_ids]
    recent_ok = False
    n = 0
    try:
        n = await a.sync_inbox_videos(db, acc, recent, token, force)
        recent_ok = bool(recent)
    except Exception as e:  # noqa: BLE001
        if not late or not isinstance(e, _inbox_errors()) or _error_kind(e) in ("limit", "account"):
            raise
        await db.commit()                      # ce qui a été lu est gardé ; les vidéos en retard quand même
        logger.info("cm : commentaires récents %s %s non relus (%s)", platform, acc_id,
                    getattr(e, "code", type(e).__name__))
    await db.commit()
    if late:
        recent_ids = {v.id for v in videos}
        late.sort(key=lambda v: v.id not in recent_ids)          # les récentes d'abord, puis le plus grand écart
        got, read, stop = await _read_videos(db, a, acc, late, token, deadline=deadline, account_ok=recent_ok)
        n += got
        if stop or deferred:
            logger.info("cm : commentaires %s %s : %d vidéo(s) en retard relue(s), %d reportée(s) au passage suivant",
                        platform, acc_id, read, deferred + len(late) - read)
    return n


async def backfill(db: AsyncSession, accounts: list[tuple[str, object, int]], *, limit: Optional[int] = None,
                   budget: Optional[float] = None) -> dict:
    """Relecture complète (POST /inbox/sync?full=1) : relit entièrement les vidéos jamais relues de ces comptes
    ((plateforme, modèle, id)), `limit` vidéos (FULL_VIDEOS_PER_CALL) et `budget` secondes (FULL_TIME_BUDGET) au plus
    pour l'appel. Les commentaires anciens ainsi retrouvés arrivent « à traiter » (status new, agent todo) sans
    notification ni réponse automatique par mot-clé (FRESH_DAYS). L'échec d'un compte n'arrête pas les autres.
    Rend `remaining` (vidéos encore à relire des comptes lisibles : rappeler tant que > 0), `blocked` (celles des
    comptes en erreur d'accès, `errors` : rappeler n'y change rien), `stopped` (comptes arrêtés par la limite de la
    plateforme ou des échecs de suite : rappeler plus tard) et `partial` (comptes interrompus par la durée de l'appel :
    rappeler tout de suite)."""
    import time
    limit = FULL_VIDEOS_PER_CALL if limit is None else limit
    deadline = time.monotonic() + (FULL_TIME_BUDGET if budget is None else budget)
    out = {"comments": 0, "videos": 0, "remaining": 0, "blocked": 0, "stopped": [], "partial": [], "errors": []}
    left = limit
    for platform, model, acc_id in accounts:
        a = platforms.find(platform)
        failed = False
        try:
            acc = await db.get(model, acc_id)
            if a is None or acc is None or acc.revoked_at is not None:
                continue
            caps = capabilities(platform, acc)
            if not caps["read"] or caps["source"] != "api":
                continue
            todo = []
            if left > 0 and time.monotonic() < deadline:
                todo = list((await db.execute(_full_query(platform, acc_id)
                                              .order_by(CmVideo.published_at.desc().nulls_last(), CmVideo.id.desc())
                                              .limit(left))).scalars().all())
            if todo:
                token = await a.valid_token(db, acc)
                got, read, stop = await _read_videos(db, a, acc, todo, token, deadline=deadline)
                out["comments"] += got
                out["videos"] += read
                left -= read
                if stop == "limit":
                    out["stopped"].append(f"{platform}:{acc_id}")
                elif stop == "deadline":
                    out["partial"].append(f"{platform}:{acc_id}")
                    left = 0
        except Exception as e:  # noqa: BLE001  (un compte en échec n'arrête pas les autres)
            await db.rollback()
            logger.info("cm : relecture complète %s %s impossible (%s)", platform, acc_id, type(e).__name__)
            out["errors"].append(f"{platform}:{acc_id}")
            failed = True
        try:
            left_here = (await db.execute(select(func.count()).select_from(
                _full_query(platform, acc_id).subquery()))).scalar_one()
            out["blocked" if failed else "remaining"] += left_here
        except Exception:  # noqa: BLE001
            await db.rollback()
    return out


async def _sync_unknown(db: AsyncSession, platform: str, acc, videos: list) -> int:
    """Ancienne branche « sinon » de _token / _sync_video pour un nom hors registre : jeton et lecture YouTube,
    chaque vidéo relue (pas de filtre par nombre de commentaires), lignes écrites sous `platform`. Pas de commit."""
    yt_a = platforms.get("youtube")      # ancien défaut (YouTube) : voir _adapter
    token = await yt_a.valid_token(db, acc)
    n = 0
    for v in videos:
        n += await yt_a.sync_video_comments(db, acc, v, token, as_platform=platform)
    return n


async def sync_one_video(db: AsyncSession, platform: str, acc, v: CmVideo) -> int:
    """Relit tout de suite les commentaires d'une seule vidéo (parcours « discussion » : le commentaire écrit sous la
    publication de test). Même lecture que sync_account ; rien si le compte ne le permet pas. Committe."""
    caps = capabilities(platform, acc)
    if not caps["read"] or caps["source"] != "api":
        return 0
    a = platforms.find(platform)
    if a is None:                             # inconnue : anciens défauts de _token / _sync_video (voir _sync_unknown)
        n = await _sync_unknown(db, platform, acc, [v])
    else:
        n = await a.sync_video_comments(db, acc, v, await a.valid_token(db, acc))
    await db.commit()
    return n


async def sync_due(db: AsyncSession, batch: int = 10) -> None:
    """Tâche planifiée : relit les commentaires des comptes qui le permettent (toutes les 15 min ; 5 min pour un
    compte visé par une réponse automatique par mot-clé)."""
    done = 0
    from src.services import cm_keywords          # comptes avec une réponse automatique : relus toutes les 5 min
    fast = await cm_keywords.auto_accounts(db)
    for a in platforms.INBOX:
        platform, model = a.name, a.model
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
            every = a.inbox_sync_every
            if a.keyword_triggers and (platform, acc.id) in fast:
                every = min(every, cm_keywords.AUTO_SYNC_EVERY)
            if not await sync_lock.claim(f"{platform}:{acc.id}:{int(utcnow().timestamp() // every.total_seconds())}"):
                continue
            try:
                await sync_account(db, platform, acc, gaps=True)
            except Exception as e:                 # une erreur de compte n'arrête pas les autres
                logger.info("cm : commentaires %s %s non relus (%s)", platform, acc_id, type(e).__name__)
                await db.rollback()
            done += 1


# --------------------------------------------------------------------------
# Actions
# --------------------------------------------------------------------------

async def act(db: AsyncSession, c: CmComment, acc, kind: str, text: Optional[str], user_id: int,
              via: Optional[str] = None) -> CmComment:
    """kind : reply | hide | private_reply. Par l'API, ou mis en file pour la routine. `via = "service"` : demandé avec
    le jeton de service (noté dans la file : une étiquette « never » posée ensuite l'annule, services/cm_flags) ; le
    statut ne change pas, l'action est notée « Traité MCP » (agent_*). `via = "rule:<id>"` : règle de mot-clé (cm
    lui-même : statut comme pour une personne). `via = "chain:<règle>"` : automatisation (statut comme une règle de
    mot-clé, et « Traité MCP » à son nom, en file dès la demande)."""
    known = platforms.find(c.platform)
    if known is not None and not known.has_inbox:
        raise pending("tiktok")         # seule plateforme sans boîte de réception (code PENDING « tiktok »)
    if kind == "private_reply" and not (known is not None and known.supports_private_reply):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Réponse privée : Instagram et Pages Facebook seulement.")
    # Instagram officiel sans la permission : un commentaire présent ici a été remonté par la
    # routine, qui a les accès -> l'action lui est confiée (comme pour un compte « routine »).
    caps = effective_caps(c.platform, acc, kind)
    # Code PENDING de la permission manquante ; plateforme inconnue : ancienne branche « sinon » (Instagram).
    codes = _adapter(c.platform, "instagram")
    if not caps["reply" if kind == "reply" else "hide" if kind == "hide" else "private_reply"]:
        raise pending(codes.inbox_pending_code(kind))
    if kind == "private_reply" and c.published_at and utcnow() - c.published_at > timedelta(days=PRIVATE_REPLY_DAYS):
        where = known.label             # réponse privée : Instagram ou Facebook seulement (contrôlé plus haut)
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"{where} n'autorise la réponse privée que 7 jours après le commentaire : écrivez-lui depuis {where}.")
    if kind == "private_reply" and c.private_replied_at:
        raise HTTPException(status.HTTP_409_CONFLICT, "Une réponse privée a déjà été envoyée pour ce commentaire.")
    now = utcnow()
    if caps["source"] == "routine":
        c.pending_action = {"type": kind, "text": text, "by": user_id, "at": now.isoformat(), **({"via": via} if via else {})}
        c.action_error = None
        if via == "service" or is_chain(via):
            # L'agent a décidé : « Traité MCP » dès la demande, pour que la file des routines (agent=todo) ne
            # réponde pas en même temps.
            mark_agent(c, AGENT_OF_KIND[kind], by=via if is_chain(via) else None, when=now)
        await db.commit()
        return c
    try:
        await call_platform(db, c, acc, kind, text)
    except _reconnect_conflicts():
        raise HTTPException(status.HTTP_409_CONFLICT, "Compte à reconnecter (page Comptes).")
    except _inbox_errors() as e:
        code = getattr(e, "code", "")
        if code in ("scope_missing", "insufficientPermissions", "forbidden", "ACCESS_TOKEN_SCOPE_INSUFFICIENT",
                    "PERMISSION_DENIED"):
            raise pending(codes.inbox_pending_code(None))
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, e.describe() if hasattr(e, "describe") else str(e))
    done(c, kind, text, user_id, now, via=via)
    await db.commit()
    return c


async def call_platform(db: AsyncSession, c: CmComment, acc, kind: str, text: Optional[str]) -> None:
    """Fait `kind` (reply | hide | private_reply) par l'API de la plateforme (jeton lu par l'adaptateur) ; les erreurs
    de l'adaptateur remontent telles quelles. Plateforme inconnue : adaptateur YouTube."""
    a = _adapter(c.platform, "youtube")
    if kind == "reply":
        await a.reply_comment(db, acc, c, text)
    elif kind == "hide":
        await a.hide_comment(db, acc, c, True)
    else:
        await a.private_reply(db, acc, c, text)


async def unhide(db: AsyncSession, c: CmComment, acc) -> None:
    """« Remettre à traiter » un commentaire masqué (par une personne, ou par un agent avec le jeton de service : le
    statut est resté « new », agent_action « hidden ») : il redevient visible sur la plateforme."""
    if (c.status != "hidden" and c.agent_action != "hidden") or acc is None \
            or capabilities(c.platform, acc)["source"] != "api":
        return
    a = platforms.find(c.platform)
    try:
        if a is not None and a.has_inbox:
            await a.hide_comment(db, acc, c, False)
    except _inbox_errors() as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, e.describe() if hasattr(e, "describe") else str(e))


def done(c: CmComment, kind: str, text: Optional[str], user_id: Optional[int], when: datetime,
         via: Optional[str] = None) -> None:
    """Action faite (par l'API ou par la routine). Demandée par le jeton de service (`via = "service"`) : la réponse
    est notée (texte, heure) mais le statut ne change pas ; « Traité MCP » à la place (agent_*). Demandée par une
    automatisation (`via = "chain:<règle>"`) ou un assistant du MCP utilisateur (`via = "mcp:<personne>"`) : statut
    changé, et « Traité MCP » à son nom."""
    agent = via == "service"
    if kind == "reply":
        c.reply_text, c.replied_at, c.replied_by_user_id = text, when, user_id
        if not agent:
            c.status = "replied"
    elif kind == "hide":
        if not agent:
            c.status = "hidden"
    else:
        c.private_replied_at = when
        if not agent and c.status == "new":
            c.status = "contacted"
    if (agent or is_named_agent(via)) and kind in AGENT_OF_KIND:
        mark_agent(c, AGENT_OF_KIND[kind], by=via if is_named_agent(via) else None, when=when)
    c.pending_action = None
    c.action_error = None


async def account_of(db: AsyncSession, platform: str, account_id: int):
    a = platforms.find(platform)
    model = a.model if a is not None and a.has_inbox else None
    return await db.get(model, account_id) if model else None


def dm_window_open(messages: list[dict], me) -> bool:
    """Instagram : on ne peut écrire que dans les 24 h qui suivent le dernier message de la personne. `me` : id du
    compte, ou ses ids (Instagram : ig_user_id ET ig_app_user_id, ses messages pouvant porter l'un ou l'autre)."""
    own = {str(me)} if isinstance(me, (str, int)) or me is None else {str(i) for i in me if i}
    for m in messages:
        if str((m.get("from") or {}).get("id")) not in own:
            t = cm._parse_time(m.get("created_time"))
            return bool(t and utcnow() - t < DM_WINDOW)
    return False


__all__ = ["capabilities", "effective_caps", "gap_videos", "backfill", "mark_synced", "mark_agent", "is_chain", "is_named_agent", "unmark_queued_agent", "cancel_queued", "agent_out", "comment_out", "ingest_routine", "sync_due", "act", "done", "pending", "IG_MODE_API"]
