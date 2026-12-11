"""Client YouTube (OAuth Google + YouTube Data API v3) — côté serveur.

Module « Chapote Publisher » YouTube (Shorts) de l'Espace client : chaque
tenant connecte ses propres chaînes et y envoie ses vidéos. TOUS les appels
Google passent par ici : le navigateur ne voit ni le client_secret ni les
jetons.

Contrats Google :
- OAuth 2.0 « Web server » (https://developers.google.com/identity/protocols/oauth2/web-server) :
  autorisation sur accounts.google.com avec access_type=offline + prompt=consent
  (refresh token à chaque connexion) ; /token et /revoke en formulaire
  urlencoded ; erreur {error, error_description}. Access token 1 h ; le refresh
  token ne change pas au refresh. invalid_grant = refresh token mort (révoqué,
  mot de passe changé, ou app « en test » : 7 jours).
- API v3 : erreur {"error": {code, message, errors: [{reason, domain}], status}}.
  Codes machine = errors[0].reason (quotaExceeded, uploadLimitExceeded…).
- videos.insert « resumable » (https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol) :
  POST /upload/youtube/v3/videos?uploadType=resumable (métadonnées JSON,
  X-Upload-Content-Length/-Type) -> en-tête Location = URL de session ; PUT
  des morceaux (multiples de 256 Kio sauf le dernier) avec Content-Range ;
  308 = « continuer » (en-tête Range = octets reçus), 200/201 = ressource vidéo.
  Reprise : PUT vide « Content-Range: bytes */total » -> 308 + Range.
  Coût : compté dans « Video uploads per day » (100 / jour par projet), pas dans les 10 000 unités.
- Projet non audité (créé après le 28/07/2020) : YouTube garde la vidéo
  PRIVÉE quel que soit privacyStatus demandé, jusqu'à l'audit de conformité.
- Short : vidéo verticale (ou carrée) de 3 min au plus. Rien d'autre à
  déclarer : YouTube la classe en Short tout seul.
"""
import asyncio
import json
import logging
import uuid
from contextlib import nullcontext
from datetime import datetime, timedelta
from io import BytesIO
from typing import Any, BinaryIO, Optional, Union
from urllib.parse import urlencode

import httpx
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from src.core.config import settings
from src.core.time import utcnow
from src.models.youtube import YouTubeAccount
from src.services import google_pkce
from src.services.crypto import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPE_UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
SCOPE_READONLY = "https://www.googleapis.com/auth/youtube.readonly"
SCOPES = f"{SCOPE_UPLOAD} {SCOPE_READONLY}"
# youtube.force-ssl couvre tout ce que fait Chapote (envoi, lecture de la chaîne, commentaires : lire, répondre,
# masquer). Une fois validé par Google, YOUTUBE_SCOPE_MODE=force_ssl le demande SEUL à la place des deux autres
# (minimum nécessaire). Avant : seulement pour la connexion de test du superadmin (vidéo de démonstration).
SCOPE_FORCE_SSL = "https://www.googleapis.com/auth/youtube.force-ssl"
# Ce que force-ssl permet aussi (un jeton force-ssl seul publie et lit la chaîne).
IMPLIED = {SCOPE_FORCE_SSL: {SCOPE_UPLOAD, SCOPE_READONLY}}


# YouTube Analytics (rétention, durée moyenne regardée, sources de trafic) des chaînes connectées. Permission
# « sensible » : demandée seulement quand YOUTUBE_EXTRA_SCOPES la contient (après son ajout dans l'écran de
# consentement du projet Google et l'activation de « YouTube Analytics API »).
SCOPE_ANALYTICS = "https://www.googleapis.com/auth/yt-analytics.readonly"
EXTRA_ALLOWED = (SCOPE_FORCE_SSL, SCOPE_ANALYTICS)


def scopes(force_ssl: bool = False) -> str:
    extra = [x for x in (settings.YOUTUBE_EXTRA_SCOPES or "").split() if x in EXTRA_ALLOWED]
    if force_ssl or settings.YOUTUBE_SCOPE_MODE == "force_ssl":
        return " ".join([SCOPE_FORCE_SSL] + [x for x in extra if x != SCOPE_FORCE_SSL])
    return " ".join([SCOPES] + extra)


def analytics_requested() -> bool:
    return SCOPE_ANALYTICS in scopes().split()


def granted(scope_str: Optional[str]) -> set[str]:
    """Permissions d'un jeton, avec celles que force-ssl comprend."""
    have = set((scope_str or "").split())
    for s in list(have):
        have |= IMPLIED.get(s, set())
    return have


def has_scope(account: YouTubeAccount, scope: str) -> bool:
    return scope in granted(account.scopes)


def missing_scopes(account: YouTubeAccount) -> list[str]:
    """Permissions demandées maintenant par l'app et pas encore données par la chaîne (reconnexion)."""
    return [s for s in scopes().split() if s not in granted(account.scopes)]

# Envoi vers YouTube : morceaux de 8 Mio (multiple de 256 Kio exigé).
CHUNK_UNIT = 256 * 1024
CHUNK_SIZE = 32 * CHUNK_UNIT
MAX_VIDEO_SIZE = 256 * 1024 * 1024 * 1024   # 256 Go (limite YouTube)
MAX_DURATION_SEC = 180                      # Short : 3 min au plus
LONG_MAX_DURATION_SEC = 12 * 3600           # vidéo longue : 12 h au plus (limite YouTube)
UNVERIFIED_MAX_SEC = 15 * 60                # chaîne non vérifiée : 15 min au plus
LONG_UPLOADS_STATUSES = ("allowed", "eligible", "disallowed")
LONG_UPLOADS_LIMITED = ("eligible", "disallowed")
ALLOWED_MIME = {"video/mp4", "video/quicktime", "video/webm"}
TITLE_MAX = 100
DESCRIPTION_MAX_BYTES = 5000
TAGS_MAX = 500
DEFAULT_CATEGORY = "22"                     # People & Blogs ; 10 = Music

# Morceau : réessais sur erreur passagère (5xx, 429, coupure réseau), en
# reprenant à l'octet confirmé par YouTube.
CHUNK_RETRY_DELAYS = (2, 5, 15)
_RETRYABLE_HTTP = {429, 500, 502, 503, 504}

REFRESH_MARGIN = timedelta(minutes=5)

# Transport httpx injectable (tests : httpx.MockTransport).
_transport: Optional[httpx.AsyncBaseTransport] = None


ERROR_MESSAGES = {
    # OAuth
    "invalid_grant": "L'autorisation Google a expiré ou a été révoquée : reconnectez la chaîne.",
    "access_denied": "Vous avez refusé l'accès : aucune chaîne n'a été connectée.",
    "authError": "L'autorisation Google a expiré ou a été révoquée : reconnectez la chaîne.",
    "scope_missing": "Chapote n'a pas reçu l'autorisation d'envoyer des vidéos : reconnectez la chaîne en cochant toutes les autorisations.",
    "no_channel": "Ce compte Google n'a pas de chaîne YouTube. Créez-en une sur youtube.com, puis reconnectez-vous.",
    # API
    "quotaExceeded": "Le quota quotidien de l'API YouTube est épuisé. Réessayez demain, après 9 h (minuit, heure du Pacifique).",
    "uploadLimitExceeded": "Cette chaîne a atteint sa limite d'envois YouTube pour aujourd'hui. Réessayez demain.",
    "rateLimitExceeded": "Trop de requêtes vers YouTube. Patientez une minute puis réessayez.",
    "userRateLimitExceeded": "Trop de requêtes vers YouTube. Patientez une minute puis réessayez.",
    "forbidden": "YouTube a refusé l'envoi pour cette chaîne.",
    "insufficientPermissions": "Chapote n'a pas reçu l'autorisation d'envoyer des vidéos : reconnectez la chaîne.",
    "youtubeSignupRequired": "Ce compte Google n'a pas de chaîne YouTube. Créez-en une sur youtube.com, puis reconnectez-vous.",
    "invalidTitle": "Titre refusé par YouTube (100 caractères au plus, sans < ni >).",
    "invalidDescription": "Description refusée par YouTube (5 000 octets au plus, sans < ni >).",
    "invalidTags": "Mots-clés refusés par YouTube (500 caractères au plus en tout).",
    "invalidCategoryId": "Catégorie YouTube invalide.",
    "invalidPublishAt": "Date de mise en ligne programmée refusée par YouTube.",
    "invalidVideoMetadata": "Métadonnées de la vidéo refusées par YouTube.",
    "backendError": "Erreur temporaire chez YouTube. Réessayez plus tard.",
    "upload_unavailable": "Le serveur d'envoi YouTube est momentanément indisponible. Réessayez dans quelques minutes.",
    "upload_network_error": "Connexion au serveur d'envoi YouTube interrompue. Réessayez dans quelques minutes.",
    "upload_session_expired": "La session d'envoi YouTube a expiré. Relancez la publication.",
    # Traitement (status.failureReason / rejectionReason)
    "codec": "Codec vidéo refusé par YouTube.",
    "conversion": "YouTube n'a pas pu convertir la vidéo.",
    "emptyFile": "Fichier vidéo vide.",
    "invalidFile": "Fichier vidéo illisible par YouTube.",
    "tooSmall": "Fichier vidéo trop petit.",
    "uploadAborted": "L'envoi à YouTube a été interrompu.",
    "claim": "Vidéo refusée : revendication de droits d'auteur.",
    "copyright": "Vidéo refusée pour atteinte aux droits d'auteur.",
    "duplicate": "Vidéo refusée par YouTube : doublon d'une vidéo déjà envoyée.",
    "inappropriate": "Vidéo refusée : contenu jugé inapproprié par YouTube.",
    "legal": "Vidéo refusée par YouTube pour raison juridique.",
    "length": "Vidéo refusée par YouTube : trop longue.",
    "termsOfUse": "Vidéo refusée : non conforme aux conditions d'utilisation de YouTube.",
    "trademark": "Vidéo refusée : atteinte à une marque.",
    "uploaderAccountClosed": "La chaîne YouTube a été fermée.",
    "uploaderAccountSuspended": "La chaîne YouTube est suspendue.",
    "deleted": "La vidéo a été supprimée de YouTube.",
    "locked_private": "YouTube a gardé la vidéo privée : tant que le projet Google n'a pas passé l'audit de conformité de l'API YouTube, toute vidéo envoyée par l'API reste privée. Passez-la en public depuis YouTube Studio.",
}


class YouTubeError(Exception):
    """Erreur renvoyée par Google (code machine + message + statut HTTP)."""

    def __init__(self, code: str, message: str = "", http_status: int = 0):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.http_status = http_status

    def describe(self) -> str:
        txt = ERROR_MESSAGES.get(self.code)
        if txt is None:
            txt = f"Erreur YouTube « {self.code} »"
            if self.message:
                txt += f" : {self.message}"
        return txt


class ReconnectRequired(Exception):
    """La chaîne doit être reconnectée (refresh token révoqué, expiré ou illisible)."""


def is_enabled() -> bool:
    return bool(settings.YOUTUBE_CLIENT_ID and settings.YOUTUBE_CLIENT_SECRET)


def max_upload_bytes() -> int:
    return min(settings.YOUTUBE_MAX_UPLOAD_MB * 1024 * 1024, MAX_VIDEO_SIZE)


def video_url(video_id: str, long_video: bool) -> str:
    """Lien public : page de lecture d'une vidéo longue (youtube_options.is_long), sinon lien du Short."""
    if long_video:
        return f"https://www.youtube.com/watch?v={video_id}"
    return f"https://youtube.com/shorts/{video_id}"


def _client(**kw) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=kw.pop("timeout", 30), transport=_transport, **kw)


def redirect_uri(app: str = "chapote") -> str:
    """URI de retour. Depuis cm.chapote.fr : YOUTUBE_CM_REDIRECT_URI si elle est déclarée chez la
    plateforme, sinon l'URI de chapote.fr (sa page de retour renvoie vers cm.chapote.fr)."""
    if app == "cm" and settings.YOUTUBE_CM_REDIRECT_URI:
        return settings.YOUTUBE_CM_REDIRECT_URI
    return settings.YOUTUBE_REDIRECT_URI


def authorize_url(state: str, app: str = "chapote", force_ssl: bool = False) -> str:
    params = {
        "client_id": settings.YOUTUBE_CLIENT_ID,
        "redirect_uri": redirect_uri(app),
        "response_type": "code",
        "scope": scopes(force_ssl),
        "access_type": "offline",
        # Toujours l'écran de choix du compte + consentement : refresh token
        # garanti, et possibilité de connecter une 2e chaîne (compte de marque).
        "prompt": "select_account consent",
        # Pas de reprise des permissions déjà accordées : un compte qui a donné youtube.force-ssl à la connexion
        # de test (en attente de validation Google) verrait sinon « application non validée » à chaque connexion.
        "include_granted_scopes": "true" if force_ssl else "false",
        "state": state,
        **google_pkce.authorize_params(state),   # PKCE S256 (bilan Google « flux sécurisés »)
    }
    return f"{AUTHORIZE_URL}?{urlencode(params)}"


# --------------------------------------------------------------------------
# Appels HTTP
# --------------------------------------------------------------------------

def _json(resp: httpx.Response) -> dict:
    if not resp.content.strip():
        return {}
    try:
        body = resp.json()
    except ValueError:
        raise YouTubeError("invalid_response", f"Réponse non JSON (HTTP {resp.status_code})", resp.status_code)
    return body if isinstance(body, dict) else {}


def _api_error(resp: httpx.Response, body: Optional[dict] = None) -> YouTubeError:
    try:
        body = body if body is not None else _json(resp)
    except YouTubeError:
        body = {}
    err = body.get("error")
    if isinstance(err, dict):
        reasons = [e.get("reason") for e in (err.get("errors") or []) if isinstance(e, dict) and e.get("reason")]
        code = reasons[0] if reasons else (err.get("status") or f"http_{resp.status_code}")
        if resp.status_code == 401 and not reasons:
            code = "authError"
        return YouTubeError(code, err.get("message") or "", resp.status_code)
    if isinstance(err, str):  # format OAuth
        return YouTubeError(err, body.get("error_description") or "", resp.status_code)
    return YouTubeError(f"http_{resp.status_code}", "", resp.status_code)


async def _oauth_post(path: str, form: dict) -> dict:
    form = {"client_id": settings.YOUTUBE_CLIENT_ID,
            "client_secret": settings.YOUTUBE_CLIENT_SECRET, **form}
    async with _client() as c:
        resp = await c.post(f"{settings.YOUTUBE_OAUTH_BASE}{path}", data=form,
                            headers={"Content-Type": "application/x-www-form-urlencoded"})
    body = _json(resp)
    if resp.status_code >= 400 or body.get("error"):
        raise _api_error(resp, body)
    return body


async def _api(method: str, path: str, access_token: str, *,
               params: Optional[dict] = None, json: Any = None) -> dict:
    async with _client() as c:
        resp = await c.request(method, f"{settings.YOUTUBE_API_BASE}{path}",
                               headers={"Authorization": f"Bearer {access_token}"},
                               params=params, json=json)
    body = _json(resp)
    if resp.status_code >= 400:
        raise _api_error(resp, body)
    return body


async def exchange_code(code: str, app: str = "chapote", state: Optional[str] = None) -> dict:
    return await _oauth_post("/token", {
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri(app),
        **google_pkce.token_params(state),
    })


async def refresh_tokens(refresh_token: str) -> dict:
    return await _oauth_post("/token", {"grant_type": "refresh_token", "refresh_token": refresh_token})


async def revoke(token: str) -> None:
    async with _client() as c:
        resp = await c.post(f"{settings.YOUTUBE_OAUTH_BASE}/revoke", data={"token": token},
                            headers={"Content-Type": "application/x-www-form-urlencoded"})
    if resp.status_code >= 400:
        raise _api_error(resp)


async def my_channel(access_token: str) -> dict:
    """Chaîne du compte autorisé : {id, title, handle, thumbnail_url}."""
    body = await _api("GET", "/youtube/v3/channels", access_token,
                      params={"part": "snippet", "mine": "true"})
    items = body.get("items") or []
    if not items:
        raise YouTubeError("no_channel", "Aucune chaîne pour ce compte Google", 400)
    ch = items[0]
    sn = ch.get("snippet") or {}
    thumbs = sn.get("thumbnails") or {}
    thumb = (thumbs.get("default") or thumbs.get("medium") or {}).get("url")
    return {"id": ch.get("id"), "title": sn.get("title"), "handle": sn.get("customUrl"),
            "thumbnail_url": thumb}


UPLOAD_OPTION = "youtube_upload"            # avancement d'un envoi anticipé, dans les options d'une cible cm
WRITABLE_SNIPPET = ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
WRITABLE_STATUS = ("privacyStatus", "publishAt", "embeddable", "license", "publicStatsViewable",
                   "selfDeclaredMadeForKids", "containsSyntheticMedia")
WRITABLE = {"snippet": WRITABLE_SNIPPET, "status": WRITABLE_STATUS, "recordingDetails": ("recordingDate",),
            "paidProductPlacementDetails": ("hasPaidProductPlacement",)}
LICENSES = ("youtube", "creativeCommon")
DEFAULT_LICENSE = "youtube"


def rfc3339(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _flag(v: Any, default: bool) -> bool:
    return default if v is None else bool(v)


def upload_fields(o: dict, title: str) -> dict:
    """Colonnes d'une publication du module YouTube tirées des options d'une cible cm et du titre du post."""
    return {"title": o.get("title") or title, "description": o.get("description") or None,
            "tags": o.get("tags") or None, "category_id": o.get("category_id") or DEFAULT_CATEGORY,
            "default_language": o.get("default_language"), "privacy_status": o.get("privacy_status") or "public",
            "made_for_kids": bool(o.get("made_for_kids")), "synthetic_media": bool(o.get("synthetic_media")),
            "notify_subscribers": _flag(o.get("notify_subscribers"), True),
            "default_audio_language": o.get("default_audio_language") or None,
            "license": o.get("license") or DEFAULT_LICENSE, "embeddable": _flag(o.get("embeddable"), True),
            "public_stats_viewable": _flag(o.get("public_stats_viewable"), True),
            "recording_date": o.get("recording_date") or None,
            "paid_product_placement": bool(o.get("paid_product_placement"))}


def recording_datetime(day: Optional[str]) -> Optional[str]:
    """Date d'enregistrement AAAA-MM-JJ de cm, sous la forme de recordingDetails.recordingDate."""
    return f"{day}T00:00:00.000Z" if day else None


def audio_language(post) -> Optional[str]:
    """Langue de l'audio envoyée à YouTube : la sienne, sinon celle de la vidéo."""
    return getattr(post, "default_audio_language", None) or post.default_language


def video_resource(post) -> dict:
    """Corps de videos.insert pour une publication : snippet, status, et les parties des réglages posés (date
    d'enregistrement, placement de produit payant). Licence et statistiques publiques ne partent que si elles
    diffèrent du réglage par défaut de YouTube."""
    snippet = {"title": post.title, "description": post.description or "",
               "categoryId": post.category_id or DEFAULT_CATEGORY}
    if post.tags:
        snippet["tags"] = list(post.tags)
    if post.default_language:
        snippet["defaultLanguage"] = post.default_language
    if audio_language(post):
        snippet["defaultAudioLanguage"] = audio_language(post)
    status = {"privacyStatus": post.privacy_status,
              "selfDeclaredMadeForKids": bool(post.made_for_kids),
              "containsSyntheticMedia": bool(post.synthetic_media),
              "embeddable": _flag(getattr(post, "embeddable", None), True)}
    if (getattr(post, "license", None) or DEFAULT_LICENSE) != DEFAULT_LICENSE:
        status["license"] = post.license
    if not _flag(getattr(post, "public_stats_viewable", None), True):
        status["publicStatsViewable"] = False
    if post.publish_at:
        status["privacyStatus"] = "private"   # exigé par YouTube pour une mise en ligne programmée
        status["publishAt"] = rfc3339(post.publish_at)
    out: dict[str, Any] = {"snippet": snippet, "status": status}
    if getattr(post, "recording_date", None):
        out["recordingDetails"] = {"recordingDate": recording_datetime(post.recording_date)}
    if getattr(post, "paid_product_placement", None):
        out["paidProductPlacementDetails"] = {"hasPaidProductPlacement": True}
    return out


async def start_upload(access_token: str, resource: dict, video_size: int, mime_type: str,
                       notify_subscribers: bool = True) -> str:
    """Ouvre une session d'envoi « resumable » ; renvoie son URL (secrète : jamais loggée). « Prévenir les
    abonnés » n'existe qu'ici, en paramètre de videos.insert."""
    params = {"uploadType": "resumable", "part": ",".join(resource),
              "notifySubscribers": "true" if notify_subscribers else "false"}
    async with _client() as c:
        resp = await c.post(f"{settings.YOUTUBE_API_BASE}/upload/youtube/v3/videos", params=params,
                            json=resource, headers={
                                "Authorization": f"Bearer {access_token}",
                                "X-Upload-Content-Length": str(video_size),
                                "X-Upload-Content-Type": mime_type,
                            })
    if resp.status_code >= 400:
        raise _api_error(resp)
    location = resp.headers.get("location")
    if not location:
        raise YouTubeError("invalid_response", "URL de session d'envoi absente")
    return location


def _received(resp: httpx.Response) -> int:
    """Octets confirmés par une réponse 308 (en-tête « Range: bytes=0-N »)."""
    rng = resp.headers.get("range") or ""
    try:
        return int(rng.rsplit("-", 1)[1]) + 1 if rng else 0
    except (IndexError, ValueError):
        return 0


async def _put(session_url: str, content: bytes, headers: dict) -> httpx.Response:
    async with _client(timeout=300) as c:
        return await c.put(session_url, content=content, headers=headers)


async def upload_status(session_url: str, video_size: int) -> tuple[int, Optional[dict]]:
    """Où en est la session : (octets reçus, ressource vidéo si l'envoi est fini)."""
    resp = await _put(session_url, b"", {"Content-Length": "0", "Content-Range": f"bytes */{video_size}"})
    if resp.status_code in (200, 201):
        return video_size, _json(resp)
    if resp.status_code == 308:
        return _received(resp), None
    if resp.status_code in (404, 410):
        raise YouTubeError("upload_session_expired", "", resp.status_code)
    raise _api_error(resp)


def _read_at(f: BinaryIO, offset: int, size: int) -> bytes:
    f.seek(offset)
    return f.read(size)


async def upload_file(session_url: str, source: Union[str, BinaryIO], video_size: int, mime_type: str,
                      chunk_size: int = 0) -> dict:
    """Envoie la vidéo par morceaux et renvoie la ressource vidéo créée. `source` : chemin d'un fichier local, ou
    fichier déjà ouvert, fermé par l'appelant (objet du magasin lu par plages) ; un seul morceau en mémoire, lu hors de
    la boucle d'événements. Sur erreur passagère, demande à YouTube l'octet atteint et reprend de là."""
    chunk_size = chunk_size or CHUNK_SIZE
    offset = 0
    failures = 0
    with open(source, "rb") if isinstance(source, str) else nullcontext(source) as f:
        while True:
            content = await asyncio.to_thread(_read_at, f, offset, chunk_size)
            end = offset + len(content) - 1
            headers = {"Content-Type": mime_type, "Content-Length": str(len(content)),
                       "Content-Range": f"bytes {offset}-{end}/{video_size}"}
            resp = None
            try:
                resp = await _put(session_url, content, headers)
            except httpx.TransportError:
                pass
            if resp is not None and resp.status_code in (200, 201):
                return _json(resp)
            if resp is not None and resp.status_code == 308:
                offset = _received(resp)
                failures = 0
                continue
            if resp is not None and resp.status_code in (404, 410):
                raise YouTubeError("upload_session_expired", "", resp.status_code)
            if resp is not None and resp.status_code not in _RETRYABLE_HTTP:
                raise _api_error(resp)
            if failures >= len(CHUNK_RETRY_DELAYS):
                if resp is None:
                    raise YouTubeError("upload_network_error", "Connexion au serveur d'envoi YouTube interrompue")
                raise YouTubeError("upload_unavailable", "", resp.status_code)
            logger.info("YouTube : morceau %s-%s/%s à renvoyer (%s), essai %s", offset, end, video_size,
                        resp.status_code if resp is not None else "réseau", failures + 2)
            await asyncio.sleep(CHUNK_RETRY_DELAYS[failures])
            failures += 1
            try:
                offset, done = await upload_status(session_url, video_size)
            except httpx.TransportError:
                continue
            if done is not None:
                return done


async def video_status(access_token: str, video_id: str) -> Optional[dict]:
    """status + processingDetails d'une vidéo (None si elle n'existe plus)."""
    body = await _api("GET", "/youtube/v3/videos", access_token,
                      params={"part": "status,processingDetails", "id": video_id})
    items = body.get("items") or []
    return items[0] if items else None


VIDEOS_LIST_MAX = 50                        # ids par appel de videos.list (limite YouTube)


async def videos_list(access_token: str, video_ids: list[str]) -> dict[str, dict]:
    """snippet, status, recordingDetails, paidProductPlacementDetails et contentDetails des vidéos qui existent encore, par id ; un appel
    (1 unité) par lot de `VIDEOS_LIST_MAX`."""
    out: dict[str, dict] = {}
    for i in range(0, len(video_ids), VIDEOS_LIST_MAX):
        body = await _api("GET", "/youtube/v3/videos", access_token, params={
            "part": "snippet,status,recordingDetails,paidProductPlacementDetails,contentDetails",
            "id": ",".join(video_ids[i:i + VIDEOS_LIST_MAX]), "maxResults": str(VIDEOS_LIST_MAX)})
        out.update({item["id"]: item for item in body.get("items") or [] if item.get("id")})
    return out


async def update_video(access_token: str, video_id: str, snippet: dict, status: dict, *, synthetic: bool,
                       **other: dict) -> bool:
    """videos.update des seuls champs donnés (valeur None : champ retiré) ; `other` : autres parties de `WRITABLE`
    (recordingDetails, paidProductPlacementDetails). YouTube remplace toute partie envoyée : la ressource est relue
    d'abord et les champs que cm ne change pas, modifiés dans YouTube Studio compris, sont renvoyés tels quels.
    YouTube ne relit pas containsSyntheticMedia : `synthetic`, la valeur connue de cm, part avec toute partie status
    pour qu'une déclaration de contenu synthétique ne soit jamais retirée. False si la vidéo n'existe plus."""
    if status and synthetic:
        status = {"containsSyntheticMedia": True, **status}
    changed = {p: changes for p, changes in {"snippet": snippet, "status": status, **other}.items() if changes}
    parts = ",".join(changed)
    body = await _api("GET", "/youtube/v3/videos", access_token, params={"part": parts, "id": video_id})
    items = body.get("items") or []
    if not items:
        return False
    resource: dict[str, Any] = {"id": video_id}
    for part, changes in changed.items():
        current = {k: v for k, v in (items[0].get(part) or {}).items() if k in WRITABLE[part]}
        resource[part] = {k: v for k, v in {**current, **changes}.items() if v is not None}
    await _api("PUT", "/youtube/v3/videos", access_token, params={"part": parts}, json=resource)
    return True


THUMBNAIL_MAX_BYTES = 2 * 1024 * 1024
THUMBNAIL_SIZE = (1280, 720)
_JPEG_QUALITIES = (90, 80, 70, 60, 50, 40)


def thumbnail_image(data: bytes) -> tuple[bytes, str]:
    """Image de thumbnails.set : telle quelle jusqu'à 2 Mo (limite YouTube), sinon réencodée en JPEG ramené à
    1280×720 au plus, qualité baissée jusqu'à passer."""
    if len(data) <= THUMBNAIL_MAX_BYTES:
        return data, "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    img = Image.open(BytesIO(data)).convert("RGB")
    img.thumbnail(THUMBNAIL_SIZE)
    out = b""
    for quality in _JPEG_QUALITIES:
        buf = BytesIO()
        img.save(buf, "JPEG", quality=quality, optimize=True)
        out = buf.getvalue()
        if len(out) <= THUMBNAIL_MAX_BYTES:
            break
    return out, "image/jpeg"


async def set_thumbnail(access_token: str, video_id: str, data: bytes) -> None:
    """thumbnails.set (youtube.upload suffit). Refus d'une chaîne non vérifiée : YouTubeError HTTP 403."""
    body, mime = await asyncio.to_thread(thumbnail_image, data)
    async with _client(timeout=120) as c:
        resp = await c.post(f"{settings.YOUTUBE_API_BASE}/upload/youtube/v3/thumbnails/set",
                            params={"videoId": video_id, "uploadType": "media"}, content=body,
                            headers={"Authorization": f"Bearer {access_token}", "Content-Type": mime})
    if resp.status_code >= 400:
        raise _api_error(resp)


async def delete_video(access_token: str, video_id: str) -> bool:
    """videos.delete ; False si la vidéo n'existe déjà plus."""
    try:
        await _api("DELETE", "/youtube/v3/videos", access_token, params={"id": video_id})
    except YouTubeError as e:
        if e.http_status == 404:
            return False
        raise
    return True


CAPTION_MAX_BYTES = 2 * 1024 * 1024
CAPTION_NAME_MAX = 150


async def _caption_upload(method: str, access_token: str, part: str, meta: dict, data: bytes) -> dict:
    """Envoi « multipart » d'une piste de sous-titres : ressource caption en JSON puis le fichier."""
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
            f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n").encode() + data + \
        f"\r\n--{boundary}--\r\n".encode()
    async with _client(timeout=120) as c:
        resp = await c.request(method, f"{settings.YOUTUBE_API_BASE}/upload/youtube/v3/captions",
                               params={"uploadType": "multipart", "part": part}, content=body,
                               headers={"Authorization": f"Bearer {access_token}",
                                        "Content-Type": f"multipart/related; boundary={boundary}"})
    if resp.status_code >= 400:
        raise _api_error(resp)
    return _json(resp)


async def captions_insert(access_token: str, video_id: str, language: str, name: str, data: bytes) -> str:
    """captions.insert (youtube.force-ssl, 400 unités) ; rend l'id de la piste."""
    meta = {"snippet": {"videoId": video_id, "language": language, "name": name, "isDraft": False}}
    out = await _caption_upload("POST", access_token, "snippet", meta, data)
    if not out.get("id"):
        raise YouTubeError("invalid_response", "Identifiant de la piste de sous-titres absent")
    return out["id"]


async def captions_update(access_token: str, caption_id: str, data: bytes) -> None:
    """captions.update : le fichier de la piste remplacé (450 unités). YouTubeError HTTP 404 si elle n'existe plus."""
    await _caption_upload("PUT", access_token, "id", {"id": caption_id}, data)


async def captions_delete(access_token: str, caption_id: str) -> bool:
    """captions.delete ; False si la piste n'existe déjà plus."""
    try:
        await _api("DELETE", "/youtube/v3/captions", access_token, params={"id": caption_id})
    except YouTubeError as e:
        if e.http_status == 404:
            return False
        raise
    return True


PLAYLISTS_MAX = 5
PLAYLIST_TITLE_MAX = 150
PLAYLISTS_READ_MAX = 1000
FIRST_COMMENT_MAX = 10000


async def playlists_mine(access_token: str) -> list[dict]:
    """Playlists de la chaîne, {id, title}, toutes les pages (1 unité par page de 50)."""
    items = await _pages("/youtube/v3/playlists", access_token,
                         {"part": "snippet", "mine": "true", "maxResults": "50"}, PLAYLISTS_READ_MAX)
    return [{"id": p["id"], "title": (p.get("snippet") or {}).get("title") or ""} for p in items if p.get("id")]


async def playlist_insert(access_token: str, title: str, privacy: str = "public") -> str:
    """playlists.insert (50 unités) ; rend l'id de la playlist créée."""
    body = await _api("POST", "/youtube/v3/playlists", access_token, params={"part": "snippet,status"},
                      json={"snippet": {"title": title}, "status": {"privacyStatus": privacy}})
    if not body.get("id"):
        raise YouTubeError("invalid_response", "Identifiant de la playlist absent")
    return str(body["id"])


async def playlist_item_insert(access_token: str, playlist_id: str, video_id: str) -> str:
    """playlistItems.insert (50 unités) : vidéo ajoutée en fin de playlist ; rend l'id de l'élément."""
    body = await _api("POST", "/youtube/v3/playlistItems", access_token, params={"part": "snippet"},
                      json={"snippet": {"playlistId": playlist_id,
                                        "resourceId": {"kind": "youtube#video", "videoId": video_id}}})
    if not body.get("id"):
        raise YouTubeError("invalid_response", "Identifiant de l'élément de playlist absent")
    return str(body["id"])


async def playlist_item_delete(access_token: str, item_id: str) -> bool:
    """playlistItems.delete (50 unités) ; False si l'élément n'existe déjà plus."""
    try:
        await _api("DELETE", "/youtube/v3/playlistItems", access_token, params={"id": item_id})
    except YouTubeError as e:
        if e.http_status == 404:
            return False
        raise
    return True


async def comment_thread_insert(access_token: str, video_id: str, text: str) -> str:
    """commentThreads.insert (50 unités) : commentaire de la chaîne sous sa vidéo ; rend l'id du fil. Commentaires
    désactivés sur la vidéo : YouTubeError HTTP 403."""
    body = await _api("POST", "/youtube/v3/commentThreads", access_token, params={"part": "snippet"},
                      json={"snippet": {"videoId": video_id, "topLevelComment": {"snippet": {"textOriginal": text}}}})
    if not body.get("id"):
        raise YouTubeError("invalid_response", "Identifiant du commentaire absent")
    return str(body["id"])


# --------------------------------------------------------------------------
# Jetons stockés
# --------------------------------------------------------------------------

def apply_tokens(account: YouTubeAccount, tok: dict, now: Optional[datetime] = None) -> None:
    now = now or utcnow()
    account.access_token_enc = encrypt_secret(tok["access_token"])
    if tok.get("refresh_token"):
        account.refresh_token_enc = encrypt_secret(tok["refresh_token"])
    account.access_token_expires_at = now + timedelta(seconds=int(tok.get("expires_in") or 3600))
    if tok.get("scope"):
        account.scopes = tok["scope"]
    account.needs_reconnect = False


def clear_tokens(account: YouTubeAccount) -> None:
    account.access_token_enc = None
    account.refresh_token_enc = None
    account.access_token_expires_at = None


def can_upload(account: YouTubeAccount) -> bool:
    return SCOPE_UPLOAD in granted(account.scopes)


async def valid_access_token(db: AsyncSession, account: YouTubeAccount, *,
                             force_refresh: bool = False,
                             margin: timedelta = REFRESH_MARGIN) -> str:
    """Access token valide, rafraîchi au besoin. Un refresh refusé
    (invalid_grant) marque la chaîne « à reconnecter » et lève ReconnectRequired.
    Jeton déjà rafraîchi par un autre processus : relu par une autre connexion, sans
    verrou ni commit de la session de l'appelant (verrous et écritures en cours de ses
    tâches). Sinon la ligne de la chaîne est verrouillée : rafraîchi ici, commité ;
    rafraîchi par un autre processus pendant l'attente du verrou, rendu tel quel (la
    ligne reste verrouillée jusqu'au commit suivant de l'appelant)."""
    if account.revoked_at is not None:
        raise ReconnectRequired("chaîne déconnectée")
    now = utcnow()

    def _fresh(acc: YouTubeAccount) -> Optional[str]:
        if force_refresh or not acc.access_token_expires_at:
            return None
        if acc.access_token_expires_at - margin <= now:
            return None
        return decrypt_secret(acc.access_token_enc)

    token = _fresh(account)
    if token:
        return token
    if not force_refresh:
        async with db.bind.connect() as conn:
            row = (await conn.execute(select(YouTubeAccount.access_token_enc, YouTubeAccount.access_token_expires_at)
                                      .where(YouTubeAccount.id == account.id))).first()
        if row is not None:
            set_committed_value(account, "access_token_enc", row.access_token_enc)
            set_committed_value(account, "access_token_expires_at", row.access_token_expires_at)
            token = _fresh(account)
            if token:
                return token
    locked = (await db.execute(
        select(YouTubeAccount).where(YouTubeAccount.id == account.id).with_for_update()
        .execution_options(populate_existing=True)
    )).scalar_one_or_none() or account
    if not force_refresh:
        token = _fresh(locked)
        if token:
            return token

    async def _dead(reason: str, *, erase: bool = False):
        # erase : la plateforme a refusé le jeton, ou il est expiré : inutilisable, effacé tout de suite
        # (politique de confidentialité, section 7 ; la reconnexion en redonne). Jamais pour un jeton
        # absent ou illisible : une clé de chiffrement erronée ne doit pas faire perdre les jetons.
        if erase:
            clear_tokens(locked)
        locked.needs_reconnect = True
        await db.commit()
        raise ReconnectRequired(reason)

    refresh = decrypt_secret(locked.refresh_token_enc)
    if not refresh:
        await _dead("refresh token absent ou illisible")
    try:
        tok = await refresh_tokens(refresh)
    except YouTubeError as e:
        # invalid_client / unauthorized_client = configuration de Chapote, pas
        # la chaîne : on ne la marque pas « à reconnecter ».
        if e.code == "invalid_grant":
            logger.info("YouTube : refresh refusé pour la chaîne %s (%s)", locked.id, e.code)
            await _dead(e.code, erase=True)
        raise
    apply_tokens(locked, tok, now)
    await db.commit()
    return tok["access_token"]


# --------------------------------------------------------------------------
# Statistiques (cm.chapote.fr) : youtube.readonly suffit (chiffres publics de la
# chaîne et des vidéos). Coût : 1 unité par appel (≈ 3 unités par relevé).
# --------------------------------------------------------------------------

def _int(v) -> Optional[int]:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def iso_duration(value: Optional[str]) -> Optional[float]:
    """Durée ISO 8601 de YouTube (PT1M5S) en secondes."""
    import re
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", value or "")
    if not m or not value:
        return None
    d, h, mi, se = m.groups()
    return int(d or 0) * 86400 + int(h or 0) * 3600 + int(mi or 0) * 60 + float(se or 0)


async def channel_stats(access_token: str) -> dict:
    """{views, subscribers, videos, uploads_playlist, title, handle, thumbnail_url, long_uploads} de la chaîne
    autorisée (nom et photo relus à chaque relevé : la chaîne a pu les changer). long_uploads : allowed, eligible,
    disallowed, ou None si YouTube ne le dit pas."""
    body = await _api("GET", "/youtube/v3/channels", access_token,
                      params={"part": "snippet,statistics,contentDetails,status", "mine": "true"})
    items = body.get("items") or []
    if not items:
        raise YouTubeError("no_channel", "Aucune chaîne pour ce compte Google", 400)
    st = items[0].get("statistics") or {}
    uploads = ((items[0].get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
    sn = items[0].get("snippet") or {}
    thumbs = sn.get("thumbnails") or {}
    long_uploads = (items[0].get("status") or {}).get("longUploadsStatus")
    return {
        "views": _int(st.get("viewCount")),
        "subscribers": None if st.get("hiddenSubscriberCount") else _int(st.get("subscriberCount")),
        "videos": _int(st.get("videoCount")),
        "uploads_playlist": uploads,
        "title": sn.get("title"), "handle": sn.get("customUrl"),
        "thumbnail_url": (thumbs.get("default") or thumbs.get("medium") or {}).get("url"),
        "long_uploads": long_uploads if long_uploads in LONG_UPLOADS_STATUSES else None,
    }


async def recent_videos(access_token: str, uploads_playlist: str, limit: int = 50) -> list[dict]:
    """Dernières vidéos de la chaîne avec leurs chiffres publics."""
    if not uploads_playlist:
        return []
    pl = await _api("GET", "/youtube/v3/playlistItems", access_token,
                    params={"part": "contentDetails", "playlistId": uploads_playlist,
                            "maxResults": str(min(limit, 50))})
    ids = [((i.get("contentDetails") or {}).get("videoId")) for i in (pl.get("items") or [])]
    ids = [i for i in ids if i]
    if not ids:
        return []
    body = await _api("GET", "/youtube/v3/videos", access_token,
                      params={"part": "snippet,statistics,contentDetails", "id": ",".join(ids)})
    out = []
    for v in body.get("items") or []:
        sn, st = v.get("snippet") or {}, v.get("statistics") or {}
        dur = iso_duration((v.get("contentDetails") or {}).get("duration"))
        thumbs = sn.get("thumbnails") or {}
        thumb = (thumbs.get("medium") or thumbs.get("default") or {}).get("url")
        short = dur is not None and dur <= MAX_DURATION_SEC
        out.append({
            "id": v.get("id"), "title": sn.get("title"), "published_at": sn.get("publishedAt"),
            "thumbnail_url": thumb, "duration_sec": dur,
            "url": f"https://youtube.com/shorts/{v.get('id')}" if short else f"https://www.youtube.com/watch?v={v.get('id')}",
            "views": _int(st.get("viewCount")), "likes": _int(st.get("likeCount")),
            "comments": _int(st.get("commentCount")),
        })
    return out


# --------------------------------------------------------------------------
# Commentaires : lecture, réponse et modération demandent youtube.force-ssl (youtube.readonly ne suffit pas
# pour commentThreads.list : 403 insufficientPermissions, vérifié en prod).
# --------------------------------------------------------------------------

# Boîte de réception : plafonds par vidéo et par passage (1 unité de quota par page de 100).
THREADS_MAX = 1000
REPLIES_MAX = 200


async def _pages(path: str, access_token: str, params: dict, max_items: Optional[int]) -> list[dict]:
    """Toutes les pages d'une liste (nextPageToken), `max_items` au plus ; `max_items` None : la première page."""
    out: list[dict] = []
    while True:
        body = await _api("GET", path, access_token, params=params)
        out += [t for t in (body.get("items") or []) if isinstance(t, dict)]
        if max_items is None:
            return out
        nxt = body.get("nextPageToken")
        if len(out) >= max_items or not nxt:
            return out[:max_items]
        params = {**params, "pageToken": nxt}


async def comment_threads(access_token: str, video_id: str, limit: int = 100,
                          max_items: Optional[int] = None) -> list[dict]:
    """Fils de commentaires d'une vidéo ; chaque fil inclut au plus 5 réponses (snippet.totalReplyCount : leur nombre
    réel, voir comment_replies). Par défaut la première page seulement (vidéos récentes, 1 unité de quota) ;
    `max_items` (THREADS_MAX) : toutes les pages, `max_items` au plus (relecture complète)."""
    return await _pages("/youtube/v3/commentThreads", access_token, {
        "part": "snippet,replies", "videoId": video_id, "maxResults": str(min(100, limit)),
        "order": "time", "textFormat": "plainText"}, max_items)


async def comment_replies(access_token: str, parent_id: str, max_items: int = REPLIES_MAX) -> list[dict]:
    """Toutes les réponses d'un commentaire (comments.list parentId, toutes les pages, `max_items` au plus)."""
    return await _pages("/youtube/v3/comments", access_token, {
        "part": "snippet", "parentId": parent_id, "maxResults": "100", "textFormat": "plainText"}, max_items)


async def comment_counts(access_token: str, video_ids: list[str]) -> dict[str, int]:
    """Nombre de commentaires de chaque vidéo (1 unité de quota pour 50 vidéos)."""
    if not video_ids:
        return {}
    body = await _api("GET", "/youtube/v3/videos", access_token,
                      params={"part": "statistics", "id": ",".join(video_ids[:50])})
    return {v.get("id"): int((v.get("statistics") or {}).get("commentCount") or 0) for v in (body.get("items") or []) if v.get("id")}


async def reply_comment(access_token: str, parent_id: str, text: str) -> str:
    body = await _api("POST", "/youtube/v3/comments", access_token, params={"part": "snippet"},
                      json={"snippet": {"parentId": parent_id, "textOriginal": text}})
    return str(body.get("id") or "")


async def hold_comment(access_token: str, comment_id: str, hidden: bool = True) -> None:
    """Masque le commentaire pour le public (« rejected » : lui et ses réponses), ou le rétablit (« published »).
    « heldForReview » est accepté par l'API mais sans effet sur un commentaire déjà publié (vu en prod)."""
    await _api("POST", "/youtube/v3/comments/setModerationStatus", access_token,
               params={"id": comment_id, "moderationStatus": "rejected" if hidden else "published"})


# --------------------------------------------------------------------------
# YouTube Analytics (yt-analytics.readonly) : chiffres privés d'une vidéo de la chaîne connectée.
# https://developers.google.com/youtube/analytics/reference/reports/query — ids=channel==MINE, filtre video==ID.
# Rétention : dimension elapsedVideoTimeRatio (100 points de 0,01 à 1), audienceWatchRatio (part des
# spectateurs encore là, peut dépasser 1 avec les relectures) et relativeRetentionPerformance (0-1, par rapport
# aux vidéos YouTube de même durée). Données consolidées avec ~2 jours de retard.
# --------------------------------------------------------------------------

ANALYTICS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
ANALYTICS_TOTALS = ("views", "estimatedMinutesWatched", "averageViewDuration", "averageViewPercentage",
                    "likes", "comments", "shares", "subscribersGained", "subscribersLost")


async def _report(access_token: str, params: dict) -> dict:
    async with _client() as c:
        resp = await c.get(ANALYTICS_URL, headers={"Authorization": f"Bearer {access_token}"},
                           params={"ids": "channel==MINE", **params})
    body = _json(resp)
    if resp.status_code >= 400:
        raise _api_error(resp, body)
    return body


def _rows(body: dict) -> list[dict]:
    names = [h.get("name") for h in body.get("columnHeaders") or []]
    return [dict(zip(names, r)) for r in body.get("rows") or []]


async def video_analytics(access_token: str, video_id: str, start: str, end: str) -> dict:
    """{totals, retention: [[ratio, audienceWatchRatio, relativeRetentionPerformance]], traffic: [{source, views}]}
    d'une vidéo, entre `start` et `end` (AAAA-MM-JJ). Trois rapports (le quota de l'API Analytics est à part)."""
    base = {"startDate": start, "endDate": end, "filters": f"video=={video_id}"}
    totals_b, ret_b, traf_b = await asyncio.gather(
        _report(access_token, {**base, "metrics": ",".join(ANALYTICS_TOTALS)}),
        _report(access_token, {**base, "dimensions": "elapsedVideoTimeRatio",
                               "metrics": "audienceWatchRatio,relativeRetentionPerformance"}),
        _report(access_token, {**base, "dimensions": "insightTrafficSourceType", "metrics": "views", "sort": "-views"}),
    )
    tot = (_rows(totals_b) or [{}])[0]
    retention = [[round(float(r.get("elapsedVideoTimeRatio") or 0), 3), round(float(r.get("audienceWatchRatio") or 0), 4),
                  None if r.get("relativeRetentionPerformance") is None else round(float(r["relativeRetentionPerformance"]), 4)]
                 for r in _rows(ret_b)]
    traffic = [{"source": r.get("insightTrafficSourceType"), "views": _int(r.get("views"))} for r in _rows(traf_b)]
    return {"totals": {k: tot.get(k) for k in ANALYTICS_TOTALS}, "retention": sorted(retention), "traffic": traffic[:8]}


async def most_popular(access_token: str, region: str = "FR", category: str = "0", limit: int = 50) -> list[dict]:
    """Vidéos populaires du moment (videos.list chart=mostPopular, 1 unité) : pour les démos de Proto Cut."""
    params = {"part": "snippet,statistics,contentDetails,status", "chart": "mostPopular", "regionCode": region,
              "maxResults": str(min(limit, 50))}
    if category and category != "0":
        params["videoCategoryId"] = category
    body = await _api("GET", "/youtube/v3/videos", access_token, params=params)
    out = []
    for v in body.get("items") or []:
        sn, st = v.get("snippet") or {}, v.get("statistics") or {}
        thumbs = sn.get("thumbnails") or {}
        out.append({
            "id": v.get("id"), "url": f"https://www.youtube.com/watch?v={v.get('id')}", "title": sn.get("title"),
            "channel": sn.get("channelTitle"), "published_at": sn.get("publishedAt"),
            "duration": iso_duration((v.get("contentDetails") or {}).get("duration")),
            "views": _int(st.get("viewCount")),
            "thumbnail": (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url"),
            "license": "Creative Commons" if (v.get("status") or {}).get("license") == "creativeCommon" else None,
        })
    return out
