"""Moteur de Chain Maker, appelé par cm_jobs.tick : scrute les sources `Poll`, lit les événements de cm_events, trouve
les automatisations actives qu'ils déclenchent et les fait jouer par cm_chain_runner.

- Fenêtre glissante d'`occurred_at` : chaque tick relit LAG avant la borne du tick précédent (curseur « events » de
  cm_chain_cursors), car un événement peut être validé après un autre plus récent. Une exécution est unique par
  (règle, `event:<id>`), réservée par INSERT … ON CONFLICT DO NOTHING : deux ticks ne la jouent jamais deux fois.
- Lots de BATCH événements, budget BUDGET par tick ; le reste attend le tick suivant.
- Anti-boucle : un événement sur un objet produit par une règle (cm_chain_produced) ne la redéclenche pas ; la
  profondeur d'une exécution est celle de l'exécution qui a produit l'objet + 1, refusée à partir de MAX_DEPTH.
- Plafond de HOURLY_CAP exécutions par heure et par règle.
- Déclencheur coupé pour la personne : aucun déclenchement, `muted_count` compte les événements.
- Horloge : chaque occurrence d'un déclencheur `Clock` d'une règle active est émise dans cm_events (dedup
  `clock:<règle>:<instant>`), puis jouée comme les autres événements.
- Attente : une exécution « waiting » reprend à son `resume_at`, ou plus tôt à l'événement attendu de son tiroir ;
  la reprise est réservée par UPDATE … WHERE status = 'waiting'."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func, or_, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert

from src.core.time import utcnow
from src.models.cm_chain import CmChainCursor, CmChainProduced, CmChainRule, CmChainRun
from src.models.cm_events import CmEvent
from src.models.user import User
from src.services import cm_bricks, cm_chain, cm_chain_runner as runner, cm_events
from src.services.bricks import chain as chain_bricks
from src.services.cm_bricks import Emitted, Reason, RunContext

logger = logging.getLogger(__name__)

BATCH = 500
LAG = timedelta(minutes=10)
BUDGET = timedelta(seconds=40)
MAX_DEPTH = 3
HOURLY_CAP = 60
EVENTS_CURSOR = "events"
POLL_CURSOR = "poll:{}"
CLOCK_CURSOR = "clock"


@dataclass(frozen=True)
class RuleRef:
    id: int
    version: int
    organization_id: Optional[int]
    owner_user_id: Optional[int]
    user_id: Optional[int]
    title: str
    trigger: dict
    updated_at: Optional[datetime] = None


@dataclass(frozen=True)
class Maker:
    rule_id: int
    run_id: int
    depth: int


Index = dict[tuple, list[RuleRef]]
_index: tuple[Any, Index] = (None, {})


def _active():
    return CmChainRule.enabled.is_(True), CmChainRule.status == "active"


def _drawer_key(key: str, org_id: Optional[int], owner_id: Optional[int]) -> tuple:
    return key, org_id, None if org_id else owner_id


async def load_index(db) -> Index:
    """Déclencheur et tiroir → règles actives ; relu seulement si une règle active change (ajout, version, statut)."""
    global _index
    signature = tuple((await db.execute(select(
        func.count(), func.max(CmChainRule.updated_at), func.coalesce(func.sum(CmChainRule.version), 0),
        func.coalesce(func.sum(CmChainRule.id), 0)).where(*_active()))).one())
    if signature == _index[0]:
        return _index[1]
    index: Index = {}
    for rule in (await db.execute(select(CmChainRule).where(*_active()).order_by(CmChainRule.id))).scalars():
        trigger = (rule.definition or {}).get("trigger")
        if not isinstance(trigger, dict) or not trigger.get("key"):
            continue
        ref = RuleRef(rule.id, rule.version, rule.organization_id, rule.owner_user_id, rule.user_id, rule.title,
                      trigger, rule.updated_at)
        index.setdefault(_drawer_key(trigger["key"], rule.organization_id, rule.owner_user_id), []).append(ref)
    _index = (signature, index)
    return index


async def _cursor(db, source: str) -> Optional[datetime]:
    row = await db.get(CmChainCursor, source)
    return datetime.fromisoformat(row.cursor) if row is not None and row.cursor else None


async def _set_cursor(db, source: str, at: datetime) -> None:
    now = utcnow()
    await db.execute(insert(CmChainCursor).values(source=source, cursor=at.isoformat(), updated_at=now)
                     .on_conflict_do_update(index_elements=["source"],
                                            set_={"cursor": at.isoformat(), "updated_at": now}))


@dataclass
class _Tick:
    catalog: runner.Bricks
    last_cursor: Optional[datetime]
    halted: set = field(default_factory=set)
    muted: dict = field(default_factory=dict)
    hour: dict = field(default_factory=dict)
    people: dict = field(default_factory=dict)
    opened: dict = field(default_factory=dict)

    async def who(self, db, ref: RuleRef):
        if ref.id not in self.people:
            rule = await db.get(CmChainRule, ref.id, populate_existing=True)
            self.people[ref.id] = await runner.who(db, rule) if rule is not None else (None, None)
        return self.people[ref.id]

    async def opened_of(self, db, owner: User) -> runner.Bricks:
        if owner.id not in self.opened:
            self.opened[owner.id] = await cm_chain.open_bricks(db, owner)
        return self.opened[owner.id]

    async def runs_this_hour(self, db, rule_id: int) -> int:
        if rule_id not in self.hour:
            self.hour[rule_id] = (await db.execute(select(func.count()).select_from(CmChainRun).where(
                CmChainRun.rule_id == rule_id, CmChainRun.started_at >= utcnow() - timedelta(hours=1),
                or_(CmChainRun.error.is_(None), CmChainRun.error != Reason.HOURLY_CAP)))).scalar_one()
        return self.hour[rule_id]


async def poll(db, index: Index, now: datetime) -> None:
    """Sources `Poll` des déclencheurs utilisés par une règle active, chacune à son rythme : ses événements sont
    réémis dans cm_events avec leur `dedup`."""
    used = {key for key, _, _ in index}
    for brick in cm_bricks.catalog():
        if brick.key not in used or not isinstance(brick.source, cm_bricks.Poll) or not cm_bricks.usable(brick):
            continue
        name = POLL_CURSOR.format(brick.key)
        last = await _cursor(db, name)
        if last is not None and now - last < brick.source.every:
            continue
        try:
            for e in await brick.source.fn(db, last or now - brick.source.every, now):
                await cm_events.emit(db, e.key, drawer=e.drawer, subject=e.subject, data=e.data, dedup=e.dedup)
            await _set_cursor(db, name, now)
            await db.commit()
        except Exception:  # noqa: BLE001 - une source en panne ne bloque pas les autres
            logger.exception("Chain : source %s illisible", brick.key)
            await db.rollback()


async def clock(db, index: Index, catalog: runner.Bricks, now: datetime) -> None:
    """Occurrences des déclencheurs `Clock` depuis le passage précédent, jamais avant la dernière modification de la
    règle."""
    last = await _cursor(db, CLOCK_CURSOR) or now - LAG
    for (key, _, _), refs in index.items():
        brick = catalog.get(key)
        if brick is None or not isinstance(brick.source, cm_bricks.Clock):
            continue
        for ref in refs:
            since = max(last, ref.updated_at or last)
            for at in chain_bricks.occurrences(key, ref.trigger.get("params") or {}, since, now):
                await cm_events.emit(db, key, drawer=(ref.organization_id, ref.owner_user_id),
                                     data={"rule_id": ref.id, "at": at.isoformat()},
                                     dedup=f"clock:{ref.id}:{at.isoformat()}")
    await _set_cursor(db, CLOCK_CURSOR, now)
    await db.commit()


async def _makers(db, rows: list) -> dict[tuple, list[Maker]]:
    subjects = {(r.subject_kind, r.subject_id) for r in rows if r.subject_kind and r.subject_id is not None}
    if not subjects:
        return {}
    out: dict[tuple, list[Maker]] = {}
    for kind, object_id, rule_id, run_id, depth in (await db.execute(
            select(CmChainProduced.object_kind, CmChainProduced.object_id, CmChainProduced.rule_id,
                   CmChainProduced.run_id, CmChainRun.depth)
            .join(CmChainRun, CmChainRun.id == CmChainProduced.run_id)
            .where(tuple_(CmChainProduced.object_kind, CmChainProduced.object_id).in_(list(subjects))))).all():
        out.setdefault((kind, object_id), []).append(Maker(rule_id, run_id, depth))
    return out


async def _done(db, pairs: list[tuple]) -> set[tuple]:
    rule_ids = {ref.id for _, ref in pairs}
    keys = {f"event:{row.id}" for row, _ in pairs}
    return set((await db.execute(select(CmChainRun.rule_id, CmChainRun.source_key).where(
        CmChainRun.rule_id.in_(rule_ids), CmChainRun.source_key.in_(keys)))).all())


async def _claim(db, ref: RuleRef, row, parent: Optional[Maker], depth: int, error: Optional[str]) -> Optional[int]:
    now = utcnow()
    run_id = (await db.execute(insert(CmChainRun).values(
        rule_id=ref.id, rule_version=ref.version, organization_id=ref.organization_id,
        owner_user_id=ref.owner_user_id, trigger_key=row.key, event_id=row.id, source_key=f"event:{row.id}",
        parent_run_id=parent.run_id if parent else None, depth=depth, status="skipped" if error else "running",
        vars={}, error=error, started_at=now, finished_at=now if error else None,
    ).on_conflict_do_nothing(index_elements=["rule_id", "source_key"]).returning(CmChainRun.id))).scalar()
    await db.commit()
    return run_id


async def _passes(db, st: _Tick, ref: RuleRef, row, event: Emitted) -> bool:
    """Filtre du déclencheur ; faux aussi quand il est coupé pour la personne (compté dans `muted_count`). Une brique
    manquante ou changée passe : l'exécution la note et bloque la règle."""
    brick, params, problem = runner.resolve(ref.trigger, st.catalog)
    if problem:
        return True
    owner, tenant = await st.who(db, ref)
    if tenant is None:
        return True
    if brick.key not in await st.opened_of(db, owner):
        if st.last_cursor is None or row.occurred_at > st.last_cursor:
            st.muted[ref.id] = st.muted.get(ref.id, 0) + 1
        return False
    if brick.evaluate is None:
        return True
    ctx = RunContext(db=db, tenant=tenant, owner=owner, rule_id=ref.id, run_id=None)
    try:
        return bool(await brick.evaluate(ctx, params, event))
    except Exception:  # noqa: BLE001 - un filtre qui lève ne déclenche rien
        logger.exception("Chain : filtre %s en échec (règle %s)", brick.key, ref.id)
        return False


async def _fire(db, st: _Tick, ref: RuleRef, row, makers: list[Maker]) -> None:
    event = Emitted.from_row(row)
    if not await _passes(db, st, ref, row, event):
        return
    parent = max(makers, key=lambda m: m.depth) if makers else None
    depth = parent.depth + 1 if parent else 0
    error = None
    if depth >= MAX_DEPTH:
        error = Reason.DEPTH_MAX
    elif await st.runs_this_hour(db, ref.id) >= HOURLY_CAP:
        error = Reason.HOURLY_CAP
    run_id = await _claim(db, ref, row, parent, depth, error)
    if run_id is None or error:
        return
    st.hour[ref.id] += 1
    await _play(db, st, run_id, lambda run, opened_of: runner.execute(db, run, event, st.catalog, opened_of))


async def _play(db, st: _Tick, run_id: int, play) -> None:
    run = await db.get(CmChainRun, run_id, populate_existing=True)
    rule_id = run.rule_id
    try:
        await play(run, lambda owner: st.opened_of(db, owner))
    except Exception:  # noqa: BLE001 - une exécution cassée n'arrête pas le tick
        logger.exception("Chain : exécution %s interrompue", run_id)
        await db.rollback()
        await db.execute(update(CmChainRun).where(CmChainRun.id == run_id, CmChainRun.status == "running")
                         .values(status="failed", error="internal", finished_at=utcnow()))
        await db.commit()
    rule = await db.get(CmChainRule, rule_id, populate_existing=True)
    if rule is None or rule.status != "active" or not rule.enabled:
        st.halted.add(rule_id)


async def _wake(db, st: _Tick, run_id: int, woke: Optional[Emitted]) -> bool:
    """Reprend l'exécution en attente `run_id` si ce tick la réserve."""
    claimed = (await db.execute(update(CmChainRun).where(CmChainRun.id == run_id, CmChainRun.status == "waiting")
                                .values(status="running", resume_at=None).returning(CmChainRun.id))).scalar()
    await db.commit()
    if claimed:
        await _play(db, st, run_id, lambda run, opened_of: runner.resume(db, run, st.catalog, opened_of, woke))
    return bool(claimed)


async def _waits(db) -> dict[str, list]:
    """Exécutions qui attendent un événement, par clé attendue."""
    out: dict[str, list] = {}
    for row in (await db.execute(select(CmChainRun.id, CmChainRun.organization_id, CmChainRun.owner_user_id,
                                        CmChainRun.resume_on).where(CmChainRun.status == "waiting"))).all():
        wait = (row.resume_on or {}).get("wait")
        if wait and wait.get("key"):
            out.setdefault(wait["key"], []).append((row, wait))
    return out


async def _wake_on(db, st: _Tick, waits: dict, rows: list) -> None:
    for event in rows:
        for item in list(waits.get(event.key, ())):
            run, wait = item
            same_drawer = (_drawer_key(event.key, event.organization_id, event.owner_user_id)
                           == _drawer_key(event.key, run.organization_id, run.owner_user_id))
            subjects = wait.get("subjects")
            if (not same_drawer or event.occurred_at <= datetime.fromisoformat(wait["since"])
                    or (subjects is not None and [event.subject_kind, event.subject_id] not in subjects)):
                continue
            waits[event.key].remove(item)
            await _wake(db, st, run.id, Emitted.from_row(event))


async def _resume_due(db, st: _Tick, now: datetime) -> None:
    due = (await db.execute(select(CmChainRun.id).where(CmChainRun.status == "waiting", CmChainRun.resume_at <= now)
                            .order_by(CmChainRun.resume_at).limit(BATCH))).scalars().all()
    for run_id in due:
        await _wake(db, st, run_id, None)


async def _batch(db, st: _Tick, index: Index, rows: list) -> None:
    pairs = [(row, ref) for row in rows
             for ref in index.get(_drawer_key(row.key, row.organization_id, row.owner_user_id), ())]
    if not pairs:
        return
    done = await _done(db, pairs)
    makers = await _makers(db, [row for row, _ in pairs])
    for row, ref in pairs:
        if ref.id in st.halted or (ref.id, f"event:{row.id}") in done:
            continue
        made = makers.get((row.subject_kind, row.subject_id), [])
        if any(m.rule_id == ref.id for m in made):
            continue
        await _fire(db, st, ref, row, made)


async def _flush_muted(db, st: _Tick) -> None:
    now = utcnow()
    for rule_id, n in st.muted.items():
        await db.execute(update(CmChainRule).where(CmChainRule.id == rule_id).values(
            muted_count=CmChainRule.muted_count + n, muted_at=now, updated_at=CmChainRule.updated_at))


async def tick(db) -> None:
    started = time.monotonic()
    index = await load_index(db)
    catalog = {b.key: b for b in cm_bricks.catalog()}
    if index:
        await poll(db, index, utcnow())
        await clock(db, index, catalog, utcnow())
    last_cursor = await _cursor(db, EVENTS_CURSOR)
    until = utcnow()
    since = (last_cursor or until) - LAG
    st = _Tick(catalog=catalog, last_cursor=last_cursor)
    waits = await _waits(db)
    events = CmEvent.__table__
    reached, last = until, None
    while index:
        query = select(events).where(events.c.occurred_at > since, events.c.occurred_at <= until)
        if last is not None:
            query = query.where(tuple_(events.c.occurred_at, events.c.id) > tuple_(*last))
        rows = (await db.execute(query.order_by(events.c.occurred_at, events.c.id).limit(BATCH))).all()
        if not rows:
            break
        await _batch(db, st, index, rows)
        await _wake_on(db, st, waits, rows)
        last = (rows[-1].occurred_at, rows[-1].id)
        if len(rows) < BATCH:
            break
        if time.monotonic() - started > BUDGET.total_seconds():
            reached = max(last_cursor or last[0], last[0])
            break
    await _resume_due(db, st, utcnow())
    await _flush_muted(db, st)
    await _set_cursor(db, EVENTS_CURSOR, reached)
    await db.commit()
