"""Surveillance des copies de la base, lancée une fois par heure par cm_jobs.housekeeping.

Le service de copie note ses passages dans `db_backup_runs` ; l'API n'a pas les clés du stockage et ne voit que cette
table. Un e-mail part aux admins de chapote (superadmins compris) pour :
- une copie en échec (`failed`) ;
- une copie dont le contrôle de restauration a échoué (`ok`, `restore_ok` faux) ;
- une copie sans résultat de contrôle plus de RESTORE_LIMIT après sa fin (`ok`, `restore_ok` vide : contrôle
  interrompu, service arrêté pendant le contrôle) ;
- un passage resté `running` plus de RUNNING_LIMIT, passé en `failed` (`interrupted`) ;
- aucune copie réussie depuis DB_BACKUP_MAX_AGE_HOURS (service arrêté ou jamais lancé) : ligne `missing`, au plus
  une par MISSING_EVERY.
Chaque ligne n'est alertée qu'une fois. DB_BACKUP_MAX_AGE_HOURS à 0 : aucune surveillance (dev, CI).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.db_backup import (
    STATUS_FAILED,
    STATUS_INSTALLED,
    STATUS_MISSING,
    STATUS_OK,
    STATUS_RUNNING,
    DbBackupRun,
)
from src.services import email_service, memberships

logger = logging.getLogger(__name__)

RUNNING_LIMIT = timedelta(hours=3)
RESTORE_LIMIT = timedelta(hours=3)
MISSING_EVERY = timedelta(hours=24)
ALERTS_PER_PASS = 20
CODE_INTERRUPTED = "interrupted"
CODE_NO_RECENT = "no_recent_backup"


async def watch(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Un passage de surveillance. Rend le nombre de lignes alertées."""
    max_age = settings.DB_BACKUP_MAX_AGE_HOURS
    if max_age <= 0:
        return 0
    now = now or utcnow()
    await _interrupt_stale(db, now)
    await _note_missing(db, now, timedelta(hours=max_age))
    return await _alert(db, now)


async def _interrupt_stale(db: AsyncSession, now: datetime) -> None:
    await db.execute(update(DbBackupRun)
                     .where(DbBackupRun.status == STATUS_RUNNING, DbBackupRun.started_at < now - RUNNING_LIMIT)
                     .values(status=STATUS_FAILED, error_code=CODE_INTERRUPTED, finished_at=now,
                             error="Copie interrompue : aucun résultat au bout de 3 h.")
                     .execution_options(synchronize_session=False))
    await db.commit()


async def _note_missing(db: AsyncSession, now: datetime, max_age: timedelta) -> None:
    last_good = (await db.execute(
        select(func.max(func.coalesce(DbBackupRun.finished_at, DbBackupRun.started_at)))
        .where(DbBackupRun.status.in_((STATUS_OK, STATUS_INSTALLED))))).scalar()
    if last_good is not None and last_good >= now - max_age:
        return
    # Une copie en cours (déjà bornée à RUNNING_LIMIT) ou une alerte récente : rien de plus.
    busy = (await db.execute(select(DbBackupRun.id).where(or_(
        and_(DbBackupRun.status == STATUS_RUNNING, DbBackupRun.started_at >= now - RUNNING_LIMIT),
        and_(DbBackupRun.status == STATUS_MISSING, DbBackupRun.started_at >= now - MISSING_EVERY),
    )).limit(1))).scalar()
    if busy is not None:
        return
    since = f"depuis le {last_good:%d/%m/%Y %H:%M} UTC" if last_good else "jamais"
    db.add(DbBackupRun(status=STATUS_MISSING, started_at=now, finished_at=now, error_code=CODE_NO_RECENT,
                       error=f"Aucune copie réussie de la base {since}."))
    await db.commit()


def _alert_filter(now: datetime):
    return and_(DbBackupRun.alerted_at.is_(None), or_(
        DbBackupRun.status.in_((STATUS_FAILED, STATUS_MISSING)),
        and_(DbBackupRun.status == STATUS_OK, DbBackupRun.restore_ok.is_(False)),
        and_(DbBackupRun.status == STATUS_OK, DbBackupRun.restore_ok.is_(None),
             func.coalesce(DbBackupRun.finished_at, DbBackupRun.started_at) < now - RESTORE_LIMIT),
    ))


async def _alert(db: AsyncSession, now: datetime) -> int:
    rows = (await db.execute(select(DbBackupRun).where(_alert_filter(now))
                             .order_by(DbBackupRun.id).limit(ALERTS_PER_PASS))).scalars().all()
    if not rows:
        return 0
    snapshot = [(r.id, _mail(r)) for r in rows]
    emails = [u.email for u in await memberships.admins(db, "chapote") if u.email]
    alerted = 0
    for run_id, (subject, body) in snapshot:
        # Réservée d'abord : une seule tâche envoie, même si deux passages se croisent.
        res = await db.execute(update(DbBackupRun)
                               .where(DbBackupRun.id == run_id, DbBackupRun.alerted_at.is_(None))
                               .values(alerted_at=now).execution_options(synchronize_session=False))
        await db.commit()
        if not res.rowcount:
            continue
        alerted += 1
        if not emails:
            logger.warning("sauvegardes : alerte %s sans admin à prévenir", run_id)
        for to in emails:
            await email_service.send_email([to], subject, body)
    return alerted


def _mail(run: DbBackupRun) -> tuple[str, str]:
    if run.status == STATUS_MISSING:
        subject = "Sauvegarde de la base : aucune copie récente"
    elif run.status == STATUS_OK and run.restore_ok is None:
        subject = "Sauvegarde de la base : contrôle de restauration sans résultat"
    elif run.status == STATUS_OK:
        subject = "Sauvegarde de la base : contrôle de restauration en échec"
    else:
        subject = "Sauvegarde de la base : copie en échec"
    lines = [subject + ".", "", f"Passage : {run.status}, commencé le {run.started_at:%d/%m/%Y %H:%M} UTC"]
    if run.error_code:
        lines.append(f"Code : {run.error_code}")
    if run.error:
        lines.append(f"Détail : {run.error[:500]}")
    if run.object_key:
        lines.append(f"Copie : {run.object_key}")
    return subject, "\n".join(lines)
