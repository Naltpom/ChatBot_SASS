"""Comptes Chapote : une identité commune, une adhésion par app (user story #33). Un admin de chapote.fr n'est ni
membre ni admin de cm ; la première visite de cm d'un compte chapote.fr le met sur la liste d'attente (« Rejoindre la
bêta ») ; le propriétaire de la plateforme est admin de chaque app ; listes de membres par app (cm, chapote.fr,
music) ; une connexion par app (session liée à son site) ; « se déconnecter de partout ». Vraie base jetable."""
import httpx
import pytest
from sqlalchemy import select
from starlette.requests import Request

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.auth_session import UserSession
from src.models.user import User, UserApp
from src.services import auth_sessions, memberships

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


@pytest.fixture
def db_app(pg_session, monkeypatch):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)
    monkeypatch.setattr(settings, "CM_APP_OPEN_AT", "")
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", False)
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", "")
    monkeypatch.setattr(settings, "PLATFORM_OWNER_EMAIL", "owner@chapote.test")
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email, *, superadmin=False, apps=None, verified=True) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_superadmin=superadmin,
             is_active=True, email_verified=verified)
    db.add(u)
    await db.flush()
    for app_, (st, role) in (apps or {}).items():
        db.add(UserApp(user_id=u.id, app=app_, status=st, role=role))
    await db.commit()
    return u


def _client(user: User, app_: str = "cm", host: str = "test") -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f"http://{host}",
                          headers={"X-Chapote-App": app_})
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


async def test_chapote_admin_is_not_cm_admin_nor_member(db_app):
    nathan = await _user(db_app, "np@chapote.test", superadmin=True, apps={"chapote": ("active", "admin")})
    async with _client(nathan, "cm") as c:
        assert (await c.get("/api/cm/admin")).status_code == 403
        me = (await c.get("/api/auth/me")).json()
        assert me["is_superadmin"] is False and me["app"] == "cm"
        launch = (await c.get("/api/cm/launch/me")).json()
        assert launch["access"] == "waitlist" and launch["staff"] is False
    row = (await db_app.execute(select(UserApp).where(UserApp.user_id == nathan.id, UserApp.app == "cm"))).scalar_one()
    assert row.status == "waitlist" and row.role == "member"
    async with _client(nathan, "chapote") as c:
        me = (await c.get("/api/auth/me")).json()
        assert me["is_superadmin"] is True and me["twofa_required"] is True
        assert (await c.get("/api/admin/users")).status_code == 200


async def test_platform_owner_is_admin_everywhere(db_app):
    owner = await _user(db_app, "Owner@chapote.test")
    async with _client(owner, "cm") as c:
        assert (await c.get("/api/cm/admin")).status_code == 200
        assert (await c.get("/api/cm/launch/me")).json()["access"] == "ok"
        me = (await c.get("/api/auth/me")).json()
        assert me["is_superadmin"] is True and me["is_platform_owner"] is True
    async with _client(owner, "music") as c:
        assert (await c.get("/api/music/admin/members")).status_code == 200
    async with _client(owner, "chapote") as c:
        assert (await c.get("/api/admin/users?scope=all")).status_code == 200
    await memberships.load(db_app, owner, refresh=True)
    assert all(memberships.is_admin(owner, a) for a in ("chapote", "cm", "music", "emails", "future-app"))


async def test_cm_admin_lists_only_cm_people_and_changes_membership(db_app):
    admin = await _user(db_app, "admin@cm.test", apps={"cm": ("active", "admin")})
    member = await _user(db_app, "member@cm.test", apps={"cm": ("active", "member")})
    waiting = await _user(db_app, "wait@cm.test", apps={"cm": ("waitlist", "member")})
    await _user(db_app, "only-chapote@chapote.test", apps={"chapote": ("active", "member")})
    async with _client(admin) as c:
        items = (await c.get("/api/cm/admin/users")).json()["items"]
        assert {i["email"] for i in items} == {"admin@cm.test", "member@cm.test"}
        assert next(i for i in items if i["email"] == "admin@cm.test")["is_superadmin"] is True
        assert [i["email"] for i in (await c.get("/api/cm/admin/users?filter=waitlist")).json()["items"]] == ["wait@cm.test"]
        assert {i["email"] for i in (await c.get("/api/cm/admin/users?filter=admin")).json()["items"]} == {"admin@cm.test"}
        # accès donné : membre de cm, libellé « beta »
        r = await c.put(f"/api/cm/admin/users/{waiting.id}/membership", json={"status": "active"})
        assert r.status_code == 200 and r.json()["status"] == "active" and r.json()["access"] == "ok"
        # admin de cm
        r = await c.put(f"/api/cm/admin/users/{member.id}/membership", json={"role": "admin"})
        assert r.json()["role"] == "admin" and r.json()["is_superadmin"] is True
        # on ne se retire pas soi-même l'administration
        assert (await c.put(f"/api/cm/admin/users/{admin.id}/membership", json={"role": "member"})).status_code == 409
    await db_app.refresh(waiting)
    assert waiting.cm_access == "beta"
    async with _client(member) as c:
        assert (await c.get("/api/cm/admin")).status_code == 200


async def test_chapote_admin_lists_chapote_members_and_owner_console(db_app):
    admin = await _user(db_app, "admin@chapote.test", superadmin=True, apps={"chapote": ("active", "admin")})
    await _user(db_app, "client@chapote.test", apps={"chapote": ("active", "member"), "cm": ("waitlist", "member")})
    other = await _user(db_app, "music-only@music.test", apps={"music": ("active", "member")})
    async with _client(admin, "chapote") as c:
        rows = (await c.get("/api/admin/users")).json()
        assert {r["email"] for r in rows} == {"admin@chapote.test", "client@chapote.test"}
        client = next(r for r in rows if r["email"] == "client@chapote.test")
        assert {"app": "cm", "status": "waitlist", "role": "member"} in client["memberships"]
        assert (await c.get("/api/admin/users?scope=all")).status_code == 403
        assert (await c.put(f"/api/admin/users/{other.id}/apps/music", json={"role": "admin"})).status_code == 403
        r = await c.put(f"/api/admin/users/{client['id']}/apps/chapote", json={"role": "admin"})
        assert r.status_code == 200 and r.json()["is_superadmin"] is True
    owner = await _user(db_app, "owner@chapote.test")
    async with _client(owner, "chapote") as c:
        assert len((await c.get("/api/admin/users?scope=all")).json()) == 4
        r = await c.put(f"/api/admin/users/{other.id}/apps/music", json={"role": "admin"})
        assert {"app": "music", "status": "active", "role": "admin"} in r.json()["memberships"]
        assert (await c.put(f"/api/admin/users/{owner.id}/apps/cm", json={"role": "member"})).status_code == 409


async def test_music_admin_members(db_app):
    shop = await _user(db_app, "shop@music.test", apps={"music": ("active", "admin")})
    buyer = await _user(db_app, "buyer@music.test", apps={"music": ("active", "member")})
    chap = await _user(db_app, "admin@chapote.test", superadmin=True, apps={"chapote": ("active", "admin")})
    async with _client(chap, "music") as c:
        r = await c.get("/api/music/admin/members")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "admin_required"
    async with _client(shop, "music") as c:
        items = (await c.get("/api/music/admin/members")).json()["items"]
        assert {i["email"] for i in items} == {"shop@music.test", "buyer@music.test"}
        r = await c.put(f"/api/music/admin/members/{buyer.id}", json={"role": "admin"})
        assert r.json()["role"] == "admin"
        assert (await c.put(f"/api/music/admin/members/{shop.id}", json={"role": "member"})).status_code == 409


async def test_music_admin_members_activity_by_app(db_app):
    from datetime import timedelta
    from src.core.time import utcnow
    from src.models.cm_mobile import CmMobileDevice
    from src.models.music import MusicAppDevice
    shop = await _user(db_app, "shop@music.test", apps={"music": ("active", "admin")})
    now = utcnow()
    for app_, ago in (("music", 2), ("music", 50), ("cm-mobile", 1), ("emails", 1)):
        ua = "okhttp/4.12.0" if app_ == "cm-mobile" else "Mozilla/5.0"
        db_app.add(UserSession(user_id=shop.id, sid=f"s-{app_}-{ago}", created_at=now, expires_at=now + timedelta(days=1),
                               last_seen_at=now - timedelta(minutes=ago), app=app_, user_agent=ua))
    db_app.add(MusicAppDevice(user_id=shop.id, token_hash="h" * 64, platform="ios", last_used_at=now - timedelta(minutes=9)))
    db_app.add(CmMobileDevice(user_id=shop.id, token_hash="c" * 64, platform="android", last_used_at=now - timedelta(minutes=30)))
    await db_app.commit()
    async with _client(shop, "music") as c:
        me = next(i for i in (await c.get("/api/music/admin/members")).json()["items"] if i["id"] == shop.id)
    assert [(a["app"], a["platform"]) for a in me["activity"]] == [("music", "web"), ("ghosthands", "ios"), ("cm", "android")]


async def test_first_visit_rules_by_app(db_app):
    u = await _user(db_app, "new@chapote.test")
    for app_ in ("chapote", "music", "cm", "emails"):
        await memberships.touch(db_app, u, app_)
    await db_app.commit()
    rows = {r.app: r.status for r in (await db_app.execute(select(UserApp).where(UserApp.user_id == u.id))).scalars()}
    assert rows == {"chapote": "active", "music": "active", "cm": "waitlist", "emails": "blocked"}


def _req(host: str, cookies: dict) -> Request:
    cookie = "; ".join(f"{k}={v}" for k, v in cookies.items())
    return Request({"type": "http", "method": "GET", "path": "/", "headers": [
        (b"host", host.encode()), (b"cookie", cookie.encode())]})


async def test_one_session_per_app_and_logout_everywhere(db_app, monkeypatch):
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "API_URL", "https://api.chapote.test")
    u = await _user(db_app, "two@chapote.test", apps={"cm": ("active", "member"), "chapote": ("active", "member")})
    device = "d" * 30
    sids = {}
    from datetime import timedelta
    from src.core.time import utcnow
    for app_ in ("cm", "chapote"):
        row = UserSession(user_id=u.id, sid=f"sid-{app_}-" + "x" * 20, created_at=utcnow(), last_seen_at=utcnow(),
                          expires_at=utcnow() + timedelta(days=30), app=app_, method="password",
                          device_hash=auth_sessions._sha(device))
        db_app.add(row)
        sids[app_] = row.sid
    await db_app.commit()
    cm_token = create_dashboard_token(u.id, sid=sids["cm"])
    # la session de cm ne vaut pas sur l'API de chapote.fr (ancien cookie commun aux sous-domaines)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://api.chapote.test") as c:
        c.cookies.set(AUTH_COOKIE_NAME, cm_token)
        assert (await c.get("/api/auth/me")).status_code == 401
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://cm.chapote.test",
                                 headers={"X-Chapote-App": "cm"}) as c:
        c.cookies.set(AUTH_COOKIE_NAME, cm_token)
        assert (await c.get("/api/auth/me")).status_code == 200
        c.cookies.set(auth_sessions.DEVICE_COOKIE, device)
        r = await c.post("/api/auth/logout-all")
        assert r.json() == {"ok": True, "closed": 2}
        cookies = r.headers.get_list("set-cookie")
        assert any(h.startswith(f"{AUTH_COOKIE_NAME}=") for h in cookies)
    open_ = (await db_app.execute(select(UserSession).where(UserSession.user_id == u.id,
                                                            UserSession.revoked_at.is_(None)))).scalars().all()
    assert open_ == []


async def test_owner_email_unconfirmed_gives_nothing(db_app):
    squatter = await _user(db_app, "owner@chapote.test", verified=False)
    await memberships.load(db_app, squatter, refresh=True)
    assert not memberships.is_owner(squatter)
    assert not any(memberships.is_admin(squatter, a) for a in ("chapote", "cm", "music", "emails"))
    ids = (await db_app.execute(select(User.id).where(memberships.admin_filter("cm")))).scalars().all()
    assert squatter.id not in ids
    async with _client(squatter, "cm") as c:
        assert (await c.get("/api/auth/me")).json()["is_platform_owner"] is False
