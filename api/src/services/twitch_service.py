"""Client Twitch (OAuth et API Helix) et chaînes Twitch connectées à cm, pour Clip Maker.

Seuls https://id.twitch.tv (OAuth) et https://api.twitch.tv (Helix) sont appelés : adresses fixes, jamais lues dans
une requête ni dans une réponse (`_send` refuse tout autre hôte). Contrats Twitch (dev.twitch.tv/docs/authentication) :
- Autorisation : id.twitch.tv/oauth2/authorize, `redirect_uri` en correspondance exacte (TWITCH_REDIRECT_URI),
  `force_verify=true` pour que la personne choisisse son compte Twitch.
- Jetons : POST /oauth2/token (authorization_code, refresh_token). Le jeton d'accès vit quelques heures : rafraîchi à
  l'usage quand il expire ou que Helix répond 401, puis l'appel est refait une fois.
- Validation : Twitch exige un GET /oauth2/validate au moins une fois par heure pour chaque jeton gardé
  (`validate_due`, tick de cm_jobs, comptes ouverts seulement). 401 : jeton rafraîchi ; rafraîchissement refusé
  (400 « Invalid refresh token ») : chaîne « à reconnecter ». Tout autre 4xx de /oauth2/token vient de la
  configuration de l'app (client_secret, client_id, redirect_uri) : erreur `unavailable`, jetons gardés.
- Révocation : POST /oauth2/revoke, d'un jeton d'accès valide (rafraîchi d'abord s'il a expiré).
- Helix : Get Users, Get Clips, Get Clips Download, Get Videos, Get Streams (en-têtes Client-Id et Bearer).

Erreurs : `TwitchError.code` = `rate_limited` (429), `unavailable` (5xx, réseau, réponse illisible), `refused` (code
ou jeton refusé par l'OAuth), `unauthorized` (401 de Helix), `scope_missing` ; `ReconnectRequired` quand la chaîne doit
être reconnectée. Aucun jeton, code ni state n'est journalisé ni renvoyé ; dans les appels à Twitch, ils passent
dans le corps ou les en-têtes, jamais dans l'URL.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional
from urllib.parse import urlencode, urlsplit

import httpx
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.twitch import TwitchAccount
from src.models.user import User
from src.services.crypto import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

ID_BASE = "https://id.twitch.tv"
HELIX_BASE = "https://api.twitch.tv/helix"
ALLOWED_HOSTS = frozenset({"id.twitch.tv", "api.twitch.tv"})
SCOPE_CLIPS = "channel:manage:clips"
SCOPES = (SCOPE_CLIPS,)
HTTP_TIMEOUT_S = 20.0
# Validation horaire : une chaîne lente ne doit pas retenir la boucle des tâches planifiées.
VALIDATE_TIMEOUT_S = 5.0
REFRESH_MARGIN = timedelta(minutes=5)
VALIDATE_EVERY = timedelta(hours=1)
VALIDATE_BATCH = 50
CLIP_DOWNLOADS_MAX = 10
PROFILE_IMAGE_URL_MAX = 1024
CODE_REFUSED_MESSAGE = "invalid authorization code"
REFRESH_REFUSED_MESSAGE = "invalid refresh token"

# Les tests y posent un httpx.MockTransport.
_transport: Optional[httpx.AsyncBaseTransport] = None
# Appelés avec l'id d'une chaîne qui vient d'être déconnectée : une feature qui garde des fichiers de la chaîne les
# efface ici, sans que ce module ne l'importe.
_disconnect_hooks: list[Callable[[int], None]] = []


class TwitchError(Exception):
    def __init__(self, code: str, status: int = 0):
        super().__init__(code)
        self.code = code
        self.status = status


class ReconnectRequired(Exception):
    """La chaîne doit être reconnectée : jeton refusé par Twitch ou illisible."""


def is_enabled() -> bool:
    return bool(settings.TWITCH_CLIENT_ID and settings.TWITCH_CLIENT_SECRET)


def authorize_url(state: str) -> str:
    params = {
        "client_id": settings.TWITCH_CLIENT_ID,
        "redirect_uri": settings.TWITCH_REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "force_verify": "true",
        "state": state,
    }
    return f"{ID_BASE}/oauth2/authorize?{urlencode(params)}"


async def _send(method: str, url: str, *, timeout: float = HTTP_TIMEOUT_S, **kw: Any) -> httpx.Response:
    u = urlsplit(url)
    if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS or u.port is not None or u.username:
        raise ValueError("hôte Twitch non autorisé")
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=_transport, follow_redirects=False) as c:
            resp = await c.request(method, url, **kw)
    except httpx.TransportError as e:
        raise TwitchError("unavailable") from e
    if resp.status_code == 429:
        raise TwitchError("rate_limited", 429)
    if resp.status_code >= 500:
        raise TwitchError("unavailable", resp.status_code)
    return resp


def _json(resp: httpx.Response) -> dict:
    try:
        body = resp.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise TwitchError("unavailable", resp.status_code)
    return body


# --------------------------------------------------------------------------- OAuth

def _message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return ""
    message = body.get("message") if isinstance(body, dict) else None
    return message.strip() if isinstance(message, str) else ""


async def _token(data: dict, refused_message: str, timeout: float = HTTP_TIMEOUT_S) -> dict:
    """`refused` seulement sur le 400 qui refuse le code ou le jeton de la personne (`refused_message`) ; tout autre
    4xx est une erreur de configuration de l'app, qu'une reconnexion ne réparerait pas."""
    sent = {"client_id": settings.TWITCH_CLIENT_ID, "client_secret": settings.TWITCH_CLIENT_SECRET, **data}
    resp = await _send("POST", f"{ID_BASE}/oauth2/token", data=sent, timeout=timeout)
    if 400 <= resp.status_code < 500:
        message = _message(resp)
        if resp.status_code == 400 and message.lower() == refused_message:
            raise TwitchError("refused", 400)
        if any(isinstance(v, str) and v and v in message for v in sent.values()):
            message = "?"
        logger.error("twitch : /oauth2/token refusé par Twitch (%s, %s) : configuration de l'app à vérifier",
                     resp.status_code, message[:120])
        raise TwitchError("unavailable", resp.status_code)
    body = _json(resp)
    if resp.status_code >= 300 or not body.get("access_token"):
        raise TwitchError("unavailable", resp.status_code)
    return body


async def exchange_code(code: str) -> dict:
    """{access_token, refresh_token, expires_in, scope: [...]}."""
    return await _token({"grant_type": "authorization_code", "code": code,
                         "redirect_uri": settings.TWITCH_REDIRECT_URI}, CODE_REFUSED_MESSAGE)


async def refresh(refresh_token: str, timeout: float = HTTP_TIMEOUT_S) -> dict:
    return await _token({"grant_type": "refresh_token", "refresh_token": refresh_token}, REFRESH_REFUSED_MESSAGE,
                        timeout)


async def validate(access_token: str, timeout: float = HTTP_TIMEOUT_S) -> Optional[dict]:
    """{client_id, login, user_id, scopes, expires_in}, ou None si Twitch ne reconnaît plus le jeton."""
    resp = await _send("GET", f"{ID_BASE}/oauth2/validate", headers={"Authorization": f"OAuth {access_token}"},
                       timeout=timeout)
    if resp.status_code in (400, 401, 403):
        return None
    if resp.status_code >= 300:
        raise TwitchError("unavailable", resp.status_code)
    return _json(resp)


async def revoke(access_token: str) -> None:
    resp = await _send("POST", f"{ID_BASE}/oauth2/revoke",
                       data={"client_id": settings.TWITCH_CLIENT_ID, "token": access_token})
    if resp.status_code >= 300:
        raise TwitchError("refused", resp.status_code)


def granted_scopes(tok: dict) -> list[str]:
    raw = tok.get("scope") or tok.get("scopes") or []
    return raw.split() if isinstance(raw, str) else [str(s) for s in raw]


# --------------------------------------------------------------------------- Helix

async def _helix(token: str, path: str, params: Optional[dict] = None) -> dict:
    resp = await _send("GET", f"{HELIX_BASE}{path}", params={k: v for k, v in (params or {}).items() if v is not None},
                       headers={"Authorization": f"Bearer {token}", "Client-Id": settings.TWITCH_CLIENT_ID or ""})
    if resp.status_code == 401:
        raise TwitchError("unauthorized", 401)
    if resp.status_code >= 300:
        raise TwitchError("unavailable", resp.status_code)
    return _json(resp)


async def current_user(token: str) -> dict:
    """Get Users sans paramètre : la personne du jeton."""
    data = (await _helix(token, "/users")).get("data") or []
    if not data or not isinstance(data[0], dict) or not data[0].get("id"):
        raise TwitchError("unavailable")
    return data[0]


async def mark_reconnect(db: AsyncSession, acc: TwitchAccount) -> None:
    acc.needs_reconnect = True
    acc.access_token_enc = None
    acc.refresh_token_enc = None
    acc.access_token_expires_at = None
    await db.commit()
    logger.info("twitch : chaîne %s à reconnecter", acc.id)


def _store_tokens(acc: TwitchAccount, tok: dict) -> None:
    acc.access_token_enc = encrypt_secret(tok["access_token"])
    if tok.get("refresh_token"):
        acc.refresh_token_enc = encrypt_secret(tok["refresh_token"])
    try:
        ttl = int(tok.get("expires_in") or 0)
    except (TypeError, ValueError):
        ttl = 0
    acc.access_token_expires_at = utcnow() + timedelta(seconds=ttl) if ttl > 0 else None
    scopes = granted_scopes(tok)
    if scopes:
        acc.scopes = " ".join(scopes)


async def _refresh_account(db: AsyncSession, acc: TwitchAccount, timeout: float = HTTP_TIMEOUT_S) -> str:
    refresh_token = decrypt_secret(acc.refresh_token_enc)
    if not refresh_token:
        await mark_reconnect(db, acc)
        raise ReconnectRequired()
    try:
        tok = await refresh(refresh_token, timeout)
    except TwitchError as e:
        if e.code != "refused":
            raise
        await mark_reconnect(db, acc)
        raise ReconnectRequired() from None
    _store_tokens(acc, tok)
    await db.commit()
    return tok["access_token"]


async def access_token(db: AsyncSession, acc: TwitchAccount) -> str:
    if acc.needs_reconnect:
        raise ReconnectRequired()
    token = decrypt_secret(acc.access_token_enc)
    expires = acc.access_token_expires_at
    if not token or (expires is not None and expires <= utcnow() + REFRESH_MARGIN):
        return await _refresh_account(db, acc)
    return token


async def call(db: AsyncSession, acc: TwitchAccount, path: str, params: Optional[dict] = None) -> dict:
    """Appel Helix au nom de la chaîne ; jeton refusé (401) : rafraîchi, puis l'appel est refait une fois. Un second
    401 n'efface les jetons que si /oauth2/validate ne reconnaît plus le jeton neuf : sinon le refus vient d'ailleurs
    (Client-Id, portée de l'appel) et une reconnexion n'y changerait rien."""
    token = await access_token(db, acc)
    try:
        return await _helix(token, path, params)
    except TwitchError as e:
        if e.code != "unauthorized":
            raise
    token = await _refresh_account(db, acc)
    try:
        return await _helix(token, path, params)
    except TwitchError as e:
        if e.code != "unauthorized":
            raise
    if await validate(token) is None:
        await mark_reconnect(db, acc)
        raise ReconnectRequired()
    logger.warning("twitch : Helix refuse un jeton valide (chaîne %s, %s)", acc.id, path)
    raise TwitchError("unavailable", 401)


def _rfc3339(value: Optional[datetime]) -> Optional[str]:
    """Date sans fuseau lue comme UTC (celles de cm le sont)."""
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


async def get_clips(db: AsyncSession, acc: TwitchAccount, *, first: int = 20, after: Optional[str] = None,
                    started_at: Optional[datetime] = None, ended_at: Optional[datetime] = None) -> dict:
    """Clips de la chaîne, faits par n'importe qui : {data, pagination: {cursor}}. Dates en RFC 3339."""
    return await call(db, acc, "/clips", {
        "broadcaster_id": acc.twitch_user_id, "first": first, "after": after,
        "started_at": _rfc3339(started_at), "ended_at": _rfc3339(ended_at)})


async def get_clip_downloads(db: AsyncSession, acc: TwitchAccount, clip_ids: list[str]) -> dict:
    """Liens de téléchargement de clips de la chaîne (10 au plus, portée channel:manage:clips) :
    {data: [{clip_id, landscape_download_url, portrait_download_url}]}."""
    if not 0 < len(clip_ids) <= CLIP_DOWNLOADS_MAX:
        raise ValueError(f"1 à {CLIP_DOWNLOADS_MAX} clips")
    return await call(db, acc, "/clips/downloads", {
        "editor_id": acc.twitch_user_id, "broadcaster_id": acc.twitch_user_id, "clip_id": list(clip_ids)})


async def get_videos(db: AsyncSession, acc: TwitchAccount, *, video_type: str = "archive", first: int = 20,
                     after: Optional[str] = None) -> dict:
    """Vidéos de la chaîne (`archive` : diffusions passées) : {data, pagination: {cursor}}."""
    return await call(db, acc, "/videos", {"user_id": acc.twitch_user_id, "type": video_type, "first": first,
                                           "after": after})


async def get_streams(db: AsyncSession, acc: TwitchAccount) -> dict:
    """Diffusion en cours de la chaîne : {data: []} hors direct."""
    return await call(db, acc, "/streams", {"user_id": acc.twitch_user_id})


# --------------------------------------------------------------------------- chaînes connectées

def account_out(acc: TwitchAccount) -> dict:
    return {
        "id": acc.id,
        "twitch_user_id": acc.twitch_user_id,
        "login": acc.login,
        "display_name": acc.display_name or acc.login,
        "profile_image_url": acc.profile_image_url,
        "broadcaster_type": acc.broadcaster_type or "",
        "scopes": (acc.scopes or "").split(),
        "status": "reconnect" if acc.needs_reconnect else "ok",
        "connected_at": acc.created_at.isoformat() if acc.created_at else None,
        "checked_at": acc.checked_at.isoformat() if acc.checked_at else None,
    }


async def _revoke_quietly(token: Optional[str], account_id: Optional[int]) -> None:
    if not token:
        return
    try:
        await revoke(token)
    except TwitchError as e:
        logger.warning("twitch : révocation chez Twitch impossible (chaîne %s, %s)", account_id, e.code)


async def revoke_remote(acc: TwitchAccount) -> None:
    """Accès de la chaîne retiré chez Twitch avant sa suppression (déconnexion, purge du compte), sans toucher la
    ligne. Twitch ne révoque qu'un jeton d'accès valide : expiré, il est d'abord rafraîchi. Ne lève jamais : un échec
    est journalisé."""
    if not is_enabled():
        return
    try:
        token = decrypt_secret(acc.access_token_enc)
        expires = acc.access_token_expires_at
        if not token or (expires is not None and expires <= utcnow()):
            refresh_token = decrypt_secret(acc.refresh_token_enc)
            token = (await refresh(refresh_token))["access_token"] if refresh_token else None
    except TwitchError as e:
        logger.warning("twitch : rafraîchissement avant révocation impossible (chaîne %s, %s)", acc.id, e.code)
        return
    await _revoke_quietly(token, acc.id)


def _profile_image(url: object) -> Optional[str]:
    if isinstance(url, str) and url.startswith("https://") and len(url) <= PROFILE_IMAGE_URL_MAX:
        return url
    return None


async def _find_account(db: AsyncSession, user_id: int, twitch_id: str) -> Optional[TwitchAccount]:
    return (await db.execute(select(TwitchAccount).where(TwitchAccount.owner_user_id == user_id,
                                                         TwitchAccount.twitch_user_id == twitch_id))).scalars().first()


def _fill(acc: TwitchAccount, profile: dict, tok: dict) -> None:
    twitch_id = acc.twitch_user_id
    acc.login = str(profile.get("login") or twitch_id)[:64]
    acc.display_name = str(profile.get("display_name") or "")[:128] or None
    acc.profile_image_url = _profile_image(profile.get("profile_image_url"))
    acc.broadcaster_type = str(profile.get("broadcaster_type") or "")[:16]
    _store_tokens(acc, tok)
    acc.needs_reconnect = False
    acc.checked_at = utcnow()


async def connect(db: AsyncSession, user_id: int, code: str) -> tuple[TwitchAccount, bool]:
    """Code d'autorisation -> chaîne connectée de la personne (même ligne à la reconnexion) : (chaîne, nouvelle).
    Sans la portée channel:manage:clips, le jeton est révoqué aussitôt et rien n'est gardé."""
    tok = await exchange_code(code)
    if SCOPE_CLIPS not in granted_scopes(tok):
        await _revoke_quietly(tok.get("access_token"), None)
        raise TwitchError("scope_missing")
    profile = await current_user(tok["access_token"])
    twitch_id = str(profile["id"])[:32]
    acc = await _find_account(db, user_id, twitch_id)
    created = acc is None
    if acc is None:
        acc = TwitchAccount(owner_user_id=user_id, twitch_user_id=twitch_id)
        db.add(acc)
    _fill(acc, profile, tok)
    try:
        await db.commit()
    except IntegrityError:
        # Deux échanges simultanés pour la même chaîne : l'autre a créé la ligne, celle-ci la met à jour.
        await db.rollback()
        acc = await _find_account(db, user_id, twitch_id)
        if acc is None:
            raise
        created = False
        _fill(acc, profile, tok)
        await db.commit()
    await db.refresh(acc)
    logger.info("twitch : chaîne %s %s pour la personne %s", acc.id, "connectée" if created else "reconnectée", user_id)
    return acc, created


async def list_accounts(db: AsyncSession, user_id: int) -> list[TwitchAccount]:
    return list((await db.execute(select(TwitchAccount).where(TwitchAccount.owner_user_id == user_id)
                                  .order_by(TwitchAccount.created_at, TwitchAccount.id))).scalars().all())


async def get_account(db: AsyncSession, user_id: int, account_id: int) -> Optional[TwitchAccount]:
    acc = await db.get(TwitchAccount, account_id)
    return acc if acc is not None and acc.owner_user_id == user_id else None


def on_disconnect(hook: Callable[[int], None]) -> None:
    if hook not in _disconnect_hooks:
        _disconnect_hooks.append(hook)


async def disconnect(db: AsyncSession, acc: TwitchAccount) -> None:
    """Jeton révoqué chez Twitch (un échec est journalisé et n'empêche rien), puis la chaîne est supprimée et les
    fonctions de `on_disconnect` appelées (un échec est journalisé)."""
    await revoke_remote(acc)
    account_id, user_id = acc.id, acc.owner_user_id
    await db.delete(acc)
    await db.commit()
    logger.info("twitch : chaîne %s déconnectée par la personne %s", account_id, user_id)
    for hook in _disconnect_hooks:
        try:
            hook(account_id)
        except Exception:
            logger.exception("twitch : nettoyage après la déconnexion de la chaîne %s", account_id)


async def _validate_one(db: AsyncSession, acc: TwitchAccount) -> None:
    token = decrypt_secret(acc.access_token_enc)
    info = await validate(token, VALIDATE_TIMEOUT_S) if token else None
    if info is None:
        info = await validate(await _refresh_account(db, acc, VALIDATE_TIMEOUT_S), VALIDATE_TIMEOUT_S)
        if info is None:
            await mark_reconnect(db, acc)
            return
    if info.get("scopes"):
        acc.scopes = " ".join(str(s) for s in info["scopes"])


async def validate_due(db: AsyncSession, now: Optional[datetime] = None) -> None:
    """Tick de cm_jobs : chaque chaîne active d'un compte ouvert dont la dernière validation date d'une heure ou plus
    est validée chez Twitch ; celles d'un compte fermé attendent sa purge. `checked_at` avance même si Twitch ne
    répond pas : jamais plus d'une tentative par heure et par chaîne."""
    if not is_enabled():
        return
    now = now or utcnow()
    rows = (await db.execute(
        select(TwitchAccount)
        .join(User, User.id == TwitchAccount.owner_user_id)
        .where(TwitchAccount.needs_reconnect.is_(False), User.is_active.is_(True),
               User.deletion_requested_at.is_(None),
               or_(TwitchAccount.checked_at.is_(None), TwitchAccount.checked_at <= now - VALIDATE_EVERY))
        .order_by(TwitchAccount.checked_at.asc().nulls_first(), TwitchAccount.id)
        .limit(VALIDATE_BATCH))).scalars().all()
    for acc in rows:
        acc.checked_at = now
        await db.commit()
        try:
            await _validate_one(db, acc)
            await db.commit()
        except ReconnectRequired:
            pass
        except TwitchError as e:
            logger.warning("twitch : validation de la chaîne %s impossible (%s)", acc.id, e.code)
