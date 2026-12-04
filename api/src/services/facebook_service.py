"""Client Pages Facebook (API Graph de Meta, Facebook Login for Business) — côté serveur, pour cm.chapote.fr.

TOUS les appels Facebook passent par ici : le navigateur ne voit ni la clé secrète de l'app ni les jetons.

Contrats Meta (https://developers.facebook.com/docs/pages-api/, …/facebook-login/facebook-login-for-business/) :
- App : app Meta « Chapote Publisher » (META_APP_ID / META_APP_SECRET).
- Autorisation : www.facebook.com/v27.0/dialog/oauth avec `config_id` (configuration Facebook Login for
  Business créée dans l'app, qui porte les permissions ; pas de `scope`). redirect_uri en correspondance exacte
  (mode strict) : https://cm.chapote.fr/facebook/callback.
- Code -> jeton utilisateur (court) -> jeton utilisateur long (60 jours, fb_exchange_token) -> GET /me/accounts :
  un jeton par Page, SANS expiration tant que la personne garde son rôle et l'accès de l'app.
- Publication d'une vidéo courte (Reel de Page) : POST /{page-id}/video_reels upload_phase=start ->
  POST rupload.facebook.com/video-upload/{version}/{video-id} (en-tête file_url : lien PUBLIC que Meta
  télécharge) -> POST /{page-id}/video_reels upload_phase=finish video_state=PUBLISHED (3 à 90 s, 30 Reels par
  24 h). Vidéo classique : POST graph-video.facebook.com/{version}/{page-id}/videos (file_url). Suivi :
  GET /{video-id}?fields=status. Texte (+ lien) : POST /{page-id}/feed (message, link). Photo :
  POST /{page-id}/photos (url, caption). Plusieurs photos : chacune par POST /{page-id}/photos published=false,
  puis POST /{page-id}/feed attached_media[i]={"media_fbid": id}. Story (Page Stories API) : photo envoyée
  published=false puis POST /{page-id}/photo_stories (photo_id) ; vidéo (3 à 60 s) par POST
  /{page-id}/video_stories upload_phase=start -> rupload (file_url) -> upload_phase=finish, suivie comme un Reel.
- Commentaires : GET /{object-id}/comments ; répondre : POST /{comment-id}/comments ; masquer : POST /{comment-id}
  is_hidden ; réponse privée : POST /{page-id}/messages recipient={comment_id}.
- Messenger (pages_messaging) : GET /{page-id}/conversations?platform=messenger, POST /{page-id}/messages
  (fenêtre de 24 h après le dernier message de la personne), webhook « messages » (POST /{page-id}/subscribed_apps).
- Désautorisation / suppression des données : `signed_request` signé avec la clé secrète de l'app Meta ; son
  user_id est l'ID « app-scoped » de la PERSONNE qui a connecté les Pages (FacebookPage.fb_user_id).

Aucun jeton n'est jamais loggé.
"""
import json
import logging
from typing import Any, Optional
from urllib.parse import urlencode

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import FacebookPage
from src.services import meta_graph
from src.services.crypto import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

SCOPE_LIST = "pages_show_list"
SCOPE_ENGAGEMENT = "pages_read_engagement"
SCOPE_POSTS = "pages_manage_posts"
SCOPE_MANAGE_ENGAGEMENT = "pages_manage_engagement"
SCOPE_USER_CONTENT = "pages_read_user_content"
SCOPE_MESSAGING = "pages_messaging"
SCOPE_INSIGHTS = "read_insights"
SCOPE_VIDEO = "publish_video"
SCOPE_BUSINESS = "business_management"
SCOPES = ",".join((SCOPE_LIST, SCOPE_ENGAGEMENT, SCOPE_POSTS, SCOPE_MANAGE_ENGAGEMENT, SCOPE_USER_CONTENT,
                   SCOPE_MESSAGING, SCOPE_INSIGHTS, SCOPE_VIDEO, SCOPE_BUSINESS))
# Sans elles, une Page ne peut pas publier.
PUBLISH_SCOPES = (SCOPE_POSTS, SCOPE_ENGAGEMENT, SCOPE_LIST)

PAGE_FIELDS = "id,name,username,category,access_token,tasks,picture.type(large){url}"
VIDEO_FIELDS = ("id,title,description,permalink_url,created_time,length,picture,"
                "comments.limit(0).summary(true),reactions.limit(0).summary(true)")
REPLY_FIELDS = "id,message,from{id,name},created_time,like_count,is_hidden"
COMMENT_FIELDS = f"{REPLY_FIELDS},comments.limit(50){{{REPLY_FIELDS}}}"

# Reel de Page : 3 à 90 s (au-delà : vidéo classique). Vidéo : MP4 ou MOV, 1 Go par lien. Photo : 10 Mo.
REEL_MIN_SEC = 3
REEL_MAX_SEC = 90
MAX_DURATION_SEC = 4 * 3600
MAX_VIDEO_SIZE = 1024 * 1024 * 1024
ALLOWED_MIME = {"video/mp4", "video/quicktime"}
IMAGE_MIME = {"image/jpeg", "image/png"}
MAX_IMAGE_SIZE = 10 * 1024 * 1024
# Post à plusieurs photos (kind « carousel ») : 2 à 10 photos, pas de vidéo (limite de cm : la documentation de
# attached_media n'en donne pas). Story : photo (10 Mo), ou vidéo de 3 à 60 s.
CAROUSEL_MAX = 10
STORY_MIN_SEC = 3
STORY_MAX_SEC = 60
DESCRIPTION_MAX = 5000
TITLE_MAX = 255
FORMATS = ("auto", "reel", "video")

ERROR_MESSAGES = {
    "invalid_token": "L'autorisation Facebook a expiré ou a été retirée : reconnectez la Page.",
    "rate_limited": "Trop de requêtes vers Facebook. Réessayez dans quelques minutes.",
    "scope_missing": "Chapote n'a pas reçu l'autorisation nécessaire sur cette Page Facebook : reconnectez-la en "
                     "acceptant toutes les autorisations (et en cochant la Page).",
    "access_denied": "Vous avez refusé l'accès : aucune Page Facebook n'a été connectée.",
    "network": "Facebook ne répond pas pour le moment. Réessayez dans quelques minutes.",
    "no_pages": "Aucune Page Facebook n'a été partagée avec Chapote. Relancez la connexion et cochez au moins une "
                "Page dont vous êtes administrateur.",
    "no_role": "Vous n'avez pas un rôle suffisant sur cette Page pour y publier (il faut pouvoir créer du contenu).",
    "video_error": "Facebook n'a pas pu traiter la vidéo (format, durée ou dimensions refusés).",
    "video_timeout": "Facebook n'a pas fini de traiter la vidéo dans l'heure. Relancez la publication.",
    "reel_duration": f"Un Reel Facebook dure de {REEL_MIN_SEC} à {REEL_MAX_SEC} secondes : choisissez « Vidéo ».",
    "no_access": "Cette Page Facebook n'a pas encore accès à Chapote Publisher. Pendant la phase de test, seules les "
                 "personnes ayant un rôle sur l'app peuvent connecter leurs Pages : demandez une invitation, puis "
                 "reconnectez la Page.",
    "no_access_reviewed": "Facebook refuse l'accès à cette Page. Reconnectez-la en acceptant toutes les autorisations.",
}


class FacebookError(meta_graph.MetaError):
    def describe(self) -> str:
        if self.code == "no_access" and settings.FACEBOOK_APP_REVIEWED:
            return ERROR_MESSAGES["no_access_reviewed"]
        txt = ERROR_MESSAGES.get(self.code)
        if txt is None:
            txt = "Erreur Facebook"
            if self.message:
                txt += f" : {self.message}"
        return txt


class ReconnectRequired(Exception):
    """La Page doit être reconnectée (jeton retiré ou illisible)."""


def is_enabled() -> bool:
    return bool(settings.META_APP_ID and settings.META_APP_SECRET and settings.FB_LOGIN_CONFIG_ID)


def _graph(path: str) -> str:
    return f"{settings.FACEBOOK_GRAPH_BASE}/{settings.FACEBOOK_API_VERSION}{path}"


def _video(path: str) -> str:
    return f"{settings.FACEBOOK_VIDEO_BASE}/{settings.FACEBOOK_API_VERSION}{path}"


async def _request(method: str, url: str, **kw) -> dict:
    return await meta_graph.request(method, url, FacebookError, **kw)


def scopes() -> str:
    return SCOPES


def has_scope(page, scope: str) -> bool:
    return scope in meta_graph.split_scopes(page.scopes)


def missing_scopes(page) -> list[str]:
    have = set(meta_graph.split_scopes(page.scopes))
    return [s for s in SCOPES.split(",") if s not in have]


def authorize_url(state: str) -> str:
    """Dialogue Facebook Login for Business : les permissions viennent de la configuration (config_id), sans `scope`."""
    params = {
        "client_id": settings.META_APP_ID,
        "redirect_uri": settings.FACEBOOK_REDIRECT_URI,
        "state": state,
        "response_type": "code",
        "config_id": settings.FB_LOGIN_CONFIG_ID,
    }
    return f"{settings.FACEBOOK_DIALOG_BASE}/{settings.FACEBOOK_API_VERSION}/dialog/oauth?{urlencode(params)}"


# --------------------------------------------------------------------------
# OAuth
# --------------------------------------------------------------------------

def clean_code(code: str) -> str:
    return code.split("#")[0].strip()


async def exchange_code(code: str) -> dict:
    """Code -> jeton utilisateur court : {access_token, expires_in}."""
    return await _request("GET", _graph("/oauth/access_token"), params={
        "client_id": settings.META_APP_ID,
        "client_secret": settings.META_APP_SECRET,
        "redirect_uri": settings.FACEBOOK_REDIRECT_URI,
        "code": clean_code(code),
    })


async def long_lived_token(short_token: str) -> dict:
    """Jeton utilisateur long (60 jours) : ses jetons de Page n'expirent pas."""
    return await _request("GET", _graph("/oauth/access_token"), params={
        "grant_type": "fb_exchange_token",
        "client_id": settings.META_APP_ID,
        "client_secret": settings.META_APP_SECRET,
        "fb_exchange_token": short_token,
    })


async def me(token: str) -> dict:
    return await _request("GET", _graph("/me"), token=token, params={"fields": "id,name"})


async def granted_scopes(token: str) -> list[str]:
    body = await _request("GET", _graph("/me/permissions"), token=token)
    return [str(p.get("permission")) for p in (body.get("data") or [])
            if isinstance(p, dict) and p.get("status") == "granted" and p.get("permission")]


async def pages(token: str, max_pages: int = 200) -> list[dict]:
    """Pages partagées avec l'app (avec leur jeton de Page)."""
    out: list[dict] = []
    params = {"fields": PAGE_FIELDS, "limit": "100"}
    while len(out) < max_pages:
        body = await _request("GET", _graph("/me/accounts"), token=token, params=params)
        out += [p for p in (body.get("data") or []) if isinstance(p, dict) and p.get("id")]
        after = ((body.get("paging") or {}).get("cursors") or {}).get("after")
        if not after or not (body.get("paging") or {}).get("next"):
            break
        params = {**params, "after": after}
    return out[:max_pages]


def page_picture(p: dict) -> Optional[str]:
    return ((p.get("picture") or {}).get("data") or {}).get("url")


def page_tasks(p: dict) -> list[str]:
    return [str(t) for t in (p.get("tasks") or [])]


def can_create(tasks: list[str]) -> bool:
    """Rôle suffisant pour publier (tâche CREATE_CONTENT ou MANAGE). Liste absente : on laisse Meta trancher."""
    return not tasks or bool({"CREATE_CONTENT", "MANAGE"} & set(tasks))


# --------------------------------------------------------------------------
# Publication
# --------------------------------------------------------------------------

def reel_ok(duration: Optional[float]) -> bool:
    return duration is None or REEL_MIN_SEC <= duration <= REEL_MAX_SEC


def pick_format(fmt: Optional[str], duration: Optional[float]) -> str:
    """« reel » ou « video » (auto : Reel si la durée le permet)."""
    if fmt in ("reel", "video"):
        return fmt
    return "reel" if reel_ok(duration) else "video"


async def start_reel(page_token: str, page_id: str) -> tuple[str, Optional[str]]:
    body = await _request("POST", _graph(f"/{page_id}/video_reels"), token=page_token, data={"upload_phase": "start"})
    if not body.get("video_id"):
        raise FacebookError("invalid_response", "Identifiant de vidéo absent")
    return str(body["video_id"]), body.get("upload_url")


async def upload_reel_from_url(page_token: str, video_id: str, file_url: str, upload_url: Optional[str] = None) -> None:
    url = upload_url or f"https://rupload.facebook.com/video-upload/{settings.FACEBOOK_API_VERSION}/{video_id}"
    await meta_graph.request("POST", url, FacebookError, headers={
        "Authorization": f"OAuth {page_token}", "file_url": file_url}, timeout=120)


async def finish_reel(page_token: str, page_id: str, video_id: str, description: str,
                      title: Optional[str] = None) -> dict:
    data = {"upload_phase": "finish", "video_id": video_id, "video_state": "PUBLISHED",
            "description": description or ""}
    if title:
        data["title"] = title
    return await _request("POST", _graph(f"/{page_id}/video_reels"), token=page_token, data=data)


async def publish_video_from_url(page_token: str, page_id: str, file_url: str, description: str,
                                 title: Optional[str] = None) -> str:
    data = {"file_url": file_url, "description": description or "", "published": "true"}
    if title:
        data["title"] = title
    body = await _request("POST", _video(f"/{page_id}/videos"), token=page_token, data=data, timeout=120)
    if not body.get("id"):
        raise FacebookError("invalid_response", "Identifiant de vidéo absent")
    return str(body["id"])


async def publish_feed(page_token: str, page_id: str, message: str, link: Optional[str] = None) -> str:
    """Publication texte (avec un lien éventuel) : {id: "<page_id>_<post_id>"}."""
    data = {"message": message or "", "published": "true"}
    if link:
        data["link"] = link
    body = await _request("POST", _graph(f"/{page_id}/feed"), token=page_token, data=data)
    if not body.get("id"):
        raise FacebookError("invalid_response", "Identifiant de publication absent")
    return str(body["id"])


async def publish_photo(page_token: str, page_id: str, image_url: str, caption: str) -> dict:
    """Photo par lien public : {id (photo), post_id}."""
    body = await _request("POST", _graph(f"/{page_id}/photos"), token=page_token,
                          data={"url": image_url, "caption": caption or "", "published": "true"})
    if not body.get("id"):
        raise FacebookError("invalid_response", "Identifiant de photo absent")
    return body


async def upload_unpublished_photo(page_token: str, page_id: str, image_url: str) -> str:
    """Photo envoyée sans être publiée (published=false) : id de la photo, pour un post à plusieurs photos
    (attached_media) ou une story (photo_stories)."""
    body = await _request("POST", _graph(f"/{page_id}/photos"), token=page_token,
                          data={"url": image_url, "published": "false"})
    if not body.get("id"):
        raise FacebookError("invalid_response", "Identifiant de photo absent")
    return str(body["id"])


async def publish_photos(page_token: str, page_id: str, photo_ids: list[str], message: str) -> str:
    """Post à plusieurs photos (déjà envoyées non publiées) : {id: "<page_id>_<post_id>"}."""
    data = {"message": message or "", "published": "true",
            **{f"attached_media[{i}]": json.dumps({"media_fbid": pid}) for i, pid in enumerate(photo_ids)}}
    body = await _request("POST", _graph(f"/{page_id}/feed"), token=page_token, data=data)
    if not body.get("id"):
        raise FacebookError("invalid_response", "Identifiant de publication absent")
    return str(body["id"])


async def publish_photo_story(page_token: str, page_id: str, photo_id: str) -> str:
    """Story photo (Page Stories API) : photo envoyée non publiée, puis /photo_stories → post_id."""
    body = await _request("POST", _graph(f"/{page_id}/photo_stories"), token=page_token, data={"photo_id": photo_id})
    if not body.get("post_id"):
        raise FacebookError("invalid_response", "Identifiant de story absent")
    return str(body["post_id"])


async def start_video_story(page_token: str, page_id: str) -> tuple[str, Optional[str]]:
    """Story vidéo, étape 1 : session d'envoi (video_id, upload_url sur rupload.facebook.com)."""
    body = await _request("POST", _graph(f"/{page_id}/video_stories"), token=page_token, data={"upload_phase": "start"})
    if not body.get("video_id"):
        raise FacebookError("invalid_response", "Identifiant de vidéo absent")
    return str(body["video_id"]), body.get("upload_url")


async def finish_video_story(page_token: str, page_id: str, video_id: str) -> Optional[str]:
    """Story vidéo, étape 3 (après l'envoi par upload_reel_from_url) : publication → post_id."""
    body = await _request("POST", _graph(f"/{page_id}/video_stories"), token=page_token,
                          data={"upload_phase": "finish", "video_id": video_id})
    return str(body["post_id"]) if body.get("post_id") else None


async def post_permalink(page_token: str, object_id: str) -> Optional[str]:
    try:
        body = await _request("GET", _graph(f"/{object_id}"), token=page_token, params={"fields": "permalink_url"})
    except FacebookError:
        return None
    return permalink(body.get("permalink_url"))


async def video_status(page_token: str, video_id: str) -> dict:
    """{status: {video_status, uploading_phase, processing_phase, publishing_phase}, permalink_url, post_id}."""
    return await _request("GET", _graph(f"/{video_id}"), token=page_token,
                          params={"fields": "status,permalink_url,created_time"})


def video_state(body: dict) -> str:
    """ready | processing | error, d'après le statut d'une vidéo."""
    st = body.get("status") or {}
    phases = [st.get(k) or {} for k in ("uploading_phase", "processing_phase", "publishing_phase")]
    if st.get("video_status") == "error" or any(p.get("status") == "error" for p in phases):
        return "error"
    pub = st.get("publishing_phase") or {}
    if pub.get("status") == "complete" or pub.get("publish_status") == "published":
        return "ready"
    if st.get("video_status") == "ready" and not pub:
        return "ready"
    return "processing"


def video_error(body: dict) -> Optional[str]:
    st = body.get("status") or {}
    for k in ("uploading_phase", "processing_phase", "publishing_phase"):
        for e in ((st.get(k) or {}).get("errors") or []):
            if isinstance(e, dict) and e.get("message"):
                return str(e["message"])
    return None


def permalink(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    return f"https://www.facebook.com{url}" if url.startswith("/") else url


# --------------------------------------------------------------------------
# Statistiques
# --------------------------------------------------------------------------

async def page_info(page_token: str, page_id: str) -> dict:
    return await _request("GET", _graph(f"/{page_id}"), token=page_token,
                          params={"fields": "id,name,username,followers_count,fan_count,picture.type(large){url}"})


async def recent_videos(page_token: str, page_id: str, limit: int = 50) -> list[dict]:
    """Vidéos et Reels de la Page, les plus récents d'abord (dédoublonnés)."""
    seen: dict[str, dict] = {}
    for edge in ("video_reels", "videos"):
        try:
            body = await _request("GET", _graph(f"/{page_id}/{edge}"), token=page_token,
                                  params={"fields": VIDEO_FIELDS, "limit": str(limit)})
        except FacebookError as e:
            if e.code == "invalid_token":
                raise
            continue
        for v in body.get("data") or []:
            if isinstance(v, dict) and v.get("id") and v["id"] not in seen:
                seen[v["id"]] = {**v, "_reel": edge == "video_reels"}
    return sorted(seen.values(), key=lambda v: v.get("created_time") or "", reverse=True)[:limit]


def summary_count(v: dict, edge: str) -> Optional[int]:
    n = ((v.get(edge) or {}).get("summary") or {}).get("total_count")
    return int(n) if isinstance(n, (int, float)) else None


async def video_views(page_token: str, video_id: str, reel: bool) -> Optional[int]:
    metrics = ("blue_reels_play_count", "total_video_views") if reel else ("total_video_views", "blue_reels_play_count")
    for metric in metrics:
        try:
            body = await _request("GET", _graph(f"/{video_id}/video_insights"), token=page_token,
                                  params={"metric": metric})
        except FacebookError as e:
            if e.code == "invalid_token":
                raise
            continue
        for item in body.get("data") or []:
            vals = item.get("values") or []
            if vals and isinstance(vals[0].get("value"), (int, float)):
                return int(vals[0]["value"])
    return None


# --------------------------------------------------------------------------
# Commentaires et Messenger
# --------------------------------------------------------------------------

# Boîte de réception : plafonds par publication et par passage (pages de 50).
COMMENTS_MAX = 1000
REPLIES_MAX = 200


async def _pages(url: str, token: str, params: dict, max_items: Optional[int]) -> list[dict]:
    """Toutes les pages d'une liste du Graph (curseur `after` tant que `paging.next` existe), `max_items` au plus ;
    `max_items` None : la première page seulement."""
    out: list[dict] = []
    while True:
        body = await _request("GET", url, token=token, params=params)
        out += [c for c in (body.get("data") or []) if isinstance(c, dict)]
        if max_items is None:
            return out
        paging = body.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after")
        if len(out) >= max_items or not after or not paging.get("next"):
            return out[:max_items]
        params = {**params, "after": after}


async def object_comments(page_token: str, object_id: str, limit: int = 50,
                          max_items: Optional[int] = None) -> list[dict]:
    """Commentaires de premier niveau, avec 50 réponses chacun au plus. Par défaut la première page seulement
    (publications récentes) ; `max_items` (COMMENTS_MAX) : toutes les pages, `max_items` au plus (relecture complète)."""
    return await _pages(_graph(f"/{object_id}/comments"), page_token,
                        {"fields": COMMENT_FIELDS, "limit": str(limit), "filter": "toplevel",
                         "order": "reverse_chronological"}, max_items)


def replies_truncated(comment: dict) -> bool:
    """Les réponses incluses (comments.limit(50)) ne sont qu'une partie : lien de page suivante."""
    return bool((((comment.get("comments") or {}).get("paging")) or {}).get("next"))


async def comment_replies(page_token: str, comment_id: str, max_items: int = REPLIES_MAX) -> list[dict]:
    """Toutes les réponses d'un commentaire (/{comment-id}/comments, toutes les pages, `max_items` au plus)."""
    return await _pages(_graph(f"/{comment_id}/comments"), page_token,
                        {"fields": REPLY_FIELDS, "limit": "50", "order": "chronological"}, max_items)


async def reply_comment(page_token: str, comment_id: str, text: str) -> str:
    body = await _request("POST", _graph(f"/{comment_id}/comments"), token=page_token, data={"message": text})
    return str(body.get("id") or "")


async def hide_comment(page_token: str, comment_id: str, hide: bool = True) -> None:
    await _request("POST", _graph(f"/{comment_id}"), token=page_token, data={"is_hidden": "true" if hide else "false"})


async def private_reply(page_token: str, page_id: str, comment_id: str, text: str) -> str:
    """Réponse privée (Messenger) à un commentaire : une seule fois, dans les 7 jours."""
    body = await _request("POST", _graph(f"/{page_id}/messages"), token=page_token, data={
        "recipient": json.dumps({"comment_id": comment_id}), "message": json.dumps({"text": text})})
    return str(body.get("message_id") or "")


async def conversations(page_token: str, page_id: str, limit: int = 25) -> list[dict]:
    body = await _request("GET", _graph(f"/{page_id}/conversations"), token=page_token, params={
        "platform": "messenger", "limit": str(limit),
        "fields": "id,updated_time,participants,messages.limit(1){id,message,from,created_time}"})
    return [c for c in (body.get("data") or []) if isinstance(c, dict)]


async def conversation_messages(page_token: str, conversation_id: str, limit: int = 30) -> list[dict]:
    body = await _request("GET", _graph(f"/{conversation_id}"), token=page_token,
                          params={"fields": f"messages.limit({int(limit)}){{id,message,from,created_time}}"})
    return [m for m in ((body.get("messages") or {}).get("data") or []) if isinstance(m, dict)]


async def send_message(page_token: str, page_id: str, recipient_id: str, text: str) -> str:
    body = await _request("POST", _graph(f"/{page_id}/messages"), token=page_token, data={
        "recipient": json.dumps({"id": recipient_id}), "messaging_type": "RESPONSE",
        "message": json.dumps({"text": text})})
    return str(body.get("message_id") or "")


async def subscribe_page(page_token: str, page_id: str) -> bool:
    """Abonne l'app aux webhooks de la Page (messages Messenger, commentaires). Idempotent."""
    body = await _request("POST", _graph(f"/{page_id}/subscribed_apps"), token=page_token,
                          data={"subscribed_fields": "messages,feed"})
    return bool(body.get("success"))


# --------------------------------------------------------------------------
# Jetons stockés
# --------------------------------------------------------------------------

def apply_page_token(page: FacebookPage, token: str) -> None:
    page.access_token_enc = encrypt_secret(token)
    page.access_token_expires_at = None      # jeton de Page tiré d'un jeton utilisateur long : sans expiration
    page.needs_reconnect = False


def clear_tokens(page) -> None:
    page.access_token_enc = None
    page.access_token_expires_at = None


def can_publish(page: FacebookPage) -> bool:
    scopes_ = set(meta_graph.split_scopes(page.scopes))
    return all(s in scopes_ for s in PUBLISH_SCOPES) and can_create(meta_graph.split_scopes(page.tasks))


async def valid_token(db: AsyncSession, page: FacebookPage) -> str:
    if page.revoked_at is not None:
        raise ReconnectRequired("Page déconnectée")
    token = decrypt_secret(page.access_token_enc) if page.access_token_enc else None
    if not token or (page.access_token_expires_at and page.access_token_expires_at <= utcnow()):
        page.needs_reconnect = True
        await db.commit()
        raise ReconnectRequired("jeton absent ou expiré")
    return token


def parse_signed_request(signed: str, now: Optional[float] = None) -> Optional[dict]:
    return meta_graph.parse_signed_request(signed, settings.META_APP_SECRET, now)


def signature_ok(body: bytes, header: Optional[str]) -> bool:
    return meta_graph.signature_ok(body, header, settings.META_APP_SECRET)


__all__: list[Any] = []
