"""Adaptateur Instagram : capacités « message par id de la personne » et « commentaire sous sa publication », et leurs
fonctions en erreurs brutes (lecture de la conversation, envoi par id, commentaire d'appel), classées par
cm_inbox_actions.platform_error. API Graph Instagram simulée au niveau HTTP (ig._transport). Vraie base jetable."""
from datetime import timedelta

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmComment
from src.models.cm_events import CmEvent
from src.services import cm_inbox_actions as actions
from src.services import ig_live
from src.services import instagram_service as ig
from src.services import platforms
from src.services.crypto import encrypt_secret
from src.services.platforms import base
from src.services.platforms import instagram as ig_adapter

from messages_helpers import IG_ID, FakeGraph, graph_error, ig_account, make_user, message

IG = platforms.get("instagram")


def _route(monkeypatch, fake, suffix, response):
    """Chemins finissant par `suffix` : `response` (httpx.Response, ou exception levée) ; le reste à `fake`."""
    def handler(request):
        if request.url.path.endswith(suffix):
            if isinstance(response, Exception):
                raise response
            return response
        return fake.handler(request)
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))


async def _reconnect(db, acc):
    acc.access_token_enc = encrypt_secret("IGlong")
    acc.access_token_expires_at = utcnow() + timedelta(days=50)
    acc.needs_reconnect = False
    await db.commit()


def test_only_instagram_has_message_capabilities():
    assert base.PlatformAdapter.supports_dm_by_id is False and base.PlatformAdapter.supports_media_comment is False
    assert {a.name for a in platforms.ALL if a.supports_dm_by_id} == {"instagram"}
    assert {a.name for a in platforms.ALL if a.supports_media_comment} == {"instagram"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_read_and_send_raw(pg_session, monkeypatch):
    graph = FakeGraph.install(monkeypatch)
    marked = []

    async def mark(ids):
        marked.append(list(ids))
    monkeypatch.setattr(ig_live, "mark", mark)
    u = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, u)
    graph.conversations["555"] = {"id": "conv-1", "messages": [message("m1", "555", 30, "SHEET")]}
    cid, msgs = await IG.dm_read_with(pg_session, acc, "555")
    assert cid == "conv-1" and [m["id"] for m in msgs] == ["m1"]
    assert await IG.dm_read_with(pg_session, acc, "777") == (None, [])
    # Envoi brut : aucune lecture de la fenêtre de 24 h (c'est à l'appelant), signal ig_live après l'envoi.
    n = len(graph.calls)
    assert await IG.dm_send_raw(pg_session, acc, "777", "  Bonjour  ") == "mid.42"
    assert [m for m, *_ in graph.calls[n:]] == ["POST"]
    assert graph.sent() == [{"recipient": {"id": "777"}, "message": {"text": "Bonjour"}}]
    assert marked == [[IG_ID]]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_scope_missing_is_raw_and_keeps_token(pg_session, monkeypatch):
    graph = FakeGraph.install(monkeypatch)
    u = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, u, messages=False)
    _route(monkeypatch, graph, "/conversations", graph_error(403, 10, "(#10) Application does not have permission"))
    with pytest.raises(ig.InstagramError) as e:
        await IG.dm_read_with(pg_session, acc, "555")
    assert e.value.code == "scope_missing"
    await pg_session.refresh(acc)
    assert not acc.needs_reconnect and acc.access_token_enc is not None
    assert actions.platform_error(e.value)[:2] == (False, "scope_missing")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_token_refused_raises_reconnect_and_marks(pg_session, monkeypatch):
    graph = FakeGraph.install(monkeypatch)
    u = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, u)
    calls = {"read": lambda: IG.dm_read_with(pg_session, acc, "555"),
             "send": lambda: IG.dm_send_raw(pg_session, acc, "555", "a"),
             "comment": lambda: IG.media_comment_raw(pg_session, acc, "1790", "a", False)}
    dead = httpx.MockTransport(lambda request: graph_error(400, 190, "The session has been invalidated"))
    for name, call in calls.items():
        monkeypatch.setattr(ig, "_transport", dead)
        with pytest.raises(ig.ReconnectRequired):
            await call()
        await pg_session.refresh(acc)
        assert acc.needs_reconnect is True and acc.access_token_enc is None, name
        # Jeton effacé : l'appel suivant lève ReconnectRequired sans appeler Instagram.
        monkeypatch.setattr(ig, "_transport", httpx.MockTransport(graph.handler))
        n = len(graph.calls)
        with pytest.raises(ig.ReconnectRequired) as e:
            await call()
        assert len(graph.calls) == n
        assert actions.platform_error(e.value)[:2] == (False, "reconnect_required")
        await _reconnect(pg_session, acc)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_send_errors_are_raw_and_classified(pg_session, monkeypatch):
    graph = FakeGraph.install(monkeypatch)
    u = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, u)
    cases = [(graph_error(400, 551, "This person isn't available right now."), False, "ig_551"),
             (graph_error(500, 2, "boom"), True, "ig_2"),
             (httpx.ConnectError("coupure"), True, "network")]
    for response, uncertain, code in cases:
        _route(monkeypatch, graph, f"/{IG_ID}/messages", response)
        with pytest.raises(ig.InstagramError) as e:
            await IG.dm_send_raw(pg_session, acc, "555", "a")
        assert actions.platform_error(e.value)[:2] == (uncertain, code)
    await pg_session.refresh(acc)
    assert not acc.needs_reconnect


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_media_comment_raw_pin_and_own(pg_session, monkeypatch):
    graph = FakeGraph.install(monkeypatch)
    u = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, u)
    r = await IG.media_comment_raw(pg_session, acc, "17900000001", "Commentez SHEET", True)
    row = (await pg_session.execute(select(CmComment).where(CmComment.external_id == "cta-1"))).scalar_one()
    assert r == {"comment_id": row.id, "external_id": "cta-1", "pinned": False, "message": ig_adapter.PIN_REFUSED}
    assert row.status == "ignored" and row.author_id == IG_ID and row.media_id == "17900000001"
    events = (await pg_session.execute(select(CmEvent).where(CmEvent.key == "community.comment.received"))).scalars()
    assert list(events) == []
    graph.pin_ok = True
    r = await IG.media_comment_raw(pg_session, acc, "17900000001", "Encore", True)
    assert r["pinned"] is True and r["message"] is None and r["comment_id"] == row.id
    n = graph.pins()
    assert (await IG.media_comment_raw(pg_session, acc, "17900000001", "Sans épingle", False))["message"] is None
    assert graph.pins() == n


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_media_comment_errors_are_raw_and_classified(pg_session, monkeypatch):
    graph = FakeGraph.install(monkeypatch)
    u = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, u)
    cases = [(graph_error(400, 100, "Media not found"), False, "ig_100"),
             (graph_error(503, 2, "boom"), True, "ig_2"),
             (httpx.ReadTimeout("délai"), True, "network"),
             (httpx.Response(200, json={}), True, "invalid_response")]   # aucun id rendu : le commentaire a pu exister
    for response, uncertain, code in cases:
        _route(monkeypatch, graph, "/comments", response)
        with pytest.raises(ig.InstagramError) as e:
            await IG.media_comment_raw(pg_session, acc, "1790", "a", False)
        assert actions.platform_error(e.value)[:2] == (uncertain, code)
    assert (await pg_session.execute(select(CmComment))).first() is None
    # Enveloppe de la route : même 502 qu'au commentaire sans id.
    with pytest.raises(HTTPException) as h:
        await IG.comment_own_media(pg_session, acc, "1790", "a", False)
    assert h.value.status_code == 502 and h.value.detail == {"code": "platform_error", "message": ig_adapter.NO_COMMENT_ID}
