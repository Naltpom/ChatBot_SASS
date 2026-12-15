"""cm.chapote.fr : messages privés Instagram en direct (webhook Meta + attente longue)."""
import hashlib
import hmac
import json
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import IG_MODE_ROUTINE, CmKeywordRule, InstagramAccount
from src.models.cm_events import CmEvent
from src.models.user import Organization
from src.cm.apps.community.inbox import actions
from src.services import ig_live
from src.cm.core import push as cm_push
from src.services import instagram_service as ig
from src.services.rate_limit import RateLimiter

from helpers.cm import IG_ID, _ig_api, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user

SECRET = "igsecret"
APP_SCOPED_ID = "26000000000000009"
# Forme et longueur d'un vrai mid Instagram (164 caractères).
LONG_MID = ("aWdfZAG1faXRlbToxOklHTWVzc2FnZAUlEOjE3ODQxNDAwMDAwMDAwMDAxOjM0MDI4MjM2Njg0MTcxMDMwMDk0OTEyODE0MDk1"
            "MDY0MzI3NDU1MjozMTk0NTY3ODkwMTIzNDU2Nzg5MDEyMzQ1Njc4OTAxMjM0NQZDZD")


def _sig(body: bytes) -> str:
    return "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()


def _same_session(monkeypatch, db):
    @asynccontextmanager
    async def same_session():
        yield db
    monkeypatch.setattr(ig_live, "AsyncSessionLocal", same_session)


async def _dm_rows(db):
    return (await db.execute(select(CmEvent).where(CmEvent.key == "community.dm.received")
                             .order_by(CmEvent.id))).scalars().all()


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
    assert ig_live.dm_events(p) == [{"ig_id": "1784", "mid": "a", "text": "salut", "sender_id": "55"}]


def _dedup(acc_id: int, mid: str) -> str:
    return f"dm:{acc_id}:{hashlib.sha256(mid.encode()).hexdigest()[:40]}:received"


def _dm(recipient: str, mid: str, **msg) -> bytes:
    return json.dumps({"object": "instagram", "entry": [{"id": recipient, "messaging": [
        {"sender": {"id": "55"}, "recipient": {"id": recipient}, "timestamp": 1,
         "message": {"mid": mid, "text": "mon numéro privé", **msg}}]}]}).encode()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_received_event(pg_session, cmenv, live, monkeypatch):
    """Message reçu → une ligne community.dm.received, sans texte ; rejoué, écho ou supprimé → rien de plus."""
    _same_session(monkeypatch, pg_session)
    pushed = []

    async def push(events):
        pushed.append(events)
    monkeypatch.setattr(cm_push, "direct_messages", push)
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.ig_app_user_id = APP_SCOPED_ID
    await pg_session.commit()

    async def post(body):
        r = await c.http.post("/api/cm/instagram/webhook", content=body,
                              headers={"x-hub-signature-256": _sig(body), "content-type": "application/json"})
        assert r.status_code == 200 and r.json() == {"ok": True}

    async with Client(pg_session) as c:
        await post(_dm(IG_ID, "mid-1"))
        await post(_dm(IG_ID, "mid-1"))
        await post(_dm(IG_ID, "mid-2", is_echo=True))
        await post(_dm(IG_ID, "mid-3", is_deleted=True))
        got = await _dm_rows(pg_session)
        assert len(got) == 1
        ev = got[0]
        assert (ev.subject_kind, ev.subject_id, ev.owner_user_id, ev.dedup) == ("instagram_account", acc.id, u.id,
                                                                                _dedup(acc.id, "mid-1"))
        assert ev.data == {"platform": "instagram", "account_id": acc.id, "sender_id": "55", "mid": "mid-1",
                           "at": "1970-01-01T00:00:00.001000"}
        await post(_dm(APP_SCOPED_ID, "mid-4"))
        assert [e.dedup for e in await _dm_rows(pg_session)] == [_dedup(acc.id, "mid-1"), _dedup(acc.id, "mid-4")]
    assert await ig_live.last([IG_ID]) > 0 and await ig_live.last(["55"]) > 0
    assert len(pushed) == 5 and pushed[0][0]["text"] == "mon numéro privé"


def _received(mid: str, ig_id: str = IG_ID) -> list[dict]:
    return [{"ig_id": ig_id, "mid": mid, "text": "mon numéro privé", "sender_id": "55"}]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_received_long_mid_one_row_per_drawer(pg_session, cmenv, monkeypatch):
    """Mid réel de 164 caractères : enregistré ; même compte connecté dans deux tiroirs → une ligne par tiroir."""
    _same_session(monkeypatch, pg_session)
    u = await _user(pg_session, "a@t.dev")
    other = await _user(pg_session, "b@t.dev")
    org = Organization(name="Org b", owner_user_id=other.id)
    pg_session.add(org)
    await pg_session.flush()
    mine = await _ig_api(pg_session, u)
    shared = InstagramAccount(organization_id=org.id, mode="api", ig_user_id=IG_ID, username="ghosthands.music")
    pg_session.add(shared)
    await pg_session.commit()
    assert len(LONG_MID) == 164

    await ig_live.record_dm_received(_received(LONG_MID))
    await ig_live.record_dm_received(_received(LONG_MID))
    got = await _dm_rows(pg_session)
    assert [(e.subject_id, e.owner_user_id, e.organization_id) for e in got] == [(mine.id, u.id, None),
                                                                                (shared.id, None, org.id)]
    assert [e.dedup for e in got] == [_dedup(mine.id, LONG_MID), _dedup(shared.id, LONG_MID)]
    assert all(len(e.dedup) <= 160 and e.data["mid"] == LONG_MID for e in got)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_received_skips_routine_and_revoked(pg_session, cmenv, monkeypatch):
    """Compte en mode routine (cm ne peut pas lui répondre) ou révoqué : aucune ligne."""
    _same_session(monkeypatch, pg_session)
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.mode = IG_MODE_ROUTINE
    await pg_session.commit()
    await ig_live.record_dm_received(_received("mid-routine"))
    acc.mode, acc.revoked_at = "api", utcnow()
    await pg_session.commit()
    await ig_live.record_dm_received(_received("mid-revoked"))
    assert await _dm_rows(pg_session) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_received_db_error_swallowed(pg_session, cmenv, monkeypatch, caplog):
    """Erreur de base : rien n'est levé (les tâches de fond suivantes tournent), le journal ne cite pas le message."""
    _same_session(monkeypatch, pg_session)
    u = await _user(pg_session, "a@t.dev")
    await _ig_api(pg_session, u)
    await pg_session.commit()

    async def broken(*a, **kw):
        raise RuntimeError("base indisponible")
    monkeypatch.setattr(ig_live.cm_events, "emit", broken)
    with caplog.at_level("WARNING", logger="cm.ig_live"):
        await ig_live.record_dm_received(_received("mid-err"))
    assert "non enregistrés" in caplog.text and "RuntimeError" in caplog.text
    assert "mon numéro privé" not in caplog.text and "mid-err" not in caplog.text
    assert await _dm_rows(pg_session) == []


async def _post_dm(c, body: bytes) -> None:
    r = await c.http.post("/api/cm/instagram/webhook", content=body,
                          headers={"x-hub-signature-256": _sig(body), "content-type": "application/json"})
    assert r.status_code == 200 and r.json() == {"ok": True}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_webhook_records_dm_before_push(pg_session, cmenv, live, monkeypatch):
    """Par le webhook : la ligne community.dm.received est écrite quand la notification push part."""
    _same_session(monkeypatch, pg_session)
    seen = []

    async def push(events):
        seen.append(([e["mid"] for e in events], [r.data["mid"] for r in await _dm_rows(pg_session)]))
    monkeypatch.setattr(cm_push, "direct_messages", push)
    u = await _user(pg_session, "a@t.dev")
    await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        await _post_dm(c, _dm(IG_ID, "mid-order"))
    assert seen == [(["mid-order"], ["mid-order"])]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_webhook_push_despite_event_error(pg_session, cmenv, live, monkeypatch):
    """Par le webhook : cm_events.emit qui lève n'empêche pas la notification push."""
    _same_session(monkeypatch, pg_session)
    pushed = []

    async def push(events):
        pushed.append([e["mid"] for e in events])
    monkeypatch.setattr(cm_push, "direct_messages", push)

    async def broken(*a, **kw):
        raise RuntimeError("base indisponible")
    monkeypatch.setattr(ig_live.cm_events, "emit", broken)
    u = await _user(pg_session, "a@t.dev")
    await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        await _post_dm(c, _dm(IG_ID, "mid-push"))
    assert pushed == [["mid-push"]]
    assert await _dm_rows(pg_session) == []


@pytest.mark.asyncio
async def test_dm_received_rollback_error_swallowed(monkeypatch, caplog):
    """Requête puis rollback qui lèvent : rien ne sort de record_dm_received, l'échec est journalisé."""
    class BrokenSession:
        async def execute(self, *a, **kw):
            raise RuntimeError("base indisponible")

        async def rollback(self):
            raise ConnectionError("connexion perdue")
    _same_session(monkeypatch, BrokenSession())
    with caplog.at_level("WARNING", logger="cm.ig_live"):
        await ig_live.record_dm_received(_received("mid-rollback"))
    assert "non enregistrés" in caplog.text and "RuntimeError" in caplog.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_received_without_sender(pg_session, cmenv, monkeypatch):
    """Événement Meta sans `sender` : la ligne est écrite avec `sender_id` nul."""
    _same_session(monkeypatch, pg_session)
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    payload = {"object": "instagram", "entry": [{"id": IG_ID, "messaging": [
        {"recipient": {"id": IG_ID}, "timestamp": 1, "message": {"mid": "mid-anon", "text": "salut"}}]}]}
    await ig_live.record_dm_received(ig_live.dm_events(payload))
    got = await _dm_rows(pg_session)
    assert [e.data for e in got] == [{"platform": "instagram", "account_id": acc.id, "sender_id": None,
                                      "mid": "mid-anon", "at": "1970-01-01T00:00:00.001000"}]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_received_batch_two_accounts(pg_session, cmenv, monkeypatch):
    """Un envoi de Meta qui porte deux messages pour deux comptes : une ligne chacun, sur son compte."""
    _same_session(monkeypatch, pg_session)
    u = await _user(pg_session, "a@t.dev")
    first = await _ig_api(pg_session, u)
    second = InstagramAccount(owner_user_id=u.id, mode="api", ig_user_id="17841400000000002", username="kiwi.signal")
    pg_session.add(second)
    await pg_session.commit()
    await ig_live.record_dm_received(_received("mid-a") + _received("mid-b", "17841400000000002"))
    got = await _dm_rows(pg_session)
    assert [(e.subject_id, e.data["mid"], e.dedup) for e in got] == [
        (first.id, "mid-a", _dedup(first.id, "mid-a")), (second.id, "mid-b", _dedup(second.id, "mid-b"))]



def _timed(mid: str, **ev) -> dict:
    return {"object": "instagram", "entry": [{"id": IG_ID, "messaging": [
        {"sender": {"id": "55"}, "recipient": {"id": IG_ID}, "message": {"mid": mid, "text": "mon numéro privé"},
         **ev}]}]}


def test_dm_events_at_from_meta_timestamp_in_ms():
    """Horodatage Meta en millisecondes → `at` ISO en UTC ; absent ou illisible → pas de `at`."""
    assert ig_live.dm_events(_timed("m", timestamp=1796558400123)) == [
        {"ig_id": IG_ID, "mid": "m", "text": "mon numéro privé", "sender_id": "55", "at": "2026-12-06T12:00:00.123000"}]
    for ts in (None, "1796558400123", True, 0, -5, float("nan"), 1e300):
        assert "at" not in ig_live.dm_events(_timed("m", timestamp=ts))[0]
    assert "at" not in ig_live.dm_events(_timed("m"))[0]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_received_at_from_meta_else_reception_never_text(pg_session, cmenv, monkeypatch):
    """`data.at` = heure Meta du message ; sans horodatage, heure de réception ; jamais le texte dans data."""
    _same_session(monkeypatch, pg_session)
    u = await _user(pg_session, "a@t.dev")
    await _ig_api(pg_session, u)
    await pg_session.commit()
    before = utcnow()
    await ig_live.record_dm_received(ig_live.dm_events(_timed("mid-timed", timestamp=1796558400123))
                                     + ig_live.dm_events(_timed("mid-untimed")))
    after = utcnow()
    timed, untimed = await _dm_rows(pg_session)
    assert timed.data["at"] == "2026-12-06T12:00:00.123000"
    assert before <= datetime.fromisoformat(untimed.data["at"]) <= after
    for row in (timed, untimed):
        assert set(row.data) == {"platform", "account_id", "sender_id", "mid", "at"}
        assert "mon numéro privé" not in json.dumps(row.data)


def test_push_wants_per_account():
    from src.cm.core.notif_prefs import PersonPrefs
    p = PersonPrefs({}, accounts={"instagram:9": {"mode": "custom", "off": ["messages"]}})
    assert not p.wants("messages", "phone", "instagram", 9) and p.wants("messages", "phone", "instagram", 10)
    assert p.wants("comments", "phone", "instagram", 9)
    assert not PersonPrefs({}, {"messages": {"phone": False}}).wants("messages", "phone", "instagram", 10)


def test_missing_scopes_offer_reconnect(monkeypatch):
    from types import SimpleNamespace
    from src.cm.apps.community.inbox import service as inbox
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


def _dm_from(sender: str, mid: str, **msg) -> bytes:
    return json.dumps({"object": "instagram", "entry": [{"id": IG_ID, "messaging": [
        {"sender": {"id": sender}, "recipient": {"id": IG_ID}, "timestamp": 1796558400123,
         "message": {"mid": mid, "text": "mon numéro privé BETA", **msg}}]}]}).encode()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_webhook_dm_calls_keywords(pg_session, cmenv, live, monkeypatch):
    """Message reçu → `on_dm` avec le compte, l'expéditeur, le texte, le mid et l'heure Meta ; écho et message du
    compte lui-même → aucun appel."""
    _same_session(monkeypatch, pg_session)

    async def push(events):
        return None
    monkeypatch.setattr(cm_push, "direct_messages", push)
    calls = []

    async def on_dm(db, platform, acc, sender_id, text, mid, at):
        calls.append((platform, acc.id, sender_id, text, mid, at))
        return {}
    monkeypatch.setattr(ig_live.cm_keywords, "on_dm", on_dm)
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.ig_app_user_id = APP_SCOPED_ID
    await pg_session.commit()
    async with Client(pg_session) as c:
        await _post_dm(c, _dm_from("55", "mid-1"))
        await _post_dm(c, _dm_from("55", "mid-2", is_echo=True))
        await _post_dm(c, _dm_from(APP_SCOPED_ID, "mid-3"))
    assert calls == [("instagram", acc.id, "55", "mon numéro privé BETA", "mid-1", datetime(2026, 12, 6, 12, 0, 0, 123000))]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_webhook_dm_keyword_failure_keeps_event(pg_session, cmenv, live, monkeypatch, caplog):
    """`on_dm` qui lève : webhook 200, événement enregistré, journal sans le texte."""
    _same_session(monkeypatch, pg_session)

    async def push(events):
        return None
    monkeypatch.setattr(cm_push, "direct_messages", push)

    async def broken(*a, **kw):
        raise RuntimeError("base indisponible")
    monkeypatch.setattr(ig_live.cm_keywords, "on_dm", broken)
    u = await _user(pg_session, "a@t.dev")
    await _ig_api(pg_session, u)
    await pg_session.commit()
    with caplog.at_level("INFO"):
        async with Client(pg_session) as c:
            await _post_dm(c, _dm_from("55", "mid-err"))
    assert "RuntimeError" in caplog.text and "mon numéro privé" not in caplog.text
    assert [e.data["mid"] for e in await _dm_rows(pg_session)] == ["mid-err"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_webhook_dm_keyword_reply_once_text_never_kept(pg_session, cmenv, live, monkeypatch, caplog):
    """Règle « Auto » sur les messages privés : réponse envoyée une fois (message rejoué : pas de second envoi) ; texte
    reçu absent de l'événement et des journaux."""
    _same_session(monkeypatch, pg_session)
    monkeypatch.setattr(actions, "reply_limiter", RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600))

    async def push(events):
        return None
    monkeypatch.setattr(cm_push, "direct_messages", push)
    sent = []

    async def token(*a):
        return "jeton"

    async def send(tok, me, recipient, text_):
        sent.append((me, recipient, text_))
        return "mid-out"
    monkeypatch.setattr(ig, "valid_token", token)
    monkeypatch.setattr(ig, "send_message", send)
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    pg_session.add(CmKeywordRule(owner_user_id=u.id, accounts=[f"instagram:{acc.id}"], created_by_user_id=u.id,
                                 words=["BETA"], messages=["Le lien"], auto=True, triggers=["dm"]))
    await pg_session.commit()
    body = json.dumps({"object": "instagram", "entry": [{"id": IG_ID, "messaging": [
        {"sender": {"id": "55"}, "recipient": {"id": IG_ID}, "timestamp": int(time.time() * 1000),
         "message": {"mid": "mid-kw", "text": "mon numéro privé BETA"}}]}]}).encode()
    with caplog.at_level("DEBUG"):
        async with Client(pg_session) as c:
            await _post_dm(c, body)
            await _post_dm(c, body)
    assert sent == [(IG_ID, "55", "Le lien")]
    assert "mon numéro privé" not in caplog.text
    rows = await _dm_rows(pg_session)
    assert len(rows) == 1 and "mon numéro privé" not in json.dumps(rows[0].data)
