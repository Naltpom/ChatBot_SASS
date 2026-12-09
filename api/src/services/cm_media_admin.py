"""Administration du stockage des médias de cm (routes `/api/cm/admin/storage…` de routers/cm_admin_storage.py ;
docs/STOCKAGE_MEDIAS.md « Administration »).

- `overview` : quota par défaut, espace total utilisé, objets, plafond global, tiroirs presque pleins et pleins,
  nombre d'exceptions.
- `set_default_quota` : quota par défaut (`cm_media_settings`, null ou 0 = sans limite).
- `list_quotas` / `set_user_quota` / `delete_user_quota` : exceptions par personne (`cm_media_user_quotas`, 0 = sans
  limite), avec la note et la personne qui l'a posée.
- Une baisse effective de quota (défaut, exception, retour à un défaut plus bas) reprend à zéro le préavis de 30 jours
  des tiroirs déjà pleins qu'elle touche (cm_media_quota.restart_notice).
- `quota_impact` : avant de baisser un quota, tiroirs qui le dépasseraient et octets au-delà (rotation passive après
  le préavis de cm_media_quota.FULL_NOTICE).
- `series` : journal `cm_media_events`, et ses totaux par jour au-delà de 24 mois (`cm_media_daily`), agrégé par
  jour de Paris : octets ajoutés, retirés, net, et espace occupé en fin de jour (cumul depuis le début du journal) ;
  global, ou les tiroirs d'une personne (le sien et ceux des équipes dont elle est propriétaire, comme le quota).
  Les lignes anonymes (comptes supprimés) ne comptent que dans le global ; le report des totaux de plus de 5 ans,
  seulement dans l'espace occupé.
- `monthly` : octets déposés (`upload`, journal et totaux par jour) par mois de Paris et par type de média, total,
  personnes qui ont déposé (les tiroirs anonymes comptent pour une), moyenne par personne ; ou ceux d'une personne.

Aucun journal d'administration n'existe dans cm : un changement de quota garde son auteur (`updated_by_id`,
`set_by_id`) et passe dans le journal applicatif (identifiants seulement).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import Date, cast, func, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm_media import (
    KIND_CARRY_OVER, KIND_UPLOAD, SETTINGS_ROW_ID, STATE_ALMOST_FULL, STATE_FULL, CmMediaDaily, CmMediaEvent,
    CmMediaObject, CmMediaSettings, CmMediaStorage, CmMediaUserQuota,
)
from src.models.user import Organization, User
from src.services import cm_media_quota
from src.services import cm_media_store

logger = logging.getLogger(__name__)

PARIS = ZoneInfo("Europe/Paris")
SERIES_DEFAULT_DAYS = 90
SERIES_MAX_DAYS = 731
MONTHLY_DEFAULT = 12
MONTHLY_MAX = 36
PAGE_SIZE = 50


class PeriodError(ValueError):
    pass


def _paris_day(col):
    """Jour de Paris d'un horodatage UTC sans fuseau."""
    return cast(func.timezone(PARIS.key, func.timezone("UTC", col)), Date)


def _utc_start(day: date) -> datetime:
    """Minuit de Paris de `day`, en UTC sans fuseau (comme les colonnes)."""
    return datetime.combine(day, time(0), PARIS).astimezone(timezone.utc).replace(tzinfo=None)


def today_paris() -> date:
    return utcnow().replace(tzinfo=timezone.utc).astimezone(PARIS).date()


def period(days: Optional[int], start: Optional[date], end: Optional[date]) -> tuple[date, date]:
    """Jours de Paris inclus. Par défaut les `SERIES_DEFAULT_DAYS` derniers jours ; `start`/`end` explicites
    priment sur `days`."""
    today = today_paris()
    end = end or today
    if end > today:
        raise PeriodError("La fin de la période ne peut pas être dans le futur.")
    if start is None:
        start = end - timedelta(days=(days or SERIES_DEFAULT_DAYS) - 1)
    if start > end:
        raise PeriodError("Le début de la période doit précéder sa fin.")
    if (end - start).days + 1 > SERIES_MAX_DAYS:
        raise PeriodError(f"Période de {SERIES_MAX_DAYS} jours au plus.")
    return start, end


def _person_conds(model, user_id: Optional[int]) -> list:
    """Tiroirs d'une personne : le sien et ceux des équipes dont elle est propriétaire."""
    if user_id is None:
        return []
    teams = select(Organization.id).where(Organization.owner_user_id == user_id)
    return [or_(model.owner_user_id == user_id, model.organization_id.in_(teams))]


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


def _who(u: Optional[User]) -> Optional[dict]:
    return {"id": u.id, "email": u.email, "name": u.name} if u is not None else None


# --------------------------------------------------------------------------
# Quota par défaut et état global
# --------------------------------------------------------------------------

async def _settings(db: AsyncSession, create: bool = False) -> Optional[CmMediaSettings]:
    row = await db.get(CmMediaSettings, SETTINGS_ROW_ID)
    if row is None and create:
        row = CmMediaSettings(id=SETTINGS_ROW_ID)
        db.add(row)
    return row


async def overview(db: AsyncSession) -> dict:
    row = await _settings(db)
    states = dict((await db.execute(select(CmMediaStorage.state, func.count()).where(
        CmMediaStorage.state.in_([STATE_ALMOST_FULL, STATE_FULL])).group_by(CmMediaStorage.state))).all())
    exceptions = (await db.execute(select(func.count()).select_from(CmMediaUserQuota))).scalar_one()
    by = await db.get(User, row.updated_by_id) if row is not None and row.updated_by_id else None
    return {"store": "s3" if cm_media_quota.enabled() else "local",
            "default_quota_bytes": (row.default_quota_bytes or None) if row is not None else None,
            "default_updated_at": _iso(row.updated_at) if row is not None and row.updated_by_id else None,
            "default_updated_by": _who(by),
            **await cm_media_quota.media_storage(db),
            "drawers_almost_full": int(states.get(STATE_ALMOST_FULL, 0)),
            "drawers_full": int(states.get(STATE_FULL, 0)), "exceptions": int(exceptions)}


async def set_default_quota(db: AsyncSession, quota_bytes: Optional[int], by: User) -> dict:
    row = await _settings(db, create=True)
    before = row.default_quota_bytes
    row.default_quota_bytes = quota_bytes or None
    row.updated_by_id = by.id
    row.updated_at = utcnow()
    if cm_media_quota.lowers(before or None, row.default_quota_bytes):
        await db.flush()
        await cm_media_quota.restart_notice(db, None, row.updated_at)
    await db.commit()
    logger.info("cm : quota par défaut du stockage %s → %s octets (admin %s)", before, row.default_quota_bytes, by.id)
    return await overview(db)


async def quota_impact(db: AsyncSession, quota_bytes: int, user_id: Optional[int]) -> dict:
    """Effet d'un quota de `quota_bytes` (0 = sans limite) : sur les tiroirs d'une personne (`user_id`, le sien et
    ceux des équipes dont elle est propriétaire), sinon sur ceux qui suivent le quota par défaut (personne sans
    exception ; les tiroirs anonymes n'ont pas de quota)."""
    person = func.coalesce(CmMediaObject.owner_user_id, Organization.owner_user_id)
    q = (select(func.sum(CmMediaObject.bytes))
         .outerjoin(Organization, Organization.id == CmMediaObject.organization_id)
         .where(CmMediaObject.deleted_at.is_(None))
         .group_by(CmMediaObject.organization_id, CmMediaObject.owner_user_id))
    if user_id is not None:
        q = q.where(person == user_id)
    else:
        q = q.where(person.is_not(None), person.not_in(select(CmMediaUserQuota.user_id)))
    used = [int(u or 0) for u in (await db.execute(q)).scalars()]
    over = [u - quota_bytes for u in used if quota_bytes and u > quota_bytes]
    return {"quota_bytes": quota_bytes or None, "user_id": user_id, "drawers": len(used),
            "drawers_over": len(over), "bytes_over": sum(over),
            "notice_days": cm_media_quota.FULL_NOTICE.days}


# --------------------------------------------------------------------------
# Exceptions par personne
# --------------------------------------------------------------------------

async def _quota_rows(db: AsyncSession, rows: list[tuple[CmMediaUserQuota, User]]) -> list[dict]:
    ids = [q.user_id for q, _ in rows]
    used = dict((await db.execute(select(CmMediaObject.owner_user_id, func.sum(CmMediaObject.bytes)).where(
        CmMediaObject.owner_user_id.in_(ids), CmMediaObject.deleted_at.is_(None))
        .group_by(CmMediaObject.owner_user_id))).all()) if ids else {}
    setters = {u.id: u for u in (await db.execute(select(User).where(
        User.id.in_({q.set_by_id for q, _ in rows if q.set_by_id})))).scalars()} if rows else {}
    return [{"user_id": q.user_id, "email": u.email, "name": u.name, "quota_bytes": int(q.quota_bytes),
             "unlimited": not q.quota_bytes, "note": q.note, "used_bytes": int(used.get(q.user_id) or 0),
             "set_by": _who(setters.get(q.set_by_id)), "updated_at": _iso(q.updated_at)} for q, u in rows]


async def list_quotas(db: AsyncSession, q: Optional[str], offset: int) -> dict:
    base = select(CmMediaUserQuota, User).join(User, User.id == CmMediaUserQuota.user_id)
    if q:
        like = f"%{q.strip()}%"
        base = base.where(or_(User.email.ilike(like), User.name.ilike(like)))
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    rows = (await db.execute(base.order_by(User.email, User.id).offset(offset).limit(PAGE_SIZE))).all()
    return {"items": await _quota_rows(db, [tuple(r) for r in rows]), "total": int(total), "offset": offset,
            "limit": PAGE_SIZE}


async def user_quota(db: AsyncSession, user_id: int) -> Optional[dict]:
    row = (await db.execute(select(CmMediaUserQuota, User).join(User, User.id == CmMediaUserQuota.user_id)
                            .where(CmMediaUserQuota.user_id == user_id))).first()
    return (await _quota_rows(db, [tuple(row)]))[0] if row else None


async def set_user_quota(db: AsyncSession, target: User, quota_bytes: int, note: Optional[str], by: User) -> dict:
    row = await db.get(CmMediaUserQuota, target.id)
    effective = (row.quota_bytes or None) if row is not None else await cm_media_store.default_quota_bytes(db)
    if row is None:
        row = CmMediaUserQuota(user_id=target.id)
        db.add(row)
    before = row.quota_bytes
    row.quota_bytes, row.note = quota_bytes, (note or "").strip() or None
    row.set_by_id, row.updated_at = by.id, utcnow()
    if cm_media_quota.lowers(effective, quota_bytes or None):
        await cm_media_quota.restart_notice(db, target.id, row.updated_at)
    await db.commit()
    logger.info("cm : quota de stockage de %s %s → %s octets (admin %s)", target.id, before, quota_bytes, by.id)
    return await user_quota(db, target.id)


async def delete_user_quota(db: AsyncSession, user_id: int, by: User) -> bool:
    row = await db.get(CmMediaUserQuota, user_id)
    if row is None:
        return False
    before = row.quota_bytes or None
    await db.delete(row)
    if cm_media_quota.lowers(before, await cm_media_store.default_quota_bytes(db)):
        await cm_media_quota.restart_notice(db, user_id)
    await db.commit()
    logger.info("cm : exception de quota de stockage de %s retirée (admin %s)", user_id, by.id)
    return True


# --------------------------------------------------------------------------
# Courbes du journal
# --------------------------------------------------------------------------

async def _sum(db: AsyncSession, q) -> int:
    return int((await db.execute(q)).scalar_one() or 0)


async def series(db: AsyncSession, start: date, end: date, user_id: Optional[int] = None) -> dict:
    """Journal détaillé et totaux des jours anciens (`cm_media_daily`) additionnés : le cumul reste juste."""
    lo, hi = _utc_start(start), _utc_start(end + timedelta(days=1))
    ev, dl = _person_conds(CmMediaEvent, user_id), _person_conds(CmMediaDaily, user_id)
    before = await _sum(db, select(func.sum(CmMediaEvent.bytes)).where(CmMediaEvent.created_at < lo, *ev)) \
        + await _sum(db, select(func.sum(CmMediaDaily.bytes)).where(
            or_(CmMediaDaily.day < start, CmMediaDaily.kind == KIND_CARRY_OVER), *dl))
    rows: dict[date, list[int]] = {}
    for model, day, cond in (
            (CmMediaEvent, _paris_day(CmMediaEvent.created_at),
             [CmMediaEvent.created_at >= lo, CmMediaEvent.created_at < hi, *ev]),
            (CmMediaDaily, CmMediaDaily.day, [CmMediaDaily.day >= start, CmMediaDaily.day <= end,
                                              CmMediaDaily.kind != KIND_CARRY_OVER, *dl])):
        added = func.coalesce(func.sum(model.bytes).filter(model.bytes > 0), 0)
        removed = func.coalesce(func.sum(-model.bytes).filter(model.bytes < 0), 0)
        for d, a, r in (await db.execute(select(day.label("day"), added, removed).where(*cond).group_by(day))).all():
            got = rows.setdefault(d, [0, 0])
            got[0] += int(a)
            got[1] += int(r)
    out, total = [], before
    for i in range((end - start).days + 1):
        d = start + timedelta(days=i)
        a, r = rows.get(d, (0, 0))
        total += a - r
        out.append({"day": d.isoformat(), "added_bytes": a, "removed_bytes": r, "net_bytes": a - r,
                    "total_bytes": total})
    return {"start": start.isoformat(), "end": end.isoformat(), "user_id": user_id, "start_total_bytes": before,
            "days": out}


def _months_back(n: int) -> tuple[date, date]:
    today = today_paris()
    y, m = today.year, today.month - (n - 1)
    while m <= 0:
        y, m = y - 1, m + 12
    return date(y, m, 1), today


async def monthly(db: AsyncSession, months: int, user_id: Optional[int] = None) -> dict:
    start, end = _months_back(months)
    parts = []
    for model, local, since in (
            (CmMediaEvent, func.timezone(PARIS.key, func.timezone("UTC", CmMediaEvent.created_at)),
             CmMediaEvent.created_at >= _utc_start(start)),
            (CmMediaDaily, CmMediaDaily.day, CmMediaDaily.day >= start)):
        parts.append(select(func.to_char(func.date_trunc("month", local), "YYYY-MM").label("month"),
                            model.media_type.label("media_type"), model.bytes.label("bytes"),
                            func.coalesce(model.owner_user_id, Organization.owner_user_id).label("person"))
                     .select_from(model).outerjoin(Organization, Organization.id == model.organization_id)
                     .where(model.kind == KIND_UPLOAD, model.bytes > 0, since))
    u = union_all(*parts).subquery()
    # Tiroirs anonymes (comptes supprimés) : comptés ensemble comme une seule personne.
    persons = func.count(func.distinct(func.coalesce(u.c.person, 0)))
    q = (select(u.c.month, u.c.media_type, func.sum(u.c.bytes), persons)
         .group_by(u.c.month, u.c.media_type).order_by(u.c.month, u.c.media_type))
    if user_id is not None:
        q = q.where(u.c.person == user_id)
    items = [{"month": m, "media_type": t, "bytes": int(b), "persons": int(p),
              "average_bytes": int(b) // int(p) if p else 0} for m, t, b, p in (await db.execute(q)).all()]
    return {"start": start.strftime("%Y-%m"), "end": end.strftime("%Y-%m"), "user_id": user_id, "items": items}
