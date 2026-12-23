import asyncio
import hashlib
import hmac
import logging
from datetime import datetime, timedelta
from typing import Any, Optional
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.tiktok import TikTokAccount, TikTokPost
from src.services.crypto import decrypt_secret, encrypt_secret
from src.services.rate_limit import RateLimiter

post_limiter = RateLimiter("rl:tiktokpost:", 30, 86400)

MEDIA_EXT = {"video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm"}


def media_sig(post: TikTokPost) -> str:
    created = post.created_at.isoformat() if post.created_at else ""
    msg = f"tiktok-media:{post.id}:{created}".encode()
    return hmac.new(settings.JWT_SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:40]


def media_url(post: TikTokPost) -> str:
    """URL signée que TikTok télécharge (TIKTOK_PULL_BASE_URL/{id}/{sig}.{ext})."""
    base = settings.TIKTOK_PULL_BASE_URL.strip().rstrip("/")
    return f"{base}/{post.id}/{media_sig(post)}.{MEDIA_EXT.get(post.mime_type or '', 'mp4')}"


logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://www.tiktok.com/v2/auth/authorize/"
SCOPES = "user.info.basic,video.upload,video.publish"
USER_INFO_FIELDS = "open_id,avatar_url,display_name"
# Champs de user/info par autorisation (Display API).
SCOPE_PROFILE = "user.info.profile"
PROFILE_FIELDS = "username,bio_description,is_verified,profile_deep_link"

# Limites FILE_UPLOAD de la doc TikTok (unités « MB » décimales : les bornes
# retenues tiennent aussi en lecture MiB — chunk unique <= 64e6 < 64 Mio,
# chunk de 10e6 >= 5 Mio).
MB = 1000 * 1000
MIN_CHUNK = 5 * MB
MAX_CHUNK = 64 * MB
MAX_LAST_CHUNK = 128 * MB
MAX_CHUNK_COUNT = 1000
CHUNK_SIZE = 10 * MB            # au-delà de 64 MB ; dernier chunk < 20 MB
MAX_VIDEO_SIZE = 4 * 1000 * MB  # « Maximum of 4GB »
MAX_DURATION_SEC = 600          # 10 min max à l'init (le créateur peut avoir moins)
ALLOWED_MIME = {"video/mp4", "video/quicktime", "video/webm"}
TITLE_MAX = 2200                # post_info.title : 2200 runes UTF-16
# Photos (Content Posting API, Photo Post) : PULL_FROM_URL seulement, JPEG ou WebP, 1080p et 20 Mo au plus.
PHOTO_TITLE_MAX = 90
PHOTO_DESCRIPTION_MAX = 4000
PHOTO_MAX = 35
PHOTO_MAX_SIZE = 20 * MB
PHOTO_MIME = {"image/jpeg", "image/png", "image/webp"}      # PNG converti en JPEG avant l'envoi
PHOTO_BOX = (1080, 1920)        # « <= 1080p » : petit côté 1080, grand côté 1920 au plus

# Envoi d'un segment : réessais sur erreur passagère du serveur d'upload
# (5xx, 429, coupure réseau) ; un segment peut être renvoyé tel quel.
CHUNK_RETRY_DELAYS = (2, 5, 15)
_RETRYABLE_HTTP = {429, 500, 502, 503, 504}

# Marge avant expiration de l'access token pour rafraîchir à la volée.
REFRESH_MARGIN = timedelta(minutes=5)

# Transport httpx injectable (tests : httpx.MockTransport).
_transport: Optional[httpx.AsyncBaseTransport] = None


# Messages FR des codes d'erreur TikTok (init, status/fetch, creator_info).
ERROR_MESSAGES = {
    "access_token_invalid": "L'autorisation TikTok a expiré ou a été révoquée : reconnectez le compte.",
    "scope_not_authorized": "Ce compte n'a pas accordé les autorisations de publication : reconnectez-le en acceptant toutes les autorisations.",
    "spam_risk_too_many_posts": "Ce compte a atteint le nombre maximal de publications autorisées pour aujourd'hui. Réessayez plus tard.",
    "spam_risk_too_many_pending_share": "Trop de vidéos en attente dans la boîte de réception TikTok de ce compte (5 par 24 h). Publiez ou supprimez-les depuis l'app TikTok, puis réessayez.",
    "spam_risk_user_banned_from_posting": "Ce compte n'est pas autorisé à publier pour le moment.",
    "reached_active_user_cap": "La limite quotidienne d'utilisateurs de l'application est atteinte. Réessayez plus tard.",
    "unaudited_client_can_only_post_to_private_accounts": "Tant que l'application n'est pas validée par TikTok, la publication n'est possible que sur un compte privé.",
    "privacy_level_option_mismatch": "Ce niveau de confidentialité n'est pas proposé par TikTok pour ce compte.",
    "rate_limit_exceeded": "Trop de requêtes vers TikTok. Patientez une minute puis réessayez.",
    "invalid_param": "TikTok a refusé la demande (paramètre invalide).",
    "url_ownership_unverified": "TikTok a refusé l'adresse des fichiers : le domaine de Chapote n'est pas encore "
                                "vérifié chez TikTok.",
    "app_version_check_failed": "L'app TikTok du téléphone est trop ancienne pour recevoir des photos en brouillon : "
                                "mettez-la à jour, puis réessayez.",
    "photo_pull_failed": "TikTok n'a pas pu récupérer les photos.",
    "invalid_publish_id": "Publication introuvable chez TikTok.",
    "token_not_authorized_for_specified_publish_id": "Cette publication n'appartient pas à ce compte TikTok.",
    "internal_error": "Erreur temporaire chez TikTok. Réessayez plus tard.",
    # fail_reason (status/fetch)
    "file_format_check_failed": "Format vidéo refusé par TikTok.",
    "duration_check_failed": "Durée de la vidéo refusée par TikTok.",
    "frame_rate_check_failed": "Fréquence d'images refusée par TikTok.",
    "picture_size_check_failed": "Dimensions de la vidéo refusées par TikTok.",
    "internal": "Erreur temporaire chez TikTok. Réessayez la publication.",
    "video_pull_failed": "TikTok n'a pas pu récupérer la vidéo.",
    "publish_cancelled": "La publication a été annulée.",
    "auth_removed": "L'autorisation a été retirée pendant le traitement : reconnectez le compte.",
    "spam_risk_text": "La légende a été jugée indésirable par TikTok.",
    "spam_risk": "La publication a été jugée à risque par TikTok.",
    "upload_unavailable": "Le serveur d'envoi TikTok est momentanément indisponible. Réessayez dans quelques minutes.",
    "upload_network_error": "Connexion au serveur d'envoi TikTok interrompue. Réessayez dans quelques minutes.",
}

# Codes creator_info / init signifiant « ce créateur ne peut pas publier maintenant ».
CANNOT_POST = {"spam_risk_too_many_posts", "spam_risk_user_banned_from_posting",
               "reached_active_user_cap", "spam_risk_too_many_pending_share"}


class TikTokError(Exception):
    """Erreur renvoyée par TikTok (code machine + message + log_id)."""

    def __init__(self, code: str, message: str = "", log_id: str = "", http_status: int = 0):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.log_id = log_id
        self.http_status = http_status

    def describe(self) -> str:
        """Message FR pour l'utilisateur (code TikTok + log_id en référence)."""
        txt = ERROR_MESSAGES.get(self.code)
        if txt is None:
            txt = f"Erreur TikTok « {self.code} »"
            if self.message:
                txt += f" : {self.message}"
        if self.log_id:
            txt += f" (réf. {self.log_id})"
        return txt


def is_enabled() -> bool:
    return bool(settings.TIKTOK_CLIENT_KEY and settings.TIKTOK_CLIENT_SECRET)


def sandbox_enabled() -> bool:
    return bool(settings.TIKTOK_SANDBOX_CLIENT_KEY and settings.TIKTOK_SANDBOX_CLIENT_SECRET)


def _creds(sandbox: bool = False) -> tuple[str, str]:
    """(client_key, client_secret) de l'app de production, ou du Sandbox pour un compte connecté par lui."""
    if sandbox:
        return settings.TIKTOK_SANDBOX_CLIENT_KEY or "", settings.TIKTOK_SANDBOX_CLIENT_SECRET or ""
    return settings.TIKTOK_CLIENT_KEY or "", settings.TIKTOK_CLIENT_SECRET or ""


def pull_enabled() -> bool:
    return bool((settings.TIKTOK_PULL_BASE_URL or "").strip())


def max_upload_bytes() -> int:
    return min(settings.TIKTOK_MAX_UPLOAD_MB * 1024 * 1024, MAX_VIDEO_SIZE)


def _client(**kw) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=kw.pop("timeout", 30), transport=_transport, **kw)


def scopes(sandbox: bool = False) -> str:
    """Autorisations demandées : celles de publication + TIKTOK_EXTRA_SCOPES
    (statistiques, à poser seulement une fois validées par TikTok) ; Sandbox :
    + TIKTOK_SANDBOX_SCOPES."""
    out = SCOPES.split(",")
    extras = (settings.TIKTOK_EXTRA_SCOPES or "").split(",")
    if sandbox:
        extras += (settings.TIKTOK_SANDBOX_SCOPES or "").split(",")
    for extra in extras:
        extra = extra.strip()
        if extra and extra not in out:
            out.append(extra)
    return ",".join(out)


def redirect_uri(app: str = "chapote") -> str:
    """URI de retour. Depuis cm.chapote.fr : TIKTOK_CM_REDIRECT_URI si elle est déclarée chez la
    plateforme, sinon l'URI de chapote.fr (sa page de retour renvoie vers cm.chapote.fr)."""
    if app == "cm" and settings.TIKTOK_CM_REDIRECT_URI:
        return settings.TIKTOK_CM_REDIRECT_URI
    return settings.TIKTOK_REDIRECT_URI


def authorize_url(state: str, app: str = "chapote", sandbox: bool = False) -> str:
    params = {
        "client_key": _creds(sandbox)[0],
        "scope": scopes(sandbox),
        "response_type": "code",
        "redirect_uri": redirect_uri(app),
        "state": state,
        # Toujours afficher l'écran d'autorisation (utile pour connecter un 2e compte).
        "disable_auto_auth": "1",
    }
    return f"{AUTHORIZE_URL}?{urlencode(params)}"


# --------------------------------------------------------------------------
# Appels HTTP
# --------------------------------------------------------------------------

def _json(resp: httpx.Response) -> dict:
    # /v2/oauth/revoke/ répond 200 avec un corps VIDE en cas de succès.
    if resp.status_code < 400 and not resp.content.strip():
        return {}
    try:
        body = resp.json()
    except ValueError:
        raise TikTokError("invalid_response", f"Réponse non JSON (HTTP {resp.status_code})",
                          http_status=resp.status_code)
    return body if isinstance(body, dict) else {}


async def _oauth_post(path: str, form: dict, sandbox: bool = False) -> dict:
    key, secret = _creds(sandbox)
    form = {"client_key": key, "client_secret": secret, **form}
    async with _client() as c:
        resp = await c.post(f"{settings.TIKTOK_API_BASE}{path}", data=form,
                            headers={"Content-Type": "application/x-www-form-urlencoded"})
    body = _json(resp)
    if resp.status_code >= 400 or body.get("error"):
        err = body.get("error")
        if isinstance(err, dict):  # certaines réponses OAuth utilisent le format v2
            if err.get("code") in (None, "", "ok") and resp.status_code < 400:
                return body
            raise TikTokError(err.get("code") or "error", err.get("message") or "",
                              err.get("log_id") or "", resp.status_code)
        raise TikTokError(str(err or f"http_{resp.status_code}"),
                          body.get("error_description") or "", body.get("log_id") or "",
                          resp.status_code)
    return body


async def _api(method: str, path: str, access_token: str, *,
               json: Any = None, params: Optional[dict] = None) -> dict:
    headers = {"Authorization": f"Bearer {access_token}"}
    if json is not None:
        headers["Content-Type"] = "application/json; charset=UTF-8"
    async with _client() as c:
        resp = await c.request(method, f"{settings.TIKTOK_API_BASE}{path}",
                               headers=headers, json=json, params=params)
    body = _json(resp)
    err = body.get("error") or {}
    code = err.get("code") if isinstance(err, dict) else str(err)
    if resp.status_code >= 400 or (code and code != "ok"):
        raise TikTokError(code or f"http_{resp.status_code}",
                          (err.get("message") if isinstance(err, dict) else "") or "",
                          (err.get("log_id") if isinstance(err, dict) else "") or "",
                          resp.status_code)
    return body.get("data") or {}


async def exchange_code(code: str, app: str = "chapote", sandbox: bool = False) -> dict:
    return await _oauth_post("/v2/oauth/token/", {
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri(app),
    }, sandbox)


async def refresh_tokens(refresh_token: str, sandbox: bool = False) -> dict:
    return await _oauth_post("/v2/oauth/token/", {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }, sandbox)


async def revoke(access_token: str, sandbox: bool = False) -> None:
    await _oauth_post("/v2/oauth/revoke/", {"token": access_token}, sandbox)


async def user_info(access_token: str) -> dict:
    data = await _api("GET", "/v2/user/info/", access_token, params={"fields": USER_INFO_FIELDS})
    return data.get("user") or {}


async def creator_info(access_token: str) -> dict:
    return await _api("POST", "/v2/post/publish/creator_info/query/", access_token, json={})


def _source_info(video_size: int, pull_url: Optional[str] = None) -> dict:
    if pull_url:
        return {"source": "PULL_FROM_URL", "video_url": pull_url}
    chunk_size, total = chunk_plan(video_size)
    return {"source": "FILE_UPLOAD", "video_size": video_size,
            "chunk_size": chunk_size, "total_chunk_count": total}


def _check_init(data: dict, pull: bool = False) -> dict:
    if not data.get("publish_id") or (not pull and not data.get("upload_url")):
        raise TikTokError("invalid_response", "publish_id/upload_url absents de la réponse init")
    return data


async def init_direct_post(access_token: str, post_info: dict, video_size: int,
                           pull_url: Optional[str] = None) -> dict:
    """Direct Post (video.publish) : publie sur le profil après traitement.
    `pull_url` : TikTok télécharge la vidéo (PULL_FROM_URL), pas d'upload_url."""
    return _check_init(await _api("POST", "/v2/post/publish/video/init/", access_token, json={
        "post_info": post_info, "source_info": _source_info(video_size, pull_url),
    }), bool(pull_url))


async def init_inbox_upload(access_token: str, video_size: int, pull_url: Optional[str] = None) -> dict:
    """Brouillon (video.upload) : la vidéo arrive dans la boîte de réception
    TikTok du créateur, qui termine l'édition et publie depuis l'app."""
    return _check_init(await _api("POST", "/v2/post/publish/inbox/video/init/", access_token, json={
        "source_info": _source_info(video_size, pull_url),
    }), bool(pull_url))


async def init_photo_post(access_token: str, post_info: dict, photo_urls: list[str], cover_index: int = 0,
                          direct: bool = True, is_aigc: bool = False) -> dict:
    """Photo seule ou carrousel (PULL_FROM_URL : TikTok télécharge chaque image) ; `direct` False : brouillon dans la
    boîte de réception TikTok (video.upload)."""
    if not 1 <= len(photo_urls) <= PHOTO_MAX:
        raise ValueError(f"photos TikTok : 1 à {PHOTO_MAX}")
    body: dict = {
        "media_type": "PHOTO", "post_mode": "DIRECT_POST" if direct else "MEDIA_UPLOAD", "post_info": post_info,
        "source_info": {"source": "PULL_FROM_URL", "photo_images": photo_urls,
                        "photo_cover_index": min(max(0, int(cover_index)), len(photo_urls) - 1)},
    }
    if is_aigc:
        body["is_aigc"] = True
    return _check_init(await _api("POST", "/v2/post/publish/content/init/", access_token, json=body), True)


async def put_chunk(upload_url: str, content: bytes, start: int, end: int,
                    total_size: int, mime_type: str) -> int:
    headers = {
        "Content-Type": mime_type,
        "Content-Length": str(len(content)),
        "Content-Range": f"bytes {start}-{end}/{total_size}",
    }
    for attempt in range(len(CHUNK_RETRY_DELAYS) + 1):
        retry = attempt < len(CHUNK_RETRY_DELAYS)
        try:
            async with _client(timeout=300) as c:
                resp = await c.put(upload_url, content=content, headers=headers)
        except httpx.TransportError as e:
            if not retry:
                raise TikTokError("upload_network_error", "Connexion au serveur d'envoi TikTok interrompue") from e
            resp = None
        if resp is not None and resp.status_code in (200, 201, 206):
            return resp.status_code
        if resp is not None and (resp.status_code not in _RETRYABLE_HTTP or not retry):
            break
        logger.info("TikTok : segment %s-%s/%s à renvoyer (%s), essai %s",
                    start, end, total_size, resp.status_code if resp is not None else "réseau", attempt + 2)
        await asyncio.sleep(CHUNK_RETRY_DELAYS[attempt])
    try:
        body = resp.json()
        err = body.get("error") or {}
    except ValueError:
        err = {}
    if resp.status_code == 403 and not err:
        err = {"code": "upload_url_expired", "message": "Lien d'envoi TikTok expiré"}
    elif resp.status_code in _RETRYABLE_HTTP and not err.get("code"):
        err = {"code": "upload_unavailable"}
    raise TikTokError(err.get("code") or f"upload_http_{resp.status_code}",
                      err.get("message") or "Échec de l'envoi d'un segment vidéo",
                      err.get("log_id") or "", resp.status_code)


async def publish_status(access_token: str, publish_id: str) -> dict:
    return await _api("POST", "/v2/post/publish/status/fetch/", access_token,
                      json={"publish_id": publish_id})


# --------------------------------------------------------------------------
# Découpage en chunks
# --------------------------------------------------------------------------

def chunk_plan(video_size: int) -> tuple[int, int]:
    """(chunk_size, total_chunk_count) conformes aux règles FILE_UPLOAD."""
    if video_size <= 0 or video_size > MAX_VIDEO_SIZE:
        raise ValueError("Taille de vidéo invalide")
    # Jusqu'à 64 MB (et toujours sous 5 MB) : UN seul chunk de la taille du
    # fichier. Un chunk unique annoncé plus petit que la vidéo est refusé par
    # TikTok (« The chunk size is invalid »).
    if video_size <= MAX_CHUNK:
        return video_size, 1
    # Au-delà : chunks de 10 MB, floor() ; le dernier absorbe le reste
    # (< 2 x 10 MB), jamais de petit chunk final.
    return CHUNK_SIZE, video_size // CHUNK_SIZE


def chunk_range(index: int, chunk_size: int, total: int, video_size: int) -> tuple[int, int]:
    """Octets [start, end] (inclus) du chunk `index` ; le dernier prend le reste."""
    if index < 0 or index >= total:
        raise ValueError("Index de chunk hors limites")
    start = index * chunk_size
    end = video_size - 1 if index == total - 1 else start + chunk_size - 1
    return start, end


# --------------------------------------------------------------------------
# Jetons stockés
# --------------------------------------------------------------------------

def apply_tokens(account: TikTokAccount, tok: dict, now: Optional[datetime] = None) -> None:
    now = now or utcnow()
    account.access_token_enc = encrypt_secret(tok["access_token"])
    if tok.get("refresh_token"):
        account.refresh_token_enc = encrypt_secret(tok["refresh_token"])
    account.access_token_expires_at = now + timedelta(seconds=int(tok.get("expires_in") or 86400))
    if tok.get("refresh_expires_in"):
        account.refresh_token_expires_at = now + timedelta(seconds=int(tok["refresh_expires_in"]))
    if tok.get("scope"):
        account.scopes = tok["scope"]
    account.needs_reconnect = False


def clear_tokens(account: TikTokAccount) -> None:
    account.access_token_enc = None
    account.refresh_token_enc = None
    account.access_token_expires_at = None
    account.refresh_token_expires_at = None


class ReconnectRequired(Exception):
    """Le compte doit être reconnecté (refresh token expiré, révoqué ou illisible)."""


# Codes OAuth signifiant que le refresh token ne servira plus jamais.
_DEAD_REFRESH = {"invalid_grant", "invalid_request", "access_token_invalid"}


async def valid_access_token(db: AsyncSession, account: TikTokAccount, *,
                             force_refresh: bool = False,
                             margin: timedelta = REFRESH_MARGIN) -> str:
    """Access token valide, rafraîchi automatiquement via le refresh token.
    Un refresh impossible marque le compte « à reconnecter » (needs_reconnect)
    et lève ReconnectRequired."""
    if account.revoked_at is not None:
        raise ReconnectRequired("compte déconnecté")
    now = utcnow()

    def _fresh(acc: TikTokAccount) -> Optional[str]:
        if force_refresh or not acc.access_token_expires_at:
            return None
        if acc.access_token_expires_at - margin <= now:
            return None
        return decrypt_secret(acc.access_token_enc)

    token = _fresh(account)
    if token:
        return token

    # Verrou de ligne : deux requêtes simultanées ne rafraîchissent pas en double
    # (le refresh token peut tourner : le 2e refresh échouerait).
    locked = (await db.execute(
        select(TikTokAccount).where(TikTokAccount.id == account.id).with_for_update()
    )).scalar_one_or_none() or account
    if not force_refresh:
        token = _fresh(locked)
        if token:
            await db.commit()           # verrou rendu : la connexion n'est pas tenue pendant l'appel qui suit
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

    if locked.refresh_token_expires_at and locked.refresh_token_expires_at <= now:
        await _dead("refresh token expiré", erase=True)
    refresh = decrypt_secret(locked.refresh_token_enc)
    if not refresh:
        await _dead("refresh token absent ou illisible")
    try:
        tok = await refresh_tokens(refresh, bool(getattr(locked, "sandbox", False)))
    except TikTokError as e:
        if e.code in _DEAD_REFRESH:
            logger.info("TikTok : refresh refusé pour le compte %s (%s)", locked.id, e.code)
            await _dead(e.code, erase=True)
        raise
    apply_tokens(locked, tok, now)
    await db.commit()
    logger.info("TikTok : access token rafraîchi pour le compte %s", locked.id)
    return tok["access_token"]


# --------------------------------------------------------------------------
# Statistiques (cm.chapote.fr) : user.info.stats et video.list, demandés
# seulement si TIKTOK_EXTRA_SCOPES les contient (validation TikTok requise).
# --------------------------------------------------------------------------

SCOPE_STATS = "user.info.stats"
SCOPE_VIDEO_LIST = "video.list"
VIDEO_LIST_FIELDS = ("id,title,video_description,create_time,cover_image_url,share_url,"
                     "view_count,like_count,comment_count,share_count,duration")
VIDEO_LIST_PAGES = 3      # 3 x 20 vidéos les plus récentes
VIDEO_LIST_ALL_PAGES = 100  # relecture complète du compte : 2 000 vidéos au plus


def has_scope(account: TikTokAccount, scope: str) -> bool:
    return scope in set((account.scopes or "").split(","))


def missing_scopes(account: TikTokAccount) -> list[str]:
    """Permissions demandées maintenant par l'app et pas encore accordées par ce compte : une reconnexion les ajoute.
    Un compte du Sandbox a ses propres permissions : jamais rien à ajouter."""
    if getattr(account, "sandbox", False):
        return []
    return [s for s in scopes().split(",") if not has_scope(account, s)]


async def user_details(access_token: str, scopes: set[str]) -> dict:
    """user/info avec les champs permis par les autorisations du compte (profil, statistiques)."""
    fields = [USER_INFO_FIELDS]
    if SCOPE_PROFILE in scopes:
        fields.append(PROFILE_FIELDS)
    if SCOPE_STATS in scopes:
        fields.append("follower_count,following_count,likes_count,video_count")
    data = await _api("GET", "/v2/user/info/", access_token, params={"fields": ",".join(fields)})
    return data.get("user") or {}


async def user_stats(access_token: str) -> dict:
    """{follower_count, following_count, likes_count, video_count} (user.info.stats)."""
    data = await _api("GET", "/v2/user/info/", access_token,
                      params={"fields": "open_id,follower_count,following_count,likes_count,video_count"})
    return data.get("user") or {}


async def list_videos(access_token: str, pages: int = VIDEO_LIST_PAGES) -> list[dict]:
    """Vidéos publiques les plus récentes du compte avec leurs chiffres (video.list), `pages` pages de 20."""
    out: list[dict] = []
    cursor = None
    for _ in range(pages):
        body: dict = {"max_count": 20}
        if cursor is not None:
            body["cursor"] = cursor
        data = await _api("POST", "/v2/video/list/", access_token, json=body,
                          params={"fields": VIDEO_LIST_FIELDS})
        out.extend(v for v in (data.get("videos") or []) if isinstance(v, dict))
        if not data.get("has_more"):
            break
        cursor = data.get("cursor")
    return out
