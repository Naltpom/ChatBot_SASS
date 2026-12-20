"""Bêta de l'app Ghost Hands : e-mail relu par un admin (envoi unique) et relance automatique à 7 jours."""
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


async def test_draft_then_send_once(pg_session, outbox):
    admin = await _user(pg_session, "admin@t.dev", is_superadmin=True)
    ana = await _user(pg_session, "ana@t.dev")
    bob = await _user(pg_session, "bob@t.dev")
    pg_session.add(GhProfile(user_id=ana.id, handle="ana"))
    a = MusicBetaSignup(user_id=ana.id, platform="android", play_email="ana.play@gmail.com", lang="fr")
    b = MusicBetaSignup(user_id=bob.id, platform="ios", lang="en")
    pg_session.add_all([a, b])
    await pg_session.commit()
    async with Client(pg_session) as cl:
        assert (await cl.as_(ana).get(f"/api/admin/music/beta/{a.id}/email")).status_code == 403
        h = cl.as_(admin)
        r = await h.get(f"/api/admin/music/beta/{a.id}/email")
        assert r.status_code == 409 and r.json()["detail"] == "not_invited"
        await h.patch(f"/api/admin/music/beta/{a.id}", json={"status": "invited"})
        d = (await h.get(f"/api/admin/music/beta/{a.id}/email")).json()
        assert d["to"] == "ana.play@gmail.com" and d["text"].startswith("Salut @ana,")
        assert "play.google.com" in d["text"] and "ana.play@gmail.com" in d["text"]
        r = await h.post(f"/api/admin/music/beta/{a.id}/email", json={"subject": "Yo", "text": "Texte relu"})
        assert r.status_code == 200 and r.json()["notified_at"]
        assert outbox == [("ana.play@gmail.com", "Yo", "Texte relu")]
        assert (await h.post(f"/api/admin/music/beta/{a.id}/email", json={"subject": "Yo", "text": "x"})).json()["detail"] == "already_sent"
        row = next(x for x in (await h.get("/api/admin/music/beta")).json()["items"] if x["id"] == a.id)
        assert row["notified_at"] and not row["can_notify"] and not row["connected"]

        d = (await h.get(f"/api/admin/music/beta/{b.id}/email")).json()
        assert d["to"] == "bob@t.dev" and "testflight.apple.com" in d["text"]
        pg_session.add(MusicAppDevice(user_id=bob.id, token_hash="b" * 64, platform="ios"))
        await pg_session.commit()
        assert (await h.get(f"/api/admin/music/beta/{b.id}/email")).json()["detail"] == "connected"
        row = next(x for x in (await h.get("/api/admin/music/beta")).json()["items"] if x["id"] == b.id)
        assert row["connected"] and not row["can_notify"]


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
