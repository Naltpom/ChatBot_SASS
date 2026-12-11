"""Client LinkedIn (OAuth OpenID Connect et API de publication) pour cm.chapote.fr.

Seuls https://www.linkedin.com (OAuth) et https://api.linkedin.com (API) sont appelés par adresse fixe ; les adresses
d'envoi de fichiers rendues par LinkedIn ne sont suivies que sur un sous-domaine https de linkedin.com (`_send`).
Contrats LinkedIn (learn.microsoft.com/linkedin) :
- Autorisation : www.linkedin.com/oauth/v2/authorization, `redirect_uri` en correspondance exacte
  (LINKEDIN_REDIRECT_URI) ; scopes `openid profile email w_member_social` (« Sign In with LinkedIn using OpenID
  Connect » et « Share on LinkedIn »).
- Jetons : POST /oauth/v2/accessToken (authorization_code, refresh_token). Jeton d'accès de 60 jours ; un refresh
  token n'est rendu qu'aux apps que LinkedIn y autorise.
- Profil : GET /v2/userinfo (sub, name, picture, email) ; auteur des publications `urn:li:person:<sub>`.
- API versionnées (/rest/…) : en-têtes `Linkedin-Version` (LINKEDIN_API_VERSION) et `X-Restli-Protocol-Version`.
  Publication : POST /rest/posts, id du post dans l'en-tête `x-restli-id`. Texte « little text » : les caractères
  réservés sont échappés par une barre oblique inverse. Image : /rest/images initializeUpload puis PUT (JPG, PNG, GIF,
  moins de 36 152 320 pixels). Plusieurs images : contenu multiImage (2 à 20). Vidéo : /rest/videos initializeUpload,
  PUT de chaque morceau donné par LinkedIn (ETag gardé), finalizeUpload (MP4, 3 s à 30 min, 75 Ko à 500 Mo).
  Document : /rest/documents initializeUpload puis PUT (PDF, 100 Mo, 300 pages). `w_member_social` est en écriture
  seule : aucun GET sur les images, vidéos ou documents envoyés.

Erreurs : `LinkedInError.code` = `invalid_token` (401), `scope_missing` (403), `rate_limited` (429), `network`
(réseau, 5xx, réponse illisible), `refused` (code OAuth ou refresh token refusé), `media_processing` (média encore
en traitement chez LinkedIn), `bad_request` (autre 4xx) ; `ReconnectRequired` quand le profil doit être reconnecté
(`valid_token`). Jetons stockés chiffrés (services/crypto). Aucun jeton, code ni secret n'est journalisé ni renvoyé ;
dans les appels à LinkedIn, ils passent dans le corps ou les en-têtes, jamais dans l'URL.
"""
from __future__ import annotations

import asyncio
import io
import logging
import os
from contextlib import nullcontext
from datetime import datetime, timedelta
from typing import Any, AsyncIterator, BinaryIO, Optional, Union
from urllib.parse import quote, urlencode, urlsplit

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import LinkedInAccount
from src.services.crypto import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

OAUTH_BASE = "https://www.linkedin.com/oauth/v2"
API_BASE = "https://api.linkedin.com"
ALLOWED_HOSTS = frozenset({"www.linkedin.com", "api.linkedin.com"})
UPLOAD_DOMAIN = "linkedin.com"
SCOPE_OPENID = "openid"
SCOPE_PROFILE = "profile"
SCOPE_EMAIL = "email"
SCOPE_SHARE = "w_member_social"
SCOPES = (SCOPE_OPENID, SCOPE_PROFILE, SCOPE_EMAIL, SCOPE_SHARE)
RESTLI_VERSION = "2.0.0"
HTTP_TIMEOUT_S = 30.0
UPLOAD_TIMEOUT_S = 300.0
READ_BLOCK = 1024 * 1024

TEXT_MAX = 3000
LITTLE_TEXT_RESERVED = frozenset("|{}@[]()<>#\\*_~")
VISIBILITIES = ("PUBLIC", "CONNECTIONS")
IMAGE_MIME = {"image/jpeg", "image/png", "image/gif"}
MAX_IMAGE_SIZE = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 36_152_320
CAROUSEL_MIN, CAROUSEL_MAX = 2, 20
VIDEO_MIME = {"video/mp4"}
MIN_VIDEO_SEC, MAX_VIDEO_SEC = 3, 30 * 60
MIN_VIDEO_SIZE, MAX_VIDEO_SIZE = 75 * 1024, 500 * 1024 * 1024
DOCUMENT_MIME = {"application/pdf"}
MAX_DOCUMENT_SIZE = 100 * 1024 * 1024
MAX_DOCUMENT_PAGES = 300
POST_URL = "https://www.linkedin.com/feed/update/{urn}"
ACCESS_TOKEN_TTL = timedelta(days=60)
# Marge avant l'expiration du jeton d'accès : il est rafraîchi à l'usage s'il existe un refresh token.
REFRESH_MARGIN = timedelta(days=1)
TRANSIENT_CODES = frozenset({"network", "rate_limited", "media_processing"})

ERROR_MESSAGES = {
    "invalid_token": "L'autorisation LinkedIn a expiré ou a été retirée : reconnectez le profil.",
    "scope_missing": "Chapote n'a pas reçu l'autorisation de publier sur ce profil LinkedIn : reconnectez-le en "
                     "acceptant toutes les autorisations.",
    "rate_limited": "Trop de requêtes vers LinkedIn. Réessayez plus tard.",
    "network": "LinkedIn ne répond pas pour le moment. Réessayez dans quelques minutes.",
    "refused": "LinkedIn a refusé l'autorisation : reconnectez le profil.",
    "access_denied": "Vous avez refusé l'accès : aucun profil LinkedIn n'a été connecté.",
    "media_processing": "LinkedIn traite encore le fichier envoyé. Nouvel essai dans quelques minutes.",
}

# Les tests y posent un httpx.MockTransport.
_transport: Optional[httpx.AsyncBaseTransport] = None


class LinkedInError(Exception):
    def __init__(self, code: str, status: int = 0, message: str = ""):
        super().__init__(code)
        self.code = code
        self.status = status
        self.message = message

    @property
    def transient(self) -> bool:
        """Erreur passagère : un nouvel essai plus tard peut réussir."""
        return self.code in TRANSIENT_CODES

    def describe(self) -> str:
        txt = ERROR_MESSAGES.get(self.code)
        if txt is None:
            txt = "Erreur LinkedIn"
            if self.message:
                txt += f" : {self.message}"
        return txt


class ReconnectRequired(Exception):
    """Le profil doit être reconnecté : jeton expiré, refusé par LinkedIn ou illisible."""


def is_enabled() -> bool:
    return bool(settings.LINKEDIN_CLIENT_ID and settings.LINKEDIN_CLIENT_SECRET)


def authorize_url(state: str) -> str:
    params = {
        "response_type": "code",
        "client_id": settings.LINKEDIN_CLIENT_ID,
        "redirect_uri": settings.LINKEDIN_REDIRECT_URI,
        "scope": " ".join(SCOPES),
        "state": state,
    }
    return f"{OAUTH_BASE}/authorization?{urlencode(params, quote_via=quote)}"


def granted_scopes(tok: dict) -> list[str]:
    """LinkedIn rend les scopes accordés séparés par des virgules (parfois des espaces)."""
    raw = tok.get("scope") or ""
    return [s for s in raw.replace(",", " ").split() if s] if isinstance(raw, str) else []


def person_urn(sub: str) -> str:
    return f"urn:li:person:{sub}"


def post_url(urn: str) -> str:
    return POST_URL.format(urn=urn)


def escape_little_text(text: str) -> str:
    return "".join(f"\\{c}" if c in LITTLE_TEXT_RESERVED else c for c in text)


def commentary(text: str, hashtags: Optional[list[str]] = None) -> str:
    """Texte du post en little text : tout est échappé, sauf la dernière ligne de hashtags quand elle ne contient que
    des `hashtags` donnés à part (option de la cible), rendus cliquables (`{hashtag|\\#|mot}`)."""
    wanted = {h.lower() for h in hashtags or []}
    head, sep, last = text.rpartition("\n\n")
    words = last.split()
    if not wanted or not sep or not words or not all(w.startswith("#") and w[1:].lower() in wanted for w in words):
        return escape_little_text(text)
    tags = " ".join("{hashtag|\\#|" + escape_little_text(w[1:]) + "}" for w in words)
    return f"{escape_little_text(head)}{sep}{tags}"


# --------------------------------------------------------------------------- HTTP

def _upload_host_ok(hostname: Optional[str]) -> bool:
    return bool(hostname) and (hostname == UPLOAD_DOMAIN or hostname.endswith(f".{UPLOAD_DOMAIN}"))


async def _send(method: str, url: str, *, upload: bool = False, timeout: float = HTTP_TIMEOUT_S,
                **kw: Any) -> httpx.Response:
    u = urlsplit(url)
    host_ok = _upload_host_ok(u.hostname) if upload else u.hostname in ALLOWED_HOSTS
    if u.scheme != "https" or not host_ok or u.port is not None or u.username:
        raise ValueError("hôte LinkedIn non autorisé")
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=_transport, follow_redirects=False) as c:
            resp = await c.request(method, url, **kw)
    except httpx.TransportError as e:
        raise LinkedInError("network") from e
    if resp.status_code == 429:
        raise LinkedInError("rate_limited", 429)
    if resp.status_code >= 500:
        raise LinkedInError("network", resp.status_code)
    return resp


def _json(resp: httpx.Response) -> dict:
    try:
        body = resp.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise LinkedInError("network", resp.status_code)
    return body


def _message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    message = body.get("message") or body.get("error_description") or ""
    return message.strip()[:300] if isinstance(message, str) else ""


def _oauth_error(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return ""
    error = body.get("error") if isinstance(body, dict) else None
    return error if isinstance(error, str) else ""


def _raise_for_api(resp: httpx.Response) -> None:
    if resp.status_code < 300:
        return
    if resp.status_code == 401:
        raise LinkedInError("invalid_token", 401)
    message = _message(resp)
    if resp.status_code == 403:
        raise LinkedInError("scope_missing", 403, message)
    if "processing" in message.lower():
        raise LinkedInError("media_processing", resp.status_code, message)
    raise LinkedInError("bad_request", resp.status_code, message)


def _rest_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Linkedin-Version": settings.LINKEDIN_API_VERSION,
            "X-Restli-Protocol-Version": RESTLI_VERSION}


async def _rest_post(token: str, path: str, body: dict) -> httpx.Response:
    resp = await _send("POST", f"{API_BASE}/rest{path}", headers=_rest_headers(token), json=body)
    _raise_for_api(resp)
    return resp


# --------------------------------------------------------------------------- OAuth

async def _token(data: dict) -> dict:
    """`refused` quand l'OAuth refuse le code ou le refresh token de la personne ; `invalid_client` vient de la
    configuration de l'app, qu'une reconnexion ne réparerait pas : `network`, jetons gardés."""
    sent = {"client_id": settings.LINKEDIN_CLIENT_ID, "client_secret": settings.LINKEDIN_CLIENT_SECRET, **data}
    resp = await _send("POST", f"{OAUTH_BASE}/accessToken", data=sent)
    if 400 <= resp.status_code < 500:
        if _oauth_error(resp) == "invalid_client":
            logger.error("linkedin : /oauth/v2/accessToken refusé (%s, invalid_client) : configuration de l'app à "
                         "vérifier", resp.status_code)
            raise LinkedInError("network", resp.status_code)
        raise LinkedInError("refused", resp.status_code)
    body = _json(resp)
    if resp.status_code >= 300 or not body.get("access_token"):
        raise LinkedInError("network", resp.status_code)
    return body


async def exchange_code(code: str) -> dict:
    """{access_token, expires_in, scope[, refresh_token, refresh_token_expires_in, id_token]}."""
    return await _token({"grant_type": "authorization_code", "code": code,
                         "redirect_uri": settings.LINKEDIN_REDIRECT_URI})


async def refresh(refresh_token: str) -> dict:
    return await _token({"grant_type": "refresh_token", "refresh_token": refresh_token})


async def userinfo(token: str) -> dict:
    """{sub, name, given_name, family_name, picture, email, …} de la personne du jeton."""
    resp = await _send("GET", f"{API_BASE}/v2/userinfo", headers={"Authorization": f"Bearer {token}"})
    _raise_for_api(resp)
    body = _json(resp)
    if not body.get("sub"):
        raise LinkedInError("network", resp.status_code)
    return body


# --------------------------------------------------------------------------- Fichiers

Source = Union[str, BinaryIO]


def _size(source: Source) -> int:
    return os.path.getsize(source) if isinstance(source, str) else source.seek(0, io.SEEK_END)


async def _read_range(source: Source, start: int, end: int) -> AsyncIterator[bytes]:
    """Octets [start, end] inclus du fichier, par blocs : une vidéo de 500 Mo ne passe jamais en mémoire. `source` :
    chemin d'un fichier local, ou fichier déjà ouvert, fermé par l'appelant (objet du magasin lu par plages)."""
    with open(source, "rb") if isinstance(source, str) else nullcontext(source) as f:
        f.seek(start)
        left = end - start + 1
        while left > 0:
            block = await asyncio.to_thread(f.read, min(READ_BLOCK, left))
            if not block:
                break
            left -= len(block)
            yield block


async def _put(token: str, url: str, source: Source, start: int, end: int) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/octet-stream",
               "Content-Length": str(end - start + 1)}
    resp = await _send("PUT", url, upload=True, timeout=UPLOAD_TIMEOUT_S, headers=headers,
                       content=_read_range(source, start, end))
    _raise_for_api(resp)
    return resp


def _value(resp: httpx.Response) -> dict:
    value = _json(resp).get("value")
    if not isinstance(value, dict):
        raise LinkedInError("network", resp.status_code)
    return value


async def _upload_single(token: str, owner: str, path: str, kind: str) -> str:
    """Image ou document : initializeUpload, puis le fichier entier sur l'adresse rendue. URN du média."""
    value = _value(await _rest_post(token, f"/{kind}s?action=initializeUpload",
                                    {"initializeUploadRequest": {"owner": owner}}))
    urn, url = value.get(kind), value.get("uploadUrl")
    if not urn or not url:
        raise LinkedInError("network")
    await _put(token, url, path, 0, os.path.getsize(path) - 1)
    return urn


async def upload_image(token: str, owner: str, path: str) -> str:
    return await _upload_single(token, owner, path, "image")


async def upload_document(token: str, owner: str, path: str) -> str:
    return await _upload_single(token, owner, path, "document")


async def upload_video(token: str, owner: str, source: Source) -> str:
    """initializeUpload, PUT de chaque morceau donné par LinkedIn (ETag gardé dans l'ordre), finalizeUpload. `source` :
    chemin d'un fichier local, ou fichier déjà ouvert (objet du magasin lu par plages, sans copie)."""
    size = _size(source)
    value = _value(await _rest_post(token, "/videos?action=initializeUpload", {"initializeUploadRequest": {
        "owner": owner, "fileSizeBytes": size, "uploadCaptions": False, "uploadThumbnail": False}}))
    urn, parts = value.get("video"), value.get("uploadInstructions")
    if not urn or not isinstance(parts, list) or not parts:
        raise LinkedInError("network")
    etags = []
    for part in parts:
        try:
            url, first, last = part["uploadUrl"], int(part["firstByte"]), int(part["lastByte"])
        except (KeyError, TypeError, ValueError) as e:
            raise LinkedInError("network") from e
        resp = await _put(token, url, source, first, last)
        etag = resp.headers.get("etag")
        if not etag:
            raise LinkedInError("network", resp.status_code)
        etags.append(etag)
    await _rest_post(token, "/videos?action=finalizeUpload", {"finalizeUploadRequest": {
        "video": urn, "uploadToken": value.get("uploadToken") or "", "uploadedPartIds": etags}})
    return urn


# --------------------------------------------------------------------------- Publication

async def create_post(token: str, author: str, text: str, *, visibility: str = "PUBLIC",
                      content: Optional[dict] = None, hashtags: Optional[list[str]] = None) -> str:
    """Publie le post et rend son URN (en-tête x-restli-id). `text` est échappé ici (little text, `commentary`) ;
    `content` est celui de la Posts API ({"media": …} ou {"multiImage": …}). Texte trop long ou visibilité inconnue :
    ValueError. `network` ici (délai, réseau, 5xx, réponse sans URN) : LinkedIn a peut-être publié."""
    if len(text) > TEXT_MAX:
        raise ValueError(f"texte LinkedIn : {TEXT_MAX} caractères au plus")
    if visibility not in VISIBILITIES:
        raise ValueError("visibilité LinkedIn inconnue")
    body: dict = {
        "author": author,
        "commentary": commentary(text, hashtags),
        "visibility": visibility,
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    if content:
        body["content"] = content
    resp = await _rest_post(token, "/posts", body)
    urn = resp.headers.get("x-restli-id")
    if not urn:
        raise LinkedInError("network", resp.status_code)
    return urn


def media_content(urn: str, *, title: Optional[str] = None, alt_text: Optional[str] = None) -> dict:
    """Contenu d'un post à un média : image (alt_text), vidéo ou document (title, exigé par LinkedIn pour un
    document)."""
    media: dict = {"id": urn}
    if title:
        media["title"] = title
    if alt_text:
        media["altText"] = alt_text
    return {"media": media}


def multi_image_content(urns: list[str], alt_texts: Optional[list[Optional[str]]] = None) -> dict:
    if not CAROUSEL_MIN <= len(urns) <= CAROUSEL_MAX:
        raise ValueError(f"multiImage LinkedIn : {CAROUSEL_MIN} à {CAROUSEL_MAX} images")
    alts = alt_texts or []
    images = []
    for i, urn in enumerate(urns):
        image: dict = {"id": urn}
        if i < len(alts) and alts[i]:
            image["altText"] = alts[i]
        images.append(image)
    return {"multiImage": {"images": images}}


# --------------------------------------------------------------------------- Jetons stockés

def has_scope(acc: LinkedInAccount, scope: str) -> bool:
    return scope in (acc.scopes or "").replace(" ", ",").split(",")


def missing_scopes(acc: LinkedInAccount) -> list[str]:
    """Scopes demandés que ce profil n'a pas accordés : une reconnexion les ajoute."""
    return [s for s in SCOPES if not has_scope(acc, s)]


def can_publish(acc: LinkedInAccount) -> bool:
    return has_scope(acc, SCOPE_SHARE)


def apply_tokens(acc: LinkedInAccount, tok: dict, now: Optional[datetime] = None) -> None:
    """Jetons d'une réponse de /oauth/v2/accessToken, chiffrés. Un refresh token absent de la réponse garde
    l'ancien : LinkedIn ne le renvoie pas toujours au rafraîchissement."""
    now = now or utcnow()
    acc.access_token_enc = encrypt_secret(tok["access_token"])
    ttl = int(tok.get("expires_in") or ACCESS_TOKEN_TTL.total_seconds())
    acc.access_token_expires_at = now + timedelta(seconds=ttl)
    if tok.get("refresh_token"):
        acc.refresh_token_enc = encrypt_secret(tok["refresh_token"])
        refresh_ttl = tok.get("refresh_token_expires_in")
        acc.refresh_token_expires_at = now + timedelta(seconds=int(refresh_ttl)) if refresh_ttl else None
    acc.needs_reconnect = False


def clear_tokens(acc: LinkedInAccount) -> None:
    acc.access_token_enc = None
    acc.access_token_expires_at = None
    acc.refresh_token_enc = None
    acc.refresh_token_expires_at = None


async def _reconnect(db: AsyncSession, acc: LinkedInAccount, reason: str) -> ReconnectRequired:
    acc.needs_reconnect = True
    await db.commit()
    return ReconnectRequired(reason)


async def valid_token(db: AsyncSession, acc: LinkedInAccount) -> str:
    """Jeton d'accès valable. Proche de l'expiration : rafraîchi si le profil a un refresh token encore valable (une
    panne passagère garde le jeton tant qu'il n'a pas expiré). Expiré sans refresh token, refresh refusé ou jeton
    illisible : « à reconnecter » (ReconnectRequired)."""
    if acc.revoked_at is not None:
        raise ReconnectRequired("profil déconnecté")
    token = decrypt_secret(acc.access_token_enc) if acc.access_token_enc else None
    if not token:
        raise await _reconnect(db, acc, "jeton illisible")
    now = utcnow()
    expires = acc.access_token_expires_at
    if expires is None or expires - REFRESH_MARGIN > now:
        return token
    refresh_token = decrypt_secret(acc.refresh_token_enc) if acc.refresh_token_enc else None
    refresh_alive = refresh_token and (acc.refresh_token_expires_at is None or acc.refresh_token_expires_at > now)
    if not refresh_alive:
        if expires <= now:
            raise await _reconnect(db, acc, "jeton expiré")
        return token
    try:
        tok = await refresh(refresh_token)
    except LinkedInError as e:
        if e.code == "refused":
            logger.warning("linkedin : rafraîchissement refusé pour le profil %s", acc.id)
            raise await _reconnect(db, acc, "refresh token refusé")
        if expires <= now:
            raise
        logger.info("linkedin : rafraîchissement du profil %s reporté (%s)", acc.id, e.code)
        return token
    apply_tokens(acc, tok, now)
    await db.commit()
    return tok["access_token"]
