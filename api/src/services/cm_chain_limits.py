"""Plafonds du plan pour Chain Maker (docs/CM_CHAIN_PLANS.md §3), comptés en SQL à chaque décision, sans cache :

- `chain_rules` : règles du tiroir de la personne, actives ou non, contrôlé à la création seulement (`check_rules`) ;
- `chain_runs_month` : exécutions jouées (`COUNTED`) de la personne depuis le début du mois civil de Paris, toutes
  règles, celles des règles supprimées comprises, y compris leurs attentes annulées par la suppression (`error` =
  `RULE_DELETED`) (`over_runs`) ;
- `clip_jobs_month` : réservations `clip.job.reserved` de la personne depuis le début du mois (`clip_jobs_month`),
  sous le verrou propre à Clip Maker.

Les comptes des règles et des exécutions se font sous `pg_advisory_xact_lock(LOCK_CLASS, personne)`, gardé jusqu'à
la fin de la transaction de l'appelant : deux réservations simultanées ne dépassent pas le plafond si l'appelant
écrit puis valide aussitôt, sans appel réseau entre les deux. Une erreur de compte remonte : rien n'est réservé.
Sans plan, ou limite nulle dans le plan : aucun compte, aucun verrou."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, Optional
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
RULE_DELETED = "rule_deleted"   # `error` d'une exécution annulée par la suppression de sa règle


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


def _rules_where() -> tuple:
    return (CmChainRule.organization_id.is_(None),)


def _runs_where(now: Optional[datetime]) -> tuple:
    return (CmChainRun.organization_id.is_(None), CmChainRun.started_at >= month_start(now),
            # Une attente annulée par la suppression de sa règle avait commencé : supprimer une règle ne rend pas de
            # quota. Celles annulées pour une autre raison (règle désactivée, arrêtée) ne comptent pas.
            or_(CmChainRun.status.in_(COUNTED),
                and_(CmChainRun.status == "cancelled", CmChainRun.error == RULE_DELETED)))


def _clip_where(now: Optional[datetime]) -> tuple:
    return (CmEvent.key == CLIP_RESERVED, CmEvent.organization_id.is_(None), CmEvent.occurred_at >= month_start(now))


async def _count(db, model, conds: tuple, user_id: int) -> int:
    return (await db.execute(select(func.count()).select_from(model).where(
        *conds, model.owner_user_id == user_id))).scalar_one()


async def _count_by_user(db, model, conds: tuple, user_ids: Iterable[int]) -> dict[int, int]:
    ids = sorted(set(user_ids))
    out = dict.fromkeys(ids, 0)
    if ids:
        rows = await db.execute(select(model.owner_user_id, func.count()).where(
            *conds, model.owner_user_id.in_(ids)).group_by(model.owner_user_id))
        out.update({uid: int(n) for uid, n in rows.all()})
    return out


async def rules_count(db, user_id: int) -> int:
    return await _count(db, CmChainRule, _rules_where(), user_id)


async def runs_month(db, user_id: int, now: Optional[datetime] = None) -> int:
    return await _count(db, CmChainRun, _runs_where(now), user_id)


async def clip_jobs_month(db, user_id: int, now: Optional[datetime] = None) -> int:
    return await _count(db, CmEvent, _clip_where(now), user_id)


async def rules_count_by_user(db, user_ids: Iterable[int]) -> dict[int, int]:
    """`rules_count` de chaque personne de `user_ids` en une requête ; 0 pour qui n'a rien."""
    return await _count_by_user(db, CmChainRule, _rules_where(), user_ids)


async def runs_month_by_user(db, user_ids: Iterable[int], now: Optional[datetime] = None) -> dict[int, int]:
    return await _count_by_user(db, CmChainRun, _runs_where(now), user_ids)


async def clip_jobs_month_by_user(db, user_ids: Iterable[int], now: Optional[datetime] = None) -> dict[int, int]:
    return await _count_by_user(db, CmEvent, _clip_where(now), user_ids)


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
