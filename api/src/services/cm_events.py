"""Bus d'événements de cm : table `cm_events`, écrite dans la transaction du changement d'état.

- `await emit(db, key, drawer=…, subject=(kind, id ou objet), data=…, dedup=…)` ;
- `emit_sync(obj, key, kind=…, data=…, dedup=…)` pour le code synchrone qui n'a que l'objet ORM : l'événement attend
  dans `session.info` et part au prochain flush de la session de l'objet (au plus tard au commit).

Le service ne commite jamais : un rollback efface l'événement avec le changement. `dedup` unique (INSERT … ON CONFLICT
DO NOTHING) : un même événement émis deux fois ne donne qu'une ligne. Sujet neuf (id encore nul) : id lu au flush,
`{id}` de `dedup` remplacé par cet id.
Tiroir : `drawer` = (organization_id, owner_user_id) ou objet qui les porte ; absent, celui du sujet, ou de sa ligne
liée (cible → publication, dont la `ref` complète alors `data`). Lignes gardées RETENTION (`purge`).
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import delete, event, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, object_session

from src.core.time import utcnow
from src.models.cm import CmPost, CmTarget
from src.models.cm_events import CmEvent

RETENTION = timedelta(days=8)

_PENDING = "cm_events.pending"
# Sujet sans tiroir propre : (modèle de la ligne liée, clé étrangère, colonnes recopiées dans data).
_LINKS = {CmTarget: (CmPost, "post_id", ("ref",))}


@dataclass
class _Event:
    key: str
    version: int
    at: datetime
    drawer: Any
    kind: Optional[str]
    subject: Any
    data: dict
    dedup: Optional[str]

    def subject_id(self) -> Optional[int]:
        if self.subject is None or isinstance(self.subject, int):
            return self.subject
        return self.subject.id

    def ready(self) -> bool:
        return self.subject is None or self.subject_id() is not None


def _drawer(session: Session, ev: _Event) -> tuple:
    source = ev.drawer if ev.drawer is not None else ev.subject
    if isinstance(source, tuple):
        return source
    if hasattr(source, "organization_id"):
        return source.organization_id, source.owner_user_id
    model, fk, extra = _LINKS[type(source)]
    row = session.connection().execute(
        select(model.organization_id, model.owner_user_id, *(getattr(model, c) for c in extra))
        .where(model.id == getattr(source, fk))).first()
    if row is None:
        return None, None
    for name, value in zip(extra, row[2:]):
        ev.data.setdefault(name, value)
    return row[0], row[1]


def _write(session: Session, ev: _Event) -> None:
    org_id, owner_id = _drawer(session, ev)
    subject_id = ev.subject_id()
    dedup = ev.dedup.replace("{id}", str(subject_id)) if ev.dedup else None
    session.connection().execute(insert(CmEvent.__table__).values(
        key=ev.key, version=ev.version, occurred_at=ev.at, organization_id=org_id, owner_user_id=owner_id,
        subject_kind=ev.kind, subject_id=subject_id, data=ev.data, dedup=dedup,
    ).on_conflict_do_nothing(index_elements=["dedup"]))


def _drain(session: Session, ready_only: bool = False) -> None:
    pending = session.info.get(_PENDING)
    if not pending:
        return
    keep = []
    for ev in pending:
        if ready_only and not ev.ready():
            keep.append(ev)
        else:
            _write(session, ev)
    session.info[_PENDING] = keep


def _queue(session: Session, ev: _Event) -> None:
    session.info.setdefault(_PENDING, []).append(ev)


async def emit(db: AsyncSession, key: str, *, drawer: Any, subject: Optional[tuple] = None,
               data: Optional[dict] = None, dedup: Optional[str] = None, version: int = 1) -> None:
    session = getattr(db, "sync_session", None)
    if session is None:                  # session sans ORM (doublure des tests unitaires) : rien à écrire
        return
    kind, ref = subject if subject is not None else (None, None)
    _queue(session, _Event(key, version, utcnow(), drawer, kind, ref, dict(data or {}), dedup))
    await db.run_sync(_drain, True)


def emit_sync(obj: Any, key: str, *, kind: str, data: Optional[dict] = None, dedup: Optional[str] = None,
              drawer: Any = None, version: int = 1) -> None:
    session = object_session(obj)
    if session is None:
        return
    _queue(session, _Event(key, version, utcnow(), drawer, kind, obj, dict(data or {}), dedup))


def emit_target(t: CmTarget, what: str, *, attempt: Optional[int] = None, **data: Any) -> None:
    """`content.target.<what>` de la cible `t` (file de sa session) : platform, account_id, post_id, ref de sa
    publication et `data` ; dedup `target:<id>:<what>`, suivi de `:<attempt>` si donné."""
    tail = f":{attempt}" if attempt is not None else ""
    emit_sync(t, f"content.target.{what}", kind="target", dedup=f"target:{{id}}:{what}{tail}",
              data={"platform": t.platform, "account_id": t.account_id, "post_id": t.post_id, **data})


async def purge(db: AsyncSession, now: Optional[datetime] = None) -> None:
    await db.execute(delete(CmEvent).where(CmEvent.occurred_at < (now or utcnow()) - RETENTION))


@event.listens_for(Session, "after_flush")
def _after_flush(session: Session, _context) -> None:
    _drain(session)


@event.listens_for(Session, "before_commit")
def _before_commit(session: Session) -> None:
    # Session sans changement : commit ne flushe pas, la file est écrite ici.
    if session.info.get(_PENDING):
        session.flush()
        _drain(session)


@event.listens_for(Session, "after_transaction_end")
def _after_transaction_end(session: Session, transaction) -> None:
    if transaction.parent is None:
        session.info.pop(_PENDING, None)
