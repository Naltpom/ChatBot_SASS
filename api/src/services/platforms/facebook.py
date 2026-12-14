"""Adaptateur Pages Facebook : ce qui distingue les Pages Facebook des autres plateformes de Chapote CM.

Textes (+ lien), photos, posts à plusieurs photos (kind « carousel », 2 à 10 photos), stories (photo, ou vidéo de 3 à
60 s) et vidéos (Reel ou vidéo classique) publiés sur une Page ; commentaires de la Page (lire,
répondre, masquer, réponse privée Messenger) ; messages Messenger ; rappels Meta (désautorisation, suppression des
données) vérifiés avec la clé de l'app Facebook (META_APP_SECRET, via fb.parse_signed_request), jamais celle d'une
autre app. Jetons de Page : sans expiration (pas de rafraîchissement planifié).

Code repris tel quel (mêmes appels, mêmes messages, même ordre des contrôles et des effets) depuis :
- cm_service : branches facebook de account_name, account_slug, account_avatar, stats_available, can_publish,
  account_view, account_status, normalize_options, check_video_for, check_image_for ; `_sync_facebook` ;
- cm_jobs : `_dispatch_facebook`, `_publish_facebook_now`, `_follow_facebook` (branche facebook de follow_target) ;
- cm_inbox : branches facebook de `capabilities`, `_is_own`, `_fb_item`, `_sync_video`, `_token`, `act` (code
  PENDING, réponse, masquage, réponse privée), `unhide` ;
- routers/cm_inbox : `_me`, `_live_ids`, `_dm_token`, `conversations`, `conversation`, `wait_messages` (abonnement
  de la Page), `send` ; services/cm_inbox_messages : partie Facebook de `dm_account` (permission Messenger) ;
- services/cm_posts._plan_targets (texte vide, taille d'image) ; routers/cm_meta (`_signed_user` : clé de l'app Facebook,
  `_revoke_meta_user` : profil effacé, `remove_facebook` : avertissement, `facebook_webhook_verify` : jeton).

Client Meta (`facebook_service`, sur meta_graph) appelé par attribut de module : les tests remplacent
meta_graph._transport (et peuvent remplacer n'importe quel `fb.*`). cm_service, cm_jobs, cm_inbox et ig_live sont
importés dans les fonctions (cycles d'import) et leurs valeurs (CONTAINER_TIMEOUT, DISPATCHING_TIMEOUT, fail_target…)
relues au moment de l'appel. Journalisation : mêmes messages, même logger (`src.services.cm_jobs`) ; jamais de jeton
(seulement `e.log_ref()`).
"""
import logging
from datetime import datetime
from typing import Any, Optional

from fastapi import HTTPException, status

from src.core.config import settings
from src.models.cm import (
    POST_KIND_CAROUSEL,
    POST_KIND_IMAGE,
    POST_KIND_STORY,
    POST_KIND_TEXT,
    POST_KIND_VIDEO,
    T_PUBLISHING,
    FacebookPage,
)
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services.platforms import options as opt
from src.services.platforms.base import (META_DM_WINDOW, META_PRIVATE_REPLY_WINDOW, Fail, PlatformAdapter, _link,
                                        _slugify, _with_hashtags, bad, meta_fail)

# Même logger que l'ancien code d'envoi et de suivi (cm_jobs) : mêmes lignes de journal, même filtrage.
_jobs_logger = logging.getLogger("src.services.cm_jobs")

DM_WINDOW_MESSAGE = "Messenger n'autorise une réponse que dans les 24 h qui suivent le dernier message de la personne."

DISCONNECT_WARNING = ("Jeton supprimé de Chapote. Pour retirer aussi l'accès côté Facebook : Paramètres et "
                      "confidentialité > Paramètres > Intégrations professionnelles.")


def _fb_item(c: dict) -> dict:
    """Commentaire de l'API Graph -> élément de cm_inbox.upsert (ancien cm_inbox._fb_item)."""
    frm = c.get("from") or {}
    return {"id": c.get("id"), "text": c.get("message"), "username": frm.get("name"), "user_id": frm.get("id"),
            "like_count": c.get("like_count"), "timestamp": c.get("created_time")}


async def _publish_facebook_now(db, t, post, acc: FacebookPage) -> None:
    """Texte (+ lien), photo, plusieurs photos ou story photo sur une Page : publiés tout de suite (pas de traitement
    à suivre). Plusieurs photos et story : photos envoyées d'abord sans être publiées (published=false)."""
    from src.services import cm_jobs
    from src.services import cm_service as cm
    o = t.options or {}
    try:
        token = await fb.valid_token(db, acc)
        t.status = T_PUBLISHING
        await db.commit()
        if post.kind == POST_KIND_TEXT:
            t.external_id = await fb.publish_feed(token, acc.page_id, o.get("description") or "", o.get("link"))
        elif post.kind == POST_KIND_CAROUSEL:
            ids = [await fb.upload_unpublished_photo(token, acc.page_id,
                                                     cm.media_url(t, it.get("mime"), i, path=it.get("path")))
                   for i, it in enumerate(post.items or [])]
            t.external_id = await fb.publish_photos(token, acc.page_id, ids, o.get("description") or "")
        elif post.kind == POST_KIND_STORY:
            photo = await fb.upload_unpublished_photo(token, acc.page_id,
                                                      cm.media_url(t, post.mime_type, path=post.media_path))
            t.external_id = await fb.publish_photo_story(token, acc.page_id, photo)
        else:
            body = await fb.publish_photo(token, acc.page_id, cm.media_url(t, post.mime_type, path=post.media_path),
                                          o.get("description") or "")
            t.external_id = str(body.get("post_id") or body["id"])
        t.url = await fb.post_permalink(token, t.external_id)
    except fb.ReconnectRequired:
        raise Fail("reconnect_required", fb.ERROR_MESSAGES["invalid_token"])
    except fb.FacebookError as e:
        _jobs_logger.info("cm : publication Facebook de la cible %s refusée (%s)", t.id, e.log_ref())
        raise meta_fail("facebook", acc.id, e)
    if t.notice and "Nouvel essai automatique" in t.notice:
        t.notice = None
    await cm_jobs._record_published(db, t, post)
    await db.commit()


class Adapter(PlatformAdapter):
    name = "facebook"
    text_option = "description"
    title_option = "title"
    label = "Facebook"
    account_label = "Page Facebook"
    access_label = "Cette Page Facebook"
    ext_key = "page_id"
    name_cols = ("name", "username", "page_id")
    model = FacebookPage
    service = fb
    kinds = ("video", "image", "text", "carousel", "story")
    reusable_options = ("format",)
    carousel_max = fb.CAROUSEL_MAX
    carousel_videos = False          # plusieurs photos seulement
    error_name = "FacebookError"

    oauth_state_scope = "facebook_oauth"
    pulls_media = True
    clears_token_on_invalid = True
    stats_metrics = ("followers", "views", "likes", "comments")   # likes = réactions ; ni partages ni enregistrements
    meta_user_attr = "fb_user_id"
    deletion_subject = "vos Pages Facebook"
    inbox_rank = 3
    inbox_reconnect_conflict = True
    supports_private_reply = True
    supports_dm = True
    dm_pending_code = "messages_fb"
    pushes_dm = True                 # webhook « messages » de la Page
    private_reply_window = META_PRIVATE_REPLY_WINDOW
    dm_reply_window = META_DM_WINDOW
    oauth_unavailable_message = "La connexion Facebook n'est pas encore disponible (configuration Meta en cours)."
    oauth_too_many_message = "Trop de tentatives de connexion Facebook. Réessayez dans une heure."
    oauth_bad_state_message = ("Lien de connexion Facebook invalide ou expiré : relancez « Connecter une Page "
                               "Facebook ».")
    oauth_incomplete_message = "Réponse Facebook incomplète : réessayez."

    # ---- Affichage ---------------------------------------------------------------------------------------
    def account_name(self, acc) -> Optional[str]:
        return acc.name or (f"@{acc.username}" if acc.username else None)

    def slug_handle(self, acc) -> str:
        # `or acc.page_id` conservé tel quel (jamais atteint : _slugify rend au moins « compte »).
        return acc.username or _slugify(acc.name or "") or acc.page_id

    def avatar(self, acc) -> Optional[str]:
        return acc.picture_url

    # ---- État du compte ----------------------------------------------------------------------------------
    def stats_available(self, acc) -> bool:
        return fb.has_scope(acc, fb.SCOPE_ENGAGEMENT)

    def can_publish(self, acc) -> bool:
        return fb.is_enabled() and fb.can_publish(acc)

    def missing_scopes(self, acc) -> list[str]:
        return fb.missing_scopes(acc)

    def view_extras(self, acc) -> dict[str, Any]:
        return {"username": acc.username, "page_id": acc.page_id, "category": acc.category,
                "missing_scopes": fb.missing_scopes(acc)}

    # ---- Publication -------------------------------------------------------------------------------------
    def normalize_options(self, acc, options: dict, post_title: str, post_caption: str) -> dict:
        o = options or {}
        desc = str(o.get("description") if o.get("description") is not None else
                   (o.get("caption") if o.get("caption") is not None else (post_caption or "")))
        desc = _with_hashtags(desc, o.get("hashtags"))
        if len(desc) > fb.DESCRIPTION_MAX:
            raise bad(f"Facebook : description trop longue ({fb.DESCRIPTION_MAX} caractères maximum).")
        fmt = o.get("format") or "auto"
        if fmt not in fb.FORMATS:
            raise bad("Facebook : format inconnu (« reel » ou « video »).")
        title = str(o.get("title") if o.get("title") is not None else (post_title or "")).strip()
        if len(title) > fb.TITLE_MAX:
            raise bad(f"Facebook : titre trop long ({fb.TITLE_MAX} caractères maximum).")
        return {"description": desc, "format": fmt, "title": title or None, "link": _link(o.get("link"), "Facebook")}

    def options_schema(self, kind: str) -> dict:
        return opt.assemble(kind, self.kinds, {
            "description": opt.text("Texte Facebook", "Facebook text", fb.DESCRIPTION_MAX),
            "format": opt.choice("Format", "Format", opt.labelled(fb.FORMATS, {
                "auto": ("Automatique", "Automatic"), "reel": ("Reel", "Reel"),
                "video": ("Vidéo classique", "Regular video")}), "auto"),
            # Un Reel ignore le titre : seulement en vidéo classique, ou en automatique si la durée l'impose.
            **opt.when({"format": ["auto", "video"]}, title=opt.text("Titre de la vidéo", "Video title", fb.TITLE_MAX)),
            "link": opt.text("Lien", "Link"),
        }, only={"description": (POST_KIND_VIDEO, POST_KIND_IMAGE, POST_KIND_TEXT, POST_KIND_CAROUSEL),
                 "format": (POST_KIND_VIDEO,), "title": (POST_KIND_VIDEO,), "link": (POST_KIND_TEXT,)})

    def check_video(self, acc, mime: str, duration: float, size: int) -> Optional[str]:
        if mime not in fb.ALLOWED_MIME:
            return "Facebook : format non pris en charge (MP4 ou MOV)."
        if duration > fb.MAX_DURATION_SEC:
            return "Facebook : vidéo trop longue."
        if size > fb.MAX_VIDEO_SIZE:
            return "Facebook : vidéo trop volumineuse (1 Go maximum)."
        return None

    def check_image(self, mime: Optional[str], size: int) -> Optional[str]:
        if mime not in fb.IMAGE_MIME:
            return "Facebook : image au format JPEG ou PNG seulement."
        if size > fb.MAX_IMAGE_SIZE:
            return "Facebook : image trop lourde (10 Mo maximum)."
        return None

    def image_max_bytes(self) -> Optional[int]:
        return fb.MAX_IMAGE_SIZE

    def check_story(self, acc, mime: Optional[str], duration: Optional[float], size: int) -> Optional[str]:
        if (mime or "").startswith("image/"):
            return self.check_image(mime, size)
        if mime not in fb.ALLOWED_MIME:
            return "Facebook : format de story non pris en charge (photo, ou vidéo MP4 ou MOV)."
        if duration is None or duration < fb.STORY_MIN_SEC or duration > fb.STORY_MAX_SEC:
            return f"Facebook : une story vidéo dure de {fb.STORY_MIN_SEC} à {fb.STORY_MAX_SEC} s."
        if size > fb.MAX_VIDEO_SIZE:
            return "Facebook : vidéo trop volumineuse (1 Go maximum)."
        return None

    def check_text_post(self, options: dict) -> Optional[str]:
        # Publication sans fichier (natures de TEXT_POST_KINDS) : options déjà normalisées.
        if not (options.get("description") or options.get("link")):
            return "Facebook : écrivez un texte ou donnez un lien."
        return None

    async def dispatch(self, db, t, post) -> None:
        """Ancien cm_jobs._dispatch_facebook : texte / photo publiés tout de suite (_publish_facebook_now) ; vidéo
        envoyée par lien signé en Reel ou en vidéo classique (traitement suivi ensuite par `follow`)."""
        from src.services import cm_service as cm
        acc = await db.get(FacebookPage, t.account_id)
        if acc is None or acc.revoked_at is not None:
            raise Fail("account_removed", "Cette Page Facebook a été déconnectée.")
        if not fb.is_enabled():
            raise Fail("disabled", "La connexion Facebook n'est pas disponible pour le moment.")
        if not fb.can_publish(acc):
            raise Fail("scope_missing", fb.ERROR_MESSAGES["scope_missing"])
        o = t.options or {}
        story_video = post.kind == POST_KIND_STORY and not (post.mime_type or "").startswith("image/")
        if post.kind in (POST_KIND_TEXT, POST_KIND_IMAGE, POST_KIND_CAROUSEL) or (
                post.kind == POST_KIND_STORY and not story_video):
            await _publish_facebook_now(db, t, post, acc)
            return
        if story_video:
            await self._send_video_story(db, t, post, acc)
            return
        fmt = fb.pick_format(o.get("format"), post.duration_sec)
        if fmt == "reel" and not fb.reel_ok(post.duration_sec):
            fmt = "video"
            t.notice = "Vidéo trop longue ou trop courte pour un Reel Facebook : publiée en vidéo classique."
        try:
            token = await fb.valid_token(db, acc)
            t.status = T_PUBLISHING
            t.options = {**o, "published_as": fmt}
            await db.commit()
            url = cm.media_url(t, post.mime_type, path=post.media_path)
            if fmt == "reel":
                video_id, upload_url = await fb.start_reel(token, acc.page_id)
                t.ig_container_id = video_id
                await db.commit()
                await fb.upload_reel_from_url(token, video_id, url, upload_url)
                await fb.finish_reel(token, acc.page_id, video_id, o.get("description") or "", None)
            else:
                video_id = await fb.publish_video_from_url(token, acc.page_id, url, o.get("description") or "",
                                                           o.get("title") or None)
                t.ig_container_id = video_id
        except fb.ReconnectRequired:
            raise Fail("reconnect_required", fb.ERROR_MESSAGES["invalid_token"])
        except fb.FacebookError as e:
            _jobs_logger.info("cm : envoi Facebook de la cible %s refusé (%s)", t.id, e.log_ref())
            raise meta_fail("facebook", acc.id, e)
        if t.notice and "Nouvel essai automatique" in t.notice:
            t.notice = None
        await db.commit()

    async def _send_video_story(self, db, t, post, acc) -> None:
        """Story vidéo (Page Stories API) : session d'envoi, vidéo téléchargée par Meta (lien signé), publication ;
        le traitement est suivi par `follow` (comme un Reel)."""
        from src.services import cm_service as cm
        o = t.options or {}
        try:
            token = await fb.valid_token(db, acc)
            t.status = T_PUBLISHING
            t.options = {**o, "published_as": "story"}
            await db.commit()
            video_id, upload_url = await fb.start_video_story(token, acc.page_id)
            t.ig_container_id = video_id
            await db.commit()
            await fb.upload_reel_from_url(token, video_id, cm.media_url(t, post.mime_type, path=post.media_path),
                                          upload_url)
            await fb.finish_video_story(token, acc.page_id, video_id)
        except fb.ReconnectRequired:
            raise Fail("reconnect_required", fb.ERROR_MESSAGES["invalid_token"])
        except fb.FacebookError as e:
            _jobs_logger.info("cm : story Facebook de la cible %s refusée (%s)", t.id, e.log_ref())
            raise meta_fail("facebook", acc.id, e)
        if t.notice and "Nouvel essai automatique" in t.notice:
            t.notice = None
        await db.commit()

    async def follow(self, db, t, post, now) -> None:
        """Ancien cm_jobs._follow_facebook (follow_target commite après)."""
        from src.services import cm_jobs
        if not t.ig_container_id:
            if now - t.updated_at > cm_jobs.DISPATCHING_TIMEOUT:
                cm_jobs.fail_target(t, "container_missing", "L'envoi à Facebook a été interrompu. Réessayez.")
            return
        acc = await db.get(FacebookPage, t.account_id)
        if acc is None or acc.revoked_at is not None:
            cm_jobs.fail_target(t, "account_removed", "Cette Page Facebook a été déconnectée.")
            return
        try:
            token = await fb.valid_token(db, acc)
            st = await fb.video_status(token, t.ig_container_id)
            state = fb.video_state(st)
            if state == "ready":
                t.external_id = t.ig_container_id
                t.url = fb.permalink(st.get("permalink_url")) or t.url
                await cm_jobs._record_published(db, t, post)
            elif state == "error":
                err = fb.video_error(st)
                cm_jobs.fail_target(t, "video_error", fb.ERROR_MESSAGES["video_error"] + (f" ({err})" if err else ""))
            elif now - t.updated_at > cm_jobs.CONTAINER_TIMEOUT:
                cm_jobs.fail_target(t, "video_timeout", fb.ERROR_MESSAGES["video_timeout"])
        except fb.ReconnectRequired:
            cm_jobs.fail_target(t, "reconnect_required", fb.ERROR_MESSAGES["invalid_token"])
        except fb.FacebookError as e:
            if e.code == "invalid_token":
                acc.needs_reconnect = True
                cm_jobs.fail_target(t, e.code, e.describe())
            else:
                _jobs_logger.info("cm : suivi Facebook de la cible %s en attente (%s)", t.id, e.log_ref())

    # ---- Statistiques ------------------------------------------------------------------------------------
    async def sync_stats(self, db, acc, full: bool = False):
        """Ancien cm_service._sync_facebook : infos de la Page, vidéos récentes, vues par tournées
        (cm_service._insight_pick ; `fb.video_views` sans try, comme avant), abonnés ; rend le relevé (commité)."""
        from src.services import cm_service as cm
        token = await fb.valid_token(db, acc)
        info = await fb.page_info(token, acc.page_id)
        acc.name = info.get("name") or acc.name
        acc.username = info.get("username") or acc.username
        acc.picture_url = fb.page_picture(info) or acc.picture_url
        videos = await fb.recent_videos(token, acc.page_id, limit=50)
        known = await cm._known_videos(db, "facebook", acc.id)
        pick = cm._insight_pick(videos, known, full) if fb.has_scope(acc, fb.SCOPE_INSIGHTS) else set()
        views_total = []
        for v in videos:
            views = None
            if v["id"] in pick:
                views = await fb.video_views(token, v["id"], bool(v.get("_reel")))
            old = known.get(str(v["id"]))
            views_total.append(views if views is not None else (old.views if old else None))
            await cm.upsert_video(db, "facebook", acc.id, str(v["id"]), title=v.get("description") or v.get("title"),
                                  url=fb.permalink(v.get("permalink_url")), thumbnail_url=v.get("picture"),
                                  published_at=cm._parse_time(v.get("created_time")), duration_sec=v.get("length"),
                                  views=views, likes=fb.summary_count(v, "reactions"),
                                  comments=fb.summary_count(v, "comments"))
        row = await cm.save_snapshot(db, "facebook", acc.id,
                                     followers=cm._num(info.get("followers_count"))
                                     if info.get("followers_count") is not None
                                     else cm._num(info.get("fan_count")),
                                     views=cm._sum(views_total),
                                     likes=cm._sum(fb.summary_count(v, "reactions") for v in videos),
                                     videos=len(videos))
        await db.commit()
        return row

    # ---- Jetons ------------------------------------------------------------------------------------------
    async def valid_token(self, db, acc) -> str:
        return await fb.valid_token(db, acc)

    # refresh_tokens_due : défaut (rien) — jeton de Page tiré d'un jeton utilisateur long, sans expiration.
    # revoke_remote : défaut (rien) — l'accès se retire dans Facebook (disconnect_warning).

    # ---- Boîte de réception ------------------------------------------------------------------------------
    def inbox_capabilities(self, acc) -> dict[str, Any]:
        from src.services import cm_inbox
        r, m = fb.has_scope(acc, fb.SCOPE_ENGAGEMENT), fb.has_scope(acc, fb.SCOPE_MANAGE_ENGAGEMENT)
        dm = fb.has_scope(acc, fb.SCOPE_MESSAGING)
        return {"read": r, "reply": m, "hide": m, "private_reply": dm, "messages": dm, "source": "api",
                "reconnect": not (r and m and dm), "notice": None if r and m and dm else cm_inbox.PENDING["reconnect_fb"]}

    def is_own_comment(self, acc, row) -> bool:
        return bool(row.author_id) and row.author_id == str(getattr(acc, "page_id", "") or "")

    def inbox_pending_code(self, kind: Optional[str]) -> str:
        # cm_inbox.act : même code pour reply / hide / private_reply et pour une erreur de permission.
        return "reconnect_fb"

    async def sync_video_comments(self, db, acc, video, token: str, deep: bool = False) -> int:
        """Ancienne branche facebook de cm_inbox._sync_video : commentaires d'une publication et leurs réponses (un
        niveau, 50 au plus) ; `deep` : toutes les pages, et toutes les réponses quand la liste incluse est tronquée.
        Pas de commit."""
        from src.services import cm_inbox
        n = 0
        comments = await (fb.object_comments(token, video.external_id, max_items=fb.COMMENTS_MAX) if deep
                          else fb.object_comments(token, video.external_id))
        for c in comments:
            if await cm_inbox.upsert(db, acc, "facebook", _fb_item(c), media_id=video.external_id, title=video.title,
                                     url=video.url):
                n += 1
            replies = (c.get("comments") or {}).get("data") or []
            if deep and c.get("id") and fb.replies_truncated(c):          # plus de 50 réponses : toutes, à part
                cid = str(c["id"])
                replies = await cm_inbox.all_replies("facebook", fb.comment_replies(token, cid), replies, cid)
            for r in replies:
                if await cm_inbox.upsert(db, acc, "facebook", _fb_item(r), media_id=video.external_id,
                                         title=video.title, url=video.url, parent=c.get("id")):
                    n += 1
        return n

    async def reply_comment(self, db, acc, c, text: str) -> None:
        token = await fb.valid_token(db, acc)
        await fb.reply_comment(token, c.external_id, text or "")

    async def hide_comment(self, db, acc, c, hidden: bool) -> None:
        # act : jeton puis masquage (True) ; unhide : `fb.hide_comment(await fb.valid_token(…), ext, False)`.
        token = await fb.valid_token(db, acc)
        await fb.hide_comment(token, c.external_id, hidden)

    async def private_reply(self, db, acc, c, text: str) -> None:
        token = await fb.valid_token(db, acc)
        await fb.private_reply(token, acc.page_id, c.external_id, text or "")

    # ---- Messages privés Messenger (routers/cm_inbox) -----------------------------------------------------
    def dm_check(self, acc) -> None:
        # Partie Facebook de services/cm_inbox_messages.dm_account (après le contrôle d'accès 404 de `account`).
        from src.services import cm_inbox
        if not fb.has_scope(acc, fb.SCOPE_MESSAGING):
            raise cm_inbox.pending("messages_fb")

    def dm_self_id(self, acc) -> str:
        return str(acc.page_id)

    def dm_live_ids(self, acc) -> list[str]:
        return [i for i in (acc.page_id,) if i]

    async def dm_conversations(self, token: str, me: str) -> list[dict]:
        # Les erreurs passent au routeur (scope_missing -> pending(dm_pending_code), sinon 502).
        return await fb.conversations(token, me)

    async def dm_messages(self, token: str, conversation_id: str) -> list[dict]:
        return await fb.conversation_messages(token, conversation_id)

    async def dm_subscribe(self, db, acc) -> None:
        # routers/cm_inbox.wait_messages : l'appelant attrape et journalise.
        await fb.subscribe_page(await fb.valid_token(db, acc), acc.page_id)

    async def dm_send(self, db, acc, conversation_id: str, recipient_id: str, text: str) -> str:
        """Envoi Messenger de routers/cm_inbox.send, après les gardes de services/cm_inbox_messages.dm_sender.
        Jeton comme `_dm_token` (à reconnecter -> 409, hors try) ; fenêtre de 24 h -> 409 ; toute erreur Facebook
        de la lecture ou de l'envoi -> 502 (try global). Signal ig_live.mark après l'envoi."""
        from src.services import cm_inbox
        from src.services import ig_live
        try:
            token = await fb.valid_token(db, acc)
        except (fb.ReconnectRequired, ig.ReconnectRequired):     # = routers/cm_inbox._dm_token
            raise HTTPException(status.HTTP_409_CONFLICT, "Compte à reconnecter (page Comptes).")
        try:
            msgs = await fb.conversation_messages(token, conversation_id)
            if not cm_inbox.dm_window_open(msgs, acc.page_id):
                raise HTTPException(status.HTTP_409_CONFLICT, DM_WINDOW_MESSAGE)
            mid = await fb.send_message(token, acc.page_id, recipient_id, text.strip())
        except fb.FacebookError as e:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, e.describe())
        await ig_live.mark(self.dm_live_ids(acc))
        return mid

    async def dm_reply(self, db, acc, sender_id: str, text: str, received_at: Optional[datetime]) -> str:
        from src.services import ig_live
        if not self.dm_window_open(received_at):
            raise HTTPException(status.HTTP_409_CONFLICT, {"code": "dm_window_closed", "message": DM_WINDOW_MESSAGE})
        token = await fb.valid_token(db, acc)
        mid = await fb.send_message(token, acc.page_id, sender_id, (text or "").strip())
        await ig_live.mark(self.dm_live_ids(acc))
        return mid

    # ---- Conformité Meta (routers/cm_meta) ----------------------------------------------------------------
    def parse_signed_request(self, signed_request: str) -> Optional[dict]:
        # Vérifié avec la clé de l'app Facebook (META_APP_SECRET, lue par le client à l'appel), jamais celle de
        # l'app Threads ou Instagram.
        return fb.parse_signed_request(signed_request)

    def webhook_verify_token(self) -> Optional[str]:
        return settings.FACEBOOK_WEBHOOK_VERIFY_TOKEN

    def erase_profile(self, acc) -> None:
        # routers/cm_meta._revoke_meta_user(erase=True), branche Facebook.
        acc.picture_url = None
        acc.fb_user_id = None
        acc.tasks = None

    def disconnect_warning(self, acc) -> Optional[str]:
        # routers/cm_meta.remove_facebook
        return DISCONNECT_WARNING

    # ---- Divers (assistant, parcours) ---------------------------------------------------------------------
    def own_ids(self, acc) -> tuple[set, set]:
        # cm_discussion._own_ids : un commentaire de la Page a from.id = page_id (_fb_item fournit toujours
        # user_id = from.id). On ne compare que l'id, comme is_own_comment : le nom affiché n'est pas unique (un
        # visiteur homonyme de la Page ne doit pas apparaître comme « c'est vous »).
        if acc is None:
            return set(), set()
        return {str(acc.page_id)} - {"None", ""}, set()

    def assistant_draft_options(self, o: dict, kids: Optional[bool], ai: Optional[bool]) -> dict:
        # cm_assistant_drafts._clean_options : clés connues du composer et de normalize_options (validées au
        # lancement). kids / ai : sans équivalent sur Facebook.
        return {k: o[k] for k in ("description", "caption", "title", "format") if k in o}

    # Défauts de la base conservés (comportement actuel) : embed_url (regex Instagram de l'ancienne branche
    # « sinon » de routers/cm_stats._embed), notif_mode, discussion_limits, manual_link_re,
    # video_id_from_url (None : Facebook absent de ces tables).
