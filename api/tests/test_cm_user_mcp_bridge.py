"""Pont du MCP utilisateur (services/cm_user_mcp_bridge.py) : même réponse que la session, liste blanche, contexte
de la personne et du canal propre à l'appel, aucune personne pontée pour une requête externe, âge minimum gardé,
tâches de fond hors du contexte ponté. Vraie base jetable pour les routes."""
import asyncio
from datetime import date

import pytest
from fastapi import Depends, FastAPI, HTTPException, Request

from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.main import app  # noqa: F401  (routes enregistrées, pont lié)
from src.models.cm_mobile import CmUserIdentity
from src.services import background, cm_user_mcp_bridge as bridge, user_apps
from src.cm.core import features as cm_features

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.cm_meta import _threads_acc, metaenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user
from src.cm.core.deps import get_cm_actor

ACCOUNTS = [("GET", "/api/cm/accounts")]
POSTS = [("POST", "/api/cm/posts"), ("GET", "/api/cm/posts/{post_id}")]


def _text_post(acc_id: int) -> dict:
    return {"title": "Annonce", "caption": "Concert samedi", "kind": "text",
            "targets": [{"platform": "threads", "account_id": acc_id, "options": {}}]}


def _same_shape(value):
    """Réponse sans ce qui change d'une création à l'autre (identifiants, horodatages)."""
    if isinstance(value, dict):
        return {k: _same_shape(v) for k, v in value.items()
                if k not in ("id", "post_id", "target_id") and not k.endswith("_at")}
    if isinstance(value, list):
        return [_same_shape(v) for v in value]
    return value


def test_allow_list():
    allow = [("GET", "/api/cm/posts/{post_id}"), ("post", "/api/cm/targets/{id}/cancel")]
    assert bridge.allowed("GET", "/api/cm/posts/12", allow)
    assert bridge.allowed("POST", "/api/cm/targets/7/cancel", allow)
    for method, path in [
        ("DELETE", "/api/cm/posts/12"),             # méthode absente de la liste
        ("GET", "/api/cm/posts/12/extra"),
        ("GET", "/api/cm/posts/12?x=1"),
        ("GET", "/api/cm/posts/.."),
        ("GET", "/api/cm/posts/12/../../admin"),
        ("GET", "/api/cm/posts/%2e%2e"),
        ("GET", "/api/cm//posts/12"),
        ("GET", "/api/auth/me"),
        ("TRACE", "/api/cm/posts/12"),
    ]:
        assert not bridge.allowed(method, path, allow), (method, path)
    assert not bridge.allowed("POST", "/api/cm/user-mcp", [("POST", "/api/cm/user-mcp")])
    assert not bridge.allowed("POST", "/api/cm/mcp", [("POST", "/api/cm/mcp")])


class _Who:
    def __init__(self, uid):
        self.id = uid


@pytest.mark.asyncio
async def test_refused_path_never_reaches_the_app(monkeypatch):
    reached = []

    async def app_(scope, receive, send):
        reached.append(scope["path"])

    monkeypatch.setattr(bridge, "_app", app_)
    with pytest.raises(bridge.BridgeError) as e:
        await bridge.call(_Who(1), "GET", "/api/cm/admin/users", allow=ACCOUNTS)
    assert e.value.status == 0 and e.value.code == "not_allowed"
    with pytest.raises(bridge.BridgeError):
        await bridge.call(None, "GET", "/api/cm/accounts", allow=ACCOUNTS)
    token = bridge.PRINCIPAL.set(1)
    try:
        with pytest.raises(RuntimeError):
            await bridge.call(_Who(2), "GET", "/api/cm/accounts", allow=ACCOUNTS)
    finally:
        bridge.PRINCIPAL.reset(token)
    assert reached == []


def test_error_message_from_route_detail():
    assert bridge._message(403, {"detail": "age_blocked", "code": "forbidden"}) == ("age_blocked", "age_blocked", "forbidden")
    off = {"code": "platform_off", "platform": "tiktok", "message": "Ce réseau n'est pas ouvert pour votre compte."}
    assert bridge._message(403, {"detail": off, "code": "forbidden"}) == (off["message"], off, "platform_off")
    invalid = [{"loc": ["body", "caption"], "msg": "Field required"}]
    assert bridge._message(422, {"detail": invalid, "code": "validation_error"})[0] == "caption : Field required"
    assert bridge._message(500, None)[0] == "Erreur 500."


def _probe(seen: dict, *, release: asyncio.Event | None = None, reached: asyncio.Event | None = None) -> FastAPI:
    """Petite app liée au pont : note ce que voit la route et ce que voit une tâche de fond qu'elle lance."""
    probe = FastAPI()

    async def record_background():
        seen["background"] = (bridge.PRINCIPAL.get(), cm_features.CHANNEL.get())

    @probe.get("/api/cm/probe")
    async def route(request: Request, db=Depends(get_db), actor=Depends(get_cm_actor)):
        user, service = actor
        seen["route"] = (bridge.PRINCIPAL.get(), cm_features.CHANNEL.get(), service)
        seen["ip"] = user_apps.client_ip(request)
        seen["has_mcp_off"] = await cm_features.has(db, user, "kind_text")
        background.spawn_background(record_background())
        if reached is not None:
            reached.set()
            await release.wait()
        return {"user": user.id}

    @probe.get("/api/cm/boom")
    async def boom(actor=Depends(get_cm_actor)):
        raise HTTPException(409, "Conflit.")

    @probe.get("/api/cm/big")
    async def big(actor=Depends(get_cm_actor)):
        return {"x": "a" * 5000}

    return probe


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_bridged_context_stays_inside_the_call(pg_session, cmenv, monkeypatch):
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    await cm_features.set_user(pg_session, a.id, "kind_text", False, channel=cm_features.MCP)
    seen: dict = {}
    reached, release = asyncio.Event(), asyncio.Event()
    probe = _probe(seen, release=release, reached=reached)

    async def _get_db():
        yield pg_session
    probe.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(bridge, "_app", probe)
    allow = [("GET", "/api/cm/probe"), ("GET", "/api/cm/boom"), ("GET", "/api/cm/big")]

    call = asyncio.create_task(bridge.call(a, "GET", "/api/cm/probe", allow=allow, client_ip="203.0.113.9"))
    await asyncio.wait_for(reached.wait(), 5)
    # Pendant l'appel ponté : ni l'appelant ni une requête externe ne voient la personne.
    assert bridge.PRINCIPAL.get() is None and cm_features.CHANNEL.get() == cm_features.APP
    import httpx
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=probe), base_url="http://test") as ext:
        r = await ext.get("/api/cm/probe", headers={"X-Cm-Principal": str(a.id), "X-Cm-Channel": "mcp"})
        assert r.status_code == 401
    release.set()
    resp = await call
    await asyncio.gather(*list(background._background_tasks))

    assert resp.status == 200 and resp.data == {"user": a.id}
    assert seen["route"] == (a.id, cm_features.MCP, False)
    assert seen["has_mcp_off"] is False
    assert seen["background"] == (None, cm_features.APP)
    assert seen["ip"] == "203.0.113.9"
    assert bridge.PRINCIPAL.get() is None and cm_features.CHANNEL.get() == cm_features.APP

    # Erreur de la route : message repris, contexte de l'appelant intact.
    with pytest.raises(bridge.BridgeError) as e:
        await bridge.call(a, "GET", "/api/cm/boom", allow=allow)
    assert e.value.status == 409 and e.value.message == "Conflit."
    assert bridge.PRINCIPAL.get() is None and cm_features.CHANNEL.get() == cm_features.APP

    with pytest.raises(bridge.BridgeError) as e:
        await bridge.call(a, "GET", "/api/cm/big", allow=allow, max_bytes=1000)
    assert e.value.code == "too_large"

    # IP signée comme par le nginx de cm ; adresse invalide ignorée.
    monkeypatch.setattr(settings, "CM_PROXY_KEY", "proxy-key")
    await bridge.call(a, "GET", "/api/cm/probe", allow=allow, client_ip="198.51.100.4")
    assert seen["ip"] == "198.51.100.4"
    await bridge.call(a, "GET", "/api/cm/probe", allow=allow, client_ip="1.2.3.4\r\nX: y")
    assert seen["ip"] != "1.2.3.4\r\nX: y"
    await asyncio.gather(*list(background._background_tasks))


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_accounts_same_as_session(pg_session, cmenv, metaenv):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    await _threads_acc(pg_session, a)
    await pg_session.commit()
    async with Client(pg_session) as c:
        session = await c.as_(a).get("/api/cm/accounts")
        assert session.status_code == 200, session.text
        bridged = await bridge.call(a, "GET", "/api/cm/accounts", allow=ACCOUNTS)
        assert bridged.data == session.json() and bridged.data
        other = await bridge.call(b, "GET", "/api/cm/accounts", allow=ACCOUNTS)
        assert other.data == (await c.as_(b).get("/api/cm/accounts")).json()
        assert other.data != bridged.data


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_text_post_same_as_session_and_mcp_channel(pg_session, cmenv, metaenv):
    a = await _user(pg_session, "a@t.dev")
    acc = await _threads_acc(pg_session, a)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(a)
        session = await h.post("/api/cm/posts", json=_text_post(acc.id))
        assert session.status_code == 200, session.text
        bridged = await bridge.call(a, "POST", "/api/cm/posts", json=_text_post(acc.id), allow=POSTS)
        assert _same_shape(bridged.data) == _same_shape(session.json())
        pid = bridged.data["post"]["id"]
        seen = await bridge.call(a, "GET", f"/api/cm/posts/{pid}", allow=POSTS)
        assert seen.data == (await h.get(f"/api/cm/posts/{pid}")).json()

        # Nature fermée pour le canal mcp seulement : refusée par le pont, acceptée par la session.
        await cm_features.set_user(pg_session, a.id, "kind_text", False, channel=cm_features.MCP)
        with pytest.raises(bridge.BridgeError) as e:
            await bridge.call(a, "POST", "/api/cm/posts", json=_text_post(acc.id), allow=POSTS)
        assert e.value.status == 403 and e.value.message
        assert (await h.post("/api/cm/posts", json=_text_post(acc.id))).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_external_request_never_bridged(pg_session, cmenv):
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        c.http.cookies.clear()
        for headers in ({}, {"X-Cm-Principal": str(a.id)}, {"X-Cm-Channel": "mcp", "X-Cm-User": str(a.id)}):
            assert (await c.http.get("/api/cm/accounts", headers=headers)).status_code == 401
        assert (await c.http.get("/api/cm/accounts", headers={"Authorization": f"Bearer {a.id}"})).status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_age_and_inactive_account_still_refused(pg_session, cmenv):
    young = await _user(pg_session, "young@t.dev")
    gone = await _user(pg_session, "gone@t.dev")
    today = date.today()
    pg_session.add(CmUserIdentity(user_id=young.id, first_name="Y", last_name="Z",
                                  birth_date=date(today.year - settings.CM_MIN_AGE + 1, 1, 1),
                                  terms_version=settings.CM_TERMS_VERSION, terms_accepted_at=utcnow()))
    gone.is_active = False
    await pg_session.commit()
    async with Client(pg_session) as c:
        with pytest.raises(bridge.BridgeError) as e:
            await bridge.call(young, "GET", "/api/cm/accounts", allow=ACCOUNTS)
        assert e.value.status == 403 and e.value.detail == "age_blocked"
        assert (await c.as_(young).get("/api/cm/accounts")).json()["detail"] == "age_blocked"
        with pytest.raises(bridge.BridgeError) as e:
            await bridge.call(gone, "GET", "/api/cm/accounts", allow=ACCOUNTS)
        assert e.value.status == 401
