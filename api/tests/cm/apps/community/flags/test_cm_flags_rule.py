"""cm.chapote.fr : étiquettes posées et retirées par une automatisation (services/cm_flags, source « rule »). Vraie
base jetable ; aucune API externe."""
import contextlib
import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import delete, select, update

from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmComment, CmCommentFlag, CmFlag, InstagramAccount
from src.models.cm_admin import CmFeatureDefault
from src.models.cm_events import CmEvent
from src.models.user import User
from src.cm.apps.community.flags import service as fl
from src.cm.apps.community.inbox import service as inbox
from src.cm.apps.community.inbox import actions
from src.cm.core import tenant as cm_tenant
from src.services.rate_limit import RateLimiter

CHAIN = "chain:7"


@pytest.fixture
def limiter(monkeypatch):
    """Limiteur neuf à chaque test (préfixe propre : Redis partagé ou mémoire du processus)."""
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    return lim


async def _drawer(db):
    """Tiroir d'une personne aux étiquettes ouvertes, avec un compte Instagram en mode routine."""
    await db.execute(delete(CmFeatureDefault).where(CmFeatureDefault.key == "flags"))
    db.add(CmFeatureDefault(key="flags", enabled=True, updated_at=utcnow()))
    await fl.ensure_system_flags(db)
    u = User(email=f"{uuid.uuid4().hex[:8]}@t.dev", hashed_password="x", is_active=True, email_verified=True, name="a")
    db.add(u)
    await db.flush()
    acc = InstagramAccount(owner_user_id=u.id, mode="routine", username="ghosthands.music")
    db.add(acc)
    await db.flush()
    return u, acc


def _c(u, acc, ext, author="lea"):
    return CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id=ext, text="Bravo",
                     author=author, author_id=f"id-{author}", status="new",
                     published_at=utcnow() - timedelta(minutes=5), media_id="m1")


async def _add(db, *rows):
    db.add_all(rows)
    await db.commit()
    return rows


async def _rule(db, c, *keys):
    await fl.set_flags(db, c, [{"key": k} for k in keys], source="rule", client=CHAIN, user_id=None)
    await db.commit()


async def _pose(db, c, key):
    return (await db.execute(select(CmCommentFlag).join(CmFlag, CmFlag.id == CmCommentFlag.flag_id).where(
        CmCommentFlag.comment_id == c.id, CmFlag.key == key).execution_options(populate_existing=True))).scalar_one_or_none()


async def _flagged(db, c):
    rows = (await db.execute(select(CmEvent).where(CmEvent.key == "community.comment.flagged",
                                                   CmEvent.subject_id == c.id).order_by(CmEvent.id))).scalars().all()
    return [(e.data["source"], e.data["flags"]) for e in rows]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_pose_source_client_event_without_classify_or_agent(pg_session):
    u, acc = await _drawer(pg_session)
    (c,) = await _add(pg_session, _c(u, acc, "c1"))
    await _rule(pg_session, c, "question")
    pose = await _pose(pg_session, c, "question")
    assert (pose.source, pose.client, pose.confirmed_at, pose.removed_at) == ("rule", CHAIN, None, None)
    assert await _flagged(pg_session, c) == [("rule", ["question"])]
    await pg_session.refresh(c)
    assert (c.classified_at, c.classified_by) == (None, None)
    assert (c.agent_processed_at, c.agent_processed_by, c.agent_action) == (None, None, None)
    # Reposée par la même automatisation : aucun nouvel événement (une règle ne se redéclenche pas sur sa pose).
    await _rule(pg_session, c, "question")
    assert await _flagged(pg_session, c) == [("rule", ["question"])]
    # Commentaire déjà classé et « Traité MCP » par une routine : la pose de l'automatisation n'y touche pas.
    (d,) = await _add(pg_session, _c(u, acc, "c2", author="tom"))
    await fl.set_flags(pg_session, d, [{"key": "remerciement"}], source="ai", client="routine", user_id=None)
    await pg_session.commit()
    await pg_session.refresh(d)
    before = (d.classified_at, d.classified_by, d.agent_processed_at, d.agent_processed_by, d.agent_action)
    await _rule(pg_session, d, "question")
    await pg_session.refresh(d)
    assert (d.classified_at, d.classified_by, d.agent_processed_at, d.agent_processed_by, d.agent_action) == before
    assert before[1] == "ai:routine" and before[4] == "flagged"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_never_overrides_human_ai_or_tombstone(pg_session):
    u, acc = await _drawer(pg_session)
    x, y, z = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2", author="tom"), _c(u, acc, "c3", author="eva"))
    await fl.set_flags(pg_session, x, [{"key": "question"}], source="human", client=None, user_id=u.id)
    await fl.set_flags(pg_session, y, [{"key": "question"}], source="ai", client="routine", user_id=None)
    await pg_session.commit()
    await _rule(pg_session, x, "question")
    await _rule(pg_session, y, "question")
    hx, hy = await _pose(pg_session, x, "question"), await _pose(pg_session, y, "question")
    assert (hx.source, hx.client, hx.confirmed_at is not None) == ("human", None, True)
    assert (hy.source, hy.client, hy.confirmed_at) == ("ai", "routine", None)
    # Retirée par une personne : l'automatisation ne la repose jamais, aucun événement.
    await _rule(pg_session, z, "question")
    await fl.remove_flag(pg_session, z, "question", source="human", user_id=u.id)
    await pg_session.commit()
    await _rule(pg_session, z, "question")
    tomb = await _pose(pg_session, z, "question")
    assert tomb.removed_at is not None and tomb.removed_source == "human" and tomb.source == "rule"
    assert await _flagged(pg_session, z) == [("rule", ["question"])]
    assert await fl.reply_modes(pg_session, [z.id]) == {}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_unflag_only_its_own_unconfirmed_poses(pg_session):
    u, acc = await _drawer(pg_session)
    x, y, z, w = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2", author="tom"),
                            _c(u, acc, "c3", author="eva"), _c(u, acc, "c4", author="max"))
    await fl.set_flags(pg_session, x, [{"key": "question"}], source="human", client=None, user_id=u.id)
    await fl.set_flags(pg_session, y, [{"key": "question"}], source="ai", client="routine", user_id=None)
    await pg_session.commit()
    await _rule(pg_session, z, "question")
    await _rule(pg_session, w, "question")
    await fl.confirm_flag(pg_session, w, "question", user_id=u.id)
    await pg_session.commit()
    for row in (x, y, w):
        with pytest.raises(fl.FlagError) as e:
            await fl.remove_flag(pg_session, row, "question", source="rule", user_id=None)
        assert e.value.code == "flag_locked" and e.value.key == "question"
        assert (await _pose(pg_session, row, "question")).removed_at is None
    await fl.remove_flag(pg_session, z, "question", source="rule", user_id=None)
    await pg_session.commit()
    assert await _pose(pg_session, z, "question") is None
    # Absente : rien. Une IA ne retire pas non plus la pose d'une automatisation.
    await fl.remove_flag(pg_session, z, "question", source="rule", user_id=None)
    await _rule(pg_session, z, "question")
    with pytest.raises(fl.FlagError) as e:
        await fl.remove_flag(pg_session, z, "question", source="ai", user_id=None)
    assert e.value.code == "flag_locked"


@contextlib.asynccontextmanager
async def _routine(db, monkeypatch, u):
    """Client HTTP du jeton de service, dont la personne est `u`."""
    token = f"svc-{uuid.uuid4().hex}"
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", token)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", u.email)

    async def _get_db():
        yield db
    app.dependency_overrides[get_db] = _get_db
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers={"Authorization": f"Bearer {token}"}) as h:
            yield h
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_chain_queued_reply_cancelled_by_never_flag(pg_session, limiter, monkeypatch):
    u, acc = await _drawer(pg_session)
    x, y, z = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2", author="tom"), _c(u, acc, "c3", author="eva"))
    t = await cm_tenant.tenant(pg_session, u, None)
    await actions.perform(pg_session, t, x, acc, "reply", "Merci", actor=u.id, via=CHAIN)
    await actions.perform(pg_session, t, y, acc, "private_reply", "Lien", actor=u.id, via=CHAIN)
    await actions.perform(pg_session, t, z, acc, "reply", "Merci", actor=u.id, via=CHAIN)
    assert fl.service_reply(x) and fl.service_reply(y) and x.agent_processed_by == CHAIN
    # Étiquette « never » posée par une personne : la réponse en file est annulée sur-le-champ.
    await fl.set_flags(pg_session, x, [{"key": "spam"}], source="human", client=None, user_id=u.id)
    await pg_session.commit()
    assert x.pending_action is None and x.action_error == "reply_blocked_by_flag"
    assert x.agent_action is None and x.agent_processed_by is None
    # Étiquette passée en « never » après la pose : GET /routine/actions annule au lieu de livrer.
    await fl.set_flags(pg_session, y, [{"key": "question"}], source="human", client=None, user_id=u.id)
    await pg_session.commit()
    await pg_session.execute(update(CmFlag).where(CmFlag.key == "question").values(reply_mode="never"))
    await pg_session.commit()
    async with _routine(pg_session, monkeypatch, u) as h:
        todo = (await h.get("/api/cm/routine/actions")).json()
    assert [(a["comment_id"], a["via"]) for a in todo] == [("c3", CHAIN)]
    await pg_session.refresh(y)
    assert y.pending_action is None and y.action_error == "reply_blocked_by_flag" and y.agent_action is None
    await pg_session.refresh(z)
    assert z.pending_action["via"] == CHAIN and inbox.is_chain(z.agent_processed_by)
