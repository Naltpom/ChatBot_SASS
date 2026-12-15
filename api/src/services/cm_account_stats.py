"""Relevés de chiffres des comptes de cm et filtre SQL par comptes, communs aux comptes, statistiques et exports."""
from datetime import timedelta
from typing import Optional

from sqlalchemy import and_, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import (
    CmAccountStat,
)
from src.services import cm_clients
from src.cm import platforms


def _metrics() -> dict[str, list[str]]:
    return {p: m for p, m in METRICS.items() if cm_clients.shows(p)}


async def _latest_stats(db: AsyncSession, platform: str, account_id: int, days: int):
    rows = (await db.execute(
        select(CmAccountStat).where(CmAccountStat.platform == platform, CmAccountStat.account_id == account_id)
        .order_by(CmAccountStat.day.desc()).limit(days + 1)
    )).scalars().all()
    if not rows:
        return None, None
    since = utcnow().date() - timedelta(days=days)
    previous = next((r for r in rows if r.day <= since), rows[-1] if len(rows) > 1 else None)
    return rows[0], previous


async def _latest_stats_bulk(db: AsyncSession, accounts, days: int) -> dict:
    """Comme `_latest_stats`, pour tous les comptes en 3 requêtes (au lieu d'une par compte) :
    {(plateforme, id): (dernier relevé, relevé de référence il y a `days` jours ou None)}."""
    if not accounts:
        return {}
    since = utcnow().date() - timedelta(days=days)
    scope = _account_filter(CmAccountStat, accounts)

    async def distinct(*conds, newest: bool):
        order = CmAccountStat.day.desc() if newest else CmAccountStat.day.asc()
        rows = (await db.execute(
            select(CmAccountStat).where(scope, *conds)
            .distinct(CmAccountStat.platform, CmAccountStat.account_id)
            .order_by(CmAccountStat.platform, CmAccountStat.account_id, order))).scalars().all()
        return {(r.platform, r.account_id): r for r in rows}

    latest = await distinct(newest=True)
    before = await distinct(CmAccountStat.day <= since, newest=True)
    after = await distinct(CmAccountStat.day > since, newest=False)
    out = {}
    for k, stat in latest.items():
        prev = before.get(k) or after.get(k)
        out[k] = (stat, prev if prev is not None and prev.id != stat.id else None)
    return out


def _sort_rows(rows: list, sort: str, order: str, value) -> list:
    """Tri stable, valeurs absentes toujours en fin de liste."""
    present = [r for r in rows if value(r) is not None]
    missing = [r for r in rows if value(r) is None]
    present.sort(key=value, reverse=order == "desc")
    return present + missing


def _account_filter(model, accounts, platform: Optional[str] = None, account_id: Optional[int] = None):
    conds = []
    for p in platforms.NAMES:
        if platform and p != platform:
            continue
        ids = [a.id for pl, a in accounts if pl == p and (account_id is None or a.id == account_id)]
        if ids:
            conds.append(and_(model.platform == p, model.account_id.in_(ids)))
    return or_(*conds) if conds else false()
# Chiffres que chaque plateforme fournit réellement par vidéo (API officielles) : {"tiktok": [...], ...}, ordre du
# registre. Chaque plateforme déclare stats_metrics (vide : aucun chiffre lisible) : GET /stats lit METRICS[p] pour
# chaque compte du périmètre.
METRICS = {a.name: list(a.stats_metrics) for a in platforms.ALL if a.stats_metrics is not None}
