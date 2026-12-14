"""Comptes Chapote : une identité commune, une adhésion par app (docs/COMPTES.md).

Un compte Chapote = une adresse e-mail (pseudo, prénom, nom, date de naissance, mot de passe ou Google : les mêmes
partout). Chaque app (chapote.fr, cm, music, emails) a ses membres : une ligne `user_apps` avec un état et un rôle.
- état : `active` (membre), `waitlist` (liste d'attente : bêta de cm), `blocked` (refusé par un admin de l'app) ;
- rôle : `member`, `admin` (administre CETTE app seulement), `service` (compte d'une routine).
Être inscrit ou admin sur chapote.fr ne donne rien sur cm ni sur music : chaque app décide de ses membres.

Le propriétaire de la plateforme (`users.is_platform_owner`, ou l'adresse PLATFORM_OWNER_EMAIL une fois confirmée)
est admin de chaque app, y compris les futures. Sans la confirmation, quiconque s'inscrirait le premier avec cette
adresse deviendrait admin partout.

chapote.fr : son rôle admin est aussi `users.is_superadmin` (gardé en phase par `set_membership`), lu tel quel par
les routes de chapote.fr (administration, équipes, chatbots, facturation).

Qui entre dans quelle app à la première connexion (`touch`) :
- chapote, music : ouvertes, membre aussitôt ;
- cm : membre si cm est ouvert à tous, si la personne a été invitée (groupe partagé) ou fait partie de l'équipe
  (CM_ACCESS_EMAILS, compte de la routine) ; sinon liste d'attente (« Rejoindre la bêta ») ;
- emails : outil interne, sur invitation d'un admin seulement (refusé sinon).
Une adhésion à cm qui devient active (`touch`, `set_membership`) allume « MCP disponible » s'il n'a jamais été réglé
(services/cm_features.py `enable_mcp_on_activation`).

Les contrôles lisent les adhésions chargées une fois par requête (`load`, appelé par get_current_user).
"""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.user import User, UserApp
from src.services import cm_features
from src.services.user_apps import APPS

ACTIVE, WAITLIST, BLOCKED = "active", "waitlist", "blocked"
STATUSES = (ACTIVE, WAITLIST, BLOCKED)
MEMBER, ADMIN, SERVICE = "member", "admin", "service"
ROLES = (MEMBER, ADMIN, SERVICE)

APP_LABELS = {"chapote": "chapote.fr", "cm": "cm.chapote.fr", "music": "music.chapote.fr", "emails": "emails.chapote.fr"}

_CACHE = "_chapote_apps"


def owner_email() -> str:
    return (settings.PLATFORM_OWNER_EMAIL or "").strip().lower()


def is_owner(user) -> bool:
    if user is None:
        return False
    if bool(getattr(user, "is_platform_owner", False)):
        return True
    if not getattr(user, "email_verified", False):
        return False
    email = (getattr(user, "email", "") or "").strip().lower()
    return bool(email) and email == owner_email()


async def load(db: AsyncSession, user, *, refresh: bool = False) -> dict[str, tuple[str, str]]:
    """Adhésions de la personne {app: (état, rôle)}, gardées sur l'objet le temps de la requête."""
    if user is None or getattr(user, "id", None) is None or db is None:
        return {}
    if not refresh:
        cached = getattr(user, _CACHE, None)
        if cached is not None:
            return cached
    rows = (await db.execute(select(UserApp.app, UserApp.status, UserApp.role)
                             .where(UserApp.user_id == user.id))).all()
    out = {a: (s or ACTIVE, r or MEMBER) for a, s, r in rows}
    try:
        setattr(user, _CACHE, out)
    except Exception:            # objet figé (tests) : pas de cache
        pass
    return out


def _of(user, app: str) -> Optional[tuple[str, str]]:
    return (getattr(user, _CACHE, None) or {}).get(app)


def is_admin(user, app: str) -> bool:
    """Admin de cette app (adhésions chargées par get_current_user ou `load`)."""
    if user is None:
        return False
    if is_owner(user):
        return True
    if app == "chapote" and bool(getattr(user, "is_superadmin", False)):
        return True
    m = _of(user, app)
    return m is not None and m[1] == ADMIN and m[0] != BLOCKED


def is_service(user, app: str) -> bool:
    m = _of(user, app)
    return m is not None and m[1] == SERVICE and m[0] == ACTIVE


def is_member(user, app: str) -> bool:
    if is_admin(user, app):
        return True
    m = _of(user, app)
    return m is not None and m[0] == ACTIVE


def status_of(user, app: str) -> Optional[str]:
    if is_owner(user):
        return ACTIVE
    m = _of(user, app)
    return m[0] if m else None


async def is_admin_db(db: AsyncSession, user, app: str) -> bool:
    if is_owner(user):
        return True
    await load(db, user)
    return is_admin(user, app)


async def is_any_admin(db: AsyncSession, user) -> bool:
    await load(db, user)
    return any(is_admin(user, a) for a in APPS)


def admin_filter(app: str):
    """Condition SQL « admin de cette app » sur la table users (listes de notification)."""
    sub = select(UserApp.user_id).where(UserApp.app == app, UserApp.role == ADMIN, UserApp.status != BLOCKED)
    conds = [User.is_platform_owner.is_(True), User.id.in_(sub)]
    if owner_email():
        from sqlalchemy import func
        conds.append((func.lower(User.email) == owner_email()) & User.email_verified.is_(True))
    if app == "chapote":
        conds.append(User.is_superadmin.is_(True))
    return or_(*conds)


def member_filter(app: str, statuses: tuple[str, ...] = (ACTIVE,)):
    sub = select(UserApp.user_id).where(UserApp.app == app, UserApp.status.in_(statuses))
    return or_(User.id.in_(sub), admin_filter(app)) if ACTIVE in statuses else User.id.in_(sub)


async def admins(db: AsyncSession, app: str) -> list[User]:
    return list((await db.execute(select(User).where(admin_filter(app), User.is_active.is_(True))
                                  .order_by(User.id))).scalars())


async def _initial_status(db: AsyncSession, user, app: str) -> str:
    if app in ("chapote", "music"):
        return ACTIVE
    if app == "cm":
        from src.services import cm_launch
        if is_owner(user) or cm_launch.is_team(user) or cm_launch.available() or await cm_launch.invited(db, user):
            return ACTIVE
        return WAITLIST
    return BLOCKED if not is_owner(user) else ACTIVE


async def touch(db: AsyncSession, user, app: str, *, signup: bool = False) -> UserApp:
    """Passage d'une personne sur une app (connexion, inscription) : crée son adhésion selon la règle de l'app
    (voir l'en-tête), ou note la dernière utilisation. Pas de commit."""
    if app not in APPS:
        app = "chapote"
    if signup and not user.signup_app:
        user.signup_app = app
    row = (await db.execute(select(UserApp).where(UserApp.user_id == user.id, UserApp.app == app))).scalar_one_or_none()
    now = utcnow()
    was_active = row is not None and row.status == ACTIVE
    if row is None:
        st = await _initial_status(db, user, app)
        row = UserApp(user_id=user.id, app=app, first_seen_at=now, last_seen_at=now, status=st,
                      role=ADMIN if is_owner(user) else MEMBER, joined_at=now if st == ACTIVE else None)
        db.add(row)
    else:
        row.last_seen_at = now
        if row.status == WAITLIST and app == "cm" and await _initial_status(db, user, app) == ACTIVE:
            row.status, row.joined_at = ACTIVE, now
    await db.flush()
    await _activated(db, user, app, was_active, row, None)
    await load(db, user, refresh=True)
    return row


async def _activated(db: AsyncSession, user, app: str, was_active: bool, row: UserApp, by_id: Optional[int]) -> None:
    """Adhésion à cm qui devient active : « MCP disponible » allumé s'il n'a jamais été réglé."""
    if app == "cm" and row.status == ACTIVE and not was_active:
        await cm_features.enable_mcp_on_activation(db, user.id, by_id)


async def ensure(db: AsyncSession, user, app: str) -> None:
    """Crée l'adhésion manquante (règle de l'app), sans noter de passage. Commit si elle a été créée."""
    if (await load(db, user)).get(app) is None:
        await touch(db, user, app)
        await db.commit()


async def set_membership(db: AsyncSession, user: User, app: str, *, status: Optional[str] = None,
                         role: Optional[str] = None, by_id: Optional[int] = None) -> UserApp:
    """Change l'état ou le rôle d'une personne dans une app (crée l'adhésion au besoin). Le propriétaire de la
    plateforme reste admin et membre de tout. `by_id` : l'admin qui fait le changement (trace de « MCP disponible »
    allumé à l'activation sur cm). Pas de commit."""
    if app not in APPS:
        raise ValueError(app)
    if status is not None and status not in STATUSES:
        raise ValueError(status)
    if role is not None and role not in ROLES:
        raise ValueError(role)
    if is_owner(user):
        status, role = ACTIVE, ADMIN
    row = (await db.execute(select(UserApp).where(UserApp.user_id == user.id, UserApp.app == app))).scalar_one_or_none()
    now = utcnow()
    was_active = row is not None and row.status == ACTIVE
    if row is None:
        row = UserApp(user_id=user.id, app=app, first_seen_at=now, last_seen_at=now,
                      status=status or ACTIVE, role=role or MEMBER)
        db.add(row)
    else:
        if status is not None:
            row.status = status
        if role is not None:
            row.role = role
    if row.status == ACTIVE and row.joined_at is None:
        row.joined_at = now
    if row.status != ACTIVE and status is not None:
        row.joined_at = None
    if app == "chapote" and role is not None:
        user.is_superadmin = row.role == ADMIN
    await db.flush()
    await _activated(db, user, app, was_active, row, by_id)
    await load(db, user, refresh=True)
    return row


def out(user) -> list[dict]:
    """Adhésions lisibles de la personne (après `load`) : [{app, status, role}] pour chaque app où elle a une ligne
    (propriétaire : toutes)."""
    res = []
    for app in APPS:
        m = _of(user, app)
        if is_owner(user):
            res.append({"app": app, "status": ACTIVE, "role": ADMIN})
        elif m is not None:
            role = ADMIN if is_admin(user, app) else m[1]
            res.append({"app": app, "status": m[0], "role": role})
        elif app == "chapote" and is_admin(user, app):
            res.append({"app": app, "status": ACTIVE, "role": ADMIN})
    return res


# ------------------------------------------------------------------ contrôles des routes ---

async def enforce_admin_2fa(request: Request, db: AsyncSession, user) -> None:
    """2FA obligatoire pour l'administration de toute app (production) : un second facteur configuré, et une session
    qui l'a franchi (claim `mfa`). Refus 403 `twofa_setup_required` / `twofa_session_required`, reconnus des fronts."""
    from src.core.security import session_has_mfa, user_has_2fa
    if settings.is_production and settings.TWOFA_ENFORCE_ADMIN:
        if not await user_has_2fa(db, user):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "twofa_setup_required")
        if not session_has_mfa(request):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "twofa_session_required")


_DEPS: dict = {}


def require_admin(app: str):
    """Dépendance FastAPI : admin de `app` (fixée par le routeur, jamais lue de la requête), 2FA comprise.
    Une seule fonction par app (les tests peuvent la remplacer par dependency_overrides)."""
    if app in _DEPS:
        return _DEPS[app]
    from src.core.database import get_db
    from src.core.security import get_current_user

    async def dep(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> User:
        if not await is_admin_db(db, user, app):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
        await enforce_admin_2fa(request, db, user)
        return user

    dep.__name__ = f"require_admin_{app}"
    _DEPS[app] = dep
    return dep
