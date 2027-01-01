"""API de l'app Ghost Hands (Android, iOS) : connexion par le navigateur (PKCE), avec Google ou avec Apple, et jeton
d'appareil, catalogue des partitions jouables, notes, droit Pro (abonnement Google Play ou App Store, ou abonnement de
music.chapote.fr déjà actif), changement du mot de passe."""
import base64
import hashlib
import hmac
import html
import json
import logging
import re
import secrets
import uuid
from datetime import timedelta
from typing import Literal, Optional
from urllib.parse import urlencode

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import (
    _encode, account_fingerprint, create_twofa_challenge_token, get_current_user, get_optional_user, hash_password,
    require_verified_session, session_has_mfa, user_has_2fa, verify_password,
)
from src.core.time import utcnow
from src.models.music import (
    SUBMISSION_DECLINED,
    SUBMISSION_PENDING,
    SUBMISSION_SELECTED,
    MusicAppDevice,
    MusicAppPurchase,
    MusicComposition,
    MusicCompositionSubmission,
    MusicSheet,
)
from src.models.user import User
from src.ghosthands.ads import service as ads
from src.ghosthands.backdrops import service as backdrops
from src.ghosthands.billing import app_store, offers
from src.ghosthands.core.auth import (
    SCOPE, app_session, app_user, entitlement, is_player_product, refuse_blocked, require_app_user, touch,
)
from src.ghosthands.core import gifts
from src.ghosthands.catalog import access, service as catalog_extra, today
from src.ghosthands.feed import service as feed_service
from src.ghosthands.catalog.difficulty import adjusted, composition_level
from src.ghosthands.images import service as images
from src.ghosthands.imports import service as imports
from src.ghosthands.members import service as members
from src.ghosthands.notify.service import notify, plan_changed
from src.ghosthands.quotas import service as quotas
from src.ghosthands.social.moderation.sanctions import moderated
from src.ghosthands.social.posts import service as posts
from src.models.apple_identity import AppleIdentity
from src.models.user import UserRegister
from src.services import account_deletion, apple_oauth, auth_sessions, cm_provisional, google_play, memberships, signup_guard
from src.services import music_app_codes as codes
from src.services.auth_service import AuthenticationError, authenticate
from src.services.org_service import consume_invitations
from src.services.rate_limit import auth_limiter, login_account_limiter, password_reset_email_limiter
from src.services.apple_accounts import AppleAuthPayload, apple_account, verified_apple_claims
from src.services.google_accounts import GoogleAuthPayload, google_account, verified_google_claims
from src.services import music_compositions as mc
from src.services import twofa_login as tl
from src.services import music_service as ms
from src.services.music_app_connect import APPLE_JS, APPLE_LOGO, CONNECT_JS, GSI, page
from src.services.background import spawn_background
from src.services.rate_limit import RateLimiter, SingleUseTokens
from src.services.user_apps import client_ip, record_app

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/music/app", tags=["music-app"])

CODE_SCOPE = "music_app_code"
CODE_TTL = timedelta(minutes=3)
ACCESS_TTL = timedelta(hours=1)
IDLE_LIMIT = timedelta(days=60)
_TAIL = r"://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]{1,300}$"
REDIRECT_RE = re.compile(r"^ghosthands" + _TAIL)
DEV_REDIRECT_RE = re.compile(r"^(exp|exps)" + _TAIL)
CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")

code_store = SingleUseTokens("rl:ghcode:", int(CODE_TTL.total_seconds()))
connect_limiter = RateLimiter("rl:ghconnect:", 30, 3600)
token_limiter = RateLimiter("rl:ghtoken:", 60, 3600)
billing_limiter = RateLimiter("rl:ghbilling:", 30, 3600)
account_limiter = RateLimiter("rl:ghaccount:", 10, 900)
PASSWORD_MIN_LENGTH = 8


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def _access_token(user_id: int, device_id: int) -> str:
    return _encode({"sub": str(user_id), "scope": SCOPE, "did": device_id}, ACCESS_TTL)


def _user_out(user: User) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name, "password_login": user.auth_source == "local"}


def _by_token(h: str):
    return select(MusicAppDevice).where(or_(MusicAppDevice.token_hash == h, MusicAppDevice.prev_token_hash == h))


async def _device_by_token(db: AsyncSession, token: str) -> MusicAppDevice:
    """Appareil du jeton : le jeton courant, ou celui qui l'a précédé tant que le courant n'a pas servi à son tour (réponse
    perdue, téléphone mis en veille)."""
    gone = HTTPException(status.HTTP_401_UNAUTHORIZED, "device_signed_out")
    if not token or len(token) > 200:
        raise gone
    dev = (await db.execute(_by_token(_hash(token)))).scalar_one_or_none()
    if dev is None or dev.revoked_at is not None:
        raise gone
    if dev.last_used_at is not None and utcnow() - dev.last_used_at > IDLE_LIMIT:
        dev.revoked_at = utcnow()
        await db.commit()
        raise gone
    return dev


# --------------------------------------------------------------------------
# Connexion
# --------------------------------------------------------------------------

def _check_connect(redirect_uri: str, challenge: str, state: str) -> None:
    redirect_ok = REDIRECT_RE.fullmatch(redirect_uri or "") or (
        not settings.is_production and DEV_REDIRECT_RE.fullmatch(redirect_uri or ""))
    if not redirect_ok or not CHALLENGE_RE.fullmatch(challenge or "") or len(state or "") > 200:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid sign-in link: start again from the app.")


@router.get("/connect.js")
async def connect_js():
    return Response(CONNECT_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/connect")
async def connect_page(request: Request, redirect_uri: str = "", challenge: str = "", state: str = "",
                       db: AsyncSession = Depends(get_db)):
    _check_connect(redirect_uri, challenge, state)
    user = await get_optional_user(request, db)
    here = html.escape(str(request.url))
    if user is None:
        site = html.escape(settings.MUSIC_URL.rstrip("/") + "/account")
        client = settings.GOOGLE_CLIENT_ID
        apple_id = apple_oauth.public_config()["apple_web_client_id"]
        sso = (f'<div id="g" data-client="{html.escape(client)}" style="display:flex;justify-content:center;min-height:44px"></div>'
               if client else "")
        if apple_id:
            back = html.escape(settings.MUSIC_URL.rstrip("/") + apple_oauth.MUSIC_REDIRECT_PATH)
            sso += (f'<button id="a" class="btn" type="button" data-client="{html.escape(apple_id)}" data-redirect="{back}" '
                    'style="background:#000;color:#fff;gap:8px">' + APPLE_LOGO + 'Continue with Apple</button>')
        if sso:
            sso += ('<form id="f" hidden><p>Two-factor code</p>'
                    '<input name="code" inputmode="numeric" autocomplete="one-time-code" aria-label="Code" '
                    'style="font:inherit;width:100%;box-sizing:border-box;min-height:48px;border-radius:12px;border:1px solid var(--line);padding:0 12px;margin:8px 0">'
                    '<button class="btn" type="submit">Confirm</button></form>'
                    '<p id="m" role="status"></p>'
                    + (f'<script src="{GSI}client" async></script>' if client else "")
                    + (f'<script src="{APPLE_JS}" async></script>' if apple_id else "")
                    + '<script src="connect.js"></script>')
        return page(
            "<h1>Sign in</h1><p>Sign in with your Chapote account (the one of music.chapote.fr) to link the app.</p>"
            + sso
            + f'<a class="btn sec" href="{site}">Email and password on music.chapote.fr</a>'
            + f'<a class="btn sec" href="{here}">I am signed in, continue</a>',
            google=bool(client), apple=bool(apple_id))
    fields = "".join(f'<input type="hidden" name="{k}" value="{html.escape(v)}">'
                     for k, v in (("redirect_uri", redirect_uri), ("challenge", challenge), ("state", state)))
    return page(
        "<h1>Link the Ghost Hands app</h1>"
        f'<div class="card"><p>Account</p><strong>{html.escape(user.email or user.name or "")}</strong></div>'
        "<p>The app will see your account and your Ghost Hands subscription. You can sign it out at any time.</p>"
        "<p><strong>Only allow it if you just started signing in from the Ghost Hands app, on your phone.</strong></p>"
        f'<form method="post" action="connect">{fields}<button class="btn" type="submit">Allow</button></form>')


@router.post("/connect")
async def connect_confirm(request: Request, redirect_uri: str = Form(""), challenge: str = Form(""),
                          state: str = Form(""), db: AsyncSession = Depends(get_db)):
    _check_connect(redirect_uri, challenge, state)
    user = await get_current_user(request, db)
    await require_verified_session(request, db, user)
    if not await connect_limiter.check(f"u:{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again in an hour.")
    code = _encode({"sub": str(user.id), "scope": CODE_SCOPE, "ch": challenge, "jti": uuid.uuid4().hex,
                    "mfa": session_has_mfa(request)}, CODE_TTL)
    sep = "&" if "?" in redirect_uri else "?"
    back = html.escape(redirect_uri + sep + urlencode({"code": code, "state": state}))
    return page(
        "<h1>Done</h1><p>Back to the app…</p>"
        f'<a class="btn" href="{back}">Open the app</a>',
        head=f'<meta http-equiv="refresh" content="0;url={back}">')


class TokenIn(BaseModel):
    code: str = Field(..., max_length=2000)
    verifier: str = Field(..., min_length=43, max_length=128)
    platform: Optional[str] = Field(None, max_length=20)


@router.post("/token")
async def token(body: TokenIn, request: Request, db: AsyncSession = Depends(get_db)):
    if not await token_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again later.")
    invalid = HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired sign-in code: start again.")
    try:
        claims = jwt.decode(body.code, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        raise invalid
    if claims.get("scope") != CODE_SCOPE or not claims.get("jti"):
        raise invalid
    if not secrets.compare_digest(_s256(body.verifier), str(claims.get("ch", ""))):
        raise invalid
    if not await code_store.claim(claims["jti"]):
        raise invalid
    user = await db.get(User, int(claims["sub"]))
    if user is None or not user.is_active:
        raise invalid
    return await _open_device(db, user, body.platform, mfa=claims.get("mfa") is True)


async def _open_device(db: AsyncSession, user: User, platform: Optional[str], mfa: bool = False) -> dict:
    """Toute connexion de l'app fait du compte un membre de music (liste des membres de l'admin)."""
    await refuse_blocked(db, user.id)
    await record_app(db, user, "music")
    refresh = secrets.token_urlsafe(48)
    await gifts.welcome_to_app(db, user)
    dev = MusicAppDevice(user_id=user.id, token_hash=_hash(refresh),
                         platform=platform if platform in ("android", "ios") else None, mfa_at=utcnow() if mfa else None)
    db.add(dev)
    await db.commit()
    return {"refresh_token": refresh, "access_token": _access_token(user.id, dev.id),
            "expires_in": int(ACCESS_TTL.total_seconds()), "user": _user_out(user)}


async def _open_or_challenge(db: AsyncSession, user: User, platform: Optional[str]):
    """Session de l'appareil, ou 403 `two_factor_required` pour un compte à second facteur : avec un challenge à
    usage unique et les méthodes que l'app sait demander (POST /2fa) pour un compte à TOTP, sans challenge pour un
    compte protégé seulement par clé d'accès, que seule la page de connexion sait vérifier."""
    if user.totp_enabled:
        return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={
            "detail": "two_factor_required", "challenge": create_twofa_challenge_token(user.id),
            "methods": ["totp", "recovery"]})
    if await user_has_2fa(db, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "two_factor_required")
    return await _open_device(db, user, platform)


class TwoFactorIn(BaseModel):
    challenge: str = Field(..., max_length=2000)
    code: str = Field(..., max_length=40)
    kind: Literal["totp", "recovery"] = "totp"
    platform: Optional[str] = Field(None, max_length=20)


@router.post("/2fa")
async def two_factor(body: TwoFactorIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Second facteur d'une connexion de l'app : code TOTP ou de secours sur le challenge reçu, puis session de
    l'appareil. Mêmes barrières que le site (limite par IP, challenge à usage unique, échecs limités)."""
    try:
        user = await tl.login_with_code(db, request, body.challenge, body.code, body.kind)
    except HTTPException as e:
        if e.status_code != status.HTTP_401_UNAUTHORIZED:
            raise
        wrong = e.detail in (tl.WRONG_CODE, tl.WRONG_RECOVERY_CODE)
        raise HTTPException(status.HTTP_400_BAD_REQUEST if wrong else status.HTTP_401_UNAUTHORIZED,
                            "wrong_code" if wrong else "challenge_expired")
    return await _open_device(db, user, body.platform, mfa=True)


class AppleIn(AppleAuthPayload):
    platform: Optional[str] = Field(None, max_length=20)


@router.post("/apple")
async def apple_sign_in(body: AppleIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Connexion avec Apple native (iOS) : le jeton d'identité ouvre la session de l'appareil, après le second facteur
    pour un compte qui en a un (voir _open_or_challenge)."""
    if not await token_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again later.")
    claims = await verified_apple_claims(body, [settings.GHOSTHANDS_IOS_BUNDLE])
    user, created = await apple_account(db, request, body, claims)
    await record_app(db, user, "music", signup=created)
    await db.commit()
    return await _open_or_challenge(db, user, body.platform)


class GoogleIn(GoogleAuthPayload):
    platform: Optional[str] = Field(None, max_length=20)


@router.post("/google")
async def google_sign_in(body: GoogleIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Connexion Google native : le jeton d'identité, émis pour le Client ID web du site, ouvre la session de
    l'appareil, après le second facteur pour un compte qui en a un (voir _open_or_challenge)."""
    if not await token_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again later.")
    claims = await verified_google_claims(body.credential)
    user, created = await google_account(db, request, body, claims)
    await record_app(db, user, "music", signup=created)
    await db.commit()
    return await _open_or_challenge(db, user, body.platform)


async def _check_ip(request: Request) -> None:
    if not await auth_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again in a few minutes.")


def _check_new_password(password: str) -> None:
    if len(password) < PASSWORD_MIN_LENGTH:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"At least {PASSWORD_MIN_LENGTH} characters.")


def _send_code(to: str, subject: str, intro: str, code: str) -> None:
    _notify(to, subject, f"Hello,\n\n{intro}\n\n{code}\n\nThis code expires in "
                         f"{int(codes.CODE_TTL.total_seconds() // 60)} minutes. Not you? Ignore this e-mail.")


class LoginIn(BaseModel):
    email: str = Field(..., max_length=320)
    password: str = Field(..., max_length=200)
    platform: Optional[str] = Field(None, max_length=20)


@router.post("/login")
async def email_login(body: LoginIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Connexion par e-mail et mot de passe, avec les barrières du site (limite par IP, tentatives par compte rendues
    si le mot de passe est juste), puis le second facteur s'il y en a un. Adresse jamais prouvée : 403
    `email_unverified` avec le jeton d'un code envoyé par e-mail, à rendre à POST /signup/verify."""
    await _check_ip(request)
    email = body.email.lower().strip()
    slot = await login_account_limiter.take(email)
    if slot is None:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again in a few minutes.")
    try:
        user = await authenticate(db, email, body.password)
    except AuthenticationError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "wrong_credentials")
    await login_account_limiter.give_back(email, slot)
    if user.auth_source != "local" or await cm_provisional.is_provisional(db, user.id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "wrong_credentials")
    if not user.email_verified and user.created_at >= settings.GHOSTHANDS_PROVEN_EMAIL_FROM:
        return JSONResponse(status_code=status.HTTP_403_FORBIDDEN,
                            content={"detail": "email_unverified", "token": await _resend_signup_code(email, user)})
    return await _open_or_challenge(db, user, body.platform)


class SignupIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(..., max_length=200)
    website: Optional[str] = Field(None, max_length=200)
    elapsed_ms: Optional[float] = Field(None, ge=0, allow_inf_nan=False)


@router.post("/signup")
async def signup(body: SignupIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Création d'un compte par e-mail : compte actif comme sur le site, adresse prouvée par le code à 6 chiffres
    envoyé par e-mail (POST /signup/verify), qui ouvre la session de l'appareil."""
    await _check_ip(request)
    guard = await signup_guard.evaluate(
        UserRegister(email=body.email, password=body.password, name=body.name, website=body.website,
                     elapsed_ms=body.elapsed_ms), "music", client_ip(request))
    if guard.rejected:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "signup_rejected")
    email = body.email.lower().strip()
    name = body.name.strip()
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Name required.")
    _check_new_password(body.password)
    if (await db.execute(select(User.id).where(User.email == email))).scalar_one_or_none() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "email_taken")
    user = User(email=email, hashed_password=hash_password(body.password), name=name)
    db.add(user)
    await db.flush()
    await record_app(db, user, "music", signup=True)
    await db.commit()
    return {"token": _signup_code(user)}


def _signup_code(user: User) -> str:
    token, code = codes.issue(user.email, "signup", _account_fp(user))
    _send_code(user.email, f"{code} is your Ghost Hands code", "Here is the code to confirm your Ghost Hands account:",
               code)
    return token


def _account_fp(user: User) -> str:
    return account_fingerprint(f"{user.id}:{user.hashed_password}")


async def _user_for_code(db: AsyncSession, claims: dict) -> User:
    user = (await db.execute(select(User).where(User.email == claims["sub"]))).scalar_one_or_none()
    if (user is None or not user.is_active or user.auth_source != "local"
            or claims.get("fp") != _account_fp(user)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "code_expired")
    return user


async def _resend_signup_code(email: str, user: Optional[User]) -> str:
    if (user is not None and user.is_active and user.auth_source == "local" and not user.email_verified
            and await password_reset_email_limiter.check(email)):
        return _signup_code(user)
    return codes.issue(email, "signup")[0]


class ResendIn(BaseModel):
    email: str = Field(..., max_length=320)


@router.post("/signup/resend")
async def signup_resend(body: ResendIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Nouveau code de confirmation, réponse identique quelle que soit l'adresse : le code ne part que vers un compte
    local actif pas encore confirmé, sous le plafond d'envois par adresse."""
    await _check_ip(request)
    email = body.email.lower().strip()
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    return {"token": await _resend_signup_code(email, user)}


class EmailCodeIn(BaseModel):
    token: str = Field(..., max_length=2000)
    code: str = Field(..., max_length=20)
    platform: Optional[str] = Field(None, max_length=20)


@router.post("/signup/verify")
async def signup_verify(body: EmailCodeIn, request: Request, db: AsyncSession = Depends(get_db)):
    await _check_ip(request)
    user = await _user_for_code(db, await codes.check(body.token, body.code, "signup"))
    if not user.email_verified:
        user.email_verified = True
        await consume_invitations(db, user)
        await db.commit()
    return await _open_or_challenge(db, user, body.platform)


class ForgotIn(BaseModel):
    email: str = Field(..., max_length=320)


@router.post("/password/forgot")
async def forgot_password(body: ForgotIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Réponse identique que l'adresse ait un compte à mot de passe ou non : un jeton, et le code par e-mail
    seulement quand un envoi est dû (compte local actif, plafond d'envois par adresse)."""
    await _check_ip(request)
    email = body.email.lower().strip()
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if (user is not None and user.is_active and user.auth_source == "local"
            and not await cm_provisional.is_provisional(db, user.id)
            and await password_reset_email_limiter.check(email)):
        token, code = codes.issue(email, "reset", _account_fp(user))
        _send_code(email, f"{code} is your Ghost Hands code",
                   "Here is the code to choose a new Ghost Hands password:", code)
        return {"token": token}
    return {"token": codes.issue(email, "reset")[0]}


class ResetIn(EmailCodeIn):
    new_password: str = Field(..., max_length=200)


@router.post("/password/reset")
async def reset_password(body: ResetIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Nouveau mot de passe après le code : les autres appareils et navigateurs sont déconnectés, puis la connexion
    de cet appareil (avec le second facteur s'il y en a un)."""
    await _check_ip(request)
    _check_new_password(body.new_password)
    user = await _user_for_code(db, await codes.check(body.token, body.code, "reset"))
    if await cm_provisional.is_provisional(db, user.id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "code_expired")
    user.hashed_password = hash_password(body.new_password)
    user.email_verified = True
    await auth_sessions.revoke_api_grants(db, user.id)
    await auth_sessions.revoke_others(db, user.id, None)
    await db.commit()
    _notify(user.email, "Your Ghost Hands password was changed",
            "Hello,\n\nThe password of your Ghost Hands account was just reset from the app. Your other devices "
            "were signed out.\n\nNot you? Write to contact@chapote.fr.")
    return await _open_or_challenge(db, user, body.platform)


class RefreshIn(BaseModel):
    refresh_token: str = Field(..., max_length=200)
    rotate: bool = False


@router.post("/refresh")
async def refresh(body: RefreshIn, request: Request, db: AsyncSession = Depends(get_db)):
    if not await token_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again later.")
    dev = await _device_by_token(db, body.refresh_token)
    user = await db.get(User, dev.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "device_signed_out")
    await refuse_blocked(db, user.id, status.HTTP_401_UNAUTHORIZED)
    touch(dev, request)
    out = {"access_token": _access_token(user.id, dev.id), "expires_in": int(ACCESS_TTL.total_seconds()),
           "user": _user_out(user)}
    if body.rotate:
        fresh = secrets.token_urlsafe(48)
        if dev.token_hash == _hash(body.refresh_token):
            dev.prev_token_hash, dev.rotated_at = dev.token_hash, utcnow()
        dev.token_hash = _hash(fresh)
        out["refresh_token"] = fresh
    await db.commit()
    return out


@router.post("/logout", status_code=204)
async def logout(body: RefreshIn, db: AsyncSession = Depends(get_db)):
    dev = (await db.execute(_by_token(_hash(body.refresh_token)))).scalar_one_or_none()
    if dev is not None and dev.revoked_at is None:
        dev.revoked_at = utcnow()
        await db.commit()


@router.get("/me")
async def me(user: User = Depends(require_app_user), session=Depends(app_session), db: AsyncSession = Depends(get_db)):
    ent = await entitlement(db, user)
    await offers.maybe_upgrade(db, user.id, ent["plan"], ent["source"])
    offer = await offers.current(db, user.id)
    member = await members.state(db, user.id, session[1].platform)
    await db.commit()
    return {"user": _user_out(user), "entitlement": ent, "offer": offers.out(offer), "member": member,
            "apple_account_token": app_store.account_token(user.id),
            "admin": await memberships.is_admin_db(db, user, "music")}


@router.post("/offer/dismiss", status_code=204)
async def offer_dismiss(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """Bandeau de l'offre fermé : il ne revient pas, l'offre reste proposée sur l'écran d'abonnement jusqu'à son échéance."""
    offer = await offers.current(db, user.id)
    if offer is not None and offer.dismissed_at is None:
        offer.dismissed_at = utcnow()
        await db.commit()


# --------------------------------------------------------------------------
# Réglages du compte
# --------------------------------------------------------------------------

async def _require_session(session: Optional[tuple[User, MusicAppDevice]] = Depends(app_session)
                           ) -> tuple[User, MusicAppDevice]:
    if session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign_in_required")
    return session


async def _check_password(user: User, password: str) -> None:
    if not await account_limiter.check(f"u:{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again in a few minutes.")
    if user.auth_source != "local":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account signs in with Google: it has no password.")
    # 403 et non 401 : l'app traite 401 comme une session perdue.
    if not verify_password(password, user.hashed_password):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Wrong password.")


def _notify(to: str, subject: str, text: str) -> None:
    spawn_background(ms.send_email([to], subject, text, reply_to=settings.MUSIC_REPLY_TO,
                                   from_addr=settings.MUSIC_EMAIL_FROM), error_label="E-mail du compte Ghost Hands")


class PasswordIn(BaseModel):
    current_password: str = Field(..., max_length=200)
    new_password: str = Field(..., max_length=200)


@router.post("/account/password")
async def change_password(body: PasswordIn, session: tuple[User, MusicAppDevice] = Depends(_require_session),
                          db: AsyncSession = Depends(get_db)):
    """Nouveau mot de passe : tous les autres appareils et navigateurs du compte sont déconnectés, celui-ci reste."""
    user, dev = session
    await _check_password(user, body.current_password)
    if len(body.new_password) < PASSWORD_MIN_LENGTH:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"At least {PASSWORD_MIN_LENGTH} characters.")
    user.hashed_password = hash_password(body.new_password)
    await auth_sessions.revoke_api_grants(db, user.id)
    await auth_sessions.revoke_others(db, user.id, None, keep_music_device=dev.id)
    _notify(user.email, "Your Ghost Hands password was changed",
            "Hello,\n\nThe password of your Ghost Hands account was just changed from the app. Your other devices "
            "were signed out.\n\nNot you? Reset your password on music.chapote.fr and write to contact@chapote.fr.")
    return {"changed": True}


class CodeIn(BaseModel):
    code: str = Field(..., max_length=40)


@router.get("/account/2fa")
async def two_factor_status(session: tuple[User, MusicAppDevice] = Depends(_require_session),
                            db: AsyncSession = Depends(get_db)):
    """État de la double authentification du compte. Une clé d'accès compte comme second facteur mais se gère sur le
    site."""
    user, _ = session
    return {"totp_enabled": user.totp_enabled, "recovery_remaining": len(user.twofa_recovery or []),
            "enabled": await user_has_2fa(db, user)}


@router.post("/account/2fa/totp/setup")
async def two_factor_setup(session: tuple[User, MusicAppDevice] = Depends(_require_session),
                           db: AsyncSession = Depends(get_db)):
    user = session[0]
    # Comme le site, qui n'ajoute une méthode que dans une session passée par le second facteur : un compte déjà
    # protégé par clé d'accès a pu ouvrir une session de l'app sans la vérifier.
    if not user.totp_enabled and await user_has_2fa(db, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "two_factor_on_site")
    secret, uri = await tl.totp_setup(db, user)
    return {"secret": secret, "otpauth_uri": uri}


@router.post("/account/2fa/totp/enable")
async def two_factor_enable(body: CodeIn, request: Request,
                            session: tuple[User, MusicAppDevice] = Depends(_require_session),
                            db: AsyncSession = Depends(get_db)):
    return {"recovery_codes": await tl.totp_enable(db, request, session[0], body.code)}


@router.post("/account/2fa/totp/disable", status_code=204)
async def two_factor_disable(body: CodeIn, request: Request,
                             session: tuple[User, MusicAppDevice] = Depends(_require_session),
                             db: AsyncSession = Depends(get_db)):
    await tl.totp_disable(db, request, session[0], body.code)


@router.post("/account/2fa/recovery")
async def two_factor_recovery(body: CodeIn, request: Request,
                              session: tuple[User, MusicAppDevice] = Depends(_require_session),
                              db: AsyncSession = Depends(get_db)):
    return {"recovery_codes": await tl.recovery_regenerate(db, request, session[0], body.code)}


class DeleteIn(BaseModel):
    password: Optional[str] = Field(None, max_length=200)
    google_credential: Optional[str] = Field(None, max_length=4096)
    apple: Optional[AppleAuthPayload] = None


async def _check_deletion_proof(db: AsyncSession, user: User, body: DeleteIn) -> None:
    """Preuve que la personne est là : son mot de passe, ou une connexion Google ou Apple faite à l'instant avec ce
    compte. 403 et non 401 : l'app traite 401 comme une session perdue."""
    refused = HTTPException(status.HTTP_403_FORBIDDEN, "reauth_failed")
    if account_deletion.needs_password(user):
        await _check_password(user, body.password or "")
        return
    if not await account_limiter.check(f"u:{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again in a few minutes.")
    try:
        if body.google_credential:
            claims = await verified_google_claims(body.google_credential)
            if str(claims.get("email", "")).lower().strip() == user.email:
                return
        elif body.apple is not None:
            claims = await verified_apple_claims(body.apple, [settings.GHOSTHANDS_IOS_BUNDLE])
            owner = (await db.execute(select(AppleIdentity.user_id).where(
                AppleIdentity.sub == str(claims.get("sub"))))).scalar_one_or_none()
            if owner == user.id:
                return
    except HTTPException:
        pass
    raise refused


@router.post("/account/delete")
async def delete_account(body: DeleteIn, session: tuple[User, MusicAppDevice] = Depends(_require_session),
                         db: AsyncSession = Depends(get_db)):
    """Suppression du compte depuis l'app, avec les mêmes refus et la même fermeture que le site (compte fermé tout
    de suite, données effacées sous DELETION_DAYS jours), plus les appareils Ghost Hands du compte."""
    user, _ = session
    await _check_deletion_proof(db, user, body)
    await account_deletion.refuse_if_blocked(db, user)
    await db.execute(update(MusicAppDevice).where(
        MusicAppDevice.user_id == user.id, MusicAppDevice.revoked_at.is_(None)).values(revoked_at=utcnow()))
    await account_deletion.close_account(db, user)
    await account_deletion.revoke_apple(db, user.id)
    return {"deleted": True, "purge_within_days": account_deletion.DELETION_DAYS}


# --------------------------------------------------------------------------
# Catalogue et notes
# --------------------------------------------------------------------------

@router.get("/catalog")
async def catalog(instrument: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    """Partitions qui ont des notes, diffusées ou ouvertes par leur vidéo parcours (`catalog/access.py`) : une autre
    partition privée (droits non acquis) n'apparaît pas dans l'app."""
    stmt = select(MusicSheet).where(access.listed())
    if instrument:
        stmt = stmt.where(MusicSheet.instrument == instrument[:40])
    sheets = (await db.execute(stmt.order_by(MusicSheet.released_at.desc().nullslast(), MusicSheet.id.desc()))).scalars().all()
    await catalog_extra.fill_levels(db, list(sheets))
    traits = await feed_service.sheet_traits(db, list(sheets))
    free_today = await today.free_sheet_id(db)
    return {"sheets": [{**catalog_extra.summary(s, traits[s.id].bpm), "free_today": s.id == free_today} for s in sheets]}


@router.get("/sheets/{sheet_id}/cover.jpg")
async def sheet_cover(sheet_id: int, db: AsyncSession = Depends(get_db)):
    """Image du morceau, publique comme le catalogue de l'app."""
    s = await db.get(MusicSheet, sheet_id)
    path = ms.cover_path(sheet_id)
    if s is None or not access.is_listed(s) or not s.has_cover or not path.exists():
        raise HTTPException(404, "Introuvable")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800, immutable"})


@router.get("/sheets/{sheet_id}/notes")
async def sheet_notes(sheet_id: int, user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    s = await db.get(MusicSheet, sheet_id)
    data = ms.load_notes(s.id) if s is not None and access.is_listed(s) else None
    if data is None:
        raise HTTPException(404, "not_found")
    free_today = not access.is_free(s) and await today.is_open(db, s)
    full = access.is_free(s) or free_today or (await entitlement(db, user))["plan"] is not None
    ad_until = None if full else await ads.song_until(db, user, s.id)
    full = full or ad_until is not None
    if not full:
        data = ms.preview_notes(data)
    data.pop("cursor", None)
    await catalog_extra.fill_levels(db, [s])
    return {**data, "id": s.id, "piece_slug": s.piece_slug, "title": s.piece_title, "composer": s.composer, "full": full,
            "level": s.level, "audio": catalog_extra.audio_url(s, full), "videos": catalog_extra.videos_of(s), "free_today": free_today,
            "decor": s.ride_decor, "ad_until": ad_until.isoformat() + "Z" if ad_until else None, "background": backdrops.url_of("sheet", s.id)}


# --------------------------------------------------------------------------
# Compositions (éditeur pour tout compte ; partages comptés par forfait, remix et imports lus réservés au Créateur ;
# l'auteur garde toujours la lecture et la suppression)
# --------------------------------------------------------------------------

async def _require_pro(db: AsyncSession, user: User) -> None:
    if not (await entitlement(db, user))["pro"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "pro_required")


async def _require_tracks(db: AsyncSession, user: User, body: mc.CompositionIn,
                          c: Optional[MusicComposition] = None) -> None:
    """Plusieurs instruments dans un morceau (mode orchestre) : réservé au Créateur, qui seul ajoute ou change une
    piste en plus."""
    if body.tracks is not None and body.clean_tracks() != (c.tracks if c is not None else None):
        await _require_pro(db, user)


async def _composition(db: AsyncSession, user: User, comp_id: int) -> MusicComposition:
    c = await db.get(MusicComposition, comp_id)
    if c is None or c.owner_id != user.id:
        raise HTTPException(404, "not_found")
    return c


async def _editable(db: AsyncSession, user: User, comp_id: int) -> MusicComposition:
    c = await _composition(db, user, comp_id)
    if await imports.locked(db, user, c.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "pro_required")
    return c


async def _composition_out(db: AsyncSession, user: User, c: MusicComposition,
                           s: Optional[MusicCompositionSubmission] = None) -> dict:
    out = {**mc.composition_out(c, s), "level_auto": composition_level(mc.snapshot(c)),
           "locked": await imports.locked(db, user, c.id)}
    if s is not None:
        out["submission"]["friends_only"] = bool(await posts.private_ids(db, [s.id]))
    return out


async def _submission(db: AsyncSession, comp_id: int) -> Optional[MusicCompositionSubmission]:
    return (await db.execute(select(MusicCompositionSubmission)
                             .where(MusicCompositionSubmission.composition_id == comp_id))).scalar_one_or_none()


async def _require_room(db: AsyncSession, user: User) -> None:
    count = (await db.execute(select(func.count(MusicComposition.id))
                              .where(MusicComposition.owner_id == user.id))).scalar_one()
    if count >= mc.MAX_COMPOSITIONS:
        raise HTTPException(409, "too_many_compositions")


@router.get("/compositions")
async def list_compositions(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(MusicComposition, MusicCompositionSubmission)
        .outerjoin(MusicCompositionSubmission, MusicCompositionSubmission.composition_id == MusicComposition.id)
        .where(MusicComposition.owner_id == user.id)
        .order_by(MusicComposition.updated_at.desc(), MusicComposition.id.desc()))).all()
    private = await posts.private_ids(db, [s.id for _, s in rows if s is not None])
    out = [mc.summary_out(c, s) for c, s in rows]
    for item, (_, s) in zip(out, rows):
        if s is not None:
            item["submission"]["friends_only"] = s.id in private
    return {"compositions": out, "limit": mc.MAX_COMPOSITIONS, "shares": await quotas.shares(db, user)}


@router.post("/compositions", status_code=201)
async def create_composition(body: mc.CompositionIn, user: User = Depends(require_app_user),
                             db: AsyncSession = Depends(get_db)):
    await _require_room(db, user)
    await _require_tracks(db, user, body)
    c = MusicComposition(owner_id=user.id, version=1)
    mc.apply(c, body)
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return await _composition_out(db, user, c)


@router.get("/compositions/{comp_id}")
async def get_composition(comp_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    c = await _composition(db, user, comp_id)
    return await _composition_out(db, user, c, await _submission(db, c.id))


@router.put("/compositions/{comp_id}")
async def update_composition(comp_id: int, body: mc.CompositionUpdate, user: User = Depends(require_app_user),
                             db: AsyncSession = Depends(get_db)):
    c = await _editable(db, user, comp_id)
    if body.version != c.version:
        raise HTTPException(409, {"code": "version_conflict", "version": c.version})
    await _require_tracks(db, user, body, c)
    mc.apply(c, body)
    c.version += 1
    await db.commit()
    await db.refresh(c)
    return await _composition_out(db, user, c, await _submission(db, c.id))


@router.delete("/compositions/{comp_id}", status_code=204)
async def delete_composition(comp_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    c = await _composition(db, user, comp_id)
    s = await _submission(db, c.id)
    posted = (s.snapshot or {}) if s is not None else {}
    files = (c.image, c.background, posted.get("image"), posted.get("background"))
    await db.delete(c)
    await db.commit()
    for name in set(files) - {None}:
        images.drop(name)


@router.put("/compositions/{comp_id}/submission")
async def submit_composition(comp_id: int, body: mc.SubmissionIn, user: User = Depends(require_app_user),
                             db: AsyncSession = Depends(get_db)):
    """Propose la composition, telle qu'elle est maintenant, pour les comptes Ghost Hands. Une proposition retenue
    ne change plus ; une proposition écartée peut être proposée de nouveau."""
    if body.terms != mc.CONSENT_TERMS:
        raise HTTPException(409, "terms_outdated")
    c = await _editable(db, user, comp_id)
    if not c.notes:
        raise HTTPException(422, "empty_composition")
    s = await _submission(db, c.id)
    if s is not None and s.status == SUBMISSION_SELECTED:
        raise HTTPException(409, "already_selected")
    if s is not None and s.status == SUBMISSION_DECLINED and await moderated(db, s.id):
        raise HTTPException(409, "moderated")
    await quotas.use_share(db, user, c.id)
    creator = (await entitlement(db, user))["pro"]
    if s is None:
        s = MusicCompositionSubmission(composition_id=c.id, user_id=user.id)
        db.add(s)
    now = utcnow()
    s.snapshot = {**mc.snapshot(c), "image": c.image, "background": c.background,
                  "backdrop": (c.backdrop if creator else None) or "auto"}
    s.level = adjusted(composition_level(s.snapshot), body.level)
    s.credit_name = " ".join(body.credit_name.split())[:80] or (user.name or "Anonymous")
    s.consent_terms = body.terms
    s.consent_at = now
    s.status = SUBMISSION_PENDING
    s.reviewed_at = None
    s.created_at = now
    await db.flush()
    await posts.set_private(db, s.id, body.friends_only)
    await db.commit()
    await db.refresh(s)
    return {"submission": {**mc.submission_out(s), "friends_only": body.friends_only}}


@router.delete("/compositions/{comp_id}/submission")
async def withdraw_submission(comp_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    c = await _composition(db, user, comp_id)
    s = await _submission(db, c.id)
    if s is not None:
        if s.status == SUBMISSION_SELECTED:
            raise HTTPException(409, "already_selected")
        await db.delete(s)
        await db.commit()
    return {"submission": None}


@router.put("/compositions/{comp_id}/share")
async def share_composition(comp_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    c = await _editable(db, user, comp_id)
    if c.share_token is None:
        await quotas.use_share(db, user, c.id)
        c.share_token = secrets.token_urlsafe(12)
        await db.commit()
    return {"share_url": mc.share_url(c.share_token)}


@router.delete("/compositions/{comp_id}/share")
async def unshare_composition(comp_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    c = await _composition(db, user, comp_id)
    c.share_token = None
    await db.commit()
    return {"share_url": None}


@router.get("/shared/{token}")
async def shared_composition(token: str, db: AsyncSession = Depends(get_db)):
    """Composition partagée par lien : la grille, lisible sans compte (page web et app)."""
    c = (await db.execute(select(MusicComposition).where(MusicComposition.share_token == token[:32]))).scalar_one_or_none()
    if c is None:
        raise HTTPException(404, "not_found")
    return {**mc.grid_out(mc.snapshot(c)), "token": c.share_token}


@router.post("/compositions/remix", status_code=201)
async def remix_composition(body: mc.RemixIn, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """Copie dans « Mes morceaux » d'une composition partagée par lien ou proposée à la communauté."""
    if body.token:
        src = (await db.execute(select(MusicComposition).where(MusicComposition.share_token == body.token))).scalar_one_or_none()
        snap, source_id = (mc.snapshot(src), src.id) if src is not None else (None, None)
    elif body.submission_id:
        sub = await db.get(MusicCompositionSubmission, body.submission_id)
        visible = sub is not None and sub.status != SUBMISSION_DECLINED and await posts.can_see(db, sub, user)
        snap, source_id = (sub.snapshot, sub.composition_id) if visible else (None, None)
    else:
        snap = source_id = None
    if snap is None:
        raise HTTPException(404, "not_found")
    await _require_pro(db, user)
    await _require_room(db, user)
    c = MusicComposition(owner_id=user.id, version=1, remix_of_id=source_id)
    mc.apply(c, mc.CompositionIn(**{**mc.grid_out(snap), "title": mc.remix_title(snap["title"])}))
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return await _composition_out(db, user, c)


# --------------------------------------------------------------------------
# Google Play
# --------------------------------------------------------------------------

def _play_error(exc: google_play.PlayError) -> HTTPException:
    return HTTPException(exc.status, exc.message)


def _level(product_id: Optional[str], state: Optional[str], held: bool = False) -> Optional[str]:
    if state not in offers.PAID_STATES + (offers.HELD_STATES if held else ()):
        return None
    return offers.level_of(product_id, is_player_product(product_id))


async def _offer_after(db: AsyncSession, row: MusicAppPurchase, before: Optional[str], info: dict):
    """Achat fait avec l'offre en cours, ou baisse de niveau qui appelle une offre (si le compte n'a pas gardé ce niveau
    autrement : autre abonnement, don)."""
    if row.user_id is None:
        return None
    await offers.accept(db, row.user_id, info.get("offer_id"), bool(info.get("yearly")))
    change = offers.drop(before, _level(row.product_id, row.state))
    if change is None:
        return None
    kind, tier = change
    if kind == "winback" and row.state != offers.ENDED:
        return None
    owner = await db.get(User, row.user_id)
    if offers.LEVEL[(await entitlement(db, owner))["plan"]] >= offers.LEVEL[tier]:
        return None
    return await offers.create(db, row.user_id, kind, tier)


async def _push_offer(db: AsyncSession, background: BackgroundTasks, offer) -> None:
    if offer is not None:
        await notify(db, background, offer.user_id, "offer_" + offer.kind, {}, "/pro")


async def _store_purchase(db: AsyncSession, purchase_token: str, info: dict, user: Optional[User],
                          store: str = "google"):
    """Enregistre l'état de l'achat ; rend (ligne, offre créée par une baisse de niveau ou None). Une transaction Apple
    signée avant la dernière reçue ne change pas l'état : elle ignorerait un remboursement."""
    row = (await db.execute(select(MusicAppPurchase).where(
        MusicAppPurchase.token_hash == _hash(purchase_token)))).scalar_one_or_none()
    before = _level(row.product_id, row.state, held=True) if row is not None else None
    if row is None:
        row = MusicAppPurchase(token_hash=_hash(purchase_token), purchase_token=purchase_token, store=store,
                               user_id=user.id if user else None, state=info["state"])
        db.add(row)
    elif user is not None and row.user_id not in (None, user.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "purchase_owned_by_another_account")
    elif user is not None:
        row.user_id = user.id
    if info.get("linked"):
        old = (await db.execute(select(MusicAppPurchase).where(
            MusicAppPurchase.token_hash == _hash(info["linked"])))).scalar_one_or_none()
        if old is not None and row.user_id is not None and old.user_id not in (None, row.user_id):
            raise HTTPException(status.HTTP_409_CONFLICT, "purchase_owned_by_another_account")
        if old is not None and old is not row:
            old.state = "SUBSCRIPTION_STATE_EXPIRED"
    signed_at = info.get("signed_at")
    if signed_at and row.signed_at and signed_at < row.signed_at:
        return row, None
    row.signed_at = signed_at
    row.state, row.expires_at = info["state"], info["expires_at"]
    row.product_id, row.order_id = info.get("product_id") or row.product_id, info.get("order_id") or row.order_id
    row.acknowledged = row.acknowledged or info.get("acknowledged", False)
    return row, await _offer_after(db, row, before, info)


class PurchaseIn(BaseModel):
    purchase_token: str = Field(..., min_length=10, max_length=4000)
    product_id: str = Field(..., min_length=1, max_length=120)


@router.post("/billing/google")
async def billing_google(body: PurchaseIn, request: Request, background: BackgroundTasks,
                         user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """Achat (ou restauration) fait dans l'app : vérifié auprès de Google, rattaché au compte, acquitté."""
    if not google_play.configured():
        raise HTTPException(503, "Google Play n'est pas configuré")
    if not await billing_limiter.check(f"u:{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again later.")
    try:
        info = await google_play.get_subscription(body.purchase_token)
    except google_play.PlayError as exc:
        raise _play_error(exc)
    row, offer = await _store_purchase(db, body.purchase_token, info, user)
    if not row.acknowledged and info["state"] == "SUBSCRIPTION_STATE_ACTIVE":
        try:
            await google_play.acknowledge(row.product_id or body.product_id, body.purchase_token)
            row.acknowledged = True
        except google_play.PlayError:
            pass
    await db.commit()
    await _push_offer(db, background, offer)
    return {"entitlement": await entitlement(db, user)}


@router.post("/billing/google/rtdn", status_code=204)
async def billing_rtdn(request: Request, background: BackgroundTasks, token: str = "", db: AsyncSession = Depends(get_db)):
    """Notifications Google Play (push Pub/Sub) : l'état de l'abonnement est relu chez Google, jamais pris du message."""
    secret = settings.GOOGLE_PLAY_RTDN_TOKEN
    if not secret or not hmac.compare_digest(token.encode(), secret.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "forbidden")
    try:
        envelope = await request.json()
        payload = json.loads(base64.b64decode(envelope["message"]["data"]))
    except (ValueError, KeyError, TypeError):
        return
    if payload.get("packageName") != settings.GHOSTHANDS_ANDROID_PACKAGE:
        return
    purchase_token = (payload.get("subscriptionNotification") or {}).get("purchaseToken")
    if not purchase_token:
        return
    try:
        info = await google_play.get_subscription(purchase_token)
    except google_play.PlayError as exc:
        if exc.status >= 500:
            raise _play_error(exc)
        return
    row = (await db.execute(select(MusicAppPurchase).where(
        MusicAppPurchase.token_hash == _hash(purchase_token)))).scalar_one_or_none()
    owner = await db.get(User, row.user_id) if row is not None and row.user_id else None
    if row is None and info.get("linked"):
        prev = (await db.execute(select(MusicAppPurchase).where(
            MusicAppPurchase.token_hash == _hash(info["linked"])))).scalar_one_or_none()
        owner = await db.get(User, prev.user_id) if prev and prev.user_id else None
    try:
        row, offer = await _store_purchase(db, purchase_token, info, owner)
    except HTTPException:
        await db.rollback()
        logger.warning("Notification Google Play ignorée : achat rattaché à deux comptes")
        return
    await db.commit()
    await _push_offer(db, background, offer)
    if row.user_id is not None:
        await plan_changed(db, background, row.user_id)



# --------------------------------------------------------------------------
# App Store
# --------------------------------------------------------------------------

class AppleTransactionIn(BaseModel):
    signed_transaction: str = Field(..., min_length=10, max_length=20000)


@router.post("/billing/apple")
async def billing_apple(body: AppleTransactionIn, background: BackgroundTasks, user: User = Depends(require_app_user),
                        db: AsyncSession = Depends(get_db)):
    """Achat (ou restauration) fait sur iPhone : transaction signée par Apple, vérifiée puis rattachée au compte."""
    if not await billing_limiter.check(f"u:{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again later.")
    try:
        info = app_store.transaction(body.signed_transaction)
    except app_store.StoreError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid_transaction")
    if info["account_token"] not in (None, app_store.account_token(user.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "purchase_owned_by_another_account")
    _, offer = await _store_purchase(db, info["key"], info, user, store="apple")
    await db.commit()
    await _push_offer(db, background, offer)
    return {"entitlement": await entitlement(db, user)}


class AppleNotificationIn(BaseModel):
    signedPayload: str = Field(..., max_length=100000)


@router.post("/billing/apple/notifications", status_code=200)
async def billing_apple_notifications(body: AppleNotificationIn, background: BackgroundTasks,
                                      db: AsyncSession = Depends(get_db)):
    """Notifications App Store Server (v2) : renouvellement, résiliation, remboursement. Seul ce qu'Apple a signé compte ;
    un abonnement jamais confirmé par l'app est gardé sans compte, comme pour Google Play."""
    try:
        info = app_store.notification(body.signedPayload)
    except app_store.StoreError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid_notification")
    if info is None:
        return {}
    try:
        row, offer = await _store_purchase(db, info["key"], info, None, store="apple")
    except HTTPException:
        await db.rollback()
        return {}
    await db.commit()
    await _push_offer(db, background, offer)
    if row.user_id is not None:
        await plan_changed(db, background, row.user_id)
    return {}


class AppleOfferIn(BaseModel):
    product_id: str = Field(..., min_length=1, max_length=120)
    # Vrai quand l'achat porte l'appAccountToken du compte : la signature doit alors le nommer.
    with_account_token: bool = False


@router.post("/billing/apple/offer")
async def billing_apple_offer(body: AppleOfferIn, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """Signature de l'offre en cours du compte pour un produit de son niveau : sans elle, StoreKit refuse la remise."""
    if not app_store.offers_configured():
        raise HTTPException(503, "offers_unavailable")
    offer = await offers.current(db, user.id)
    tier = "player" if is_player_product(body.product_id) else "creator"
    if offer is None or offer.tier != tier or not body.product_id.startswith(settings.GHOSTHANDS_IOS_BUNDLE + "."):
        raise HTTPException(403, "no_offer")
    return app_store.offer_signature(body.product_id, offer.kind, user.id if body.with_account_token else None)
