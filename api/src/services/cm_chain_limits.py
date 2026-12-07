"""Plafonds du plan pour Chain Maker (docs/CM_CHAIN_PLANS.md §3), comptés en SQL à chaque décision, sans cache :

- `chain_rules` : règles du tiroir de la personne, actives ou non, contrôlé à la création seulement (`check_rules`) ;
- `chain_runs_month` : exécutions jouées (`COUNTED`) de la personne depuis le début du mois civil de Paris, toutes
  règles, celles des règles supprimées comprises, y compris leurs attentes annulées par la suppression (`over_runs`) ;
- `clip_jobs_month` : réservations `clip.job.reserved` de la personne depuis le début du mois (`clip_jobs_month`),
  sous le verrou propre à Clip Maker.

Les comptes des règles et des exécutions se font sous `pg_advisory_xact_lock(LOCK_CLASS, personne)`, gardé jusqu'à
la fin de la transaction de l'appelant : deux réservations simultanées ne dépassent pas le plafond si l'appelant
écrit puis valide aussitôt, sans appel réseau entre les deux. Une erreur de compte remonte : rien n'est réservé.
Sans plan, ou limite nulle dans le plan : aucun compte, aucun verrou."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select

from src.core.time import utcnow
from src.models.cm_chain import CmChainRule, CmChainRun
from src.models.cm_events import CmEvent
from src.services import cm_plans
from src.services.bricks.chain import COUNTED

LOCK_CLASS = 0x63506C6E        # pg_advisory_xact_lock(classe, personne) : « cPln »
PARIS = ZoneInfo("Europe/Paris")
CLIP_RESERVED = "clip.job.reserved"


def month_start(now: Optional[datetime] = None) -> datetime:
    """Début du mois civil de Paris contenant `now` (UTC sans fuseau), en UTC sans fuseau."""
    local = (now or utcnow()).replace(tzinfo=timezone.utc).astimezone(PARIS)
    start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(timezone.utc).replace(tzinfo=None)


def rules_full(limit: int) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, {
        "code": "plan_limit", "limit": limit,
        "message": f"Votre plan permet {limit} automatisations : supprimez-en une pour en créer une autre."})


async def lock(db, user_id: int) -> None:
    await db.execute(select(func.pg_advisory_xact_lock(LOCK_CLASS, user_id)))


async def rules_count(db, user_id: int) -> int:
    return (await db.execute(select(func.count()).select_from(CmChainRule).where(
        CmChainRule.organization_id.is_(None), CmChainRule.owner_user_id == user_id))).scalar_one()


async def runs_month(db, user_id: int, now: Optional[datetime] = None) -> int:
    return (await db.execute(select(func.count()).select_from(CmChainRun).where(
        CmChainRun.owner_user_id == user_id, CmChainRun.organization_id.is_(None),
        CmChainRun.started_at >= month_start(now),
        # Une attente annulée par la suppression de sa règle avait commencé : supprimer une règle ne rend pas de quota.
        or_(CmChainRun.status.in_(COUNTED), and_(CmChainRun.status == "cancelled", CmChainRun.rule_id.is_(None)))
    ))).scalar_one()


async def clip_jobs_month(db, user_id: int, now: Optional[datetime] = None) -> int:
    return (await db.execute(select(func.count()).select_from(CmEvent).where(
        CmEvent.key == CLIP_RESERVED, CmEvent.organization_id.is_(None), CmEvent.owner_user_id == user_id,
        CmEvent.occurred_at >= month_start(now)))).scalar_one()


async def check_rules(db, user_id: Optional[int], cache: Optional[dict] = None) -> None:
    """403 `plan_limit` (avec `limit`) si la personne a déjà autant de règles que son plan en permet ; sinon le verrou
    reste pris jusqu'au commit de la règle créée."""
    if user_id is None:
        return
    limit = await cm_plans.limit_of(db, user_id, "chain_rules", cache)
    if limit is None:
        return
    await lock(db, user_id)
    if await rules_count(db, user_id) >= limit:
        raise rules_full(limit)


async def over_runs(db, user_id: Optional[int], cache: Optional[dict] = None) -> bool:
    """Vrai si une exécution de plus dépasserait `chain_runs_month` ; le verrou reste pris jusqu'au commit de la
    réservation."""
    if user_id is None:
        return False
    limit = await cm_plans.limit_of(db, user_id, "chain_runs_month", cache)
    if limit is None:
        return False
    await lock(db, user_id)
    return await runs_month(db, user_id) >= limit


async def clip_jobs_limit(db, user_id: int) -> Optional[int]:
    """`clip_jobs_month` du plan si la personne l'a atteint, sinon None. À appeler sous le verrou de Clip Maker."""
    limit = await cm_plans.limit_of(db, user_id, "clip_jobs_month")
    if limit is None or await clip_jobs_month(db, user_id) < limit:
        return None
    return limit
