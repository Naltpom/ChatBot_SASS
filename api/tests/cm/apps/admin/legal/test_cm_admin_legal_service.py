"""Textes légaux de l'administration de cm (`/api/cm/admin/legal*`) ouverts au jeton de service : compte du jeton
superadmin ou admin de cm → 200 et auteur = compte du jeton ; jeton faux 401, compte non admin 403, jeton non
configuré 503 ; sans Bearer, la session d'un admin de cm (second facteur compris) ; les autres routes /api/cm/admin
ne prennent pas le jeton. Sans base (faux service), plus un parcours sur vraie base (`real_db`)."""
import httpx
import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.cm_admin import CmLegalVersion
from src.models.user import User, UserApp
from src.routers import cm_auth
from src.services import memberships
from src.cm.apps.admin.legal import service as cm_legal
from src.cm.apps.admin.vision import service as cm_vision

SERVICE = "service-token-legal"
OK = {"Authorization": f"Bearer {SERVICE}"}

LEGAL_ROUTES = [("GET", "/api/cm/admin/legal", None),
                ("PUT", "/api/cm/admin/legal/terms/draft", {"content": "# CGU", "notify": False}),
                ("DELETE", "/api/cm/admin/legal/terms/draft", None),
                ("POST", "/api/cm/admin/legal/terms/publish", None)]


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeDB:
    def __init__(self, user=None):
        self.user = user
        self.commits = 0

    async def execute(self, *a, **kw):
        return Obj(scalar_one_or_none=lambda: self.user)

    async def commit(self):
        self.commits += 1


@pytest.fixture
def api(monkeypatch):
    state = {"db": FakeDB(), "session": None, "calls": [], "twofa": []}

    async def _get_db():
        yield state["db"]

    async def session_user(request, db):
        if state["session"] is None:
            from fastapi import HTTPException
            raise HTTPException(401, "Authentification requise")
        return state["session"]

    # Admin de cm = l'attribut `cm_admin` du faux compte.
    async def admin_cm(db, user, app_name):
        assert app_name == "cm"
        return bool(user.cm_admin)

    async def twofa(request, db, user):
        state["twofa"].append(user.id)

    async def admin_out(db, lang):
        return [{"kind": "terms"}]

    async def save_draft(db, kind, fields, by):
        state["calls"].append(("save_draft", kind, by))

    async def delete_draft(db, kind):
        state["calls"].append(("delete_draft", kind))

    async def publish(db, kind, by):
        state["calls"].append(("publish", kind, by))

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(cm_auth, "get_current_user", session_user)
    monkeypatch.setattr(memberships, "is_admin_db", admin_cm)
    monkeypatch.setattr(memberships, "enforce_admin_2fa", twofa)
    for name, fn in (("admin_out", admin_out), ("save_draft", save_draft), ("delete_draft", delete_draft),
                     ("publish", publish)):
        monkeypatch.setattr(cm_legal, name, fn)
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "claude@t.dev")
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    yield client, state
    app.dependency_overrides.pop(get_db, None)


def _account(uid, *, superadmin=False, cm_admin=False):
    return Obj(id=uid, is_superadmin=superadmin, cm_admin=cm_admin, is_active=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("account", [_account(7, superadmin=True), _account(7, cm_admin=True)])
async def test_service_token_of_an_admin_reaches_the_four_routes_and_is_the_author(api, account):
    client, state = api
    state["db"] = FakeDB(account)
    async with client:
        for method, path, body in LEGAL_ROUTES:
            r = await client.request(method, path, json=body, headers=OK)
            assert r.status_code == 200, (path, r.text)
            assert r.json() == [{"kind": "terms"}]
    assert state["calls"] == [("save_draft", "terms", 7), ("delete_draft", "terms"), ("publish", "terms", 7)]
    assert state["db"].commits == 3
    assert state["twofa"] == []


@pytest.mark.asyncio
async def test_service_token_refusals(api, monkeypatch):
    client, state = api
    async with client:
        state["db"] = FakeDB(_account(7, superadmin=True))
        for method, path, body in LEGAL_ROUTES:
            assert (await client.request(method, path, json=body,
                                         headers={"Authorization": "Bearer faux"})).status_code == 401, path
        state["db"] = FakeDB(_account(8))
        for method, path, body in LEGAL_ROUTES:
            r = await client.request(method, path, json=body, headers=OK)
            assert r.status_code == 403 and r.json()["detail"] == "Réservé aux administrateurs", path
        # Bearer présent mais faux, avec une session d'admin valide : jamais de repli sur le cookie.
        state["session"] = _account(9, cm_admin=True)
        assert (await client.get("/api/cm/admin/legal", headers={"Authorization": "Bearer faux"})).status_code == 401
        monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", None)
        for method, path, body in LEGAL_ROUTES:
            assert (await client.request(method, path, json=body, headers=OK)).status_code == 503, path
    assert state["calls"] == []


@pytest.mark.asyncio
async def test_without_bearer_the_admin_session_rule_is_unchanged(api):
    client, state = api
    async with client:
        for method, path, body in LEGAL_ROUTES:
            assert (await client.request(method, path, json=body)).status_code == 401, path
        state["session"] = _account(3)
        for method, path, body in LEGAL_ROUTES:
            assert (await client.request(method, path, json=body)).status_code == 403, path
        state["session"] = _account(4, cm_admin=True)
        for method, path, body in LEGAL_ROUTES:
            assert (await client.request(method, path, json=body)).status_code == 200, path
    assert state["calls"] == [("save_draft", "terms", 4), ("delete_draft", "terms"), ("publish", "terms", 4)]
    assert state["twofa"] == [4, 4, 4, 4]


@pytest.mark.asyncio
async def test_other_admin_routes_still_ignore_the_service_token(api):
    client, state = api
    state["db"] = FakeDB(_account(7, superadmin=True))
    async with client:
        for path in ("/api/cm/admin", "/api/cm/admin/notifications", "/api/cm/admin/changelog",
                     "/api/cm/admin/user-stories", "/api/cm/admin/features"):
            assert (await client.get(path, headers=OK)).status_code == 401, path


@pytest.mark.asyncio
async def test_vision_admin_keeps_the_same_rule(api, monkeypatch):
    client, state = api

    async def admin_list(db):
        return []

    monkeypatch.setattr(cm_vision, "admin_list", admin_list)
    async with client:
        state["db"] = FakeDB(_account(8))
        assert (await client.get("/api/cm/admin/vision", headers=OK)).status_code == 403
        state["db"] = FakeDB(_account(7, cm_admin=True))
        assert (await client.get("/api/cm/admin/vision", headers=OK)).status_code == 200
        assert (await client.get("/api/cm/admin/vision")).status_code == 401


# --------------------------------------------------------------------------
# Vraie base : brouillon et publication notés au nom du compte du jeton
# --------------------------------------------------------------------------

@pytest.fixture
def db_app(pg_session, monkeypatch):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "claude@t.dev")
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email, *, admin=False) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_superadmin=False,
             is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    if admin:
        from app_admins import make_admin
        await make_admin(db, u, apps=("cm",))
    return u


def _client(*, token: str | None = None, user: User | None = None) -> httpx.AsyncClient:
    headers = {"X-Chapote-App": "cm"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_token_drafts_and_publishes_as_its_account(db_app):
    db = db_app
    svc = await _user(db, "claude@t.dev")
    await db.commit()
    svc_id = svc.id
    async with _client(token=SERVICE) as c:
        assert (await c.get("/api/cm/admin/legal")).status_code == 403
    from app_admins import make_admin
    await make_admin(db, svc, apps=("cm",), commit=True)
    async with _client(token=SERVICE) as c:
        assert (await c.get("/api/cm/admin/legal")).status_code == 200
        r = await c.put("/api/cm/admin/legal/sales/draft", json={"content": "# CGV", "notify": False})
        assert r.status_code == 200, r.text
        r = await c.post("/api/cm/admin/legal/sales/publish")
        assert r.status_code == 200, r.text
        await c.put("/api/cm/admin/legal/sales/draft", json={"content": "# CGV 2", "notify": False})
        assert (await c.delete("/api/cm/admin/legal/sales/draft")).status_code == 200
        assert (await c.get("/api/cm/admin/notifications")).status_code == 401
    db.expire_all()
    rows = (await db.execute(select(CmLegalVersion).where(CmLegalVersion.kind == "sales"))).scalars().all()
    assert len(rows) == 1
    assert rows[0].version == 1 and rows[0].created_by == svc_id and rows[0].published_by == svc_id
