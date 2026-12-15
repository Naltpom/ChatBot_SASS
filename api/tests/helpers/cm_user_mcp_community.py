import asyncio
import json
import secrets
from typing import Optional
import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmComment, CmGroup, CmGroupAccount, CmGroupShare
from src.models.user import User
from src.services import cm_ai_connections, cm_user_mcp, mcp_oauth, rate_limit
from src.cm.core import features as cm_features
from src.services import instagram_service as ig
from messages_helpers import ig_account


BASE = "https://cm.chapote.fr"


P = "/api/cm/user-mcp"


CLAUDE = "https://claude.ai/api/mcp/auth_callback"


ALL_SCOPES = "content:read content:write community:read community:write"


LIMITERS = ("cm_user_mcp_limiter", "cm_user_mcp_anon_limiter")


@pytest_asyncio.fixture
async def env(pg_engine, pg_session, monkeypatch):
    await cm_ai_connections.set_global(pg_session, True, None, None)
    monkeypatch.setattr(settings, "CM_URL", BASE)
    monkeypatch.setattr(cm_user_mcp, "SessionFactory",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    for name in LIMITERS:
        async def allow(key, _name=name):
            return True
        monkeypatch.setattr(getattr(rate_limit, name), "check", allow)

    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    started, stop = asyncio.Event(), asyncio.Event()

    async def serve():
        async with cm_user_mcp.running():
            started.set()
            await stop.wait()
    task = asyncio.create_task(serve())
    await started.wait()
    try:
        yield pg_session
    finally:
        stop.set()
        await task
        app.dependency_overrides.pop(get_db, None)
        cm_ai_connections.clear_global_cache()


@pytest.fixture
def sent(monkeypatch) -> list:
    """Appels aux commentaires Instagram (réponse, masquage, réponse privée), sans réseau."""
    calls: list = []

    async def reply(token, cid, text):
        calls.append(("reply", text))
        return "r1"

    async def hide(token, cid, hidden=True):
        calls.append(("hide", hidden))

    async def private(token, ig_user_id, cid, text):
        calls.append(("private", text))
        return "dm1"
    monkeypatch.setattr(ig, "reply_comment", reply)
    monkeypatch.setattr(ig, "hide_comment", hide)
    monkeypatch.setattr(ig, "private_reply", private)
    return calls


def http() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)


async def _user(db, email: str, mcp: bool = True) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0], is_active=True, email_verified=True)
    db.add(u)
    await db.commit()
    if mcp:
        await cm_features.set_mcp_access(db, u.id, True, None)
    return u


async def _token(db, user: User, scope: str = ALL_SCOPES) -> str:
    oauth = cm_ai_connections.APP
    client, _ = await oauth.register_client(db, {"client_name": "Claude", "redirect_uris": [CLAUDE]}, None)
    verifier = secrets.token_urlsafe(48)
    code = await oauth.create_code(db, client, user.id, CLAUDE, mcp_oauth.pkce_s256(verifier), scope, None)
    tokens = await oauth.exchange_code(db, client, code, CLAUDE, verifier, None)
    await db.commit()
    return tokens["access_token"]


async def rpc(c, token: str, method: str, params: Optional[dict] = None) -> httpx.Response:
    return await c.post(P, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream",
                                 "Content-Type": "application/json"})


async def tool(c, token: str, name: str, **args) -> tuple[bool, object]:
    r = await rpc(c, token, "tools/call", {"name": name, "arguments": args})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    text = result["content"][0]["text"]
    return (False, text) if result.get("isError") else (True, json.loads(text))


async def ok(c, token: str, name: str, **args):
    done, data = await tool(c, token, name, **args)
    assert done, data
    return data


async def as_app(c, user: User, method: str, path: str, *, expect: int = 200, **kwargs) -> object:
    """La même route avec la session de la personne (cookie), comme le site."""
    c.cookies.clear()
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    r = await c.request(method, path, **kwargs)
    c.cookies.clear()
    assert r.status_code == expect, (path, r.text)
    return r.json()


def view(c: dict) -> dict:
    """Ce qu'une action change sur un commentaire, sans ce qui distingue deux jumeaux (id, heures)."""
    return {"status": c["status"], "reply_text": c["reply_text"], "replied": bool(c["replied_at"]),
            "private": bool(c["private_replied_at"]), "pending": c["pending"], "error": c["error"],
            "agent": (c.get("agent") or {}).get("action"), "reply_mode": c.get("reply_mode"),
            "flags": sorted((f["key"], f["source"], f["confirmed"]) for f in c.get("flags") or [])}


@pytest_asyncio.fixture
async def world(env):
    """titi (sans MCP, étiquettes ouvertes dans l'app) : un compte Instagram dans le groupe « Musique », partagé avec
    toto (« Peut publier », mots-clés permis) et vivi (« Lecture seule ») ; une étiquette « fan_club » dans son tiroir."""
    db = env
    titi = await _user(db, "titi@t.dev", mcp=False)
    toto = await _user(db, "toto@t.dev")
    vivi = await _user(db, "vivi@t.dev")
    for u in (titi, toto, vivi):
        await cm_features.set_user(db, u.id, "flags", True)
    insta = await ig_account(db, titi)
    group = CmGroup(owner_user_id=titi.id, name="Musique", color="blue")
    db.add(group)
    await db.flush()
    db.add(CmGroupAccount(group_id=group.id, platform="instagram", account_id=insta.id))
    db.add_all([CmGroupShare(group_id=group.id, email=toto.email, user_id=toto.id, role="editor", keywords=True,
                             status="accepted"),
                CmGroupShare(group_id=group.id, email=vivi.email, user_id=vivi.id, role="viewer", status="accepted")])
    await db.commit()
    async with http() as c:
        await as_app(c, titi, "POST", "/api/cm/flags", expect=201, json={"label": "Fan club"})
    return {"titi": titi, "toto": toto, "vivi": vivi, "insta": insta, "group": group, "drawer": -titi.id,
            "account": f"instagram:{insta.id}"}


async def twins(db, w, name: str, status: str = "new", n: int = 2) -> list[int]:
    """Commentaires identiques du compte de titi, auteurs distincts (« Contacté » touche ceux du même auteur)."""
    rows = [CmComment(owner_user_id=w["titi"].id, platform="instagram", account_id=w["insta"].id,
                      external_id=f"{name}-{i}", media_id="m1", author=f"{name}{i}", author_id=f"9{i}{len(name)}",
                      text="Bravo", status=status, published_at=utcnow()) for i in range(n)]
    db.add_all(rows)
    await db.commit()
    return [r.id for r in rows]
