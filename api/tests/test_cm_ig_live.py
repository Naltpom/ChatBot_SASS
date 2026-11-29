"""cm.chapote.fr : messages privés Instagram en direct (webhook Meta + attente longue)."""
import hashlib
import hmac
import json

import pytest

from src.core.config import settings
from src.services import ig_live
from src.services import instagram_service as ig

from test_cm import IG_ID, _ig_api, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user

SECRET = "igsecret"


def _sig(body: bytes) -> str:
    return "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_SECRET", SECRET)
    monkeypatch.setattr(settings, "INSTAGRAM_WEBHOOK_VERIFY_TOKEN", "verif-123")
    monkeypatch.setattr(settings, "REDIS_URL", "")     # repli mémoire
    ig_live._memory.clear()
    subs = []

    async def subscribe(token):
        subs.append(token)
        return True
    monkeypatch.setattr(ig, "subscribe_messages", subscribe)
    return subs


def test_touched_ids_reads_messaging_events():
    payload = {"object": "instagram", "entry": [{"id": "1784", "time": 1, "messaging": [
        {"sender": {"id": "55"}, "recipient": {"id": "1784"}, "timestamp": 1, "message": {"mid": "m", "text": "yo"}}]}]}
    assert ig_live.touched_ids(payload) == {"1784", "55"}
    assert ig_live.touched_ids({"object": "page", "entry": [{"id": "1"}]}) == set()
    assert ig_live.touched_ids({"object": "instagram", "entry": [{"id": "1", "changes": [{"field": "comments"}]}]}) == set()


def test_signature_checked():
    body = b'{"object":"instagram"}'
    settings_secret = settings.INSTAGRAM_CLIENT_SECRET
    try:
        settings.INSTAGRAM_CLIENT_SECRET = SECRET
        assert ig_live.signature_ok(body, _sig(body))
        assert not ig_live.signature_ok(body + b" ", _sig(body))
        assert not ig_live.signature_ok(body, None)
    finally:
        settings.INSTAGRAM_CLIENT_SECRET = settings_secret


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_webhook_wakes_waiting_page(pg_session, cmenv, live):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_MESSAGES])
    await pg_session.commit()
    async with Client(pg_session) as c:
        # Vérification de l'URL par Meta.
        r = await c.http.get("/api/cm/instagram/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verif-123", "hub.challenge": "42"})
        assert r.status_code == 200 and r.text == "42"
        r = await c.http.get("/api/cm/instagram/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "faux", "hub.challenge": "42"})
        assert r.status_code == 403
        h = c.as_(u)
        first = (await h.get(f"/api/cm/inbox/wait?account_id={acc.id}")).json()
        assert first["changed"] is False and first["at"] > 0 and len(live) == 1    # abonnement webhook fait une fois
        # Envoi mal signé : refusé, rien ne bouge.
        body = json.dumps({"object": "instagram", "entry": [{"id": IG_ID, "messaging": [{"sender": {"id": "55"}, "recipient": {"id": IG_ID}}]}]}).encode()
        r = await c.http.post("/api/cm/instagram/webhook", content=body, headers={"x-hub-signature-256": "sha256=00", "content-type": "application/json"})
        assert r.status_code == 403
        r = await c.http.post("/api/cm/instagram/webhook", content=body, headers={"x-hub-signature-256": _sig(body), "content-type": "application/json"})
        assert r.status_code == 200
        h = c.as_(u)
        got = (await h.get(f"/api/cm/inbox/wait?account_id={acc.id}&since={first['at'] - 1}")).json()
        assert got["changed"] is True and len(live) == 1


def test_seen_and_comment_events():
    seen = {"object": "instagram", "entry": [{"id": "1784", "messaging": [
        {"sender": {"id": "55"}, "recipient": {"id": "1784"}, "timestamp": 1795900000000, "read": {"mid": "m1"}}]}]}
    assert ig_live.seen_events(seen) == [("1784", "55", 1795900000.0)]
    com = {"object": "instagram", "entry": [{"id": "1784", "changes": [{"field": "comments", "value": {"id": "c1", "text": "top"}}]}]}
    assert ig_live.comment_ids(com) == {"1784"} and ig_live.seen_events(com) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_seen_shown_on_conversation(pg_session, cmenv, live, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_MESSAGES])
    await pg_session.commit()
    msgs = [{"id": "m2", "message": "réponse", "from": {"id": IG_ID}, "created_time": "2026-11-28T22:00:00+0000"},
            {"id": "m1", "message": "salut", "from": {"id": "55", "username": "lea"}, "created_time": "2026-11-28T21:59:00+0000"}]

    async def conv(token, cid, limit=30):
        return msgs
    monkeypatch.setattr(ig, "conversation_messages", conv)
    async with Client(pg_session) as c:
        h = c.as_(u)
        assert (await h.get(f"/api/cm/inbox/conversations/cv1?account_id={acc.id}")).json()["seen_at"] is None
        body = json.dumps({"object": "instagram", "entry": [{"id": IG_ID, "messaging": [
            {"sender": {"id": "55"}, "recipient": {"id": IG_ID}, "timestamp": 1795903300000, "read": {"mid": "m2"}}]}]}).encode()
        assert (await c.http.post("/api/cm/instagram/webhook", content=body,
                                  headers={"x-hub-signature-256": _sig(body), "content-type": "application/json"})).status_code == 200
        h = c.as_(u)
        assert (await h.get(f"/api/cm/inbox/conversations/cv1?account_id={acc.id}")).json()["seen_at"] == 1795903300.0


def test_dm_events_skip_echo():
    p = {"object": "instagram", "entry": [{"id": "1784", "messaging": [
        {"sender": {"id": "55"}, "recipient": {"id": "1784"}, "message": {"mid": "a", "text": "salut"}},
        {"sender": {"id": "1784"}, "recipient": {"id": "55"}, "message": {"mid": "b", "text": "moi", "is_echo": True}},
        {"sender": {"id": "55"}, "recipient": {"id": "1784"}, "read": {"mid": "a"}}]}]}
    assert ig_live.dm_events(p) == [{"ig_id": "1784", "mid": "a", "text": "salut"}]


def test_push_wants_per_account():
    from src.services.cm_notif_prefs import PersonPrefs
    p = PersonPrefs({}, accounts={"instagram:9": {"mode": "custom", "off": ["messages"]}})
    assert not p.wants("messages", "phone", "instagram", 9) and p.wants("messages", "phone", "instagram", 10)
    assert p.wants("comments", "phone", "instagram", 9)
    assert not PersonPrefs({}, {"messages": {"phone": False}}).wants("messages", "phone", "instagram", 10)


def test_missing_scopes_offer_reconnect(monkeypatch):
    from types import SimpleNamespace
    from src.services import cm_inbox as inbox
    monkeypatch.setattr(settings, "INSTAGRAM_EXTRA_SCOPES", f"{ig.SCOPE_COMMENTS},{ig.SCOPE_MESSAGES}")
    old = SimpleNamespace(mode="api", scopes=ig.SCOPES)
    assert ig.missing_scopes(old) == [ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES]
    caps = inbox.capabilities("instagram", old)
    assert caps["reconnect"] is True and "Reconnectez" in caps["notice"]
    new = SimpleNamespace(mode="api", scopes=ig.scopes())
    assert ig.missing_scopes(new) == [] and inbox.capabilities("instagram", new)["notice"] is None
    assert ig.missing_scopes(SimpleNamespace(mode="routine", scopes="")) == []
    monkeypatch.setattr(settings, "INSTAGRAM_EXTRA_SCOPES", "")
    assert "Meta" in inbox.capabilities("instagram", old)["notice"]
