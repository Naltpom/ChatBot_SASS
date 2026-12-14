import httpx
import pytest

from src.core.config import settings
from src.core.security import AUTH_COOKIE_NAME
from src.main import app

pytestmark = pytest.mark.asyncio

ROUTE = "/api/auth/logout"


@pytest.fixture
def prod(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "APP_URL", "https://chapote.fr")


def _client(host: str, cookie: bool = True) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f"https://{host}")
    if cookie:
        c.cookies.set(AUTH_COOKIE_NAME, "x")
    return c


def _refused(r: httpx.Response) -> bool:
    return r.status_code == 403 and "Origine de la requête refusée" in r.text


@pytest.mark.parametrize("origin", ["https://music.chapote.fr", "https://evil.example", "null"])
async def test_other_site_with_cookie_refused(prod, origin):
    async with _client("cm.chapote.fr") as c:
        assert _refused(await c.post(ROUTE, headers={"Origin": origin}))


async def test_referer_used_without_origin(prod):
    async with _client("cm.chapote.fr") as c:
        assert _refused(await c.post(ROUTE, headers={"Referer": "https://music.chapote.fr/page"}))
        assert not _refused(await c.post(ROUTE, headers={"Referer": "https://cm.chapote.fr/page"}))


@pytest.mark.parametrize("host,origin", [
    ("cm.chapote.fr", "https://cm.chapote.fr"),
    ("music.chapote.fr", "https://music.chapote.fr"),
    ("emails.chapote.fr", "https://emails.chapote.fr"),
    ("api.chapote.fr", "https://chapote.fr"),
    ("cm.chapote.fr", "https://chapote.fr"),
])
async def test_each_site_keeps_its_own_requests(prod, host, origin):
    async with _client(host) as c:
        assert not _refused(await c.post(ROUTE, headers={"Origin": origin}))


async def test_without_cookie_or_origin_or_on_read(prod):
    async with _client("cm.chapote.fr", cookie=False) as c:
        assert not _refused(await c.post(ROUTE, headers={"Origin": "https://evil.example"}))
    async with _client("cm.chapote.fr") as c:
        assert not _refused(await c.post(ROUTE))
        assert not _refused(await c.get("/api/auth/me", headers={"Origin": "https://evil.example"}))


async def test_mcp_consent_from_cm_passes(prod):
    async with _client("cm.chapote.fr") as c:
        r = await c.post("/api/cm/user-mcp/oauth/consent", headers={"Origin": "https://cm.chapote.fr"}, data={})
        assert not _refused(r)
        r = await c.post("/api/cm/user-mcp/oauth/consent", headers={"Origin": "https://music.chapote.fr"}, data={})
        assert _refused(r)


async def test_refusal_translated(prod):
    async with _client("cm.chapote.fr") as c:
        r = await c.post(ROUTE, headers={"Origin": "https://evil.example", "X-Chapote-Lang": "en"})
        assert r.status_code == 403 and r.json()["detail"] == "Request origin refused"


async def test_dev_sites_accepted_outside_production(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "dev")
    monkeypatch.setattr(settings, "CM_URL", "http://localhost:3003")
    async with _client("localhost:8001") as c:
        assert not _refused(await c.post(ROUTE, headers={"Origin": "http://localhost:3003"}))
        assert _refused(await c.post(ROUTE, headers={"Origin": "https://evil.example"}))
