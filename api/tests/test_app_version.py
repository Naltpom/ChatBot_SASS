"""Version déployée : GET /api/version, et version notée sur chaque avis (Réglages → Aide et avis, site et app)."""
import httpx
import pytest

from src.core.config import settings
from src.main import app
from src.cm.apps.espace.mobile.router import client_line

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user


@pytest.mark.asyncio
async def test_version_endpoint(monkeypatch):
    monkeypatch.setattr(settings, "APP_VERSION", "v1.1.2")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/api/version")
    assert r.status_code == 200 and r.json() == {"version": "v1.1.2"}


def test_client_line():
    web = {"platform": "web", "os": "Chrome · Windows", "app_version": "v1.1.2", "api_version": "v1.1.2"}
    assert client_line(web) == "site v1.1.2 · API v1.1.2 · Chrome · Windows"
    android = {"platform": "android", "os": "Android 14 · Pixel 7", "app_version": "1.0.0", "app_build": "7",
               "bundle": "1a2b3c4d", "api_version": "v1.1.3"}
    assert client_line(android) == "app Android 1.0.0 (build 7, mise à jour 1a2b3c4d) · API v1.1.3 · Android 14 · Pixel 7"
    assert client_line({"platform": "web", "api_version": "dev"}) == "site ? · API dev"
    assert client_line({"api_version": "v1.1.2", "os": "Application · Android"}) == "version inconnue · API v1.1.2 · Application · Android"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_feedback_carries_versions(pg_session, cmenv, monkeypatch):
    """Le site et l'app joignent leur version ; l'API ajoute la sienne (jamais celle que le client annonce)."""
    from src.cm.apps.espace.mobile import router as cm_mobile
    sent = []
    monkeypatch.setattr(cm_mobile, "send_account_email", lambda to, subject, body, **kw: sent.append(body))
    monkeypatch.setattr(settings, "APP_VERSION", "v1.1.2")
    a = await _user(pg_session, "a@t.dev")
    admin = await _user(pg_session, "root@t.dev")
    admin.is_superadmin = True
    from app_admins import make_admin
    await make_admin(pg_session, admin)
    await pg_session.commit()
    chrome = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    async with Client(pg_session) as c:
        h = c.as_(a)
        # Site : pas de système annoncé -> lu dans l'agent du navigateur.
        r = await h.post("/api/cm/mobile/feedback", headers={"User-Agent": chrome},
                         json={"context": "general", "text": "Un souci", "client": {"platform": "web", "app_version": "v1.1.2"}})
        assert r.status_code == 200
        # App : version, build, mise à jour ; plateforme inconnue ignorée ailleurs, espaces écrasés.
        r = await h.post("/api/cm/mobile/feedback", json={"context": "new_post_abandon", "reason": "when", "client": {
            "platform": "Android", "os": "Android 14\n· Pixel 7", "app_version": "1.0.0", "app_build": "7",
            "bundle": "1a2b3c4d", "api_version": "faux"}})
        assert r.status_code == 200
        # Ancien client, sans rien : l'avis passe quand même.
        assert (await h.post("/api/cm/mobile/feedback", json={"context": "new_post_abandon", "reason": "other"})).status_code == 200
        assert (await h.post("/api/cm/mobile/feedback", json={"context": "general", "text": "x",
                                                               "client": {"os": "y" * 121}})).status_code == 422
        rows = (await c.as_(admin).get("/api/cm/mobile/feedback")).json()
    old, app_row, web = rows
    assert web["platform"] == "web" and web["app_version"] == "v1.1.2" and web["os"] == "Chrome · Windows"
    assert web["api_version"] == "v1.1.2" and web["app_build"] is None
    assert app_row["platform"] == "android" and app_row["os"] == "Android 14 · Pixel 7"
    assert (app_row["app_version"], app_row["app_build"], app_row["bundle"], app_row["api_version"]) == ("1.0.0", "7", "1a2b3c4d", "v1.1.2")
    assert old["platform"] is None and old["app_version"] is None and old["api_version"] == "v1.1.2"
    assert len(sent) == 1 and "Depuis : site v1.1.2 · API v1.1.2 · Chrome · Windows" in sent[0]
