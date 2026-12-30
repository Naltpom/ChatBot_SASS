"""Session de l'app Ghost Hands (jeton d'accès `music_app` lié à un appareil) et droits du compte : abonnement
créateur (Pro : éditeur, import, remix, tout jouer) ou joueur (tout jouer)."""
from datetime import timedelta
from typing import Literal, Optional

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import bearer_scheme, get_current_user
from src.core.time import utcnow
from src.models.music import SUB_ACTIVE_STATES, MusicAppDevice, MusicAppPurchase, MusicProGift, MusicSubscription
from src.models.user import User, UserApp
from src.services import geoip, google_play, memberships
from src.services.memberships import BLOCKED
from src.services.user_apps import client_ip

SCOPE = "music_app"
TOUCH_EVERY = timedelta(minutes=5)   # activité de l'appareil, lue par l'admin (« en ligne » = 15 min)
Plan = Optional[Literal["creator", "player"]]


def touch(dev: MusicAppDevice, request: Request) -> None:
    """Note l'activité de l'appareil (sans commit) ; un pays introuvable laisse le dernier connu."""
    dev.last_used_at = utcnow()
    place = geoip.lookup(client_ip(request))
    if place and place.country:
        dev.country = place.country


async def app_session(request: Request, credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
                      db: AsyncSession = Depends(get_db)) -> Optional[tuple[User, MusicAppDevice]]:
    """Compte et appareil de l'app, ou None sans jeton. Un jeton invalide ou d'un appareil déconnecté : 401, pour que
    l'app se reconnecte."""
    if credentials is None:
        return None
    try:
        claims = jwt.decode(credentials.credentials, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session_expired")
    if claims.get("scope") != SCOPE:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session_expired")
    dev = await db.get(MusicAppDevice, int(claims.get("did") or 0))
    user = await db.get(User, int(claims["sub"]))
    if dev is None or dev.revoked_at is not None or user is None or not user.is_active or dev.user_id != user.id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "device_signed_out")
    await refuse_blocked(db, user.id, status.HTTP_401_UNAUTHORIZED)
    if dev.last_used_at is None or utcnow() - dev.last_used_at > TOUCH_EVERY:
        touch(dev, request)
        await db.commit()
    return user, dev


async def require_app_admin(db: AsyncSession, user: User, dev: MusicAppDevice, mfa: bool = True) -> User:
    """Mode admin de l'app : admin de music, sur un appareil qui a franchi le second facteur (production)."""
    if not await memberships.is_admin_db(db, user, "music"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admin_required")
    if mfa and settings.is_production and settings.TWOFA_ENFORCE_ADMIN and dev.mfa_at is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "twofa_session_required")
    return user


async def admin_app_session(request: Request, credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
                            db: AsyncSession = Depends(get_db)) -> Optional[tuple[User, MusicAppDevice]]:
    """Session de l'app sur une route admin partagée avec le site : un autre jeton Bearer (expiré, d'une autre surface)
    laisse la main au cookie."""
    if credentials is None:
        return None
    try:
        scope = jwt.decode(credentials.credentials, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]).get("scope")
    except jwt.PyJWTError:
        return None
    return await app_session(request, credentials, db) if scope == SCOPE else None


async def music_admin(request: Request, session: Optional[tuple[User, MusicAppDevice]] = Depends(admin_app_session),
                      db: AsyncSession = Depends(get_db)) -> User:
    """Admin de music depuis l'app (jeton d'appareil) ou depuis le site (cookie, mêmes règles que require_admin)."""
    if session is not None:
        return await require_app_admin(db, *session)
    return await memberships.require_admin("music")(request, await get_current_user(request, db), db)


def blocked_users():
    """Accès refusé par un admin de music (`user_apps`) : vaut pour l'app comme pour le site."""
    return select(UserApp.user_id).where(UserApp.app == "music", UserApp.status == BLOCKED)


async def is_blocked(db: AsyncSession, user_id: int) -> bool:
    return await db.scalar(blocked_users().where(UserApp.user_id == user_id)) is not None


async def refuse_blocked(db: AsyncSession, user_id: int, code: int = status.HTTP_403_FORBIDDEN) -> None:
    """401 sur une session ouverte, pour que l'app se déconnecte ; 403 à la connexion, pour qu'elle l'explique."""
    if await is_blocked(db, user_id):
        raise HTTPException(code, "account_blocked")


async def app_user(session: Optional[tuple[User, MusicAppDevice]] = Depends(app_session)) -> Optional[User]:
    return session[0] if session else None


async def require_app_user(user: Optional[User] = Depends(app_user)) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign_in_required")
    return user


def is_player_product(product_id: Optional[str]) -> bool:
    if not product_id or not settings.GHOSTHANDS_PLAYER_PRODUCT:
        return False
    return product_id == settings.GHOSTHANDS_PLAYER_PRODUCT or product_id.startswith(settings.GHOSTHANDS_IOS_BUNDLE + ".player.")


async def entitlement(db: AsyncSession, user: Optional[User]) -> dict:
    """`pro` = abonnement créateur : offert par un admin, abonnement des boutiques hors offre joueur, ou abonnement
    music.chapote.fr en cours (lu, jamais modifié). `plan` vaut `player` pour la seule offre joueur, payée ou offerte ;
    le plus haut niveau l'emporte."""
    floor = {"pro": False, "plan": None, "source": None, "expires_at": None}
    if user is None:
        return floor
    gift = await db.get(MusicProGift, user.id)
    if gift is not None and gift.ends_at is not None and gift.ends_at <= utcnow():
        gift = None
    if gift is not None:
        given = {"source": "gift", "expires_at": gift.ends_at.isoformat() + "Z" if gift.ends_at else None}
        if gift.plan == "creator":
            return {"pro": True, "plan": "creator", **given}
        floor = {"pro": False, "plan": "player", **given}
    rows = (await db.execute(select(MusicAppPurchase).where(MusicAppPurchase.user_id == user.id)
                             .order_by(MusicAppPurchase.expires_at.desc().nullslast()))).scalars().all()
    player = None
    for p in rows:
        if not google_play.entitled(p.state, p.expires_at):
            continue
        out = {"source": p.store, "expires_at": p.expires_at.isoformat() + "Z", "product_id": p.product_id,
               "renewing": p.state != "SUBSCRIPTION_STATE_CANCELED"}
        if not is_player_product(p.product_id):
            return {"pro": True, "plan": "creator", **out}
        player = player or {"pro": False, "plan": "player", **out}
    now = utcnow()
    subs = (await db.execute(select(MusicSubscription).where(
        MusicSubscription.user_id == user.id, MusicSubscription.status.in_(SUB_ACTIVE_STATES)))).scalars().all()
    for sub in subs:
        end = sub.current_period_end
        if (end is None and settings.MOCK_BILLING) or (end is not None and end > now):
            return {"pro": True, "plan": "creator", "source": "web", "expires_at": end.isoformat() + "Z" if end else None}
    return player or floor


async def plans(db: AsyncSession, user_ids: set[int]) -> dict[int, str]:
    """Forfait de chaque compte de `user_ids` (absent : gratuit), par les mêmes règles que `entitlement`, en trois
    requêtes."""
    if not user_ids:
        return {}
    now = utcnow()
    gifts = await db.execute(select(MusicProGift.user_id, MusicProGift.plan).where(
        MusicProGift.user_id.in_(user_ids), (MusicProGift.ends_at.is_(None)) | (MusicProGift.ends_at > now)))
    found = [(r.user_id, r.plan) for r in gifts]
    bought = await db.execute(select(MusicAppPurchase.user_id, MusicAppPurchase.state, MusicAppPurchase.expires_at,
                                     MusicAppPurchase.product_id).where(MusicAppPurchase.user_id.in_(user_ids)))
    found += [(r.user_id, "player" if is_player_product(r.product_id) else "creator") for r in bought
              if google_play.entitled(r.state, r.expires_at)]
    web = await db.execute(select(MusicSubscription.user_id, MusicSubscription.current_period_end).where(
        MusicSubscription.user_id.in_(user_ids), MusicSubscription.status.in_(SUB_ACTIVE_STATES)))
    found += [(r.user_id, "creator") for r in web if (r.current_period_end is None and settings.MOCK_BILLING)
              or (r.current_period_end is not None and r.current_period_end > now)]
    out: dict[int, str] = {}
    for user_id, plan in found:
        if out.get(user_id) != "creator":
            out[user_id] = plan
    return out


async def creators(db: AsyncSession, user_ids: set[int]) -> set[int]:
    return {user_id for user_id, plan in (await plans(db, user_ids)).items() if plan == "creator"}


async def plan_of(db: AsyncSession, user: Optional[User]) -> Plan:
    return (await entitlement(db, user))["plan"]
