"""cm.chapote.fr : journal de diagnostic des connexions (lecture seule, jeton de service)."""
import pytest

from test_cm import _ig_api, _service, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_debug_records_bad_state_and_lists_accounts(pg_session, cmenv, monkeypatch):
    monkeypatch.setattr("src.routers.cm._require_ig", lambda: None)
    u = await _user(pg_session, "a@t.dev")
    await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        assert (await h.get("/api/cm/debug/events")).status_code == 401          # jamais sans le jeton de service
        r = await h.post("/api/cm/instagram/oauth/exchange", json={"code": "x", "state": "pas-un-jwt"})
        assert r.status_code == 400
        s = _service(c.http)
        ev = (await s.get("/api/cm/debug/events?kind=instagram")).json()
        assert ev and ev[0]["kind"] == "instagram.exchange.failed" and "illisible" in ev[0]["why"]
        rows = (await s.get("/api/cm/debug/instagram-accounts?username=@GhostHands.music")).json()
        assert len(rows) == 1 and rows[0]["has_token"] is True and "access_token" not in str(rows[0]).replace("has_token", "")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reattach_personal_reconnection_into_team_row(pg_session, cmenv):
    """Reconnecté par erreur dans l'espace perso : la ligne d'origine (équipe) reprend jetons et planning."""
    from datetime import timedelta
    from sqlalchemy import select
    from src.core.time import utcnow
    from src.models.cm import CmPost, CmTarget, InstagramAccount
    from src.services.crypto import encrypt_secret
    from test_tiktok import _org
    await _user(pg_session, "a@t.dev")            # porteur du jeton de service (cmenv)
    owner = await _user(pg_session, "o@t.dev")
    other = await _user(pg_session, "x@t.dev")
    org = await _org(pg_session, owner)
    old = InstagramAccount(organization_id=org.id, mode="api", ig_user_id="555", username="review", revoked_at=utcnow())
    new = InstagramAccount(owner_user_id=owner.id, mode="api", ig_user_id="555", username="review", scopes="a,b",
                           access_token_enc=encrypt_secret("T"), access_token_expires_at=utcnow() + timedelta(days=50))
    stranger = InstagramAccount(owner_user_id=other.id, mode="api", ig_user_id="555", username="review",
                                access_token_enc=encrypt_secret("T2"))
    pg_session.add_all([old, new, stranger])
    await pg_session.flush()
    post = CmPost(organization_id=org.id, user_id=owner.id, title="t", file_name="v.mp4", video_size=1, status="ready")
    pg_session.add(post)
    await pg_session.flush()
    later = CmTarget(post_id=post.id, platform="instagram", account_id=old.id, scheduled_at=utcnow() + timedelta(hours=5),
                     status="CANCELLED", fail_reason="account_disconnected", options={})
    past = CmTarget(post_id=post.id, platform="instagram", account_id=old.id, scheduled_at=utcnow() - timedelta(hours=1),
                    status="CANCELLED", fail_reason="account_disconnected", options={})
    pg_session.add_all([later, past])
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert (await c.as_(owner).post("/api/cm/debug/instagram-reattach", json={"from_id": new.id, "into_id": old.id})).status_code == 401
        s = _service(c.http)
        rr = await s.post("/api/cm/debug/instagram-reattach", json={"from_id": stranger.id, "into_id": old.id})
        assert rr.status_code == 403, rr.text
        r = await s.post("/api/cm/debug/instagram-reattach", json={"from_id": new.id, "into_id": old.id})
        assert r.status_code == 200, r.text
        assert r.json()["restored_targets"] == 1
    await pg_session.refresh(old); await pg_session.refresh(new); await pg_session.refresh(later); await pg_session.refresh(past)
    assert old.revoked_at is None and old.access_token_enc and old.scopes == "a,b"
    assert new.revoked_at is not None and new.access_token_enc is None
    assert later.status == "SCHEDULED" and past.status == "CANCELLED"
