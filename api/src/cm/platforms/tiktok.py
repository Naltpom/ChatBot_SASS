import re
from datetime import datetime, timedelta
from typing import Any, Optional

from src.core.config import settings
from src.core.time import utcnow
from src.models import tiktok as tk_models
from src.models.cm import POST_KIND_CAROUSEL, POST_KIND_IMAGE, T_INBOX, T_PUBLISHING, T_SCHEDULED
from src.models.tiktok import TikTokAccount, TikTokPost
from src.services import cm_media_links
from src.services import tiktok_jobs
from src.services import tiktok_service as tt
from src.cm.platforms import options as opt
from src.cm.platforms import tiktok_photos
from src.services.rate_limit import SingleUseTokens
from src.cm.platforms.base import (
    Fail,
    Later,
    PlatformAdapter,
    _bool,
    active_count,
    _cover_ms,
    _slugify,
    _utf16_len,
    _cap_hashtags,
    _with_hashtags,
    bad,
    release_connection,
)

# Repli TikTok (option fallback_draft) : visibilité refusée tant que l'app n'est pas auditée -> brouillon.
# (ré-exportés par cm_jobs sous les mêmes noms)
DRAFT_FALLBACK_REASONS = ("unaudited_client_can_only_post_to_private_accounts", "privacy_level_option_mismatch")
DRAFT_FALLBACK_NOTICE = ("TikTok n'a pas accepté la publication directe (application pas encore validée) : "
                         "la vidéo est partie en brouillon dans l'app TikTok, à publier depuis le téléphone.")

# Identifiant de la vidéo dans un lien complet (routers/cm_manual.video_id, routers/cm_targets.mark_published).
_VIDEO_ID = re.compile(r"/video/(\d+)")
# Lien TikTok accepté par la saisie manuelle (= services/cm_post_access.TIKTOK_VIDEO_RE, même motif ; Phase 2 : le routeur
# ré-exporte cet objet, `TIKTOK_VIDEO_RE = platforms.tiktok.MANUAL_LINK_RE`). Gardé ici pour que le paquet
# platforms n'importe pas les routeurs.
MANUAL_LINK_RE = re.compile(r"^https://(?:www\.|m\.|vm\.|vt\.)?tiktok\.com/[^\s]*$")


def _cover_in_video(ms, duration_sec) -> Optional[int]:
    """Instant de la miniature ramené dans la vidéo (TikTok refuse un instant après la fin)."""
    if ms is None:
        return None
    ms = max(0, int(ms))
    if duration_sec:
        ms = min(ms, max(0, int(duration_sec * 1000) - 50))
    return ms


def _tiktok_url(t, video_id: str, kind: str = "video") -> Optional[str]:
    user = (t.options or {}).get("username")
    return f"https://www.tiktok.com/@{user}/{kind}/{video_id}" if user else None


PHOTO_KINDS = (POST_KIND_IMAGE, POST_KIND_CAROUSEL)
PHOTOS_CLOSED = ("TikTok : les photos et carrousels s'ouvriront une fois le domaine de Chapote vérifié chez TikTok.")
# Suivi d'une publication photo (statut relu par post/publish/status/fetch) : abandon au-delà.
PHOTO_FOLLOW_FOR = timedelta(hours=24)
PHOTO_DONE = "PUBLISH_COMPLETE"
PHOTO_INBOX = "SEND_TO_USER_INBOX"
PHOTO_FAILED = "FAILED"


TIKTOK_MAX_HASHTAGS = 5
# Relevé horaire : les vidéos récentes ; toutes les vidéos du compte une fois par 24 h.
full_video_read = SingleUseTokens("rl:tiktokvideosall:", 86400)


class Adapter(PlatformAdapter):
    name = "tiktok"
    text_option = "title"
    label = "TikTok"
    account_label = "Compte TikTok"
    access_label = "Ce compte TikTok"
    ext_key = "open_id"
    name_cols = ("display_name", "username", "open_id")
    model = TikTokAccount
    service = tt
    kinds = ("video", "image", "carousel")
    carousel_max = tt.PHOTO_MAX
    carousel_videos = False
    # Photos : TikTok télécharge les images par les liens signés de l'API (PULL_FROM_URL).
    pulls_media = True
    reusable_options = ("mode", "privacy_level", "allow_comment", "allow_duet", "allow_stitch", "fallback_draft",
                        "auto_add_music")
    # La publication directe veut que le créateur choisisse la visibilité au moment de publier (consignes de partage de
    # contenu de TikTok) : sans personne, seulement un brouillon à finir dans l'app.
    unattended_options = {"mode": ("draft",)}
    error_name = "TikTokError"

    oauth_state_scope = "tiktok_oauth"
    connect_explicit_only = True
    limits_active_posts = True
    stats_metrics = ("followers", "views", "likes", "comments", "shares")
    thumbnail_option = "cover_timestamp_ms"
    oauth_unavailable_message = "Le module TikTok n'est pas disponible pour le moment."
    oauth_too_many_message = "Trop de tentatives de connexion TikTok. Réessayez dans une heure."
    oauth_bad_state_message = ("Lien de connexion TikTok invalide ou expiré : relancez « Se connecter avec TikTok » "
                               "depuis l'Espace client.")
    oauth_incomplete_message = "Réponse TikTok incomplète : réessayez."
    manual_link_example = "https://www.tiktok.com/@compte/video/…"

    # ---- Affichage (cm_service.account_name / account_slug / account_avatar) ------------------------------
    def account_name(self, acc) -> Optional[str]:
        return acc.display_name

    def slug_handle(self, acc) -> str:
        return acc.username or _slugify(acc.display_name or "")

    def avatar(self, acc) -> Optional[str]:
        return acc.avatar_url

    def embed_url(self, video) -> Optional[str]:
        # routers/cm_stats._embed
        return f"https://www.tiktok.com/embed/v2/{video.external_id}"

    # ---- État du compte (cm_service.stats_available / can_publish / account_view) -------------------------
    def stats_available(self, acc) -> bool:
        return tt.has_scope(acc, tt.SCOPE_STATS) or tt.has_scope(acc, tt.SCOPE_VIDEO_LIST)

    def can_publish(self, acc) -> bool:
        # Après le garde générique (compte absent, déconnecté, à reconnecter) de cm_service.can_publish.
        return tt.is_enabled() and ("video.publish" in (acc.scopes or "").split(",")
                                    or "video.upload" in (acc.scopes or "").split(","))

    def missing_scopes(self, acc) -> list[str]:
        return tt.missing_scopes(acc)

    def view_extras(self, acc) -> dict[str, Any]:
        return {"can_direct": "video.publish" in (acc.scopes or "").split(","),
                "can_draft": "video.upload" in (acc.scopes or "").split(","),
                "missing_scopes": tt.missing_scopes(acc)}

    # ---- Publication -------------------------------------------------------------------------------------
    def normalize_options(self, acc, options: dict, post_title: str, post_caption: str) -> dict:
        o = options or {}
        mode = o.get("mode") or "direct"
        if mode not in ("direct", "draft"):
            raise bad("TikTok : mode de publication inconnu.")
        scopes = (acc.scopes or "").split(",")
        if (mode == "direct" and "video.publish" not in scopes) or (mode == "draft" and "video.upload" not in scopes):
            raise bad(tt.ERROR_MESSAGES["scope_not_authorized"])
        title = o.get("title") if o.get("title") is not None else o.get("caption")
        title = (post_caption or post_title or "") if title is None else str(title)
        # 5 hashtags au plus en tout (légende comprise) : TikTok refuse au-delà ; aussi pour le texte à copier (brouillon).
        title = _cap_hashtags(_with_hashtags(title, o.get("hashtags")), TIKTOK_MAX_HASHTAGS)
        # Brouillon : TikTok n'accepte pas de légende, elle est gardée pour être copiée dans l'app.
        out = {"mode": mode, "title": title,
               "privacy_level": o.get("privacy_level") if mode == "direct" else None,
               "allow_comment": _bool(o.get("allow_comment")), "allow_duet": _bool(o.get("allow_duet")),
               "allow_stitch": _bool(o.get("allow_stitch")),
               "brand_organic": mode == "direct" and _bool(o.get("brand_organic")),
               "brand_content": mode == "direct" and _bool(o.get("brand_content")),
               "fallback_draft": mode == "direct" and _bool(o.get("fallback_draft")),
               # Miniature : instant de la vidéo (ms) dont l'image sert de couverture (publication directe seulement).
               "cover_timestamp_ms": _cover_ms(o.get("cover_timestamp_ms"), "TikTok") if mode == "direct" else None,
               # Couverture importée (image de la publication), ajoutée en dernière image de la vidéo à l'envoi.
               "cover_image": mode == "direct" and _bool(o.get("cover_image")),
               # Contenu généré par IA (étiquette TikTok « Généré par IA »), publication directe seulement.
               "is_aigc": mode == "direct" and _bool(o.get("is_aigc")),
               # Photos : musique ajoutée par TikTok (publication directe seulement).
               "auto_add_music": mode == "direct" and _bool(o.get("auto_add_music"))}
        if mode == "direct":
            if not out["privacy_level"]:
                raise bad("TikTok : choisissez qui peut voir cette vidéo.")
            if out["brand_content"] and out["privacy_level"] == "SELF_ONLY":
                raise bad("TikTok : la visibilité d'un contenu de marque ne peut pas être privée.")
            if _utf16_len(title) > tt.TITLE_MAX:
                raise bad(f"TikTok : légende trop longue ({tt.TITLE_MAX} caractères maximum).")
        return out

    def options_schema(self, kind: str) -> dict:
        direct = {"mode": "direct"}
        return opt.assemble(kind, self.kinds, {
            "mode": opt.choice("Mode", "Mode", (("direct", "Publication directe", "Direct post"),
                                                ("draft", "Brouillon dans l'app TikTok", "Draft in the TikTok app")),
                               "direct"),
            "title": opt.text("Légende TikTok", "TikTok caption", tt.TITLE_MAX),
            # Ni visibilité par défaut ni case précochée : consignes de partage de contenu de TikTok.
            **opt.when(direct, privacy_level=opt.choice("Qui peut voir cette vidéo", "Who can view this video", (
                ("PUBLIC_TO_EVERYONE", "Tout le monde", "Everyone"), ("MUTUAL_FOLLOW_FRIENDS", "Amis", "Friends"),
                ("FOLLOWER_OF_CREATOR", "Abonnés", "Followers"), ("SELF_ONLY", "Moi uniquement", "Only me")))),
            **opt.when(direct,
                       allow_comment=opt.flag("Autoriser les commentaires", "Allow comments", False),
                       allow_duet=opt.flag("Autoriser les duos", "Allow duets", False),
                       allow_stitch=opt.flag("Autoriser les collages", "Allow stitches", False),
                       brand_organic=opt.flag("Votre marque", "Your brand", False),
                       brand_content=opt.flag("Contenu de marque", "Branded content", False),
                       fallback_draft=opt.flag("Brouillon si la publication directe est refusée",
                                               "Draft if the direct post is refused", False),
                       is_aigc=opt.flag("Contenu généré par IA", "AI-generated content", False),
                       cover_timestamp_ms=opt.integer("Miniature (ms dans la vidéo)",
                                                      "Thumbnail (ms into the video)"),
                       cover_image=opt.flag("Image de la publication en couverture (ajoutée à la fin de la vidéo)",
                                            "Post image as cover (added at the end of the video)", False),
                       auto_add_music=opt.flag("Ajouter une musique", "Add music", False)),
        }, required=("privacy_level",), only={
            "allow_duet": ("video",), "allow_stitch": ("video",), "cover_timestamp_ms": ("video",),
            "cover_image": ("video",), "auto_add_music": PHOTO_KINDS})

    def kind_available(self, kind: str) -> bool:
        return kind not in PHOTO_KINDS or bool(settings.TIKTOK_PHOTOS)

    def kind_refused(self, acc, kind: str, options: dict) -> Optional[str]:
        if kind in PHOTO_KINDS and not self.kind_available(kind):
            return PHOTOS_CLOSED
        return None

    def check_image(self, mime: Optional[str], size: int) -> Optional[str]:
        if mime not in tt.PHOTO_MIME:
            return "TikTok : image au format JPEG, PNG ou WebP seulement."
        if size > tt.PHOTO_MAX_SIZE:
            return "TikTok : image trop lourde (20 Mo maximum)."
        return None

    def image_max_bytes(self) -> Optional[int]:
        return tt.PHOTO_MAX_SIZE

    async def pulled_image(self, path: str) -> Optional[bytes]:
        return await tiktok_photos.pulled_jpeg(path)

    def check_video(self, acc, mime: str, duration: float, size: int) -> Optional[str]:
        if mime not in tt.ALLOWED_MIME:
            return "TikTok : format non pris en charge (MP4, MOV ou WebM)."
        if duration > tt.MAX_DURATION_SEC:
            return f"TikTok : vidéo trop longue ({int(duration)} s pour {tt.MAX_DURATION_SEC} s maximum)."
        if size > tt.MAX_VIDEO_SIZE:       # TIKTOK_MAX_UPLOAD_MB reste propre au module TikTok de chapote.fr
            return "TikTok : vidéo trop volumineuse."
        return None

    async def dispatch(self, db, t, post) -> None:
        """Ancien cm_jobs._dispatch_tiktok : `is_enabled` testé AVANT le compte ; TikTokError -> Fail sans reconnect."""
        from src.services import cm_jobs
        if not tt.is_enabled():
            raise Fail("disabled", "Le module TikTok n'est pas disponible pour le moment.")
        acc = await db.get(TikTokAccount, t.account_id)
        if acc is None or acc.revoked_at is not None:
            raise Fail("account_removed", "Ce compte TikTok a été déconnecté.")
        tenant = cm_jobs._tenant_of_post(post)
        if await active_count(db, TikTokPost, tk_models.POST_ACTIVE, tenant) >= cm_jobs.MAX_ACTIVE_POSTS:
            raise Later()
        o = t.options or {}
        await release_connection(db)
        try:
            token = await tt.valid_access_token(db, acc)
            info = await tt.creator_info(token)
        except tt.ReconnectRequired:
            raise Fail("reconnect_required", tt.ERROR_MESSAGES["access_token_invalid"])
        except tt.TikTokError as e:
            raise Fail(e.code, e.describe())
        if info.get("creator_username") and acc.username != info["creator_username"]:
            acc.username = info["creator_username"]
        if (post.kind or "video") in PHOTO_KINDS:
            return await self._dispatch_photos(db, t, post, token, info, tenant)
        max_dur = min(info.get("max_video_post_duration_sec") or tt.MAX_DURATION_SEC, tt.MAX_DURATION_SEC)
        if (post.duration_sec or 0) > max_dur:
            raise Fail("duration_check_failed",
                       f"Vidéo trop longue : {int(post.duration_sec)} s pour {max_dur} s maximum sur ce compte.")
        direct = o.get("mode") == "direct"
        if direct and o.get("privacy_level") not in (info.get("privacy_level_options") or []):
            if not o.get("fallback_draft"):
                raise Fail("privacy_level_option_mismatch", tt.ERROR_MESSAGES["privacy_level_option_mismatch"])
            # Repli demandé : TikTok ne propose pas cette visibilité (app pas encore auditée) -> brouillon.
            direct = False
            t.notice = DRAFT_FALLBACK_NOTICE
        if not await tt.post_limiter.check(tenant.key):
            raise Fail("daily_limit", "Limite quotidienne de publications TikTok atteinte pour vos comptes.")
        tp = TikTokPost(
            organization_id=post.organization_id, owner_user_id=post.owner_user_id,
            tiktok_account_id=acc.id, user_id=post.user_id, mode="direct" if direct else "draft",
            title=o.get("title") if direct else None, privacy_level=o.get("privacy_level") if direct else None,
            disable_comment=not o.get("allow_comment") or bool(info.get("comment_disabled")),
            disable_duet=not o.get("allow_duet") or bool(info.get("duet_disabled")),
            disable_stitch=not o.get("allow_stitch") or bool(info.get("stitch_disabled")),
            brand_organic=direct and bool(o.get("brand_organic")), brand_content=direct and bool(o.get("brand_content")),
            cover_timestamp_ms=_cover_in_video(o.get("cover_timestamp_ms"), post.duration_sec) if direct else None,
            is_aigc=direct and bool(o.get("is_aigc")),
            file_name=post.file_name, mime_type=post.mime_type, video_size=post.video_size,
            received_bytes=post.video_size, duration_sec=post.duration_sec,
            status=tk_models.POST_QUEUED,
        )
        db.add(tp)
        await db.flush()
        t.tiktok_post_id = tp.id
        t.options = {**o, "username": info.get("creator_username")}
        t.status = T_PUBLISHING
        await db.commit()
        tiktok_jobs.launch(tp.id)

    async def _dispatch_photos(self, db, t, post, token: str, info: dict, tenant) -> None:
        """Photo seule ou carrousel : la cible passe PUBLISHING (les liens signés ne servent qu'alors), puis TikTok
        télécharge les images (PULL_FROM_URL). Le suivi relit le statut par `photo_publish_id`."""
        if not self.kind_available(post.kind):
            raise Fail("photos_closed", PHOTOS_CLOSED)
        o = t.options or {}
        direct = o.get("mode") == "direct"
        if direct and o.get("privacy_level") not in (info.get("privacy_level_options") or []):
            if not o.get("fallback_draft"):
                raise Fail("privacy_level_option_mismatch", tt.ERROR_MESSAGES["privacy_level_option_mismatch"])
            direct = False
            t.notice = DRAFT_FALLBACK_NOTICE
        if not await tt.post_limiter.check(tenant.key):
            raise Fail("daily_limit", "Limite quotidienne de publications TikTok atteinte pour vos comptes.")
        if post.kind == POST_KIND_CAROUSEL:
            urls = [cm_media_links.api_media_url(t.id, "image/jpeg", i) for i in range(len(post.items or []))]
        else:
            urls = [cm_media_links.api_media_url(t.id, "image/jpeg")]
        post_info: dict = {"description": o.get("title") or ""}
        if post.title:
            post_info["title"] = post.title[:tt.PHOTO_TITLE_MAX]
        if direct:
            post_info.update(privacy_level=o.get("privacy_level"),
                             disable_comment=not o.get("allow_comment") or bool(info.get("comment_disabled")),
                             auto_add_music=bool(o.get("auto_add_music")),
                             brand_content_toggle=bool(o.get("brand_content")),
                             brand_organic_toggle=bool(o.get("brand_organic")))
        t.options = {**o, "username": info.get("creator_username"), "mode": "direct" if direct else "draft",
                     "photo_sent_at": utcnow().isoformat()}
        t.status = T_PUBLISHING
        await db.commit()
        try:
            data = await tt.init_photo_post(token, post_info, urls, int(o.get("photo_cover_index") or 0),
                                            direct=direct, is_aigc=direct and bool(o.get("is_aigc")))
        except tt.ReconnectRequired:
            raise Fail("reconnect_required", tt.ERROR_MESSAGES["access_token_invalid"])
        except tt.TikTokError as e:
            raise Fail(e.code, e.describe())
        t.options = {**t.options, "photo_publish_id": data["publish_id"]}
        await db.commit()

    async def _follow_photos(self, db, t, post, now, cm_jobs) -> None:
        """Statut de la publication photo relu chez TikTok (`cm_jobs` : module de l'appelant, pour ses fonctions
        d'état de cible)."""
        o = t.options or {}
        sent = o.get("photo_sent_at")
        try:
            started = datetime.fromisoformat(sent) if sent else t.updated_at
        except ValueError:
            started = t.updated_at
        if not o.get("photo_publish_id"):
            if now - started > cm_jobs.DISPATCHING_TIMEOUT:
                cm_jobs.fail_target(t, "dispatch_interrupted", "L'envoi des photos à TikTok a été interrompu. "
                                                               "Réessayez.")
            return
        acc = await db.get(TikTokAccount, t.account_id)
        if acc is None or acc.revoked_at is not None:
            cm_jobs.fail_target(t, "account_removed", "Ce compte TikTok a été déconnecté.")
            return
        try:
            token = await tt.valid_access_token(db, acc)
            data = await tt.publish_status(token, o["photo_publish_id"])
        except tt.ReconnectRequired:
            cm_jobs.fail_target(t, "reconnect_required", tt.ERROR_MESSAGES["access_token_invalid"])
            return
        except tt.TikTokError as e:
            if e.code in ("invalid_publish_id", "token_not_authorized_for_specified_publish_id"):
                cm_jobs.fail_target(t, e.code, e.describe())
            return
        status = data.get("status")
        if status == PHOTO_FAILED:
            reason = data.get("fail_reason") or "failed"
            cm_jobs.fail_target(t, reason, tt.ERROR_MESSAGES.get(reason, f"Publication refusée par TikTok ({reason})."))
        elif status == PHOTO_INBOX:
            t.status = T_INBOX
            t.notice = "Photos envoyées dans la boîte de réception TikTok : terminez la publication dans l'app."
        elif status == PHOTO_DONE:
            ids = data.get("publicaly_available_post_id") or []
            t.external_id = str(ids[0]) if ids else None
            t.url = _tiktok_url(t, t.external_id, "photo") if t.external_id else None
            await cm_jobs._record_published(db, t, post)
        elif now - started > PHOTO_FOLLOW_FOR:
            cm_jobs.fail_target(t, "timeout", "TikTok n'a pas terminé la publication des photos dans les 24 h.")

    async def follow(self, db, t, post, now) -> None:
        """Branche tiktok de cm_jobs.follow_target (sans commit : follow_target commite après)."""
        from src.services import cm_jobs
        if post is not None and (post.kind or "video") in PHOTO_KINDS:
            await self._follow_photos(db, t, post, now, cm_jobs)
        elif t.tiktok_post_id:
            tp = await db.get(TikTokPost, t.tiktok_post_id)
            if tp is None:
                cm_jobs.fail_target(t, "lost", "Publication TikTok introuvable.")
            elif tp.status == tk_models.POST_COMPLETE:
                ids = tp.post_ids or []
                t.external_id = str(ids[0]) if ids else None
                t.url = _tiktok_url(t, t.external_id) if t.external_id else None
                await cm_jobs._record_published(db, t, post)
            elif tp.status == tk_models.POST_INBOX:
                t.status = T_INBOX
                t.notice = "Vidéo envoyée dans la boîte de réception TikTok : terminez la publication dans l'app."
            elif tp.status == tk_models.POST_FAILED and tp.mode == "direct" and (t.options or {}).get("fallback_draft") \
                    and tp.fail_reason in DRAFT_FALLBACK_REASONS:
                # Publication directe refusée : nouvel envoi en brouillon (boîte de réception TikTok).
                t.options = {**(t.options or {}), "mode": "draft"}
                t.tiktok_post_id = None
                t.status = T_SCHEDULED
                t.scheduled_at = now
                t.notice = DRAFT_FALLBACK_NOTICE
            elif tp.status == tk_models.POST_FAILED:
                cm_jobs.fail_target(t, tp.fail_reason or "failed", tp.error_message or "Publication refusée par TikTok.")
        else:
            cm_jobs.fail_target(t, "lost", "Publication TikTok introuvable.")

    # ---- Statistiques ------------------------------------------------------------------------------------
    async def sync_stats(self, db, acc, full: bool = False):
        """Ancien cm_service._sync_tiktok (`full` sans effet)."""
        from src.services import cm_service as cm
        # Nom et photo relus à chaque relevé (le lien de la photo TikTok expire, et le compte a pu changer).
        token = await tt.valid_access_token(db, acc)
        info = await tt.user_info(token)
        acc.display_name = info.get("display_name") or acc.display_name
        acc.avatar_url = info.get("avatar_url") or acc.avatar_url
        if not self.stats_available(acc):
            row = await cm.save_snapshot(db, "tiktok", acc.id, error=(
                "Statistiques TikTok pas encore autorisées : elles arriveront quand TikTok aura validé "
                "l'accès aux chiffres et que le compte aura été reconnecté."))
            await db.commit()
            return row
        followers = likes = count = views = None
        if tt.has_scope(acc, tt.SCOPE_STATS):
            u = await tt.user_stats(token)
            followers, likes, count = (cm._num(u.get("follower_count")), cm._num(u.get("likes_count")),
                                       cm._num(u.get("video_count")))
        if tt.has_scope(acc, tt.SCOPE_VIDEO_LIST):
            full = not await full_video_read.is_used(str(acc.id))
            videos = await tt.list_videos(token, tt.VIDEO_LIST_ALL_PAGES if full else tt.VIDEO_LIST_PAGES)
            if full:
                await full_video_read.claim(str(acc.id))
            for v in videos:
                if v.get("id"):
                    await cm.upsert_video(db, "tiktok", acc.id, str(v["id"]),
                                          title=v.get("title") or v.get("video_description"), url=v.get("share_url"),
                                          thumbnail_url=v.get("cover_image_url"),
                                          published_at=cm._parse_time(v.get("create_time")),
                                          duration_sec=v.get("duration"), views=cm._num(v.get("view_count")),
                                          likes=cm._num(v.get("like_count")), comments=cm._num(v.get("comment_count")),
                                          shares=cm._num(v.get("share_count")))
            await db.flush()
            views = await cm.videos_views_total(db, "tiktok", acc.id)
        row = await cm.save_snapshot(db, "tiktok", acc.id, followers=followers, views=views, likes=likes, videos=count)
        await db.commit()
        return row

    def stats_sync_eligible(self, acc) -> bool:
        # cm_jobs.sync_due : `platform == "tiktok" and not cm.stats_available("tiktok", acc)` -> ignoré.
        return self.stats_available(acc)

    # ---- Jetons ------------------------------------------------------------------------------------------
    async def valid_token(self, db, acc) -> str:
        return await tt.valid_access_token(db, acc)

    async def revoke_remote(self, db, acc) -> bool:
        """routers/tiktok.disconnect_account et cm_provisional._revoke_accounts : révocation tentée seulement si
        le module est actif et qu'un jeton de rafraîchissement existe. Les erreurs passent à l'appelant."""
        if tt.is_enabled() and acc.refresh_token_enc:
            await tt.revoke(await tt.valid_access_token(db, acc))
            return True
        return False

    # ---- Boîte de réception ------------------------------------------------------------------------------
    def inbox_capabilities(self, acc) -> dict[str, Any]:
        from src.cm.apps.community.inbox import service as cm_inbox
        return {"read": False, "reply": False, "hide": False, "private_reply": False, "messages": False,
                "source": None, "notice": cm_inbox.PENDING["tiktok"]}

    # ---- Divers ------------------------------------------------------------------------------------------
    def discussion_limits(self, upload_max: int) -> Optional[dict]:
        # cm_discussion.platform_limits
        return {"max_bytes": min(tt.MAX_VIDEO_SIZE, upload_max), "max_duration_sec": tt.MAX_DURATION_SEC,
                "min_duration_sec": 0}

    def assistant_draft_options(self, o: dict, kids: Optional[bool], ai: Optional[bool]) -> dict:
        # cm_assistant_drafts._clean_options (`o` déjà filtré des None par le wrapper)
        out = {"mode": "direct"}
        for k in ("privacy_level", "allow_comment", "allow_duet", "allow_stitch", "caption", "title", "cover_timestamp_ms"):
            if k in o:
                out[k] = o[k]
        if ai is not None:
            out["is_aigc"] = bool(ai)
        return out

    def manual_link_re(self) -> Optional[re.Pattern]:
        # routers/cm_manual.LINKS["tiktok"] (= services/cm_post_access.TIKTOK_VIDEO_RE, même motif).
        return MANUAL_LINK_RE

    def video_id_from_url(self, url: str) -> Optional[str]:
        # routers/cm_manual.video_id (le test `if not url` reste dans le wrapper ; repris ici par prudence).
        if not url:
            return None
        m = _VIDEO_ID.search(url)
        return m.group(1) if m else None
