"""Client Threads (API Threads de Meta) — côté serveur, pour cm.chapote.fr.

TOUS les appels Threads passent par ici : le navigateur ne voit ni la clé secrète de l'app ni les jetons.

Contrats Meta (https://developers.facebook.com/docs/threads/) :
- App : l'app Threads a SON identifiant et SA clé secrète (différents de l'app Meta « Chapote Publisher ») :
  THREADS_APP_ID / THREADS_APP_SECRET.
- Autorisation : threads.com/oauth/authorize (redirect_uri en correspondance exacte :
  https://cm.chapote.fr/threads/callback). Code échangé sur graph.threads.com/oauth/access_token (jeton court,
  1 h), puis graph.threads.com/access_token?grant_type=th_exchange_token (jeton long, 60 jours), rafraîchi par
  /refresh_access_token?grant_type=th_refresh_token (jeton d'au moins 24 h, encore valable).
- Publication : POST /{user-id}/threads (media_type TEXT | IMAGE | VIDEO | CAROUSEL ; image_url / video_url
  PUBLICS que Meta télécharge ; carrousel : 2 à 20 conteneurs is_carousel_item=true, puis un conteneur CAROUSEL
  avec children), suivi du conteneur (GET /{id}?fields=status,error_message : IN_PROGRESS -> FINISHED | ERROR |
  EXPIRED | PUBLISHED), puis POST /{user-id}/threads_publish (creation_id). 250 publications par 24 h et par
  profil (GET /{user-id}/threads_publishing_limit). Texte : 500 caractères (un emoji compte pour sa longueur en
  UTF-8), 5 liens au plus, un sujet (topic_tag). Image : JPEG ou PNG, 8 Mo. Vidéo : MP4 ou MOV, 5 min, 1 Go.
- Sondage (https://developers.facebook.com/docs/threads/create-posts/polls) : poll_attachment
  {"option_a", "option_b"[, "option_c", "option_d"]} en JSON sur un conteneur TEXT seulement ; 2 à 4 choix de 1 à
  25 caractères ; incompatible avec text_attachment.
- Texte long (https://developers.facebook.com/docs/threads/create-posts/text-attachments) : text_attachment
  {"plaintext"} en JSON sur un conteneur TEXT seulement ; 10 000 caractères ; incompatible avec poll_attachment.
  Chapote n'y joint jamais de link_attachment : le lien est refusé sur un texte long (choix de produit), et les URL
  du texte et du texte long comptent ensemble dans la limite de 5 liens.
- Fil : chaque suite est un conteneur TEXT avec reply_to_id = id publié du post précédent (répondre à son propre post
  est permis), publié comme les autres ; 1 000 réponses par 24 h et par profil. Chapote borne un fil à THREAD_MAX
  suites de 500 caractères, la limite de 5 liens s'appliquant à chaque post.
- Partage en story Instagram : crossreshare_to_ig=true sur le conteneur (permission threads_share_to_instagram, profil
  Threads relié à un compte Instagram). La réponse de threads_publish porte crossreshare_to_ig_status
  (SUCCESS | FAILED) ; un échec du partage ne bloque pas la publication Threads.
- Réponses (commentaires) : GET /{media-id}/conversation ; répondre = conteneur TEXT avec reply_to_id puis
  publication ; masquer : POST /{reply-id}/manage_reply (hide=true|false).
- Statistiques : GET /{media-id}/insights (views, likes, replies, reposts, quotes, shares) et
  GET /{user-id}/threads_insights (followers_count).
- Désautorisation / suppression des données : `signed_request` signé avec la clé secrète de l'app Threads.

Aucun jeton n'est jamais loggé.
"""
import json
import logging
from datetime import datetime, timedelta
from typing import Any, Optional
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import ThreadsAccount
from src.services import meta_graph
from src.services.crypto import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

SCOPE_BASIC = "threads_basic"
SCOPE_PUBLISH = "threads_content_publish"
SCOPE_READ_REPLIES = "threads_read_replies"
SCOPE_MANAGE_REPLIES = "threads_manage_replies"
SCOPE_INSIGHTS = "threads_manage_insights"
SCOPE_MENTIONS = "threads_manage_mentions"
SCOPE_DELETE = "threads_delete"
SCOPE_SHARE_IG = "threads_share_to_instagram"
SCOPES = ",".join((SCOPE_BASIC, SCOPE_PUBLISH, SCOPE_READ_REPLIES, SCOPE_MANAGE_REPLIES, SCOPE_INSIGHTS,
                   SCOPE_MENTIONS, SCOPE_DELETE, SCOPE_SHARE_IG))

PROFILE_FIELDS = "id,username,name,threads_profile_picture_url"
MEDIA_FIELDS = "id,media_product_type,media_type,permalink,text,timestamp,thumbnail_url,is_quote_post"
REPLY_FIELDS = "id,text,username,timestamp,hide_status,replied_to,root_post,is_reply_owned_by_me,has_replies"

TEXT_MAX = 500
MAX_DURATION_SEC = 300
MAX_VIDEO_SIZE = 1024 * 1024 * 1024
ALLOWED_MIME = {"video/mp4", "video/quicktime"}
IMAGE_MIME = {"image/jpeg", "image/png"}
MAX_IMAGE_SIZE = 8 * 1024 * 1024
CAROUSEL_MIN, CAROUSEL_MAX = 2, 20
LINKS_MAX = 5
POLL_CHOICES_MIN, POLL_CHOICES_MAX = 2, 4
POLL_CHOICE_MAX = 25
LONG_TEXT_MAX = 10_000
THREAD_MAX = 10
REPLY_CONTROL = ("everyone", "accounts_you_follow", "mentioned_only", "parent_post_author_only", "followers_only")

LONG_TOKEN_TTL = timedelta(days=60)
REFRESH_AHEAD = timedelta(days=10)

ERROR_MESSAGES = {
    "invalid_token": "L'autorisation Threads a expiré ou a été retirée : reconnectez le profil.",
    "rate_limited": "Trop de requêtes vers Threads. Réessayez dans quelques minutes.",
    "publish_limit": "Ce profil a atteint la limite de 250 publications Threads par 24 h.",
    "container_error": "Threads n'a pas pu traiter la vidéo (format, durée ou dimensions refusés).",
    "container_expired": "Threads a abandonné le traitement de la vidéo. Relancez la publication.",
    "container_timeout": "Threads n'a pas fini de traiter la vidéo dans l'heure. Relancez la publication.",
    "scope_missing": "Chapote n'a pas reçu l'autorisation nécessaire sur ce profil Threads : reconnectez-le en "
                     "acceptant toutes les autorisations.",
    "access_denied": "Vous avez refusé l'accès : aucun profil Threads n'a été connecté.",
    "network": "Threads ne répond pas pour le moment. Réessayez dans quelques minutes.",
    "no_access": "Ce profil Threads n'a pas encore accès à Chapote Publisher. Pendant la phase de test, seuls les "
                 "profils invités comme testeurs Threads peuvent être connectés : demandez une invitation, acceptez-la "
                 "dans Threads (Paramètres du compte → Autorisations du site web → Invitations), puis reconnectez-le.",
    "not_tester": "Ce profil Threads n'a pas encore accepté son invitation de testeur de Chapote Publisher : "
                  "acceptez-la dans Threads (Paramètres du compte → Autorisations du site web → Invitations), puis "
                  "reconnectez-le.",
    "no_access_reviewed": "Threads refuse l'accès à ce profil. Reconnectez-le en acceptant toutes les autorisations.",
    "share_ig_failed": "Publié sur Threads, mais Threads n'a pas pu partager la publication en story Instagram "
                       "(profil Threads relié à aucun compte Instagram, ou partage refusé).",
    "share_ig_scope": "Publié sur Threads sans story Instagram : reconnectez le profil Threads en acceptant le partage "
                      "sur Instagram.",
}


class ThreadsError(meta_graph.MetaError):
    def describe(self) -> str:
        if self.code == "no_access" and settings.THREADS_APP_REVIEWED:
            return ERROR_MESSAGES["no_access_reviewed"]
        txt = ERROR_MESSAGES.get(self.code)
        if txt is None:
            txt = "Erreur Threads"
            if self.message:
                txt += f" : {self.message}"
        return txt


class ReconnectRequired(Exception):
    """Le profil doit être reconnecté (jeton expiré, retiré ou illisible)."""


def is_enabled() -> bool:
    return bool(settings.THREADS_APP_ID and settings.THREADS_APP_SECRET)


def _graph(path: str) -> str:
    return f"{settings.THREADS_GRAPH_BASE}/{settings.THREADS_API_VERSION}{path}"


async def _request(method: str, url: str, **kw) -> dict:
    return await meta_graph.request(method, url, ThreadsError, **kw)


def scopes() -> str:
    return SCOPES


def has_scope(acc, scope: str) -> bool:
    return scope in meta_graph.split_scopes(acc.scopes)


def missing_scopes(acc) -> list[str]:
    """Permissions demandées maintenant que ce profil n'a pas encore données : une reconnexion les ajoute."""
    have = set(meta_graph.split_scopes(acc.scopes))
    return [s for s in SCOPES.split(",") if s not in have]


def authorize_url(state: str) -> str:
    params = {
        "client_id": settings.THREADS_APP_ID,
        "redirect_uri": settings.THREADS_REDIRECT_URI,
        "response_type": "code",
        "scope": scopes(),
        "state": state,
    }
    return f"{settings.THREADS_AUTHORIZE_URL}?{urlencode(params)}"


# --------------------------------------------------------------------------
# OAuth
# --------------------------------------------------------------------------

def clean_code(code: str) -> str:
    return code.split("#")[0].strip()


async def exchange_code(code: str) -> dict:
    """Code -> jeton court : {access_token, user_id}."""
    body = await _request("POST", f"{settings.THREADS_GRAPH_BASE}/oauth/access_token", data={
        "client_id": settings.THREADS_APP_ID,
        "client_secret": settings.THREADS_APP_SECRET,
        "grant_type": "authorization_code",
        "redirect_uri": settings.THREADS_REDIRECT_URI,
        "code": clean_code(code),
    })
    return {"access_token": body.get("access_token"), "user_id": str(body.get("user_id") or "")}


async def long_lived_token(short_token: str) -> dict:
    """{access_token, expires_in} (60 jours)."""
    return await _request("GET", f"{settings.THREADS_GRAPH_BASE}/access_token", params={
        "grant_type": "th_exchange_token",
        "client_secret": settings.THREADS_APP_SECRET,
        "access_token": short_token,
    })


async def refresh_token(token: str) -> dict:
    return await _request("GET", f"{settings.THREADS_GRAPH_BASE}/refresh_access_token", params={
        "grant_type": "th_refresh_token", "access_token": token,
    })


async def profile(token: str) -> dict:
    return await _request("GET", _graph("/me"), token=token, params={"fields": PROFILE_FIELDS})


# --------------------------------------------------------------------------
# Publication
# --------------------------------------------------------------------------

async def create_container(token: str, user_id: str, *, media_type: str, text: Optional[str] = None,
                           image_url: Optional[str] = None, video_url: Optional[str] = None,
                           children: Optional[list[str]] = None, carousel_item: bool = False,
                           reply_control: Optional[str] = None, topic_tag: Optional[str] = None,
                           link_attachment: Optional[str] = None, alt_text: Optional[str] = None,
                           reply_to_id: Optional[str] = None, crossreshare_to_ig: bool = False,
                           poll_attachment: Optional[list[str]] = None,
                           text_attachment: Optional[str] = None) -> str:
    """Conteneur Threads (TEXT, IMAGE, VIDEO, CAROUSEL ; élément de carrousel avec carousel_item). Sondage :
    `poll_attachment` = choix dans l'ordre, envoyés en option_a..option_d sur un conteneur TEXT seulement (autre
    conteneur ou nombre de choix hors limites : ValueError). Texte long : `text_attachment` envoyé en plaintext sur
    un conteneur TEXT seulement, non vide, LONG_TEXT_MAX caractères au plus, jamais avec un sondage (sinon
    ValueError)."""
    if poll_attachment is not None and (media_type != "TEXT"
                                        or not POLL_CHOICES_MIN <= len(poll_attachment) <= POLL_CHOICES_MAX):
        raise ValueError(f"poll_attachment : conteneur TEXT et {POLL_CHOICES_MIN} à {POLL_CHOICES_MAX} choix")
    if text_attachment is not None and (media_type != "TEXT" or not text_attachment
                                        or len(text_attachment) > LONG_TEXT_MAX or poll_attachment is not None):
        raise ValueError(f"text_attachment : conteneur TEXT sans sondage, 1 à {LONG_TEXT_MAX} caractères")
    data: dict = {"media_type": media_type}
    if carousel_item:
        data["is_carousel_item"] = "true"
    if image_url:
        data["image_url"] = image_url
    if video_url:
        data["video_url"] = video_url
    if children:
        data["children"] = ",".join(children)
    if not carousel_item:
        if text is not None:
            data["text"] = text
        if reply_control and reply_control != "everyone":
            data["reply_control"] = reply_control
        if topic_tag:
            data["topic_tag"] = topic_tag
        if link_attachment and media_type == "TEXT":
            data["link_attachment"] = link_attachment
        if poll_attachment:
            data["poll_attachment"] = json.dumps(
                {f"option_{letter}": c for letter, c in zip("abcd", poll_attachment)}, ensure_ascii=False)
        if text_attachment:
            data["text_attachment"] = json.dumps({"plaintext": text_attachment}, ensure_ascii=False)
        if reply_to_id:
            data["reply_to_id"] = reply_to_id
        if crossreshare_to_ig and not reply_to_id:
            data["crossreshare_to_ig"] = "true"
    if alt_text and media_type in ("IMAGE", "VIDEO"):
        data["alt_text"] = alt_text[:1000]
    body = await _request("POST", _graph(f"/{user_id}/threads"), token=token, data=data)
    if not body.get("id"):
        raise ThreadsError("invalid_response", "Identifiant de conteneur absent")
    return str(body["id"])


async def create_video_container(token: str, user_id: str, video_url: str, text: str,
                                 reply_control: Optional[str] = None, topic_tag: Optional[str] = None) -> str:
    return await create_container(token, user_id, media_type="VIDEO", video_url=video_url, text=text or "",
                                  reply_control=reply_control, topic_tag=topic_tag)


async def publishing_quota(token: str, user_id: str) -> Optional[tuple[int, int]]:
    """(publications des dernières 24 h, limite) ; None si Threads ne répond pas clairement."""
    body = await _request("GET", _graph(f"/{user_id}/threads_publishing_limit"), token=token,
                          params={"fields": "quota_usage,config"})
    row = (body.get("data") or [{}])[0]
    usage, total = row.get("quota_usage"), (row.get("config") or {}).get("quota_total")
    if isinstance(usage, int) and isinstance(total, int) and total > 0:
        return usage, total
    return None


async def container_status(token: str, container_id: str) -> dict:
    """{status: IN_PROGRESS | FINISHED | ERROR | EXPIRED | PUBLISHED, error_message}."""
    return await _request("GET", _graph(f"/{container_id}"), token=token, params={"fields": "status,error_message"})


async def publish(token: str, user_id: str, container_id: str) -> dict:
    """Publication d'un conteneur prêt : {id, crossreshare_to_ig_status?} (SUCCESS | FAILED si partage demandé)."""
    body = await _request("POST", _graph(f"/{user_id}/threads_publish"), token=token,
                          data={"creation_id": container_id})
    if not body.get("id"):
        raise ThreadsError("invalid_response", "Identifiant de publication absent")
    return {**body, "id": str(body["id"])}


async def publish_container(token: str, user_id: str, container_id: str) -> str:
    return (await publish(token, user_id, container_id))["id"]


async def media_info(token: str, media_id: str) -> dict:
    return await _request("GET", _graph(f"/{media_id}"), token=token, params={"fields": "id,permalink,timestamp"})


async def delete_media(token: str, media_id: str) -> None:
    await _request("DELETE", _graph(f"/{media_id}"), token=token)


# --------------------------------------------------------------------------
# Statistiques
# --------------------------------------------------------------------------

async def recent_media(token: str, user_id: str, limit: int = 50) -> list[dict]:
    body = await _request("GET", _graph(f"/{user_id}/threads"), token=token,
                          params={"fields": MEDIA_FIELDS, "limit": str(limit)})
    return [m for m in (body.get("data") or []) if isinstance(m, dict)]


def _insight_values(body: dict) -> dict:
    out: dict[str, Any] = {}
    for item in body.get("data") or []:
        name = item.get("name")
        if not name:
            continue
        if "total_value" in item:
            out[name] = (item.get("total_value") or {}).get("value")
        elif item.get("values"):
            vals = [v.get("value") for v in item["values"] if isinstance(v.get("value"), (int, float))]
            out[name] = sum(vals) if vals else None
    return out


async def media_insights(token: str, media_id: str) -> dict:
    """{views, likes, replies, reposts, quotes, shares} d'une publication (à vie)."""
    return _insight_values(await _request("GET", _graph(f"/{media_id}/insights"), token=token,
                                          params={"metric": "views,likes,replies,reposts,quotes,shares"}))


async def followers(token: str, user_id: str) -> Optional[int]:
    body = await _request("GET", _graph(f"/{user_id}/threads_insights"), token=token,
                          params={"metric": "followers_count"})
    v = _insight_values(body).get("followers_count")
    return int(v) if isinstance(v, (int, float)) else None


# --------------------------------------------------------------------------
# Réponses (boîte de réception)
# --------------------------------------------------------------------------

# Boîte de réception : plafond par publication et par passage (pages de 100).
CONVERSATION_MAX = 1000


async def conversation(token: str, media_id: str, limit: int = 100, max_items: Optional[int] = None) -> list[dict]:
    """Réponses sous une publication (tous niveaux), avec `replied_to` pour le fil. Par défaut la première page
    (`limit`) seulement (publications récentes) ; `max_items` (CONVERSATION_MAX) : toutes les pages, `max_items` au
    plus (relecture complète)."""
    out: list[dict] = []
    params = {"fields": REPLY_FIELDS, "limit": str(limit), "reverse": "false"}
    while True:
        body = await _request("GET", _graph(f"/{media_id}/conversation"), token=token, params=params)
        out += [c for c in (body.get("data") or []) if isinstance(c, dict)]
        if max_items is None:
            return out
        paging = body.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after")
        if len(out) >= max_items or not after or not paging.get("next"):
            return out[:max_items]
        params = {**params, "after": after}


async def reply(token: str, user_id: str, reply_to_id: str, text: str) -> str:
    """Répond à une publication ou à une réponse : conteneur TEXT puis publication."""
    container = await create_container(token, user_id, media_type="TEXT", text=text, reply_to_id=reply_to_id)
    return await publish_container(token, user_id, container)


async def hide_reply(token: str, reply_id: str, hide: bool = True) -> None:
    await _request("POST", _graph(f"/{reply_id}/manage_reply"), token=token,
                   data={"hide": "true" if hide else "false"})


# --------------------------------------------------------------------------
# Jetons stockés
# --------------------------------------------------------------------------

def apply_long_token(account: ThreadsAccount, tok: dict, now: Optional[datetime] = None) -> None:
    now = now or utcnow()
    account.access_token_enc = encrypt_secret(tok["access_token"])
    ttl = int(tok.get("expires_in") or LONG_TOKEN_TTL.total_seconds())
    account.access_token_expires_at = now + timedelta(seconds=ttl)
    account.needs_reconnect = False


def clear_tokens(account) -> None:
    account.access_token_enc = None
    account.access_token_expires_at = None


def can_publish(account: ThreadsAccount) -> bool:
    return has_scope(account, SCOPE_PUBLISH)


def can_share_to_instagram(account: ThreadsAccount) -> bool:
    return has_scope(account, SCOPE_SHARE_IG)


async def valid_token(db: AsyncSession, account: ThreadsAccount) -> str:
    """Jeton valable. Expiré ou illisible => « à reconnecter »."""
    if account.revoked_at is not None:
        raise ReconnectRequired("profil déconnecté")
    token = decrypt_secret(account.access_token_enc) if account.access_token_enc else None
    if not token or (account.access_token_expires_at and account.access_token_expires_at <= utcnow()):
        account.needs_reconnect = True
        await db.commit()
        raise ReconnectRequired("jeton expiré")
    return token


async def refresh_if_due(db: AsyncSession, account: ThreadsAccount) -> None:
    """Rafraîchit le jeton long s'il expire bientôt (tâche planifiée)."""
    if account.revoked_at is not None or account.needs_reconnect:
        return
    if account.access_token_expires_at and account.access_token_expires_at - REFRESH_AHEAD > utcnow():
        return
    locked = (await db.execute(
        select(ThreadsAccount).where(ThreadsAccount.id == account.id).with_for_update()
    )).scalar_one_or_none() or account
    try:
        token = await valid_token(db, locked)
        tok = await refresh_token(token)
    except ReconnectRequired:
        return
    except ThreadsError as e:
        if e.code in ("invalid_token", "oauth_error"):
            if e.code == "invalid_token":
                clear_tokens(locked)
            locked.needs_reconnect = True
            await db.commit()
        logger.warning("Threads : rafraîchissement du profil %s en échec (%s)", locked.id, e.code)
        return
    if tok.get("access_token"):
        apply_long_token(locked, tok)
        await db.commit()
        logger.info("Threads : jeton rafraîchi pour le profil %s", locked.id)


def parse_signed_request(signed: str, now: Optional[float] = None) -> Optional[dict]:
    return meta_graph.parse_signed_request(signed, settings.THREADS_APP_SECRET, now)
