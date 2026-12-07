"""Bus d'événements de cm : table `cm_events`, écrite dans la transaction du changement d'état.

- `await emit(db, key, drawer=…, subject=(kind, id ou objet), data=…, dedup=…)` ;
- `emit_sync(obj, key, kind=…, data=…, dedup=…)` pour le code synchrone qui n'a que l'objet ORM ;
- `emit_target(t, what, **data)` : `content.target.<what>` d'une cible, tiroir et `ref` lus sur sa publication ;
- `await withdraw(db, dedup)` : retire une réservation par sa clé d'unicité.

Un événement est mis en file dans `session.info` et écrit au flush suivant de la session (au plus tard au commit), en
un seul INSERT … ON CONFLICT DO NOTHING. Le service ne commite jamais : un rollback efface l'événement avec le
changement, un savepoint annulé efface ceux émis pendant le savepoint. `dedup` unique : un même événement émis deux
fois ne donne qu'une ligne. Sujet neuf (id encore nul) : id lu au flush, `{id}` de `dedup` remplacé par cet id.
Tiroir : `drawer` = (organization_id, owner_user_id) ou objet qui les porte ; absent, celui du sujet.
Lignes immuables, sauf le retrait d'une réservation (`withdraw`) ; gardées RETENTION, ou la durée de leur clé dans
RETENTION_BY_KEY (`purge`).

Consommateurs : relire une fenêtre glissante de `occurred_at` (un id plus petit peut être validé après un plus grand)
et compter sur l'unicité (règle, événement) de ses exécutions pour ne rien traiter deux fois.
"""
import re
from dataclasses import dataclass, field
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
# Réservations comptées sur un mois civil (plafond `clip_jobs_month` d'un plan) : plus d'un mois de garde.
RETENTION_BY_KEY = {"clip.job.reserved": timedelta(days=40)}

_STATE = "cm_events.state"
_KIND_RE = re.compile(r"^[a-z][a-z_]{0,19}$")
# États finaux : un seul événement par cible, même si le passage est relu ou rejoué.
_TARGET_ONCE = ("published", "cancelled", "removed")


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
    of_target: bool = False

    def row(self, posts: dict) -> dict:
        subject_id = self.subject if self.subject is None or isinstance(self.subject, int) else self.subject.id
        if self.kind is not None and subject_id is None:
            raise RuntimeError(f"cm_events : sujet {self.kind} sans id à l'écriture de {self.key}")
        org_id, owner_id = (None, None) if self.drawer is None else \
            self.drawer if isinstance(self.drawer, tuple) else (self.drawer.organization_id, self.drawer.owner_user_id)
        data = self.data
        if self.of_target:
            t = self.subject
            data = {"platform": t.platform, "account_id": t.account_id, "post_id": t.post_id, **data}
            post = posts.get(t.post_id)
            if post is not None:
                org_id, owner_id = post.organization_id, post.owner_user_id
                data.setdefault("ref", post.ref)
        return {"key": self.key, "version": self.version, "occurred_at": self.at, "organization_id": org_id,
                "owner_user_id": owner_id, "subject_kind": self.kind, "subject_id": subject_id, "data": data,
                "dedup": self.dedup.replace("{id}", str(subject_id)) if self.dedup else None}


@dataclass
class _Queue:
    events: list = field(default_factory=list)
    written: int = 0
    savepoints: dict = field(default_factory=dict)


def _drawer_of(source: Any) -> Any:
    """Tiroir validé ; celui d'un objet est lu à l'écriture (objet peut-être expiré par un commit, rechargé au flush)."""
    if isinstance(source, tuple) and len(source) == 2 \
            and all(v is None or isinstance(v, int) for v in source):
        return source
    if hasattr(type(source), "organization_id") and hasattr(type(source), "owner_user_id"):
        return source
    raise ValueError(f"cm_events : tiroir invalide ({type(source).__name__})")


def _check_kind(kind: Any) -> None:
    if not isinstance(kind, str) or not _KIND_RE.match(kind):
        raise ValueError(f"cm_events : type de sujet invalide ({kind!r})")


def _queue(session: Session, ev: _Event) -> None:
    if not session.in_transaction():          # la file vit avec la transaction : un rollback doit la vider
        session.begin()
    q = session.info.get(_STATE)
    if q is None:
        q = session.info[_STATE] = _Queue()
    q.events.append(ev)


def _write(session: Session) -> None:
    q = session.info.get(_STATE)
    if q is None or q.written >= len(q.events):
        return
    todo = q.events[q.written:]
    post_ids = {ev.subject.post_id for ev in todo if ev.of_target}
    posts = {}
    if post_ids:
        posts = {r.id: r for r in session.connection().execute(
            select(CmPost.id, CmPost.organization_id, CmPost.owner_user_id, CmPost.ref)
            .where(CmPost.id.in_(post_ids)))}
    rows = [ev.row(posts) for ev in todo]
    session.connection().execute(insert(CmEvent.__table__).on_conflict_do_nothing(index_elements=["dedup"]), rows)
    q.written = len(q.events)


async def emit(db: AsyncSession, key: str, *, drawer: Any, subject: Optional[tuple] = None,
               data: Optional[dict] = None, dedup: Optional[str] = None, version: int = 1) -> None:
    session = getattr(db, "sync_session", None)
    if session is None:
        raise TypeError(f"cm_events.emit : session ORM attendue, reçu {type(db).__name__}")
    kind, ref = subject if subject is not None else (None, None)
    if subject is not None:
        _check_kind(kind)
    _queue(session, _Event(key, version, utcnow(), _drawer_of(drawer), kind, ref, dict(data or {}), dedup))


def emit_sync(obj: Any, key: str, *, kind: str, data: Optional[dict] = None, dedup: Optional[str] = None,
              drawer: Any = None, version: int = 1) -> None:
    _check_kind(kind)
    tiroir = _drawer_of(obj if drawer is None else drawer)
    session = object_session(obj)
    if session is None:
        return
    _queue(session, _Event(key, version, utcnow(), tiroir, kind, obj, dict(data or {}), dedup))


def emit_target(t: CmTarget, what: str, **data: Any) -> None:
    """`content.target.<what>` de la cible `t` : platform, account_id, post_id, `data`, puis tiroir et `ref` de sa
    publication (lus à l'écriture). Dedup `target:<id>:<what>` pour published, cancelled et removed."""
    session = object_session(t)
    if session is None:
        return
    dedup = f"target:{{id}}:{what}" if what in _TARGET_ONCE else None
    _queue(session, _Event(f"content.target.{what}", 1, utcnow(), None, "target", t, data, dedup, of_target=True))


async def purge(db: AsyncSession, now: Optional[datetime] = None) -> None:
    now = now or utcnow()
    await db.execute(delete(CmEvent).where(CmEvent.occurred_at < now - RETENTION,
                                           CmEvent.key.not_in(list(RETENTION_BY_KEY))))
    for key, kept in RETENTION_BY_KEY.items():
        await db.execute(delete(CmEvent).where(CmEvent.key == key, CmEvent.occurred_at < now - kept))


def _write_queued(session: Session) -> None:
    session.flush()
    _write(session)


async def withdraw(db: AsyncSession, dedup: str) -> None:
    """Supprime la ligne de clé d'unicité `dedup`, seule modification permise d'une ligne : une réservation dont
    l'action a été refusée à coup sûr. Dans la transaction de l'appelant, sans commit ; un événement de cette clé
    encore en file est écrit d'abord, pour être retiré lui aussi."""
    if not isinstance(dedup, str) or not dedup:     # None deviendrait `dedup IS NULL` : toutes les lignes sans clé
        raise ValueError(f"cm_events.withdraw : clé d'unicité attendue, reçu {dedup!r}")
    await db.run_sync(_write_queued)
    await db.execute(delete(CmEvent).where(CmEvent.dedup == dedup).execution_options(synchronize_session=False))


async def erase_for_account(db: AsyncSession, platform: str, account_id: int) -> None:
    await db.execute(delete(CmEvent).where(CmEvent.data["platform"].as_string() == platform,
                                           CmEvent.data["account_id"].as_string() == str(account_id))
                     .execution_options(synchronize_session=False))


@event.listens_for(Session, "after_flush")
def _after_flush(session: Session, _context) -> None:
    _write(session)


@event.listens_for(Session, "before_commit")
def _before_commit(session: Session) -> None:
    q = session.info.get(_STATE)
    if q is not None and q.written < len(q.events):
        session.flush()
        _write(session)


@event.listens_for(Session, "after_transaction_create")
def _after_transaction_create(session: Session, transaction) -> None:
    if transaction.nested:
        q = session.info.get(_STATE)
        if q is None:
            q = session.info[_STATE] = _Queue()
        q.savepoints[transaction] = (len(q.events), q.written)


@event.listens_for(Session, "after_soft_rollback")
def _after_soft_rollback(session: Session, previous_transaction) -> None:
    q = session.info.get(_STATE)
    if q is None or not previous_transaction.nested:
        return
    mark = q.savepoints.pop(previous_transaction, None)
    if mark is not None:
        del q.events[mark[0]:]
        q.written = min(q.written, mark[1])


@event.listens_for(Session, "after_transaction_end")
def _after_transaction_end(session: Session, transaction) -> None:
    if transaction.parent is None:
        session.info.pop(_STATE, None)
