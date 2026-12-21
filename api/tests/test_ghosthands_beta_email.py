"""Bêta de l'app Ghost Hands : e-mails automatiques lus dans l'admin, échec visible, relance unique à 7 jours."""
from datetime import timedelta

import pytest

from src.core.time import utcnow
from src.ghosthands.beta import service
from src.ghosthands.social.models import GhProfile
from src.models.music import BETA_INVITED, MusicAppDevice, MusicBetaSignup

from helpers.music import Client, _user

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


@pytest.fixture
def outbox(monkeypatch):
    sent: list[tuple[str, str, str]] = []

    async def _send(to, subject, text):
        sent.append((to, subject, text))
        return True
    monkeypatch.setattr(service, "_send", _send)
    return sent


async def test_admin_reads_the_sent_emails_and_failures(pg_session, outbox, monkeypatch):
    admin = await _user(pg_session, "admin@t.dev", is_superadmin=True)
    ana = await _user(pg_session, "ana@t.dev")
    bob = await _user(pg_session, "bob@t.dev")
    pg_session.add(GhProfile(user_id=ana.id, handle="ana"))
    a = MusicBetaSignup(user_id=ana.id, platform="ios", lang="fr")
    b = MusicBetaSignup(user_id=bob.id, platform="ios", lang="en")
    pg_session.add_all([a, b])
    await pg_session.commit()

    async def down(to, subject, text):
        return to != "bob@t.dev" and await ok(to, subject, text)
    ok = service._send
    monkeypatch.setattr(service, "_send", down)
    assert await service.welcome(pg_session) == 1
    async with Client(pg_session) as cl:
        assert (await cl.as_(ana).get("/api/admin/music/beta")).status_code == 403
        assert (await cl.as_(ana).get("/api/admin/music/beta/move")).status_code == 403
        rows = {x["id"]: x for x in (await cl.as_(admin).get("/api/admin/music/beta")).json()["items"]}
    [mail] = rows[a.id]["mails"]
    assert mail["kind"] == "notify" and mail["to"] == "ana@t.dev" and mail["text"].startswith("Salut @ana,")
    assert (mail["subject"], mail["text"]) == outbox[0][1:] and rows[a.id]["status"] == BETA_INVITED
    assert rows[b.id]["mails"] == [] and rows[b.id]["email_failed_at"] and rows[a.id]["email_failed_at"] is None


async def test_remind_once_after_seven_days_unless_connected(pg_session, outbox):
    now = utcnow()
    users = [await _user(pg_session, f"u{i}@t.dev") for i in range(4)]
    late, fresh, joined, other = (
        MusicBetaSignup(user_id=users[0].id, platform="android", play_email="u0@gmail.com", status=BETA_INVITED,
                        notified_at=now - timedelta(days=8)),
        MusicBetaSignup(user_id=users[1].id, platform="ios", notified_at=now - timedelta(days=3)),
        MusicBetaSignup(user_id=users[2].id, platform="ios", notified_at=now - timedelta(days=8)),
        MusicBetaSignup(user_id=users[3].id, platform="ios", notified_at=now - timedelta(days=8)),
    )
    pg_session.add_all([late, fresh, joined, other,
                        MusicAppDevice(user_id=users[2].id, token_hash="j" * 64, platform="ios"),
                        MusicAppDevice(user_id=users[3].id, token_hash="o" * 64, platform="android")])
    await pg_session.commit()
    assert await service.tick(pg_session, now) == 2
    assert sorted(to for to, _, _ in outbox) == ["u0@gmail.com", "u3@t.dev"]
    assert late.reminded_at == now and joined.reminded_at is None and fresh.reminded_at is None
    assert await service.tick(pg_session, now + timedelta(hours=1)) == 0
