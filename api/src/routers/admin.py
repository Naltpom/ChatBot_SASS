"""Back-office superadmin (staff) : vue sur tous les clients, leurs
bots, leurs membres ; activation/desactivation.

Pour CONFIGURER un bot client, l'admin utilise les memes endpoints /api/bots/*
que les clients (require_org_access laisse passer les superadmins) — le
frontend ouvre simplement la page bot normale.
"""
from datetime import datetime, timedelta
from typing import Optional

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import VISITOR_SOURCES
from src.core.database import get_db
from src.core.security import get_current_user, require_superadmin
from src.core.time import utcnow
from src.models.bot import Bot, BotOut
from src.models.conversation import Message
from src.models.user import Membership, Organization, User, UserApp
from src.services import memberships

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_superadmin)])


class AdminOrgPatch(BaseModel):
    name: Optional[str] = None
    is_active: Optional[bool] = None


def _last_n_months(now: datetime, n: int = 6) -> list[tuple[int, int]]:
    """Les `n` derniers mois calendaires (couples (annee, mois)), du plus ancien
    au plus recent, mois courant inclus."""
    months: list[tuple[int, int]] = []
    y, m = now.year, now.month
    for _ in range(n):
        months.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    months.reverse()
    return months


async def _signups_by_month(db: AsyncSession, months: list[tuple[int, int]]) -> list[dict]:
    """Inscriptions orgs/users agregees par mois calendaire (GROUP BY, pas de
    N+1), alignees sur `months` (zero pour les mois sans inscription)."""
    six_start = datetime(months[0][0], months[0][1], 1)

    async def _by_month(model) -> dict[str, int]:
        month_expr = func.date_trunc("month", model.created_at)
        rows = (await db.execute(
            select(month_expr, func.count())
            .where(model.created_at >= six_start)
            .group_by(month_expr)
        )).all()
        return {d.strftime("%Y-%m"): count for d, count in rows}

    org_signups = await _by_month(Organization)
    user_signups = await _by_month(User)
    return [
        {"month": f"{y:04d}-{m:02d}",
         "orgs": org_signups.get(f"{y:04d}-{m:02d}", 0),
         "users": user_signups.get(f"{y:04d}-{m:02d}", 0)}
        for y, m in months
    ]


@router.get("/stats")
async def admin_stats(db: AsyncSession = Depends(get_db)):
    """Agregats du dashboard operateur : orgs/users/bots, messages 7 jours,
    inscriptions sur 6 mois. Tout en GROUP BY (jamais de N+1). Miroir factuel
    de la base."""
    now = utcnow()

    orgs_total = (await db.execute(select(func.count(Organization.id)))).scalar() or 0
    orgs_active = (await db.execute(
        select(func.count(Organization.id)).where(Organization.is_active.is_(True))
    )).scalar() or 0

    users_total = (await db.execute(select(func.count(User.id)))).scalar() or 0
    bots_total = (await db.execute(select(func.count(Bot.id)))).scalar() or 0

    # Messages visiteurs 7 jours (whitelist source : exclut les marqueurs [lead])
    since = now - timedelta(days=7)
    msgs_7d = (await db.execute(
        select(func.count(Message.id))
        .join(Bot, Bot.id == Message.bot_id)
        .where(Message.role == "user", Message.source.in_(VISITOR_SOURCES),
               Message.created_at >= since)
    )).scalar() or 0

    signups_by_month = await _signups_by_month(db, _last_n_months(now))

    return {
        "orgs_total": orgs_total,
        "orgs_active": orgs_active,
        "orgs_suspended": orgs_total - orgs_active,
        "users_total": users_total,
        "bots_total": bots_total,
        "msgs_7d": msgs_7d,
        "signups_by_month": signups_by_month,
    }


@router.get("/organizations")
async def list_organizations(db: AsyncSession = Depends(get_db)):
    """Tous les clients avec compteurs : membres, bots, msgs 7j."""
    orgs = (await db.execute(select(Organization).order_by(Organization.created_at))).scalars().all()

    member_counts = dict((await db.execute(
        select(Membership.organization_id, func.count(Membership.id))
        .group_by(Membership.organization_id)
    )).all())
    bot_counts = dict((await db.execute(
        select(Bot.organization_id, func.count(Bot.id)).group_by(Bot.organization_id)
    )).all())
    byok_counts = dict((await db.execute(
        select(Bot.organization_id, func.count(Bot.id))
        .where(Bot.api_key_mode == "byok")
        .group_by(Bot.organization_id)
    )).all())
    since = utcnow() - timedelta(days=7)
    # Whitelist source : exclut les marqueurs systeme ([lead]...) des compteurs
    msgs7 = dict((await db.execute(
        select(Bot.organization_id, func.count(Message.id))
        .join(Bot, Bot.id == Message.bot_id)
        .where(Message.role == "user", Message.source.in_(VISITOR_SOURCES),
               Message.created_at >= since)
        .group_by(Bot.organization_id)
    )).all())
    # Email du premier admin de l'org (contact du client) — roles admin|member
    owners = {}
    for org_id, email in (await db.execute(
        select(Membership.organization_id, User.email)
        .join(User, User.id == Membership.user_id)
        .where(Membership.role == "admin")
        .order_by(Membership.created_at)
    )).all():
        owners.setdefault(org_id, email)

    out = []
    for org in orgs:
        out.append({
            "id": org.id,
            "name": org.name,
            "is_active": org.is_active,
            "created_at": org.created_at.isoformat(),
            "contact": owners.get(org.id),
            "members": member_counts.get(org.id, 0),
            "bots": bot_counts.get(org.id, 0),
            "byok": byok_counts.get(org.id, 0) > 0,
            "msgs_7d": msgs7.get(org.id, 0),
        })
    return out


@router.patch("/organizations/{org_id}")
async def patch_organization(org_id: int, body: AdminOrgPatch, db: AsyncSession = Depends(get_db)):
    org = await db.get(Organization, org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation introuvable")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(org, field, value)
    await db.commit()
    return {"id": org.id, "name": org.name, "is_active": org.is_active}


@router.get("/organizations/{org_id}/bots", response_model=list[BotOut])
async def org_bots(org_id: int, db: AsyncSession = Depends(get_db)):
    from src.routers.bots_helpers import attach_week_stats
    from src.services.usage_service import bots_week_stats

    result = await db.execute(select(Bot).where(Bot.organization_id == org_id).order_by(Bot.created_at))
    week = await bots_week_stats(db, org_id)
    out = []
    for b in result.scalars().all():
        out.append(attach_week_stats(BotOut.from_bot(b), b.id, week))
    return out


@router.get("/organizations/{org_id}/members")
async def org_members(org_id: int, db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == org_id)
        .order_by(User.name)
    )).all()
    return [{"id": u.id, "name": u.name, "email": u.email, "role": role,
             "auth_source": u.auth_source, "is_active": u.is_active} for u, role in rows]


async def _apps_by_user(db: AsyncSession, ids: list[int]) -> dict[int, dict[str, tuple[str, str]]]:
    out: dict[int, dict[str, tuple[str, str]]] = {i: {} for i in ids}
    if ids:
        for uid, app, st, role in (await db.execute(select(UserApp.user_id, UserApp.app, UserApp.status, UserApp.role)
                                                    .where(UserApp.user_id.in_(ids)))).all():
            out.setdefault(uid, {})[app] = (st, role)
    return out


def _user_row(u: User, apps: dict[str, tuple[str, str]]) -> dict:
    setattr(u, "_chapote_apps", apps)
    return {
        "id": u.id, "name": u.name, "email": u.email, "nickname": u.nickname,
        "first_name": u.first_name, "last_name": u.last_name,
        "birth_date": u.birth_date.isoformat() if u.birth_date else None,
        "auth_source": u.auth_source,
        # `is_superadmin` : admin de chapote.fr (nom gardé pour le site).
        "is_superadmin": memberships.is_admin(u, "chapote"), "is_platform_owner": memberships.is_owner(u),
        "is_active": u.is_active, "signup_app": u.signup_app,
        "created_at": u.created_at.isoformat() if u.created_at else None,
        "last_login": u.last_login.isoformat() if u.last_login else None,
        "member": memberships.is_member(u, "chapote"),
        "memberships": memberships.out(u),
    }


@router.get("/users")
async def list_users(scope: Literal["chapote", "all"] = "chapote", q: Optional[str] = Query(None, max_length=100),
                     db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Comptes de chapote.fr (ses membres : pas les personnes venues seulement de cm ou de music). `scope=all` :
    la console de tous les comptes Chapote avec leurs adhésions à chaque app (propriétaire de la plateforme)."""
    if scope == "all" and not memberships.is_owner(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé au propriétaire de la plateforme.")
    stmt = select(User)
    if scope == "chapote":
        stmt = stmt.where(memberships.member_filter("chapote", (memberships.ACTIVE, memberships.BLOCKED)))
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.email).like(like), func.lower(User.name).like(like)))
    users = (await db.execute(stmt.order_by(User.created_at))).scalars().all()
    apps = await _apps_by_user(db, [u.id for u in users])
    return [_user_row(u, apps.get(u.id, {})) for u in users]


class AppMembershipIn(BaseModel):
    status: Optional[Literal["active", "waitlist", "blocked"]] = None
    role: Optional[Literal["member", "admin", "service"]] = None


@router.put("/users/{user_id}/apps/{app}")
async def set_user_app(user_id: int, app: Literal["chapote", "cm", "music", "emails"], body: AppMembershipIn,
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Adhésion d'un compte à une app : chapote.fr par ses admins ; les autres apps depuis cette console par le
    propriétaire de la plateforme seulement (sinon : l'administration de chaque app). Le propriétaire ne se change
    pas ; on ne se retire pas soi-même l'administration."""
    if app != "chapote" and not memberships.is_owner(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé au propriétaire de la plateforme.")
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable.")
    if memberships.is_owner(target):
        raise HTTPException(status.HTTP_409_CONFLICT, "Le propriétaire de la plateforme reste admin de chaque app.")
    if target.id == user.id and (body.role in ("member", "service") or (body.status and body.status != "active")):
        raise HTTPException(status.HTTP_409_CONFLICT, "Vous ne pouvez pas vous retirer vous-même l'administration.")
    if app == "cm" and body.status is not None:
        from src.services import cm_launch
        if body.status == memberships.ACTIVE:
            await cm_launch.grant(db, target, target.cm_access if target.cm_access in cm_launch.GRANTED else "beta",
                                  user.id)
        else:
            target.cm_access = None
            await memberships.set_membership(db, target, app, status=body.status, by_id=user.id)
    elif body.status is not None:
        await memberships.set_membership(db, target, app, status=body.status, by_id=user.id)
    if body.role is not None:
        await memberships.set_membership(db, target, app, role=body.role, by_id=user.id)
    await db.commit()
    await db.refresh(target)
    apps = await _apps_by_user(db, [target.id])
    return _user_row(target, apps.get(target.id, {}))
