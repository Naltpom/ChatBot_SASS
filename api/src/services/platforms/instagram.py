"""Adaptateur Instagram (Reels, photos, carrousels, stories) : ce qui distingue Instagram des autres plateformes de
Chapote CM.

Natures (user story 48) : video (Reel), image (photo du fil), carousel (2 à 10 photos et vidéos : un conteneur par
élément, puis le conteneur CAROUSEL créé par le suivi quand ils sont tous prêts, comme Threads), story (photo, ou
vidéo de 3 à 60 s ; ni légende ni sticker par l'API). Les images sont converties en JPEG avant l'envoi
(cm_post_store.ensure_jpeg_media). Photos, carrousels et stories demandent la connexion officielle (pas la routine).

Deux modes de compte : API officielle (IG_MODE_API) et « routine » (IG_MODE_ROUTINE, compte géré par l'outil
de bureau, sans jeton : publication, chiffres, commentaires et actions passent par la routine).

Code repris tel quel (mêmes appels, mêmes messages, même ordre des contrôles et des effets) depuis :
- cm_service : branches instagram (souvent l'ancienne branche « sinon ») de account_name, account_slug,
  account_avatar, stats_available, can_publish, account_view, account_status, normalize_options,
  check_video_for ; `_sync_instagram`, `_instagram_history` ; `IG_USERNAME`, `IG_MENTION`, `IG_MEDIA_MAX`,
  `HISTORY_CHUNK_DAYS`, `HISTORY_MAX_DAYS` (ré-exportés là-bas) ;
- cm_jobs : `_dispatch_instagram` (conteneur de Reel, lien signé, quota), `_follow_instagram`, `_already_online`,
  partie Instagram de `refresh_instagram_tokens`, filtre Instagram de `sync_due` ;
- cm_inbox : branches instagram de `capabilities` (ancien défaut), `comment_out` (profil, ig.me), `_is_own`,
  `_sync_video`, `_token`, `act` (répondre, masquer, réponse privée), `unhide` ;
- routers/cm_inbox (messages privés) : partie Instagram de `_me`, `_live_ids`, `conversations`, `conversation`,
  `wait_messages` (abonnement), `send` ; services/cm_inbox_messages : partie Instagram de `dm_account` ;
- routers/cm : `_meta_user_id` (signed_request vérifié avec la clé de l'app Instagram, via cm_oauth.signed_user),
  `instagram_webhook_verify` (jeton), `_revoke_ig_user` (profil effacé, publications à venir annulées),
  `remove_instagram` (avertissement, mode API seulement) ;
- routers/cm_notifications (`ig_mode`), cm_discussion.platform_limits, routers/cm_manual.LINKS["instagram"].

Client appelé par attribut de module (`ig.profile(...)` ; monkeypatch des tests : ig.profile, ig.all_media,
ig.media_insights, ig._request, ig._transport, ig.private_reply, ig.reply_comment, ig.media_comments,
ig.recent_media, ig.conversation_messages, ig.send_message, ig.subscribe_messages, ig.is_enabled…).
cm_service, cm_jobs, cm_inbox, cm_library, ig_live et les routeurs sont importés dans les fonctions (cycles
d'import) ; les valeurs relues sur ces modules (INSIGHTS_PER_SYNC, CONTAINER_TIMEOUT, DISPATCHING_TIMEOUT…) le
sont au moment de l'appel. Aucun jeton ni lien signé n'est journalisé (seulement `e.code`, `e.log_ref()`).
"""
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy import delete, or_, select, update

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import (
    IG_MODE_API,
    IG_MODE_ROUTINE,
    POST_KIND_CAROUSEL,
    POST_KIND_IMAGE,
    POST_KIND_STORY,
    POST_KIND_VIDEO,
    T_AWAITING_ROUTINE,
    T_CANCELLED,
    T_PUBLISHED,
    T_PUBLISHING,
    CmAccountStat,
    CmPost,
    CmTarget,
    CmVideo,
    InstagramAccount,
)
from src.services import instagram_service as ig
from src.services.platforms import options as opt
from src.services.platforms.base import (META_DM_WINDOW, META_PRIVATE_REPLY_WINDOW, Fail, PlatformAdapter, Retry, _bool,
                                        _cover_ms, _slugify, _with_hashtags, bad)

# Journaux sous les noms d'origine (mêmes messages, mêmes loggers qu'avant le déplacement).
_stats_logger = logging.getLogger("src.services.cm_service")
_jobs_logger = logging.getLogger("src.services.cm_jobs")
_keywords_logger = logging.getLogger("cm.keywords")

# Options d'un Reel (anciens cm_service.IG_USERNAME / IG_MENTION, ré-exportés là-bas).
IG_USERNAME = re.compile(r"^[A-Za-z0-9._]{1,30}$")
IG_MENTION = re.compile(r"(?<![\w@])@([A-Za-z0-9._]{1,30})")

IG_MEDIA_MAX = 500   # publications Instagram lues par relevé (au-delà, la liste n'est pas complète)

HISTORY_CHUNK_DAYS = 60       # jours d'historique récupérés par relevé (une requête par jour)
HISTORY_MAX_DAYS = 365

# Saisie manuelle d'un lien publié (ancien routers/cm_manual.LINKS["instagram"]).
MANUAL_LINK_RE = re.compile(r"^https://(?:www\.)?instagram\.com/(?:[\w.]+/)?(?:reels?|p|tv)/[\w-]+/?(?:[?#]\S*)?$")

# Avertissement de la déconnexion (routers/cm_instagram.remove_instagram, mode API seulement).
DISCONNECT_WARNING = ("Jetons supprimés de Chapote. Pour retirer aussi l'accès côté Instagram : Paramètres > "
                      "Applications et sites web, dans l'app Instagram.")


async def _instagram_history(db, acc: InstagramAccount, token: str, media: list[dict]) -> None:
    """Remonte l'historique du compte avant le 1er relevé de Chapote, 60 jours par relevé, jusqu'à la création du
    compte (1re publication) ou un an : les courbes de la page Stats couvrent alors les périodes choisies."""
    from src.services import cm_service as cm
    earliest = (await db.execute(select(CmAccountStat).where(
        CmAccountStat.platform == "instagram", CmAccountStat.account_id == acc.id,
        or_(CmAccountStat.followers.is_not(None), CmAccountStat.views.is_not(None)))
        .order_by(CmAccountStat.day).limit(1))).scalar_one_or_none()
    if earliest is None:
        return
    starts = [cm._parse_time(m.get("timestamp")) for m in media]
    born = min((d.date() for d in starts if d), default=None)
    floor = utcnow().date() - timedelta(days=HISTORY_MAX_DAYS)
    if born:
        floor = max(floor, born - timedelta(days=1))
    if earliest.day <= floor:
        acc.history_done = True
        await db.commit()
        return
    first = max(floor + timedelta(days=1), earliest.day - timedelta(days=HISTORY_CHUNK_DAYS))
    days = [d for d in await ig.daily_history(token, acc.ig_user_id, first, earliest.day)
            if d.get("views") is not None or d.get("followers_gained") is not None]   # jour sans chiffre : on s'arrête
    added = await cm.backfill_history(db, "instagram", acc.id, days)
    if added == 0 or first <= floor + timedelta(days=1):
        acc.history_done = True
    await db.commit()


async def _already_online(token: str, acc, t, kind: Optional[str] = POST_KIND_VIDEO) -> bool:
    """Instagram a répondu par une erreur mais le Reel est peut-être en ligne quand même (cas
    connu) : on le cherche parmi les dernières publications (même légende, publiée depuis l'envoi).
    Photo : media_type IMAGE ; carrousel : CAROUSEL_ALBUM. Story : jamais (absente de /media, et sans légende)."""
    from src.services import cm_service as cm
    kind = kind or POST_KIND_VIDEO
    if kind == POST_KIND_STORY:
        return False
    caption = ((t.options or {}).get("caption") or "").strip()
    since = (t.updated_at or utcnow()) - timedelta(minutes=30)
    try:
        items = await ig.recent_media(token, acc.ig_user_id, limit=10)
    except ig.InstagramError:
        return False
    for m in items:
        when = cm._parse_time(m.get("timestamp"))
        if kind == POST_KIND_IMAGE:
            same_kind = m.get("media_type") == "IMAGE"
        elif kind == POST_KIND_CAROUSEL:
            same_kind = m.get("media_type") == "CAROUSEL_ALBUM"
        else:
            same_kind = m.get("media_product_type") in (None, "REELS") or m.get("media_type") == "VIDEO"
        if (m.get("caption") or "").strip() == caption and when and when >= since and same_kind:
            t.external_id = m.get("id")
            t.url = m.get("permalink")
            return True
    return False


def _media_error(kind: Optional[str]) -> str:
    """Message d'un conteneur refusé : la vidéo d'un Reel, sinon le fichier (photo, carrousel, story)."""
    return ig.ERROR_MESSAGES["container_error" if (kind or POST_KIND_VIDEO) == POST_KIND_VIDEO else "media_error"]


async def _instagram_carousel(db, t, acc, now) -> None:
    """Carrousel : quand tous les éléments sont prêts (FINISHED), création du conteneur CAROUSEL avec la légende
    (suivi ensuite comme un Reel : publié quand il est prêt). Repris de platforms/threads._threads_carousel."""
    from src.services import cm_jobs
    o = t.options or {}
    token = await ig.valid_token(db, acc)
    states = [(await ig.container_status(token, c)) for c in o.get("children") or []]
    bad_state = next((st for st in states if st.get("status_code") in ("ERROR", "EXPIRED")), None)
    if bad_state is not None:
        cm_jobs.fail_target(t, "container_error", ig.ERROR_MESSAGES["media_error"]
                            + (f" ({bad_state.get('status')})" if bad_state.get("status") else ""))
        return
    if not all(st.get("status_code") == "FINISHED" for st in states):
        if now - t.updated_at > cm_jobs.CONTAINER_TIMEOUT:
            cm_jobs.fail_target(t, "container_timeout", ig.ERROR_MESSAGES["container_timeout"])
        return
    t.ig_container_id = await ig.create_media_container(
        token, acc.ig_user_id, media_type="CAROUSEL", children=list(o["children"]), caption=o.get("caption") or "",
        collaborators=o.get("collaborators") or None)


DM_WINDOW_MESSAGE ="Instagram n'autorise une réponse que dans les 24 h qui suivent le dernier message de la personne."
MESSAGE_REQUEST_HINT = ("Si c'est une demande de message, acceptez-la d'abord dans l'app Instagram "
                        "(Messages → Demandes → Accepter), puis renvoyez votre réponse.")
NO_COMMENT_ID = "Instagram n'a pas rendu l'identifiant du commentaire."
PIN_REFUSED = "Commentaire publié, mais Instagram a refusé de l'épingler."


def window_closed() -> HTTPException:
    """Fenêtre de 24 h fermée (envoi par conversation ou par id de la personne)."""
    return HTTPException(status.HTTP_409_CONFLICT, {"code": "dm_window_closed", "message": DM_WINDOW_MESSAGE})


def platform_error(message: str) -> HTTPException:
    return HTTPException(status.HTTP_502_BAD_GATEWAY, {"code": "platform_error", "message": message})


def reconnect_required() -> HTTPException:
    """Routes de la routine : compte à reconnecter (jeton absent / expiré, ou refusé par Meta)."""
    return HTTPException(status.HTTP_409_CONFLICT, {"code": "reconnect_required",
                                                    "message": "Compte à reconnecter (page Comptes)."})


def own_ids(acc) -> set[str]:
    """Ids du compte dans les messages privés : ig_user_id et l'id app-scoped (ig_app_user_id)."""
    return {i for i in (str(acc.ig_user_id or ""), str(acc.ig_app_user_id or "")) if i}


async def _token_refused(db, acc) -> HTTPException:
    """Jeton refusé par Meta (code 190 : mot de passe changé, session invalidée…) sur une route de la routine :
    compte marqué à reconnecter et jeton effacé (inutilisable ; confidentialité, section 7), comme au relevé
    (cm_service.sync_account) et au rafraîchissement planifié -> 409 `reconnect_required`, pas 502."""
    _jobs_logger.info("cm : jeton Instagram refusé par Meta (compte %s) : à reconnecter", acc.id)
    ig.clear_tokens(acc)
    acc.needs_reconnect = True
    await db.commit()
    return reconnect_required()


async def _raw(db, acc, call):
    """`call(jeton)` en erreurs brutes : jeton refusé par Meta -> compte marqué (_token_refused, réponse HTTP
    inutilisée), ig.ReconnectRequired ; les autres ig.InstagramError passent telles quelles."""
    try:
        return await call(await ig.valid_token(db, acc))
    except ig.InstagramError as e:
        if e.code != "invalid_token":
            raise
        await _token_refused(db, acc)
        raise ig.ReconnectRequired("jeton refusé par Meta") from e


def _attachments(m: dict) -> list[dict]:
    """Pièces jointes d'un message privé lu par l'API : [{type, url}] (image, video, audio, file, share… ; url None
    quand Instagram n'en donne pas)."""
    out = []
    for a in ((m.get("attachments") or {}).get("data") or []):
        if not isinstance(a, dict):
            continue
        img, vid = a.get("image_data") or {}, a.get("video_data") or {}
        payload = a.get("payload") or {}
        if img:
            kind, url = "image", img.get("url") or img.get("preview_url")
        elif vid:
            kind, url = "video", vid.get("url") or vid.get("preview_url")
        elif a.get("file_url"):
            kind, url = "file", a.get("file_url")
        else:
            kind, url = str(a.get("type") or "unknown"), payload.get("url") if isinstance(payload, dict) else None
        out.append({"type": kind, "url": url or None})
    return out


def send_error(e: ig.InstagramError) -> HTTPException:
    """Erreur d'envoi d'un message privé -> 502 `platform_error`."""
    if e.code in ("invalid_token", "rate_limited", "network", "scope_missing", "no_access"):
        return platform_error(e.describe())
    # Cas le plus fréquent : la conversation est encore une « demande de message » (personne non suivie),
    # à laquelle Instagram n'autorise pas de réponse par l'API tant qu'elle n'est pas acceptée.
    return platform_error(f"{e.describe()} {MESSAGE_REQUEST_HINT}")


async def _post_dm(token: str, acc, recipient_id: str, text: Optional[str], attachment: Optional[dict]) -> str:
    """Envoi (texte, ou pièce jointe par lien) en erreurs brutes, puis signal ig_live."""
    from src.services import ig_live
    if attachment:
        mid = await ig.send_attachment(token, acc.ig_user_id, recipient_id, attachment["type"], attachment["url"])
    else:
        mid = await ig.send_message(token, acc.ig_user_id, recipient_id, (text or "").strip())
    await ig_live.mark([i for i in (acc.ig_user_id, acc.ig_app_user_id) if i])   # autres onglets / appareils ouverts
    return mid


class Adapter(PlatformAdapter):
    name = "instagram"
    label = "Instagram"
    account_label = "Compte Instagram"
    access_label = "Ce compte Instagram"
    ext_key = "ig_user_id"
    name_cols = ("username", "name", "ig_user_id")
    model = InstagramAccount
    service = ig
    kinds = ("video", "image", "carousel", "story")
    reusable_options = ("share_to_feed",)
    carousel_max = ig.CAROUSEL_MAX
    error_name = "InstagramError"

    health_key = "instagram_api"
    oauth_state_scope = "instagram_oauth"
    pulls_media = True
    serves_cover = True
    supports_full_sync = True
    clears_token_on_invalid = True
    stats_metrics = ("followers", "views", "likes", "comments", "shares", "saves")
    thumbnail_option = "thumb_offset_ms"
    inbox_rank = 0
    inbox_routine_fallback = True
    supports_private_reply = True
    supports_dm = True
    dm_read_receipts = True
    dm_pending_code = "messages_ig"
    pushes_dm = True
    private_reply_window = META_PRIVATE_REPLY_WINDOW
    dm_reply_window = META_DM_WINDOW
    keyword_sends_per_tick = 30      # Instagram n'aime pas les rafales de messages privés
    supports_dm_by_id = True
    supports_media_comment = True
    match_by_username = True
    app_user_attr = "ig_app_user_id"
    oauth_unavailable_message = "La connexion Instagram n'est pas encore disponible (validation Meta en cours)."
    oauth_too_many_message = "Trop de tentatives de connexion Instagram. Réessayez dans une heure."
    oauth_bad_state_message = "Lien de connexion Instagram invalide ou expiré : relancez « Connecter Instagram »."
    oauth_incomplete_message = "Réponse Instagram incomplète : réessayez."
    manual_link_example = "https://www.instagram.com/reel/…"

    # ---- Affichage (cm_service.account_name / account_slug / account_avatar, cm_inbox.comment_out) ---------
    def account_name(self, acc) -> Optional[str]:
        return f"@{acc.username}" if acc.username else acc.name

    def slug_handle(self, acc) -> str:
        return acc.username or _slugify(acc.name or "")

    def avatar(self, acc) -> Optional[str]:
        return acc.profile_picture_url

    def profile_url(self, author: Optional[str]) -> Optional[str]:
        return f"https://www.instagram.com/{author}/" if author else None

    def dm_url(self, author: Optional[str]) -> Optional[str]:
        return f"https://ig.me/m/{author}" if author else None

    def notif_mode(self, acc) -> Optional[str]:
        # routers/cm_notifications._settings : ig_mode = getattr(acc, "mode", None) pour Instagram.
        return getattr(acc, "mode", None)

    # ---- État du compte (cm_service.stats_available / can_publish / account_view / account_status) --------
    def stats_available(self, acc) -> bool:
        return acc.mode == IG_MODE_ROUTINE or ig.SCOPE_INSIGHTS in (acc.scopes or "").split(",") \
            or ig.SCOPE_BASIC in (acc.scopes or "").split(",")

    def can_publish(self, acc) -> bool:
        # Après le garde générique (compte absent, déconnecté, à reconnecter) de cm_service.can_publish.
        if acc.mode == IG_MODE_API:
            return ig.is_enabled() and ig.can_publish(acc)
        return True

    def missing_scopes(self, acc) -> list[str]:
        return ig.missing_scopes(acc)

    def needs_permission_update(self, acc) -> bool:
        # cm_service.account_status : mode API seulement (la routine n'a pas de permissions Meta).
        return bool(getattr(acc, "mode", "api") == "api" and ig.missing_scopes(acc))

    def view_extras(self, acc) -> dict[str, Any]:
        return {"username": acc.username,
                # Nouvelles permissions (commentaires, messages) : une reconnexion suffit à les donner.
                "missing_scopes": ig.missing_scopes(acc)}

    # ---- Publication -------------------------------------------------------------------------------------
    def normalize_options(self, acc, options: dict, post_title: str, post_caption: str) -> dict:
        # Instagram (Reel) : ancienne branche « sinon » de cm_service.normalize_options.
        o = options or {}
        caption = str(o.get("caption") if o.get("caption") is not None else (post_caption or ""))
        caption = _with_hashtags(caption, o.get("hashtags"))
        collab = [str(u).strip().lstrip("@") for u in (o.get("collaborators") or []) if str(u).strip()]
        if len(collab) > 3 or any(not IG_USERNAME.match(u) for u in collab):
            raise bad("Instagram : 3 collaborateurs au plus, nom d'utilisateur Instagram sans espace.")
        if len(caption) > ig.CAPTION_MAX:
            raise bad(f"Instagram : légende trop longue ({ig.CAPTION_MAX} caractères maximum).")
        if caption.count("#") > ig.HASHTAGS_MAX:
            raise bad(f"Instagram : {ig.HASHTAGS_MAX} hashtags au plus.")
        if len(set(m.lower() for m in IG_MENTION.findall(caption))) > ig.MENTIONS_MAX:
            raise bad(f"Instagram : {ig.MENTIONS_MAX} mentions (@compte) au plus dans la légende.")
        thumb = _cover_ms(o.get("thumb_offset_ms"), "Instagram")
        out = {"caption": caption, "share_to_feed": _bool(o.get("share_to_feed"), True), "thumb_offset_ms": thumb,
               "collaborators": collab}
        # Reel d'essai : montré d'abord aux non-abonnés ; « auto » = partagé aux abonnés par Instagram s'il marche,
        # « manual » = partagé depuis l'app Instagram. Connexion officielle seulement (pas la routine).
        trial = o.get("trial")
        if trial not in (None, "", False):
            if trial not in ("auto", "manual"):
                raise bad("Instagram : Reel d'essai « auto » ou « manual ».")
            if getattr(acc, "mode", None) != IG_MODE_API:
                raise bad("Instagram : les Reels d'essai demandent un compte connecté officiellement (pas la routine).")
            out["trial"] = trial
        return out

    def options_schema(self, kind: str) -> dict:
        feed = (POST_KIND_VIDEO, POST_KIND_IMAGE, POST_KIND_CAROUSEL)
        return opt.assemble(kind, self.kinds, {
            "caption": opt.text("Légende Instagram", "Instagram caption", ig.CAPTION_MAX),
            "share_to_feed": opt.flag("Afficher aussi le Reel dans le fil", "Also show the Reel in the feed", True),
            "thumb_offset_ms": opt.integer("Couverture (ms dans la vidéo)", "Cover (ms into the video)"),
            "collaborators": opt.texts("Collaborateurs (3 au plus)", "Collaborators (3 at most)"),
            "trial": opt.choice("Reel d’essai", "Trial Reel", (
                ("auto", "Instagram le partage à mes abonnés s’il marche",
                 "Instagram shares it with my followers if it performs well"),
                ("manual", "Je décide moi-même dans l’app Instagram", "I decide myself in the Instagram app"))),
        }, only={"caption": feed, "collaborators": feed, "share_to_feed": (POST_KIND_VIDEO,),
                 "thumb_offset_ms": (POST_KIND_VIDEO,), "trial": (POST_KIND_VIDEO,)})

    def check_video(self, acc, mime: str, duration: float, size: int) -> Optional[str]:
        if mime not in ig.ALLOWED_MIME:
            return "Instagram : format non pris en charge (MP4 ou MOV)."
        if duration < ig.MIN_DURATION_SEC or duration > ig.MAX_DURATION_SEC:
            return f"Instagram : un Reel dure de {ig.MIN_DURATION_SEC} s à {ig.MAX_DURATION_SEC // 60} min."
        if size > ig.MAX_VIDEO_SIZE:
            return "Instagram : vidéo trop volumineuse (300 Mo maximum)."
        return None

    def check_image(self, mime: Optional[str], size: int) -> Optional[str]:
        # Photo du fil, image d'un carrousel ou d'une story : JPEG (PNG et WebP convertis avant l'envoi), 8 Mo.
        if mime not in ig.IMAGE_MIME:
            return "Instagram : image au format JPEG, PNG ou WebP seulement."
        if size > ig.MAX_IMAGE_SIZE:
            return "Instagram : image trop lourde (8 Mo maximum)."
        return None

    def image_max_bytes(self) -> Optional[int]:
        return ig.MAX_IMAGE_SIZE

    def check_story(self, acc, mime: Optional[str], duration: Optional[float], size: int) -> Optional[str]:
        if (mime or "").startswith("image/"):
            return self.check_image(mime, size)
        if mime not in ig.ALLOWED_MIME:
            return "Instagram : format de story non pris en charge (photo, ou vidéo MP4 ou MOV)."
        if duration is None or duration < ig.STORY_MIN_SEC or duration > ig.STORY_MAX_SEC:
            return f"Instagram : une story vidéo dure de {ig.STORY_MIN_SEC} à {ig.STORY_MAX_SEC} s."
        if size > ig.STORY_MAX_VIDEO_SIZE:
            return "Instagram : vidéo de story trop volumineuse (100 Mo maximum)."
        return None

    def kind_refused(self, acc, kind: str, options: dict) -> Optional[str]:
        """Photos, carrousels et stories : connexion officielle seulement (la routine ne publie que des Reels) ;
        Reel d'essai : vidéo seulement ; story : ni collaborateurs (refusés par Instagram)."""
        if kind == POST_KIND_VIDEO:
            return None
        if getattr(acc, "mode", None) != IG_MODE_API:
            return ("Instagram : les photos, carrousels et stories demandent un compte connecté officiellement "
                    "(pas la routine).")
        o = options or {}
        if o.get("trial"):
            return "Instagram : seul un Reel peut être un Reel d'essai."
        if kind == POST_KIND_STORY and o.get("collaborators"):
            return "Instagram : pas de collaborateurs sur une story."
        return None

    async def _send_media(self, db, t, post, token: str, acc, o: dict) -> Optional[str]:
        """Photo, carrousel ou story (images converties en JPEG d'abord) : conteneur créé, rendu ; carrousel :
        conteneurs des éléments rangés dans les options (`children`), le CAROUSEL est créé par le suivi (None)."""
        from src.services import cm_post_store
        from src.services import cm_service as cm
        try:
            await cm_post_store.ensure_jpeg_media(db, post)
        except Exception as e:
            _jobs_logger.info("cm : image de la publication %s non convertie en JPEG (%s)", post.id, type(e).__name__)
            raise Fail("invalid_image", "Instagram : image illisible, impossible de la convertir en JPEG.")
        if post.kind == POST_KIND_CAROUSEL:
            children = []
            for i, it in enumerate(post.items or []):
                image = (it.get("mime") or "").startswith("image/")
                url = cm.media_url(t, it.get("mime"), i, path=it.get("path"))
                children.append(await ig.create_media_container(
                    token, acc.ig_user_id, carousel_item=True, media_type=None if image else "VIDEO",
                    image_url=url if image else None, video_url=None if image else url))
            t.options = {**o, "children": children}
            return None
        image = (post.mime_type or "").startswith("image/")
        url = cm.media_url(t, post.mime_type, path=post.media_path)
        if post.kind == POST_KIND_STORY:
            return await ig.create_media_container(token, acc.ig_user_id, media_type="STORIES",
                                                   image_url=url if image else None,
                                                   video_url=None if image else url)
        return await ig.create_media_container(token, acc.ig_user_id, image_url=url, caption=o.get("caption") or "",
                                               collaborators=o.get("collaborators") or None)

    async def dispatch(self, db, t, post) -> None:
        """Ancien cm_jobs._dispatch_instagram : compte testé AVANT `is_enabled` ; routine -> « à publier par la
        routine » avant tout ; conteneur créé avec le lien signé (Meta télécharge la vidéo), publié au suivi."""
        from src.services import cm_library
        from src.services import cm_post_store
        from src.services import cm_service as cm
        acc = await db.get(InstagramAccount, t.account_id)
        if acc is None or acc.revoked_at is not None:
            raise Fail("account_removed", "Ce compte Instagram a été déconnecté.")
        kind = post.kind or POST_KIND_VIDEO
        if acc.mode != IG_MODE_API and kind != POST_KIND_VIDEO:
            # Compte passé à la routine après la programmation : elle ne publie que des Reels.
            raise Fail("routine_kind", self.kind_refused(acc, kind, {}))
        if acc.mode != IG_MODE_API:
            t.status = T_AWAITING_ROUTINE
            await db.commit()
            return
        if not ig.is_enabled():
            raise Fail("disabled", "La connexion Instagram n'est pas disponible pour le moment.")
        if not ig.can_publish(acc):
            raise Fail("scope_missing", ig.ERROR_MESSAGES["scope_missing"])
        o = t.options or {}
        try:
            token = await ig.valid_token(db, acc)
            # Limite de 100 publications par 24 h : vérifiée avant (sinon Meta télécharge la vidéo pour rien).
            try:
                quota = await ig.publishing_quota(token, acc.ig_user_id)
            except ig.InstagramError as e:
                if e.code == "invalid_token":
                    raise
                quota = None              # la vérification ne doit pas bloquer l'envoi
            if quota and quota[0] >= quota[1]:
                raise Fail("publish_limit", ig.ERROR_MESSAGES["publish_limit"])
            # Le conteneur est créé avec le lien signé : Meta télécharge la vidéo.
            t.status = T_PUBLISHING
            await db.commit()
            if kind != POST_KIND_VIDEO:
                container = await self._send_media(db, t, post, token, acc, o)
                if container is None:          # carrousel : éléments envoyés, CAROUSEL créé par le suivi
                    if t.notice and "Nouvel essai automatique" in t.notice:
                        t.notice = None
                    await db.commit()
                    return
                t.ig_container_id = container
                if t.notice and "Nouvel essai automatique" in t.notice:
                    t.notice = None
                await db.commit()
                return
            await cm_library.ensure_cover(db, post)
            await cm_post_store.ensure_jpeg_cover(db, post)          # Instagram n'accepte que le JPEG pour cover_url
            cover = cm.cover_url(t, path=post.cover_path) if cm.has_file(post.cover_path) else None
            container = await ig.create_reel_container(
                token, acc.ig_user_id, cm.media_url(t, post.mime_type, path=post.media_path), o.get("caption") or "",
                bool(o.get("share_to_feed", True)), o.get("thumb_offset_ms"), cover, o.get("collaborators") or None,
                o.get("trial"))
        except ig.ReconnectRequired:
            raise Fail("reconnect_required", ig.ERROR_MESSAGES["invalid_token"])
        except ig.InstagramError as e:
            _jobs_logger.info("cm : envoi Instagram de la cible %s refusé (%s)", t.id, e.log_ref())
            if e.code == "invalid_token":
                raise Fail(e.code, e.describe(), reconnect_ig=acc.id)
            if e.transient:
                raise Retry(e.code, e.describe())
            # Le compte publie ses Reels normaux : le refus vise l'option d'essai, pas la connexion.
            if e.code == "scope_missing" and o.get("trial"):
                raise Fail("trial_unavailable", ig.ERROR_MESSAGES["trial_unavailable"])
            raise Fail(e.code, e.describe())
        t.ig_container_id = container
        if t.notice and "Nouvel essai automatique" in t.notice:
            t.notice = None
        await db.commit()

    async def follow(self, db, t, post, now: datetime) -> None:
        """Ancien cm_jobs._follow_instagram (sans commit : follow_target commite après). Le NameError latent
        sur `token` (InstagramError levée par valid_token puis `_already_online(token, …)`) est conservé."""
        from src.services import cm_jobs
        kind = (post.kind if post is not None else None) or POST_KIND_VIDEO
        if not t.ig_container_id and (t.options or {}).get("children"):
            # Carrousel : éléments envoyés, conteneur CAROUSEL créé quand ils sont tous prêts.
            acc = await db.get(InstagramAccount, t.account_id)
            if acc is None or acc.revoked_at is not None:
                cm_jobs.fail_target(t, "account_removed", "Ce compte Instagram a été déconnecté.")
                return
            try:
                await _instagram_carousel(db, t, acc, now)
            except ig.ReconnectRequired:
                cm_jobs.fail_target(t, "reconnect_required", ig.ERROR_MESSAGES["invalid_token"])
            except ig.InstagramError as e:
                if e.code == "invalid_token":
                    acc.needs_reconnect = True
                    cm_jobs.fail_target(t, e.code, e.describe())
                elif not e.transient and e.code != "network":
                    cm_jobs.fail_target(t, e.code, e.describe())
                else:
                    _jobs_logger.info("cm : carrousel Instagram de la cible %s en attente (%s)", t.id, e.log_ref())
            return
        if not t.ig_container_id:
            if now - t.updated_at > cm_jobs.DISPATCHING_TIMEOUT:
                cm_jobs.fail_target(t, "container_missing", "L'envoi à Instagram a été interrompu. Réessayez.")
            return
        acc = await db.get(InstagramAccount, t.account_id)
        if acc is None or acc.revoked_at is not None:
            cm_jobs.fail_target(t, "account_removed", "Ce compte Instagram a été déconnecté.")
            return
        try:
            token = await ig.valid_token(db, acc)
            st = await ig.container_status(token, t.ig_container_id)
            code = st.get("status_code")
            if code == "FINISHED":
                media_id = await ig.publish_container(token, acc.ig_user_id, t.ig_container_id)
                t.external_id = media_id
                try:
                    t.url = (await ig.media_info(token, media_id)).get("permalink")
                except ig.InstagramError:
                    pass
                await cm_jobs._record_published(db, t, post)
            elif code == "PUBLISHED":
                await cm_jobs._record_published(db, t, post)
            elif code == "ERROR":
                if await _already_online(token, acc, t, kind):
                    await cm_jobs._record_published(db, t, post)
                    return
                cm_jobs.fail_target(t, "container_error", _media_error(kind)
                                    + (f" ({st.get('status')})" if st.get("status") else ""))
            elif code == "EXPIRED":
                cm_jobs.fail_target(t, "container_expired", ig.ERROR_MESSAGES["container_expired"])
            elif now - t.updated_at > cm_jobs.CONTAINER_TIMEOUT:
                cm_jobs.fail_target(t, "container_timeout", ig.ERROR_MESSAGES["container_timeout"])
        except ig.ReconnectRequired:
            cm_jobs.fail_target(t, "reconnect_required", ig.ERROR_MESSAGES["invalid_token"])
        except ig.InstagramError as e:
            if e.code == "invalid_token":
                acc.needs_reconnect = True
                cm_jobs.fail_target(t, e.code, e.describe())
            elif e.code in ("publish_limit",):
                if await _already_online(token, acc, t, kind):
                    await cm_jobs._record_published(db, t, post)
                    return
                cm_jobs.fail_target(t, e.code, e.describe())
            else:
                if await _already_online(token, acc, t, kind):
                    await cm_jobs._record_published(db, t, post)
                    return
                _jobs_logger.info("cm : suivi Instagram de la cible %s en attente (%s)", t.id, e.log_ref())

    # ---- Statistiques ------------------------------------------------------------------------------------
    async def sync_stats(self, db, acc, full: bool = False):
        """Ancien cm_service._sync_instagram. Routine : dernier relevé envoyé par la routine, sinon ligne d'attente
        commitée (comme TikTok « non autorisé » ; la routine la remplace par ses chiffres). API : profil, liste des
        publications (Reels supprimés retirés si la liste est complète), vues par tournées de
        cm_service.INSIGHTS_PER_SYNC (toutes si `full`), puis historique."""
        from src.services import cm_service as cm
        if acc.mode != IG_MODE_API:     # chiffres envoyés par la routine
            row = (await db.execute(select(CmAccountStat).where(
                CmAccountStat.platform == "instagram", CmAccountStat.account_id == acc.id)
                .order_by(CmAccountStat.day.desc()).limit(1))).scalar_one_or_none()
            if row is None:
                row = await cm.save_snapshot(db, "instagram", acc.id, error="En attente des chiffres de la routine.")
                await db.commit()
            return row
        token = await ig.valid_token(db, acc)
        prof = await ig.profile(token)
        if prof.get("id") and not acc.ig_app_user_id:     # comptes connectés avant le stockage de l'ID des rappels Meta
            acc.ig_app_user_id = str(prof["id"])
        media = await ig.all_media(token, acc.ig_user_id, max_items=IG_MEDIA_MAX)
        # Liste complète (moins que la limite lue) : les Reels supprimés sur Instagram sortent du calendrier et des stats.
        if len(media) < IG_MEDIA_MAX:
            live = [str(m["id"]) for m in media if m.get("id")]
            await db.execute(delete(CmVideo).where(CmVideo.platform == "instagram", CmVideo.account_id == acc.id,
                                                   CmVideo.external_id.not_in(live)))
            # Publications de Chapote supprimées depuis Instagram : retirées du calendrier (historique gardé).
            # Stories : jamais dans /media (et effacées au bout de 24 h) : elles restent publiées.
            stories = select(CmPost.id).where(CmPost.kind == POST_KIND_STORY)
            await db.execute(update(CmTarget).where(
                CmTarget.platform == "instagram", CmTarget.account_id == acc.id, CmTarget.status == T_PUBLISHED,
                CmTarget.external_id.is_not(None), CmTarget.external_id.not_in(live),
                CmTarget.post_id.not_in(stories))
                .values(status=T_CANCELLED, notice="Supprimée sur Instagram."))
        # Vues (insights) : une requête par Reel, donc par tournées. D'abord ceux qui n'ont encore aucun
        # chiffre, puis les 15 plus récents, puis ceux dont le relevé est le plus ancien.
        reels = [m for m in media if m.get("media_type") == "VIDEO" or m.get("media_product_type") == "REELS"]
        known = {v.external_id: v for v in (await db.execute(select(CmVideo).where(
            CmVideo.platform == "instagram", CmVideo.account_id == acc.id))).scalars()}
        never = [m["id"] for m in reels if not known.get(str(m["id"])) or known[str(m["id"])].views is None]
        newest = [m["id"] for m in reels[:15]]
        stale = sorted((m["id"] for m in reels),
                       key=lambda i: (known[str(i)].stats_updated_at or datetime.min) if str(i) in known else datetime.min)
        pick: list = []
        for i in never + newest + stale:
            if i not in pick:
                pick.append(i)
        pick = set(pick if full else pick[:cm.INSIGHTS_PER_SYNC])
        views_total = []
        for m in reels:
            insights = {}
            if m["id"] in pick:
                try:
                    insights = await ig.media_insights(token, m["id"], account=str(acc.ig_user_id or acc.id),
                                                       product_type=m.get("media_product_type"))
                except ig.InstagramError as e:
                    if e.code == "invalid_token":
                        raise
                    if e.code == "rate_limited":     # Instagram limite déjà : plus de chiffres demandés cette fois
                        pick = set()
            v = cm._num(insights.get("views"))
            views_total.append(v if v is not None else (known[str(m["id"])].views if str(m["id"]) in known else None))
            await cm.upsert_video(db, "instagram", acc.id, str(m["id"]), title=m.get("caption"), url=m.get("permalink"),
                                  thumbnail_url=m.get("thumbnail_url"), published_at=cm._parse_time(m.get("timestamp")),
                                  views=v, likes=cm._num(m.get("like_count")), comments=cm._num(m.get("comments_count")),
                                  shares=cm._num(insights.get("shares")), saves=cm._num(insights.get("saved")),
                                  reach=cm._num(insights.get("reach")),
                                  avg_watch_ms=cm._num(insights.get("ig_reels_avg_watch_time")),
                                  interactions=cm._num(insights.get("total_interactions")))
        acc.username = prof.get("username") or acc.username
        acc.name = prof.get("name") or acc.name
        acc.profile_picture_url = prof.get("profile_picture_url") or acc.profile_picture_url
        row = await cm.save_snapshot(db, "instagram", acc.id, followers=cm._num(prof.get("followers_count")),
                                     views=cm._sum(views_total), likes=cm._sum(cm._num(m.get("like_count")) for m in media),
                                     videos=cm._num(prof.get("media_count")))
        await db.commit()
        if not acc.history_done:
            try:
                await _instagram_history(db, acc, token, media)
            except ig.InstagramError as e:
                _stats_logger.info("cm : historique Instagram %s non récupéré (%s)", acc.id, e.code)
        return row

    def stats_sync_eligible(self, acc) -> bool:
        # cm_jobs.sync_due : `platform == "instagram" and acc.mode != IG_MODE_API` -> ignoré.
        return acc.mode == IG_MODE_API

    # ---- Jetons ------------------------------------------------------------------------------------------
    async def valid_token(self, db, acc) -> str:
        return await ig.valid_token(db, acc)

    async def refresh_tokens_due(self, db) -> None:
        """Partie Instagram de cm_jobs.refresh_instagram_tokens : comptes API actifs, pas à reconnecter."""
        accounts = (await db.execute(
            select(InstagramAccount).where(InstagramAccount.mode == IG_MODE_API,
                                           InstagramAccount.revoked_at.is_(None),
                                           InstagramAccount.needs_reconnect.is_(False))
        )).scalars().all()
        for acc in accounts:
            await ig.refresh_if_due(db, acc)

    # ---- Boîte de réception ------------------------------------------------------------------------------
    def inbox_capabilities(self, acc) -> dict[str, Any]:
        # Ancienne branche « sinon » de cm_inbox.capabilities (routine : pas de clé "reconnect").
        from src.services import cm_inbox
        if acc.mode == IG_MODE_ROUTINE:
            return {"read": True, "reply": True, "hide": True, "private_reply": True, "messages": False,
                    "source": "routine", "notice": None}
        c, m = ig.has_scope(acc, ig.SCOPE_COMMENTS), ig.has_scope(acc, ig.SCOPE_MESSAGES)
        # Permission déjà demandée par l'app (testeurs, ou après validation Meta) : il suffit de reconnecter le compte.
        upgrade = bool(ig.missing_scopes(acc)) and not (c and m)
        return {"read": c, "reply": c, "hide": c, "private_reply": m, "messages": m, "source": "api", "reconnect": upgrade,
                "notice": None if c and m else cm_inbox.PENDING["reconnect_ig" if upgrade else "comments_ig" if not c
                                                                else "messages_ig"]}

    def is_own_comment(self, acc, row) -> bool:
        # cm_inbox._is_own (précédence and/or copiée telle quelle).
        mine = (getattr(acc, "username", None) or "").lstrip("@").lower()
        return bool(mine) and (row.author or "").lstrip("@").lower() == mine \
            or bool(row.author_id) and row.author_id in {str(getattr(acc, "ig_user_id", "") or ""),
                                                         str(getattr(acc, "ig_app_user_id", "") or "")}

    def inbox_pending_code(self, kind: Optional[str]) -> str:
        # cm_inbox.act (ancienne branche « sinon ») : identique au défaut de la base, explicite ici.
        return "messages_ig" if kind == "private_reply" else "comments_ig"

    async def sync_video_comments(self, db, acc, video, token: str, deep: bool = False) -> int:
        """Branche instagram de cm_inbox._sync_video : commentaires et leurs réponses incluses (première page) ;
        `deep` : toutes les pages, et toutes les réponses par /{comment-id}/replies quand la liste incluse est
        tronquée. Pas de commit."""
        from src.services import cm_inbox
        n = 0
        v = video
        comments = await (ig.media_comments(token, v.external_id, max_items=ig.COMMENTS_MAX) if deep
                          else ig.media_comments(token, v.external_id))
        for c in comments:
            if await cm_inbox.upsert(db, acc, self.name, c, media_id=v.external_id, title=v.title, url=v.url):
                n += 1
            replies = (c.get("replies") or {}).get("data") or []
            if deep and c.get("id") and ig.replies_truncated(c):
                cid = str(c["id"])
                replies = await cm_inbox.all_replies(self.name, ig.comment_replies(token, cid), replies, cid)
            for r in replies:
                if await cm_inbox.upsert(db, acc, self.name, r, media_id=v.external_id, title=v.title, url=v.url,
                                         parent=c.get("id")):
                    n += 1
        return n

    async def reply_comment(self, db, acc, c, text: str) -> None:
        token = await ig.valid_token(db, acc)
        await ig.reply_comment(token, c.external_id, text or "")

    async def hide_comment(self, db, acc, c, hidden: bool) -> None:
        # act : jeton puis masquage (True) ; unhide : `ig.hide_comment(await ig.valid_token(…), ext, False)`.
        token = await ig.valid_token(db, acc)
        await ig.hide_comment(token, c.external_id, hidden)

    async def private_reply(self, db, acc, c, text: str) -> None:
        token = await ig.valid_token(db, acc)
        await ig.private_reply(token, acc.ig_user_id, c.external_id, text or "")

    # ---- Messages privés (routers/cm_inbox) ---------------------------------------------------------------
    def dm_check(self, acc) -> None:
        # Partie Instagram de services/cm_inbox_messages.dm_account (après le contrôle d'accès 404 de `account`).
        from src.services import cm_inbox
        if acc.mode == IG_MODE_ROUTINE:
            raise cm_inbox.pending("routine_dm")
        if not ig.has_scope(acc, ig.SCOPE_MESSAGES):
            raise cm_inbox.pending("messages_ig")

    def dm_self_id(self, acc) -> str:
        return str(acc.ig_user_id)

    def dm_live_ids(self, acc) -> list[str]:
        return [i for i in (acc.ig_user_id, acc.ig_app_user_id) if i]

    async def dm_conversations(self, token: str, me: str) -> list[dict]:
        # Les erreurs passent au routeur (scope_missing -> pending(dm_pending_code), sinon 502).
        return await ig.conversations(token, me)

    async def dm_messages(self, token: str, conversation_id: str) -> list[dict]:
        return await ig.conversation_messages(token, conversation_id)

    async def dm_subscribe(self, db, acc) -> None:
        # routers/cm_inbox.wait_messages : l'appelant attrape et journalise.
        await ig.subscribe_messages(await ig.valid_token(db, acc))

    async def dm_send(self, db, acc, conversation_id: str, recipient_id: str, text: str,
                      attachment: Optional[dict] = None) -> str:
        """Partie Instagram de routers/cm_inbox.send, après les gardes de services/cm_inbox_messages.dm_sender.
        Jeton comme `_dm_token` et Facebook (à reconnecter -> 409, hors try d'envoi) ; `ig.conversation_messages`
        HORS try (erreurs non converties) ; fenêtre de 24 h -> 409 `dm_window_closed`, erreur d'envoi -> 502
        `platform_error` (avec l'explication « demande de message » sauf codes listés). `attachment` : {type: image|file,
        url} au lieu du texte. Signal ig_live.mark après l'envoi (autres onglets / appareils ouverts)."""
        from src.services import cm_inbox
        try:
            token = await ig.valid_token(db, acc)
        except ig.ReconnectRequired:     # = routers/cm_inbox._dm_token et FacebookAdapter.dm_send
            raise HTTPException(status.HTTP_409_CONFLICT, "Compte à reconnecter (page Comptes).")
        msgs = await ig.conversation_messages(token, conversation_id)
        if not cm_inbox.dm_window_open(msgs, own_ids(acc)):
            raise window_closed()
        try:
            return await _post_dm(token, acc, recipient_id, text, attachment)
        except ig.InstagramError as e:
            raise send_error(e)

    async def dm_reply(self, db, acc, sender_id: str, text: str, received_at: Optional[datetime]) -> str:
        if not self.dm_window_open(received_at):
            raise window_closed()
        return await self.dm_send_raw(db, acc, sender_id, text)

    async def dm_first_contact(self, db, acc, author_id: Optional[str]) -> Optional[bool]:
        from src.services import cm_inbox
        if not author_id or getattr(acc, "mode", None) != IG_MODE_API \
                or not cm_inbox.capabilities(self.name, acc).get("messages"):
            return None
        try:
            convs = await ig.conversation_with(await ig.valid_token(db, acc), acc.ig_user_id, author_id)
        except Exception as e:                          # réseau, permission… : on ne sait pas
            _keywords_logger.info("cm : conversation avec %s non lue (%s)", author_id, type(e).__name__)
            return None
        me = own_ids(acc)
        for cv in convs:
            for m in ((cv.get("messages") or {}).get("data") or []):
                if str((m.get("from") or {}).get("id")) not in me:
                    return False                        # la personne a déjà écrit au compte : conversation acceptée
        return True

    # ---- Routine : messages par id de la personne, commentaire d'appel (docs/CM_ROUTINES.md) ----------------
    async def routine_token(self, db, acc) -> str:
        """Jeton des routes de la routine : à reconnecter -> 409 `reconnect_required`."""
        try:
            return await ig.valid_token(db, acc)
        except ig.ReconnectRequired:
            raise reconnect_required()

    async def routine_error(self, db, acc, e, pending_code: str) -> HTTPException:
        """Erreur Instagram d'une route de la routine : à reconnecter ou jeton refusé par Meta -> 409
        `reconnect_required`, permission manquante -> 403 `permission_pending`, le reste -> 502 `platform_error`."""
        from src.services import cm_inbox
        if isinstance(e, ig.ReconnectRequired):
            return reconnect_required()
        if e.code == "invalid_token":
            return await _token_refused(db, acc)
        if e.code == "scope_missing":
            return cm_inbox.pending(pending_code)
        return platform_error(NO_COMMENT_ID if e.message == NO_COMMENT_ID else e.describe())

    async def dm_lookup(self, db, acc, user_id: str) -> dict:
        """Conversation avec la personne `user_id` (id Instagram du commentaire) : messages (du plus ancien au plus
        récent, 50 au plus), fenêtre de 24 h, et si elle suit le compte (None quand Instagram refuse : pas encore de
        consentement, code 230, toute erreur de l'API)."""
        from src.services import cm_inbox
        from src.services import cm_service as cm
        token = await self.routine_token(db, acc)
        me = str(acc.ig_user_id)
        mine = own_ids(acc)
        try:
            cid, msgs = await ig.conversation_with_messages(token, me, user_id)
        except ig.InstagramError as e:
            raise await self.routine_error(db, acc, e, self.dm_pending_code)
        try:
            follows = await ig.user_follows_business(token, user_id)
        except ig.InstagramError as e:          # pas de consentement (230), refus, réseau : inconnu, jamais une erreur
            _jobs_logger.info("cm : abonnement Instagram inconnu (compte %s, %s)", acc.id, e.log_ref())
            follows = None
        out = []
        for m in reversed(msgs):                # Instagram rend le plus récent d'abord
            frm = str((m.get("from") or {}).get("id") or "")
            at = m.get("created_time")       # Instagram : « +0000 » -> ISO 8601 de cm (« Z »), comme les autres dates
            out.append({"id": str(m.get("id") or ""), "text": m.get("message") or "", "at": cm.iso(cm._parse_time(at)) or at,
                        "from_id": frm, "mine": frm in mine, "attachments": _attachments(m)})
        return {"conversation_id": cid, "messages": out, "can_write": cm_inbox.dm_window_open(msgs, mine),
                "follows": follows}

    async def dm_read_with(self, db, acc, user_id: str) -> tuple[Optional[str], list[dict]]:
        """(id, messages du plus récent au plus ancien) de la conversation avec `user_id`, en erreurs brutes (_raw)."""
        return await _raw(db, acc, lambda token: ig.conversation_with_messages(token, str(acc.ig_user_id), user_id))

    async def dm_send_raw(self, db, acc, recipient_id: str, text: Optional[str], attachment=None) -> str:
        """Envoi par id de la personne en erreurs brutes (_raw), sans contrôle de la fenêtre de 24 h."""
        return await _raw(db, acc, lambda token: _post_dm(token, acc, recipient_id, text, attachment))

    async def media_comment_raw(self, db, acc, media_id: str, text: str, pin: bool) -> dict:
        """Commentaire du compte sous sa publication `media_id` en erreurs brutes (_raw), épinglé si `pin` et accepté,
        enregistré comme écrit par le compte (ignored) -> {comment_id (CmComment), external_id, pinned, message}."""
        from src.services import cm_inbox

        async def post(token: str) -> tuple[str, bool]:
            cid = await ig.comment_media(token, media_id, text)
            if not cid:     # invalid_response sans statut : issue incertaine, le commentaire a pu être créé
                raise ig.InstagramError("invalid_response", NO_COMMENT_ID)
            try:
                return cid, bool(pin and await ig.pin_comment(token, cid))
            except ig.InstagramError as e:      # épinglage refusé : pas une erreur
                _jobs_logger.info("cm : épinglage Instagram refusé (compte %s, %s)", acc.id, e.log_ref())
                return cid, False

        cid, pinned = await _raw(db, acc, post)
        title, url = await cm_inbox._video_title(db, self.name, acc.id, media_id)
        row = await cm_inbox.upsert(db, acc, self.name, {
            "id": cid, "username": acc.username, "from": {"id": str(acc.ig_user_id or ""), "username": acc.username},
            "text": text, "timestamp": utcnow().strftime("%Y-%m-%dT%H:%M:%S+0000")},
            media_id=media_id, title=title, url=url)
        await db.flush()
        out = {"comment_id": row.id, "external_id": cid, "pinned": pinned,
               "message": PIN_REFUSED if pin and not pinned else None}
        await db.commit()
        return out

    async def dm_send_to(self, db, acc, recipient_id: str, text: Optional[str], attachment: Optional[dict]) -> str:
        """Envoi par id de la personne : fenêtre de 24 h lue dans sa conversation (aucune : fermée), erreurs HTTP."""
        from src.services import cm_inbox
        try:
            _cid, msgs = await self.dm_read_with(db, acc, recipient_id)
        except (ig.ReconnectRequired, ig.InstagramError) as e:
            raise await self.routine_error(db, acc, e, self.dm_pending_code)
        if not cm_inbox.dm_window_open(msgs, own_ids(acc)):
            raise window_closed()
        try:
            return await self.dm_send_raw(db, acc, recipient_id, text, attachment)
        except ig.ReconnectRequired:
            raise reconnect_required()
        except ig.InstagramError as e:
            raise send_error(e)

    async def comment_own_media(self, db, acc, media_id: str, text: str, pin: bool) -> dict:
        """Commentaire d'appel d'une route (media_comment_raw) -> {id Instagram, pinned}, erreurs HTTP."""
        try:
            r = await self.media_comment_raw(db, acc, media_id, text, pin)
        except (ig.ReconnectRequired, ig.InstagramError) as e:
            raise await self.routine_error(db, acc, e, "comments_ig")
        return {"id": r["external_id"], "pinned": r["pinned"]}

    # ---- Conformité Meta (routers/cm) ---------------------------------------------------------------------
    def parse_signed_request(self, signed_request: str) -> Optional[dict]:
        # Vérifié avec la clé de l'app Instagram (INSTAGRAM_CLIENT_SECRET, lue par le client à l'appel).
        return ig.parse_signed_request(signed_request)

    def webhook_verify_token(self) -> Optional[str]:
        return settings.INSTAGRAM_WEBHOOK_VERIFY_TOKEN

    def erase_profile(self, acc) -> None:
        # routers/cm_instagram._revoke_ig_user(erase_profile=True)
        acc.name = None
        acc.profile_picture_url = None

    def disconnect_warning(self, acc) -> Optional[str]:
        # routers/cm_instagram.remove_instagram : compte connecté officiellement seulement (la routine n'a pas d'accès Meta).
        if acc.mode == IG_MODE_API:
            return DISCONNECT_WARNING
        return None

    # ---- Divers ------------------------------------------------------------------------------------------
    def discussion_limits(self, upload_max: int) -> Optional[dict]:
        # cm_discussion.platform_limits
        return {"max_bytes": min(ig.MAX_VIDEO_SIZE, upload_max), "max_duration_sec": ig.MAX_DURATION_SEC,
                "min_duration_sec": ig.MIN_DURATION_SEC}

    def manual_link_re(self) -> Optional[re.Pattern]:
        # routers/cm_manual.LINKS["instagram"] ; video_id_from_url : défaut None (le lien ne donne pas l'id).
        return MANUAL_LINK_RE
