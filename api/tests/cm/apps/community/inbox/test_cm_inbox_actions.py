"""cm.chapote.fr : gardes communes des actions sur un commentaire (services/cm_inbox_actions.perform), appelées sans
passer par la route. Vraie base jetable ; aucune API externe."""
import contextlib
import uuid
from datetime import timedelta

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmComment, InstagramAccount
from src.models.cm_admin import CmFeatureDefault
from src.models.user import User
from src.cm.apps.community.flags import service as cm_flags
from src.cm.apps.community.inbox import service as inbox
from src.cm.apps.community.inbox import actions
from src.cm.core import tenant as cm_tenant
from src.services import instagram_service as ig
from src.services.rate_limit import RateLimiter

CHAIN = "chain:7"


@pytest.fixture
def limiter(monkeypatch):
    """Limiteur neuf à chaque test (préfixe propre : Redis partagé ou mémoire du processus)."""
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    return lim


async def _drawer(db, username="ghosthands.music"):
    u = User(email=f"{uuid.uuid4().hex[:8]}@t.dev", hashed_password="x", is_active=True, email_verified=True, name="a")
    db.add(u)
    await db.flush()
    acc = InstagramAccount(owner_user_id=u.id, mode="routine", username=username)
    db.add(acc)
    await db.flush()
    return u, acc


def _c(u, acc, ext, author="lea", platform="instagram", **kw):
    return CmComment(owner_user_id=u.id, platform=platform, account_id=acc.id if acc else 1, external_id=ext,
                     text="Bravo", author=author, author_id=kw.pop("author_id", f"id-{author}"),
                     status=kw.pop("status", "new"), published_at=utcnow() - timedelta(minutes=5),
                     media_id="m1", **kw)


async def _add(db, *rows):
    db.add_all(rows)
    await db.commit()
    return rows


async def _refused(coro) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        await coro
    return e.value


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_never_flag_blocks_non_humans_only(pg_session, limiter):
    await pg_session.execute(delete(CmFeatureDefault).where(CmFeatureDefault.key == "flags"))
    pg_session.add(CmFeatureDefault(key="flags", enabled=True, updated_at=utcnow()))
    await cm_flags.ensure_system_flags(pg_session)
    u, acc = await _drawer(pg_session)
    (x,) = await _add(pg_session, _c(u, acc, "c1"))
    await cm_flags.set_flags(pg_session, x, [{"key": "spam"}], source="human", client=None, user_id=u.id)
    await pg_session.commit()
    t = await cm_tenant.tenant(pg_session, u, None)
    for kind in ("reply", "private_reply"):
        e = await _refused(actions.perform(pg_session, t, x, acc, kind, "Merci", actor=u.id, via="service"))
        assert e.status_code == 409 and e.detail["code"] == "reply_blocked_by_flag"
    assert x.pending_action is None and x.agent_action is None
    # Masquer reste permis à la routine ; répondre reste permis à une personne.
    got = await actions.perform(pg_session, t, x, acc, "hide", None, actor=u.id, via="service")
    assert got.pending_action["type"] == "hide" and got.agent_action == "hidden"
    (y,) = await _add(pg_session, _c(u, acc, "c2"))
    await cm_flags.set_flags(pg_session, y, [{"key": "spam"}], source="human", client=None, user_id=u.id)
    await pg_session.commit()
    got = await actions.perform(pg_session, t, y, acc, "reply", "  Restons polis  ", actor=u.id)
    assert got.pending_action["type"] == "reply" and got.pending_action["text"] == "Restons polis"
    assert "via" not in got.pending_action and got.agent_action is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_edit_right_empty_text_and_platform_without_inbox(pg_session, limiter):
    u, acc = await _drawer(pg_session)
    x, tk = await _add(pg_session, _c(u, acc, "c1"), _c(u, None, "t1", platform="tiktok"))
    t = await cm_tenant.tenant(pg_session, u, None)
    for kind in ("reply", "private_reply"):
        for text in (None, "", "   "):
            e = await _refused(actions.perform(pg_session, t, x, acc, kind, text, actor=u.id))
            assert e.status_code == 400 and e.detail == "Écrivez la réponse."
    # Le texte est contrôlé avant la plateforme ; sans boîte de réception : permission en attente « tiktok ».
    e = await _refused(actions.perform(pg_session, t, tk, None, "reply", " ", actor=u.id))
    assert e.status_code == 400
    # Compte introuvable (déconnecté) : même refus, avant tout appel à la plateforme.
    for c, kind, text in ((tk, "reply", "Merci"), (tk, "hide", None), (x, "reply", "Merci"), (x, "hide", None)):
        e = await _refused(actions.perform(pg_session, t, c, None, kind, text, actor=u.id))
        assert e.status_code == 403 and e.detail == inbox.pending("tiktok").detail
    viewer = await cm_tenant.tenant(pg_session, u, None)
    viewer.cm_role = "viewer"
    for kind in ("reply", "ignore", "contacted", "reopen"):
        e = await _refused(actions.perform(pg_session, viewer, x, acc, kind, "Merci", actor=u.id))
        assert e.status_code == 403
    await pg_session.refresh(x)
    assert x.status == "new" and x.pending_action is None and tk.pending_action is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reply_limiter_429(pg_session, monkeypatch):
    monkeypatch.setattr(actions, "reply_limiter", RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600))
    u, acc = await _drawer(pg_session)
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2"))
    t = await cm_tenant.tenant(pg_session, u, None)
    assert (await actions.perform(pg_session, t, x, acc, "reply", "Merci", actor=u.id)).pending_action["type"] == "reply"
    e = await _refused(actions.perform(pg_session, t, y, acc, "hide", None, actor=u.id))
    assert e.status_code == 429 and e.detail == "Beaucoup de réponses d'un coup : réessayez dans un moment."
    assert y.pending_action is None
    # Les changements de statut ne consomment pas le limiteur.
    assert (await actions.perform(pg_session, t, y, acc, "contacted", None, actor=u.id)).status == "contacted"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_contacted_spreads_to_author_new_comments_on_same_account(pg_session, limiter):
    u, acc = await _drawer(pg_session)
    other = InstagramAccount(owner_user_id=u.id, mode="routine", username="easy.neuron")
    pg_session.add(other)
    await pg_session.flush()
    rows = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2"), _c(u, acc, "c3", status="ignored"),
                      _c(u, acc, "c4", author="tom"), _c(u, other, "c5"),
                      _c(u, acc, "c6", author="lea.piano", author_id=None), _c(u, acc, "c7", author="lea.piano", author_id=None))
    t = await cm_tenant.tenant(pg_session, u, None)
    await actions.perform(pg_session, t, rows[0], acc, "contacted", None, actor=u.id)
    await actions.perform(pg_session, t, rows[5], acc, "contacted", None, actor=u.id)
    got = dict((await pg_session.execute(select(CmComment.external_id, CmComment.status)
                                         .execution_options(populate_existing=True))).all())
    assert got == {"c1": "contacted", "c2": "contacted", "c3": "ignored", "c4": "new", "c5": "new",
                   "c6": "contacted", "c7": "contacted"}
    assert (await actions.perform(pg_session, t, rows[0], acc, "reopen", None, actor=u.id)).status == "new"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_ignore_by_service_is_agent_skip_by_person_is_status(pg_session, limiter):
    u, acc = await _drawer(pg_session)
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2"))
    t = await cm_tenant.tenant(pg_session, u, None)
    got = await actions.perform(pg_session, t, x, acc, "ignore", None, actor=u.id, via="service")
    assert got.status == "new" and got.agent_action == "skipped" and got.agent_processed_by == inbox.agent_client()
    got = await actions.perform(pg_session, t, y, acc, "ignore", None, actor=u.id)
    assert got.status == "ignored" and got.agent_action is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_never_flag_and_ignore_with_chain_via(pg_session, limiter):
    await pg_session.execute(delete(CmFeatureDefault).where(CmFeatureDefault.key == "flags"))
    pg_session.add(CmFeatureDefault(key="flags", enabled=True, updated_at=utcnow()))
    await cm_flags.ensure_system_flags(pg_session)
    u, acc = await _drawer(pg_session)
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2"))
    await cm_flags.set_flags(pg_session, x, [{"key": "spam"}], source="human", client=None, user_id=u.id)
    await pg_session.commit()
    t = await cm_tenant.tenant(pg_session, u, None)
    for kind in ("reply", "private_reply"):
        e = await _refused(actions.perform(pg_session, t, x, acc, kind, "Merci", actor=u.id, via=CHAIN))
        assert e.status_code == 409 and e.detail["code"] == "reply_blocked_by_flag"
    assert x.pending_action is None and x.agent_action is None
    # « Lu » demandé par une automatisation : statut changé comme une règle de mot-clé, rien de noté côté agent
    # (seules les actions fortes le sont).
    got = await actions.perform(pg_session, t, y, acc, "ignore", None, actor=u.id, via=CHAIN)
    assert got.status == "ignored" and got.agent_action is None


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
async def test_chain_queued_for_routine_then_done(pg_session, limiter, monkeypatch):
    u, acc = await _drawer(pg_session)
    x, y, z = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2", author="tom"), _c(u, acc, "c3", author="eva"))
    ids = (x.id, y.id, z.id)
    t = await cm_tenant.tenant(pg_session, u, None)
    got = await actions.perform(pg_session, t, x, acc, "reply", " Merci ! ", actor=u.id, via=CHAIN)
    assert got.pending_action["via"] == CHAIN and got.pending_action["text"] == "Merci !"
    assert got.status == "new" and got.agent_action == "replied" and got.agent_processed_by == CHAIN
    await actions.perform(pg_session, t, y, acc, "hide", None, actor=u.id, via=CHAIN)
    await actions.perform(pg_session, t, z, acc, "private_reply", "Lien", actor=u.id, via=CHAIN)
    async with _routine(pg_session, monkeypatch, u) as h:
        todo = (await h.get("/api/cm/routine/actions")).json()
        assert sorted((a["comment_id"], a["type"], a["via"]) for a in todo) == [
            ("c1", "reply", CHAIN), ("c2", "hide", CHAIN), ("c3", "private_reply", CHAIN)]
        for i in ids:
            assert (await h.post(f"/api/cm/routine/actions/{i}/done", json={"ok": True})).status_code == 200
    rows = {r.external_id: r for r in (await pg_session.execute(
        select(CmComment).where(CmComment.id.in_(ids)).execution_options(populate_existing=True))).scalars()}
    assert {k: (r.status, r.agent_action, r.agent_processed_by, r.pending_action) for k, r in rows.items()} == {
        "c1": ("replied", "replied", CHAIN, None), "c2": ("hidden", "hidden", CHAIN, None),
        "c3": ("contacted", "private_replied", CHAIN, None)}
    assert rows["c1"].reply_text == "Merci !" and rows["c3"].private_replied_at is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_chain_queued_failed_or_cancelled_removes_agent(pg_session, limiter, monkeypatch):
    u, acc = await _drawer(pg_session)
    x, y, z = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2", author="tom"), _c(u, acc, "c3", author="eva"))
    t = await cm_tenant.tenant(pg_session, u, None)
    for row in (x, y, z):
        await actions.perform(pg_session, t, row, acc, "reply", "Merci", actor=u.id, via=CHAIN)
    xid = x.id
    async with _routine(pg_session, monkeypatch, u) as h:
        r = await h.post(f"/api/cm/routine/actions/{xid}/done", json={"ok": False, "error": "Instagram a refusé"})
        assert r.status_code == 200
    await pg_session.refresh(x)
    assert x.pending_action is None and x.action_error == "Instagram a refusé"
    assert x.status == "new" and x.agent_action is None and x.agent_processed_by is None
    await inbox.cancel_queued(pg_session, y, "account_moved")
    assert y.pending_action is None and y.agent_action is None and y.action_error == "account_moved"
    # « Traité MCP » d'un autre agent posé entre-temps : gardé.
    inbox.mark_agent(z, "replied", "claude-cloud", force=True)
    await inbox.cancel_queued(pg_session, z, "account_moved")
    assert z.pending_action is None and z.agent_action == "replied" and z.agent_processed_by == "claude-cloud"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_and_keyword_rule_via_unchanged(pg_session, limiter):
    u, acc = await _drawer(pg_session)
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2", author="tom"))
    t = await cm_tenant.tenant(pg_session, u, None)
    got = await actions.perform(pg_session, t, x, acc, "reply", "Merci", actor=u.id, via="service")
    assert got.pending_action["via"] == "service" and got.agent_processed_by == inbox.agent_client()
    got = await actions.perform(pg_session, t, y, acc, "reply", "Merci", actor=u.id, via="rule:5")
    assert got.pending_action["via"] == "rule:5" and got.agent_action is None
    for row in (x, y):
        act = row.pending_action
        inbox.done(row, act["type"], act["text"], act["by"], utcnow(), via=act["via"])
    assert (x.status, x.agent_action, x.agent_processed_by) == ("new", "replied", inbox.agent_client())
    assert (y.status, y.agent_action) == ("replied", None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_call_platform_raises_raw_errors_act_converts_and_chain_marks(pg_session, limiter, monkeypatch):
    u, _ = await _drawer(pg_session)
    acc = InstagramAccount(owner_user_id=u.id, mode="api", ig_user_id="17841400000000001", username="easy.neuron",
                           scopes=",".join([ig.SCOPES, ig.SCOPE_COMMENTS]))
    pg_session.add(acc)
    await pg_session.flush()
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2", author="tom"))
    sent = []

    async def token(db, a):
        return "tok"

    async def refused(tok, cid, text):
        sent.append(cid)
        raise ig.InstagramError("bad_request", "Texte refusé", http_status=400)
    monkeypatch.setattr(ig, "valid_token", token)
    monkeypatch.setattr(ig, "reply_comment", refused)
    with pytest.raises(ig.InstagramError):
        await inbox.call_platform(pg_session, x, acc, "reply", "Merci")
    e = await _refused(inbox.act(pg_session, x, acc, "reply", "Merci", u.id, via=CHAIN))
    assert e.status_code == 502 and sent == ["c1", "c1"]
    assert x.status == "new" and x.agent_action is None and x.reply_text is None

    async def ok(tok, cid, text):
        sent.append(cid)
        return "r1"
    monkeypatch.setattr(ig, "reply_comment", ok)
    got = await inbox.act(pg_session, y, acc, "reply", "Merci", u.id, via=CHAIN)
    assert got.pending_action is None and got.status == "replied" and got.reply_text == "Merci"
    assert got.agent_action == "replied" and got.agent_processed_by == CHAIN and sent[-1] == "c2"
