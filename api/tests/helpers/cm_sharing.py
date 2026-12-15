import uuid
import pytest
from src.cm.apps.espace.team import router as cm_team
from src.services.rate_limit import RateLimiter
from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr("src.services.cm_share.send_account_email",
                        lambda to, subject, text, **kw: sent.append({"to": to, "subject": subject, "text": text, **kw}))
    monkeypatch.setattr(cm_team, "resend_limiter", RateLimiter(f"rl:test-cmresend:{uuid.uuid4().hex}:", 2, 3600))
    monkeypatch.setattr(cm_team, "resend_person_limiter", RateLimiter(f"rl:test-cmresendp:{uuid.uuid4().hex}:", 3, 3600))
    monkeypatch.setattr(cm_team, "resend_to_limiter", RateLimiter(f"rl:test-cmresendto:{uuid.uuid4().hex}:", 10, 3600))
    return sent


async def _named(db, email, name):
    u = await _user(db, email)
    u.name = name
    return u


async def _group(c, owner, org_id, name, *accounts):
    r = await c.as_(owner).post("/api/cm/groups", json={"org_id": org_id, "name": name, "accounts": [
        {"platform": "tiktok", "account_id": a.id} for a in accounts]})
    assert r.status_code == 200, r.text
    return r.json()
