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
from typing import Optional
from urllib.parse import urlencode

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import (
    _encode, get_current_user, get_optional_user, hash_password, require_verified_session, verify_password,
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
from src.ghosthands.billing import app_store, offers
from src.ghosthands.core.auth import SCOPE, app_session, app_user, entitlement, is_player_product, require_app_user
from src.ghosthands.notify.service import notify
from src.services import apple_oauth, auth_sessions, google_play
from src.services.apple_accounts import AppleAuthPayload, apple_account, verified_apple_claims
from src.services.google_accounts import GoogleAuthPayload, google_account, verified_google_claims
from src.services import music_compositions as mc
from src.services import music_service as ms
from src.services.music_app_connect import APPLE_JS, APPLE_LOGO, CONNECT_JS, GSI, page
from src.services.background import spawn_background
from src.services.rate_limit import RateLimiter, SingleUseTokens
from src.services.user_apps import client_ip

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


async def _device_by_token(db: AsyncSession, token: str) -> MusicAppDevice:
    gone = HTTPException(status.HTTP_401_UNAUTHORIZED, "device_signed_out")
    if not token or len(token) > 200:
        raise gone
    dev = (await db.execute(select(MusicAppDevice).where(MusicAppDevice.token_hash == _hash(token)))).scalar_one_or_none()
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
    code = _encode({"sub": str(user.id), "scope": CODE_SCOPE, "ch": challenge, "jti": uuid.uuid4().hex}, CODE_TTL)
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
    return await _open_device(db, user, body.platform)


async def _open_device(db: AsyncSession, user: User, platform: Optional[str]) -> dict:
    refresh = secrets.token_urlsafe(48)
    dev = MusicAppDevice(user_id=user.id, token_hash=_hash(refresh), last_used_at=utcnow(),
                         platform=platform if platform in ("android", "ios") else None)
    db.add(dev)
    await db.commit()
    return {"refresh_token": refresh, "access_token": _access_token(user.id, dev.id),
            "expires_in": int(ACCESS_TTL.total_seconds()), "user": _user_out(user)}


class AppleIn(AppleAuthPayload):
    platform: Optional[str] = Field(None, max_length=20)


@router.post("/apple")
async def apple_sign_in(body: AppleIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Connexion avec Apple native (iOS) : le jeton d'identité ouvre directement la session de l'appareil. Un compte
    à double authentification passe par la page de connexion, qui demande son code."""
    if not await token_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again later.")
    claims = await verified_apple_claims(body, [settings.GHOSTHANDS_IOS_BUNDLE])
    user, _ = await apple_account(db, request, body, claims)
    if user.totp_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "two_factor_required")
    return await _open_device(db, user, body.platform)


class GoogleIn(GoogleAuthPayload):
    platform: Optional[str] = Field(None, max_length=20)


@router.post("/google")
async def google_sign_in(body: GoogleIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Connexion Google native (Android) : le jeton d'identité, émis pour le Client ID web du site, ouvre directement
    la session de l'appareil. Un compte à double authentification passe par la page de connexion, qui demande son
    code."""
    if not await token_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again later.")
    claims = await verified_google_claims(body.credential)
    user, _ = await google_account(db, request, body, claims)
    if user.totp_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "two_factor_required")
    return await _open_device(db, user, body.platform)


class RefreshIn(BaseModel):
    refresh_token: str = Field(..., max_length=200)


@router.post("/refresh")
async def refresh(body: RefreshIn, request: Request, db: AsyncSession = Depends(get_db)):
    if not await token_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts: try again later.")
    dev = await _device_by_token(db, body.refresh_token)
    user = await db.get(User, dev.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "device_signed_out")
    dev.last_used_at = utcnow()
    await db.commit()
    return {"access_token": _access_token(user.id, dev.id), "expires_in": int(ACCESS_TTL.total_seconds()),
            "user": _user_out(user)}


@router.post("/logout", status_code=204)
async def logout(body: RefreshIn, db: AsyncSession = Depends(get_db)):
    dev = (await db.execute(select(MusicAppDevice).where(
        MusicAppDevice.token_hash == _hash(body.refresh_token)))).scalar_one_or_none()
    if dev is not None and dev.revoked_at is None:
        dev.revoked_at = utcnow()
        await db.commit()


@router.get("/me")
async def me(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    ent = await entitlement(db, user)
    await offers.maybe_upgrade(db, user.id, ent["plan"], ent["source"])
    offer = await offers.current(db, user.id)
    await db.commit()
    return {"user": _user_out(user), "entitlement": ent, "offer": offers.out(offer)}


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
    await db.execute(update(MusicAppDevice).where(
        MusicAppDevice.user_id == user.id, MusicAppDevice.id != dev.id, MusicAppDevice.revoked_at.is_(None)
    ).values(revoked_at=utcnow()))
    await auth_sessions.revoke_api_grants(db, user.id)
    await auth_sessions.revoke_others(db, user.id, None)
    _notify(user.email, "Your Ghost Hands password was changed",
            "Hello,\n\nThe password of your Ghost Hands account was just changed from the app. Your other devices "
            "were signed out.\n\nNot you? Reset your password on music.chapote.fr and write to contact@chapote.fr.")
    return {"changed": True}


# --------------------------------------------------------------------------
# Catalogue et notes
# --------------------------------------------------------------------------

@router.get("/catalog")
async def catalog(instrument: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    """Partitions diffusées qui ont des notes : une partition privée (droits non acquis) n'apparaît pas dans l'app."""
    stmt = select(MusicSheet).where(MusicSheet.has_notes.is_(True), MusicSheet.published.is_(True))
    if instrument:
        stmt = stmt.where(MusicSheet.instrument == instrument[:40])
    sheets = (await db.execute(stmt.order_by(MusicSheet.released_at.desc().nullslast(), MusicSheet.id.desc()))).scalars().all()
    return {"sheets": [{
        "id": s.id, "piece_slug": s.piece_slug, "title": s.piece_title, "composer": s.composer, "instrument": s.instrument,
        "instrument_label": s.instrument_label, "free": s.public_domain, "has_cover": s.has_cover, "cover": ms.app_cover_url(s),
        "likes": s.instagram_likes, "released_at": s.released_at.isoformat() + "Z" if s.released_at else None,
    } for s in sheets]}


@router.get("/sheets/{sheet_id}/cover.jpg")
async def sheet_cover(sheet_id: int, db: AsyncSession = Depends(get_db)):
    """Image du morceau, publique comme le catalogue de l'app."""
    s = await db.get(MusicSheet, sheet_id)
    path = ms.cover_path(sheet_id)
    if s is None or not s.has_notes or not s.published or not s.has_cover or not path.exists():
        raise HTTPException(404, "Introuvable")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800, immutable"})


@router.get("/sheets/{sheet_id}/notes")
async def sheet_notes(sheet_id: int, user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    s = await db.get(MusicSheet, sheet_id)
    data = ms.load_notes(s.id) if s is not None and s.has_notes and s.published else None
    if data is None:
        raise HTTPException(404, "not_found")
    full = s.public_domain or (await entitlement(db, user))["plan"] is not None
    if not full:
        data = ms.preview_notes(data)
    data.pop("cursor", None)
    return {**data, "id": s.id, "piece_slug": s.piece_slug, "title": s.piece_title, "composer": s.composer, "full": full}


# --------------------------------------------------------------------------
# Compositions (éditeur, Pro pour créer et modifier ; l'auteur garde toujours la lecture et la suppression)
# --------------------------------------------------------------------------

async def _require_pro(db: AsyncSession, user: User) -> None:
    if not (await entitlement(db, user))["pro"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "pro_required")


async def _composition(db: AsyncSession, user: User, comp_id: int) -> MusicComposition:
    c = await db.get(MusicComposition, comp_id)
    if c is None or c.owner_id != user.id:
        raise HTTPException(404, "not_found")
    return c


async def _submission(db: AsyncSession, comp_id: int) -> Optional[MusicCompositionSubmission]:
    return (await db.execute(select(MusicCompositionSubmission)
                             .where(MusicCompositionSubmission.composition_id == comp_id))).scalar_one_or_none()


async def _require_room(db: AsyncSession, user: User) -> None:
    await _require_pro(db, user)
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
    return {"compositions": [mc.summary_out(c, s) for c, s in rows], "limit": mc.MAX_COMPOSITIONS}


@router.post("/compositions", status_code=201)
async def create_composition(body: mc.CompositionIn, user: User = Depends(require_app_user),
                             db: AsyncSession = Depends(get_db)):
    await _require_room(db, user)
    c = MusicComposition(owner_id=user.id, version=1)
    mc.apply(c, body)
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return mc.composition_out(c)


@router.get("/compositions/{comp_id}")
async def get_composition(comp_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    c = await _composition(db, user, comp_id)
    return mc.composition_out(c, await _submission(db, c.id))


@router.put("/compositions/{comp_id}")
async def update_composition(comp_id: int, body: mc.CompositionUpdate, user: User = Depends(require_app_user),
                             db: AsyncSession = Depends(get_db)):
    await _require_pro(db, user)
    c = await _composition(db, user, comp_id)
    if body.version != c.version:
        raise HTTPException(409, {"code": "version_conflict", "version": c.version})
    mc.apply(c, body)
    c.version += 1
    await db.commit()
    await db.refresh(c)
    return mc.composition_out(c, await _submission(db, c.id))


@router.delete("/compositions/{comp_id}", status_code=204)
async def delete_composition(comp_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    await db.delete(await _composition(db, user, comp_id))
    await db.commit()


@router.put("/compositions/{comp_id}/submission")
async def submit_composition(comp_id: int, body: mc.SubmissionIn, user: User = Depends(require_app_user),
                             db: AsyncSession = Depends(get_db)):
    """Propose la composition, telle qu'elle est maintenant, pour les comptes Ghost Hands. Une proposition retenue
    ne change plus ; une proposition écartée peut être proposée de nouveau."""
    await _require_pro(db, user)
    if body.terms != mc.CONSENT_TERMS:
        raise HTTPException(409, "terms_outdated")
    c = await _composition(db, user, comp_id)
    if not c.notes:
        raise HTTPException(422, "empty_composition")
    s = await _submission(db, c.id)
    if s is not None and s.status == SUBMISSION_SELECTED:
        raise HTTPException(409, "already_selected")
    if s is None:
        s = MusicCompositionSubmission(composition_id=c.id, user_id=user.id)
        db.add(s)
    now = utcnow()
    s.snapshot = mc.snapshot(c)
    s.credit_name = " ".join(body.credit_name.split())[:80] or (user.name or "Anonymous")
    s.consent_terms = body.terms
    s.consent_at = now
    s.status = SUBMISSION_PENDING
    s.reviewed_at = None
    s.created_at = now
    await db.commit()
    await db.refresh(s)
    return {"submission": mc.submission_out(s)}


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
    c = await _composition(db, user, comp_id)
    if c.share_token is None:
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
        visible = sub is not None and sub.status != SUBMISSION_DECLINED
        snap, source_id = (sub.snapshot, sub.composition_id) if visible else (None, None)
    else:
        snap = source_id = None
    if snap is None:
        raise HTTPException(404, "not_found")
    await _require_room(db, user)
    c = MusicComposition(owner_id=user.id, version=1, remix_of_id=source_id)
    mc.apply(c, mc.CompositionIn(**{**mc.grid_out(snap), "title": mc.remix_title(snap["title"])}))
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return mc.composition_out(c)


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
    """Enregistre l'état de l'achat ; rend (ligne, offre créée par une baisse de niveau ou None)."""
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
        _, offer = await _store_purchase(db, purchase_token, info, owner)
    except HTTPException:
        await db.rollback()
        logger.warning("Notification Google Play ignorée : achat rattaché à deux comptes")
        return
    await db.commit()
    await _push_offer(db, background, offer)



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
        _, offer = await _store_purchase(db, info["key"], info, None, store="apple")
    except HTTPException:
        await db.rollback()
        return {}
    await db.commit()
    await _push_offer(db, background, offer)
    return {}


class AppleOfferIn(BaseModel):
    product_id: str = Field(..., min_length=1, max_length=120)


@router.post("/billing/apple/offer")
async def billing_apple_offer(body: AppleOfferIn, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """Signature de l'offre en cours du compte pour un produit de son niveau : sans elle, StoreKit refuse la remise."""
    if not app_store.offers_configured():
        raise HTTPException(503, "offers_unavailable")
    offer = await offers.current(db, user.id)
    tier = "player" if is_player_product(body.product_id) else "creator"
    if offer is None or offer.tier != tier or not body.product_id.startswith(settings.GHOSTHANDS_IOS_BUNDLE + "."):
        raise HTTPException(403, "no_offer")
    return app_store.offer_signature(body.product_id, offer.kind)
