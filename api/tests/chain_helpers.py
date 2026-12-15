"""Tests de Chain Maker : registre de briques de test, personnes, automatisations, événements et lecture des
exécutions, partagés par les fichiers test_cm_chain*.py."""
from sqlalchemy import select

from app_admins import make_admin
from src.models.cm_chain import CmChainRun, CmChainStep
from src.models.user import User, UserApp
from src.services import cm_bricks, cm_events
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.core import tenant as cm_tenant

NOTES: list = []
LEVEL = {"level": {"type": "integer", "minimum": 0}}


def brick(key, kind, **fields):
    return cm_bricks.Brick(key=key, kind=kind, version=1, provider="test", label=key, label_en=key, summary=key,
                           summary_en=key, **fields)


def block(key, **params):
    return {"key": key, "version": 1, "params": params}


async def _trigger_vars(ctx, params, event):
    return {"thing.id": event.subject[1] if event.subject else None, "level": event.data.get("level", 0)}


async def _trigger_filter(ctx, params, event):
    return "level" not in params or event.data.get("level", 0) == params["level"]


async def _note(ctx, params):
    NOTES.append(params.get("text"))
    return cm_bricks.Outcome("ok", output={"text": params.get("text")})


async def dry(ctx, params):
    return cm_bricks.Outcome("ok")


MADE = brick("test.thing.made", "trigger", params={"type": "object", "properties": LEVEL},
             outputs={"thing.id": "integer", "level": "integer"}, source=cm_bricks.Outbox(),
             evaluate=_trigger_filter, run=_trigger_vars)
NOTE = brick("test.thing.note", "action", params={"type": "object", "properties": {"text": {"type": "string"}}},
             outputs={"text": "text"}, effect="notify", run=_note, dry_run=dry)


def use_bricks(monkeypatch, bricks: list) -> list:
    """Registre de briques réduit à `bricks` (liste gardée : la modifier change le catalogue) ; NOTES vidée."""
    monkeypatch.setattr(cm_bricks, "_BRICKS", [])
    monkeypatch.setattr(cm_bricks, "_TEMPLATES", [])
    monkeypatch.setattr(cm_bricks, "_ANNOUNCED", {})
    monkeypatch.setattr(cm_bricks, "_SOURCES", {})
    monkeypatch.setattr(cm_bricks, "_PRODUCERS", [cm_bricks._declared])
    monkeypatch.setattr(cm_bricks, "_discovered", True)
    monkeypatch.setattr(cm_bricks, "_feature_index", ((), {}))
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    cm_bricks.producer(lambda: list(bricks))
    NOTES.clear()
    return bricks


async def make_user(db, email: str) -> User:
    """Admin de CM (Chain Maker ouvert)."""
    u = User(email=email, hashed_password="x", name="Test", is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    await make_admin(db, u, ("cm",))
    return u


async def make_rule(db, user, trigger, steps, conditions=None, title="r"):
    """Automatisation active du tiroir de `user`, vérifiée comme par l'API."""
    tenant = await cm_tenant.tenant(db, user, None)
    definition = {"trigger": trigger, "steps": steps, "conditions": conditions or []}
    return await cm_chain.create_rule(db, user, tenant, title=title, definition=definition, enabled=True)


async def emit_event(db, owner_id, key="test.thing.made", thing=1000, **data):
    await cm_events.emit(db, key, drawer=(None, owner_id), subject=("thing", thing), data=data)
    await db.commit()


async def runs_of(db, rule_id=None):
    q = select(CmChainRun).order_by(CmChainRun.id).execution_options(populate_existing=True)
    if rule_id is not None:
        q = q.where(CmChainRun.rule_id == rule_id)
    return list((await db.execute(q)).scalars())


async def steps_of(db, run_id):
    return list((await db.execute(select(CmChainStep).where(CmChainStep.run_id == run_id)
                                  .order_by(CmChainStep.idx))).scalars())
