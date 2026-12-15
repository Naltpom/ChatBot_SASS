"""cm.chapote.fr : « Traité MCP » (agent_*) séparé du statut « Traité interface ». Les actions du jeton de service ne
changent plus le statut ; celles d'une personne (cookie) gardent leur comportement. Vraie base jetable ; API Instagram
simulée."""
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
import pytest_asyncio
from sqlalchemy import select

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmComment
from src.models.cm_admin import CmFeatureDefault
from src.services import instagram_service as ig

from helpers.cm import _ig_api, _ig_routine, _service, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _shared_group, _user


def _c(u, acc, ext, text="Bravo", author="lea", minutes=5, media="m1", **kw):
    return CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id=ext, text=text, author=author,
                     author_id=f"id-{author}", status=kw.pop("status", "new"),
                     published_at=utcnow() - timedelta(minutes=minutes), media_id=media, **kw)


def _as(c, uid):
    c.http.headers.pop("Authorization", None)
    return c.as_(NS(id=uid))


@pytest_asyncio.fixture
async def flagsopen(cmenv, pg_session, monkeypatch):
    """Étiquettes activées pour tous (réglage global de la fonctionnalité « flags »)."""
    pg_session.add(CmFeatureDefault(key="flags", enabled=True, updated_at=utcnow()))
    await pg_session.commit()
    monkeypatch.setattr(settings, "CM_SERVICE_CLIENT", "claude-cloud")
    return cmenv


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_bearer_actions_mark_agent_not_status(pg_session, flagsopen, monkeypatch):
    u = await _user(pg_session, "a@t.dev")                              # = CM_SERVICE_USER_EMAIL
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    rows = [_c(u, acc, f"a{i}", author=f"p{i}") for i in range(1, 8)]
    pg_session.add_all(rows)
    await pg_session.commit()
    ids = [x.id for x in rows]
    uid = u.id
    sent = []

    async def reply(token, cid, text):
        sent.append(("reply", cid, text))
        return "r"

    async def hide(token, cid, hidden):
        sent.append(("hide", cid, hidden))

    async def private(token, ig_user_id, cid, text):
        sent.append(("private", cid, text))
        return "dm"
    monkeypatch.setattr(ig, "reply_comment", reply)
    monkeypatch.setattr(ig, "hide_comment", hide)
    monkeypatch.setattr(ig, "private_reply", private)
    async with Client(pg_session) as c:
        s = _service(c.http)
        assert (await s.get("/api/cm/config")).json()["features"]["agent_status"] is True
        r = await s.post(f"/api/cm/comments/{ids[0]}/reply", json={"text": "Merci !"})
        assert r.status_code == 200, r.text
        x = r.json()
        assert x["status"] == "new" and x["reply_text"] == "Merci !" and x["replied_at"]
        assert x["agent"]["action"] == "replied" and x["agent"]["by"] == "claude-cloud" and x["agent"]["processed_at"]
        x = (await s.post(f"/api/cm/comments/{ids[1]}/hide")).json()
        assert x["status"] == "new" and x["agent"]["action"] == "hidden"
        x = (await s.post(f"/api/cm/comments/{ids[2]}/private-reply", json={"text": "Lien"})).json()
        assert x["status"] == "new" and x["private_replied_at"] and x["agent"]["action"] == "private_replied"
        x = (await s.post(f"/api/cm/comments/{ids[3]}/ignore")).json()
        assert x["status"] == "new" and x["agent"]["action"] == "skipped"
        assert sent == [("reply", "a1", "Merci !"), ("hide", "a2", True), ("private", "a3", "Lien")]   # rien pour ignore
        # Étiquettes du jeton de service : « flagged » seulement sans action plus forte.
        r = await s.post("/api/cm/inbox/comments/flags/batch", json={"items": [
            {"id": ids[0], "flags": [{"key": "remerciement"}]}, {"id": ids[4], "flags": [{"key": "question"}]}]})
        assert all(x["ok"] for x in r.json()), r.text
        # Une personne (cookie) : comportement d'avant, statut changé, rien de noté côté agent.
        h = _as(c, uid)
        x = (await h.post(f"/api/cm/comments/{ids[5]}/reply", json={"text": "Coucou"})).json()
        assert x["status"] == "replied" and x["agent"] is None
        x = (await h.post(f"/api/cm/comments/{ids[6]}/ignore")).json()
        assert x["status"] == "ignored" and x["agent"] is None
        got = {x["external_id"]: x for x in (await h.get("/api/cm/inbox/comments?status=all&limit=50")).json()}
        assert got["a1"]["agent"]["action"] == "replied"                 # l'étiquette ne rétrograde pas « replied »
        assert got["a5"]["agent"]["action"] == "flagged" and got["a5"]["status"] == "new"
        # Filtres : agent=todo / done, indépendants du statut (todo par défaut = nouveaux).
        todo = [x["external_id"] for x in (await h.get("/api/cm/inbox/comments?status=all&agent=todo")).json()]
        assert sorted(todo) == ["a6", "a7"]
        done = [x["external_id"] for x in (await h.get("/api/cm/inbox/comments?agent=done")).json()]
        assert sorted(done) == ["a1", "a2", "a3", "a4", "a5"]
        assert sorted(x["external_id"] for x in (await h.get("/api/cm/inbox/comments")).json()) == ["a1", "a2", "a3", "a4", "a5"]
        vids = (await h.get("/api/cm/inbox/videos?agent=done")).json()
        assert vids[0]["new"] == 5 and (await h.get("/api/cm/inbox/videos?agent=todo")).json() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_routine_account_queue_and_done_keep_status(pg_session, flagsopen):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    a, b = _c(u, acc, "r1"), _c(u, acc, "r2", author="tom")
    pg_session.add_all([a, b])
    await pg_session.commit()
    aid, bid, uid = a.id, b.id, u.id
    async with Client(pg_session) as c:
        s = _service(c.http)
        x = (await s.post(f"/api/cm/comments/{aid}/hide")).json()
        assert x["pending"] == "hide" and x["status"] == "new" and x["agent"]["action"] == "hidden"
        todo = (await s.get("/api/cm/routine/actions")).json()
        assert [(t["comment_id"], t["type"], t["via"]) for t in todo] == [("r1", "hide", "service")]
        assert (await s.post(f"/api/cm/routine/actions/{aid}/done", json={"ok": True})).status_code == 200
        # Une personne demande une réponse : la routine la fait, le statut change comme avant.
        h = _as(c, uid)
        assert (await h.post(f"/api/cm/comments/{bid}/reply", json={"text": "Merci"})).json()["pending"] == "reply"
        s = _service(c.http)
        assert (await s.post(f"/api/cm/routine/actions/{bid}/done", json={"ok": True})).status_code == 200
    ra, rb = await pg_session.get(CmComment, aid), await pg_session.get(CmComment, bid)
    await pg_session.refresh(ra)
    await pg_session.refresh(rb)
    assert ra.status == "new" and ra.agent_action == "hidden" and ra.pending_action is None
    assert rb.status == "replied" and rb.agent_action is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_agent_done_single_batch_and_read(pg_session, flagsopen):
    u = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    acc_b = await _ig_routine(pg_session, owner=b, username="b.account")
    await _shared_group(pg_session, b, u, acc_b, role="viewer")          # le compte de service, en lecture chez b
    own = _c(u, acc, "own", author="ghosthands.music")
    rows = [_c(u, acc, "d1"), _c(u, acc, "d2", author="tom"), _c(u, acc, "d3", author="ana"), _c(u, acc, "d4", author="bo"),
            own, _c(b, acc_b, "x1")]
    pg_session.add_all(rows)
    await pg_session.commit()
    ids = {x.external_id: x.id for x in rows}
    uid = u.id
    async with Client(pg_session) as c:
        s = _service(c.http)
        r = await s.post(f"/api/cm/inbox/comments/{ids['d1']}/agent-done", json={"note": "partition : envoi par la règle cm"})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "new" and r.json()["agent"] == {
            "processed_at": r.json()["agent"]["processed_at"], "by": "claude-cloud", "action": "skipped",
            "note": "partition : envoi par la règle cm"}
        r = await s.post(f"/api/cm/inbox/comments/{ids['own']}/agent-done")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "own_comment"
        assert (await s.post("/api/cm/inbox/comments/999999/agent-done")).status_code == 404
        r = await s.post("/api/cm/inbox/comments/agent-done", json={"items": [
            {"id": ids["d2"], "note": "vu"}, {"id": 999999}, {"id": ids["x1"]}, {"id": ids["own"]}]})
        assert [(x["id"], x["ok"], x.get("error")) for x in r.json()] == [
            (ids["d2"], True, None), (999999, False, "not_found"), (ids["x1"], False, "forbidden"),
            (ids["own"], False, "own_comment")]
        # « Lu » en lot avec le jeton de service : statut inchangé, les pas-encore-traités deviennent « Traité MCP ».
        r = await s.post("/api/cm/inbox/comments/read", json={"ids": [ids["d3"]], "agent": "todo"})
        assert r.json() == {"count": 1}
        # Une personne : « Lu » comme avant (statut ignored), et elle peut aussi dire « traité » pour l'agent.
        h = _as(c, uid)
        assert (await h.post("/api/cm/inbox/comments/read", json={"ids": [ids["d4"]]})).json() == {"count": 1}
        x = (await h.post(f"/api/cm/inbox/comments/{ids['d4']}/agent-done", json={"action": "skipped"})).json()
        assert x["agent"]["by"] == "human" and x["status"] == "ignored"
        got = {x["external_id"]: x for x in (await h.get("/api/cm/inbox/comments?status=all&limit=50")).json()}
    assert got["d2"]["agent"]["note"] == "vu" and got["d2"]["status"] == "new"
    assert got["d3"]["agent"]["action"] == "skipped" and got["d3"]["status"] == "new"
    assert got["d4"]["status"] == "ignored"
    assert (await pg_session.execute(select(CmComment.agent_processed_at).where(CmComment.id == ids["x1"]))).scalar_one() is None


# --------------------------------------------------------------------------
# Relecture (02/12/2026) : action en file jamais faite, actions fortes gardées, « Remettre à traiter »
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_queued_agent_action_never_done_returns_to_todo(pg_session, flagsopen):
    """Réponse du jeton mise en file pour la routine : « Traité MCP » à la demande ; la routine échoue (ok=false), une
    étiquette « never » l'annule ou le compte change de tiroir → « Traité MCP » retiré, le commentaire revient dans
    agent=todo (rien n'est parti)."""
    from src.cm.core import access as cm_access
    from src.cm.apps.community.flags import service as cm_flags
    u = await _user(pg_session, "a@t.dev")
    other = await _user(pg_session, "b@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    rows = [_c(u, acc, "q1"), _c(u, acc, "q2", author="tom"), _c(u, acc, "q3", author="ana"), _c(u, acc, "q4", author="bo")]
    pg_session.add_all(rows)
    await pg_session.commit()
    ids = {x.external_id: x.id for x in rows}
    async with Client(pg_session) as c:
        s = _service(c.http)
        for ext in ("q1", "q2", "q3"):
            x = (await s.post(f"/api/cm/comments/{ids[ext]}/reply", json={"text": "Merci"})).json()
            assert x["pending"] == "reply" and x["agent"]["action"] == "replied"
        x = (await s.post(f"/api/cm/comments/{ids['q4']}/hide")).json()
        assert x["agent"]["action"] == "hidden"
        r = await s.post(f"/api/cm/routine/actions/{ids['q1']}/done", json={"ok": False, "error": "Instagram a refusé"})
        assert r.status_code == 200
        x = {y["external_id"]: y for y in (await s.get("/api/cm/inbox/comments?status=all&agent=todo")).json()}
        assert "q1" in x and x["q1"]["agent"] is None and x["q1"]["error"] == "Instagram a refusé" and x["q1"]["pending"] is None
    q2 = await pg_session.get(CmComment, ids["q2"])
    await pg_session.refresh(q2)
    await cm_flags.block_queued_reply(pg_session, q2)
    await pg_session.commit()
    await pg_session.refresh(q2)
    assert q2.agent_processed_at is None and q2.action_error == "reply_blocked_by_flag" and q2.pending_action is None
    acc = await pg_session.get(type(acc), acc.id)
    await cm_access.move_account(pg_session, "instagram", acc, NS(owner_user_id=other.id), other.id)
    await pg_session.commit()
    q3, q4 = await pg_session.get(CmComment, ids["q3"]), await pg_session.get(CmComment, ids["q4"])
    await pg_session.refresh(q3)
    await pg_session.refresh(q4)
    assert q3.pending_action is None and q3.action_error == cm_access.ACCOUNT_MOVED and q3.agent_processed_at is None
    assert q4.pending_action is None and q4.agent_processed_at is None and q4.status == "new"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_skip_does_not_overwrite_stronger_agent_action(pg_session, flagsopen, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    a = _c(u, acc, "s1")
    pg_session.add(a)
    await pg_session.commit()
    aid = a.id

    async def reply(token, cid, text):
        return "r"
    monkeypatch.setattr(ig, "reply_comment", reply)
    async with Client(pg_session) as c:
        s = _service(c.http)
        assert (await s.post(f"/api/cm/comments/{aid}/reply", json={"text": "Merci"})).json()["agent"]["action"] == "replied"
        assert (await s.post(f"/api/cm/comments/{aid}/ignore")).json()["agent"]["action"] == "replied"
        r = await s.post(f"/api/cm/inbox/comments/{aid}/agent-done", json={"note": "rejeu"})
        assert r.status_code == 200 and r.json()["agent"]["action"] == "replied"
        r = await s.post("/api/cm/inbox/comments/agent-done", json={"items": [{"id": aid}]})
        assert r.json() == [{"id": aid, "ok": True}]
        got = (await s.get("/api/cm/inbox/comments?status=all&agent=done")).json()
    assert [(x["external_id"], x["agent"]["action"]) for x in got] == [("s1", "replied")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reopen_unhides_comment_hidden_by_agent(pg_session, flagsopen, monkeypatch):
    """Masqué avec le jeton (statut resté « new ») puis « Remettre à traiter » par une personne : de nouveau visible
    sur Instagram, plus « masqué » pour l'agent (passé, par une personne)."""
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    a = _c(u, acc, "h1")
    pg_session.add(a)
    await pg_session.commit()
    aid, uid = a.id, u.id
    calls = []

    async def hide(token, cid, hidden):
        calls.append((cid, hidden))
    monkeypatch.setattr(ig, "hide_comment", hide)
    async with Client(pg_session) as c:
        s = _service(c.http)
        x = (await s.post(f"/api/cm/comments/{aid}/hide")).json()
        assert x["status"] == "new" and x["agent"]["action"] == "hidden"
        h = _as(c, uid)
        x = (await h.post(f"/api/cm/comments/{aid}/reopen")).json()
    assert calls == [("h1", True), ("h1", False)]
    assert x["status"] == "new" and x["agent"]["action"] == "skipped" and x["agent"]["by"] == "human"
