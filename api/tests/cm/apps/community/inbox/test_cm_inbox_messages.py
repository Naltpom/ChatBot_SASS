"""Gardes des routes de messages privés et du commentaire d'appel (services/cm_inbox_messages) : POST /inbox/dm/send,
POST /inbox/conversations/{id}/send, POST /inbox/media/comment et GET /inbox/dm/lookup, avec le cookie de session et
avec le jeton de service. Puis les erreurs Instagram de ces routes. API Graph simulée au niveau HTTP
(ig._transport). Vraie base jetable."""
import httpx
import pytest
import pytest_asyncio
from fastapi import HTTPException

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import FacebookPage, InstagramAccount
from src.cm.apps.community.inbox import service as cm_inbox
from src.cm.apps.community.inbox import actions
from src.cm.apps.community.inbox import messages as inbox_messages
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services.crypto import encrypt_secret
from src.cm.platforms import instagram as ig_adapter

from messages_helpers import IG_ID, FakeGraph, graph_error, ig_account, make_user, message

SERVICE = "jeton-de-service-des-tests"
AUTHS = ("cookie", "service")
DM_SEND = ("POST", "/api/cm/inbox/dm/send", {"recipient_id": "555", "text": "Voici la partition"})
CONV_SEND = ("POST", "/api/cm/inbox/conversations/conv-1/send", {"recipient_id": "555", "text": "Voici la partition"})
MEDIA = ("POST", "/api/cm/inbox/media/comment", {"media_id": "17900000001", "text": "Commentez SHEET"})
LOOKUP = ("GET", "/api/cm/inbox/dm/lookup", None)
WRITES = (DM_SEND, CONV_SEND, MEDIA)
UNSUPPORTED = {"code": "platform_unsupported", "message": "Instagram seulement."}
EMPTY_TEXT = {"code": "empty_text", "message": "Écrivez le commentaire."}
NOT_AVAILABLE = "This person isn't available right now."
TOO_MANY_MESSAGES = "Beaucoup de messages d'un coup : réessayez dans un moment."
TOO_MANY_REPLIES = "Beaucoup de réponses d'un coup : réessayez dans un moment."


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "a@t.dev")


@pytest_asyncio.fixture
async def client(pg_session):
    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    yield http
    await http.aclose()
    app.dependency_overrides.pop(get_db, None)


def _as(http: httpx.AsyncClient, user, auth: str, monkeypatch) -> httpx.AsyncClient:
    """`http` au nom de `user` : cookie de session, ou jeton de service dont la personne est `user`."""
    http.cookies.clear()
    http.headers.pop("Authorization", None)
    if auth == "cookie":
        http.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    else:
        monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", user.email)
        http.headers["Authorization"] = f"Bearer {SERVICE}"
    return http


async def _call(http, route, account_id, query: str = "", body: dict | None = None) -> httpx.Response:
    method, path, default = route
    url = f"{path}?account_id={account_id}{query}" + ("&user_id=555" if route is LOOKUP else "")
    if method == "GET":
        return await http.get(url)
    return await http.post(url, json=body if body is not None else default)


def _posted(graph: FakeGraph) -> list:
    return [c for c in graph.calls if c[0] == "POST"]


async def _routine(db, owner) -> InstagramAccount:
    acc = InstagramAccount(owner_user_id=owner.id, mode="routine", username="routine.acc")
    db.add(acc)
    await db.commit()
    return acc


async def _no_comments(db, owner) -> InstagramAccount:
    acc = await ig_account(db, owner)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_MESSAGES])
    await db.commit()
    return acc


async def _page(db, owner) -> FacebookPage:
    page = FacebookPage(owner_user_id=owner.id, page_id="100200300", fb_user_id="10000000000000001", name="Ghost Hands",
                        username="ghosthandsmusic", scopes=fb.SCOPES, tasks="CREATE_CONTENT,MODERATE,MANAGE",
                        access_token_enc=encrypt_secret("PAGEtokA"))
    db.add(page)
    await db.commit()
    return page


async def _share_read_only(http, monkeypatch, owner, guest, accounts: list[dict]) -> str:
    """`accounts` de `owner` partagés en lecture seule avec `guest`, invitation acceptée ; rend le `&org_id=…` du
    tiroir de `owner`."""
    monkeypatch.setattr("src.services.cm_share.send_account_email", lambda *a, **k: None)
    r = await _as(http, owner, "cookie", monkeypatch).post(
        "/api/cm/sharing/give", json={"email": guest.email, "role": "viewer", "accounts": accounts})
    assert r.status_code == 200, r.text
    gid = r.json()["group"]["id"]
    h = _as(http, guest, "cookie", monkeypatch)
    inv = next(i for i in (await h.get("/api/cm/invitations")).json() if i["group_id"] == gid)
    assert (await h.post(f"/api/cm/invitations/{inv['id']}/accept")).status_code == 200
    return f"&org_id={-owner.id}"


def _edit_refused(r: httpx.Response) -> bool:
    """403 du droit d'écrire (cm_access.require*), pas celui d'une permission du compte."""
    return r.status_code == 403 and isinstance(r.json()["detail"], str) and "ne permet pas" in r.json()["detail"]


class FullLimiter:
    async def check(self, key) -> bool:
        return False


def test_pure_guards_raise_the_route_errors():
    with pytest.raises(HTTPException) as e:
        inbox_messages.instagram_only("facebook")
    assert e.value.status_code == 400 and e.value.detail == UNSUPPORTED
    inbox_messages.instagram_only("instagram")
    with pytest.raises(HTTPException) as e:
        inbox_messages.check_attachment("facebook", {"type": "file", "url": "https://x.fr/p.pdf"})
    assert e.value.status_code == 400 and e.value.detail["code"] == "attachment_unsupported"
    inbox_messages.check_attachment("facebook", None)
    inbox_messages.check_attachment("instagram", {"type": "file", "url": "https://x.fr/p.pdf"})
    with pytest.raises(HTTPException) as e:
        inbox_messages.comment_text("  \n ")
    assert e.value.status_code == 422 and e.value.detail == EMPTY_TEXT
    assert inbox_messages.comment_text("  Commentez SHEET ") == "Commentez SHEET"


# --------------------------------------------------------------------------
# Gardes, avec le cookie et avec le jeton de service
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("auth", AUTHS)
async def test_unknown_foreign_or_revoked_account_is_404(pg_session, client, service, monkeypatch, auth):
    graph = FakeGraph.install(monkeypatch)
    a = await make_user(pg_session, "a@t.dev")
    b = await make_user(pg_session, "b@t.dev")
    acc = await ig_account(pg_session, a)
    foreign = await ig_account(pg_session, b)
    h = _as(client, a, auth, monkeypatch)
    for route in (*WRITES, LOOKUP):
        for account_id in (999999, foreign.id):
            r = await _call(h, route, account_id)
            assert r.status_code == 404 and r.json()["detail"] == "Compte introuvable", (route[1], r.text)
    acc.revoked_at = utcnow()
    await pg_session.commit()
    for route in (*WRITES, LOOKUP):
        r = await _call(h, route, acc.id)
        assert r.status_code == 404 and r.json()["detail"] == "Compte introuvable", (route[1], r.text)
    assert graph.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("auth", AUTHS)
async def test_read_only_share_cannot_write(pg_session, client, service, monkeypatch, auth):
    graph = FakeGraph.install(monkeypatch)
    toto = await make_user(pg_session, "toto@t.dev")
    tata = await make_user(pg_session, "tata@t.dev")
    acc = await ig_account(pg_session, toto)
    graph.conversations["555"] = {"id": "conv-1", "messages": [message("m1", "555", 30, "SHEET")]}
    org = await _share_read_only(client, monkeypatch, toto, tata, [{"platform": "instagram", "account_id": acc.id}])
    h = _as(client, tata, auth, monkeypatch)
    for route in WRITES:
        r = await _call(h, route, acc.id, org)
        assert r.status_code == 403, (route[1], r.text)
    r = await _call(h, LOOKUP, acc.id, org)                 # lire = voir le compte
    assert r.status_code == 200 and r.json()["conversation_id"] == "conv-1", r.text
    assert _posted(graph) == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("auth", AUTHS)
async def test_platform_and_attachment_unsupported(pg_session, client, service, monkeypatch, auth):
    graph = FakeGraph.install(monkeypatch)
    a = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, a)
    page = await _page(pg_session, a)
    h = _as(client, a, auth, monkeypatch)
    for route in (DM_SEND, MEDIA, LOOKUP):
        for account_id, platform in ((acc.id, "facebook"), (999999, "youtube")):     # avant le compte (404)
            r = await _call(h, route, account_id, f"&platform={platform}")
            assert r.status_code == 400 and r.json()["detail"] == UNSUPPORTED, (route[1], r.text)
    attachment = {"recipient_id": "555", "attachment": {"type": "file", "url": "https://x.fr/p.pdf"}}
    r = await _call(h, CONV_SEND, page.id, "&platform=facebook", attachment)
    assert r.status_code == 400 and r.json()["detail"] == {"code": "attachment_unsupported",
                                                          "message": "Pièce jointe : Instagram seulement."}, r.text
    r = await _call(h, CONV_SEND, 999999, "&platform=facebook", attachment)              # après le compte
    assert r.status_code == 404, r.text
    assert graph.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("auth", AUTHS)
async def test_empty_call_comment_is_422_before_the_account(pg_session, client, service, monkeypatch, auth):
    graph = FakeGraph.install(monkeypatch)
    a = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, a)
    h = _as(client, a, auth, monkeypatch)
    for account_id in (acc.id, 999999):
        r = await _call(h, MEDIA, account_id, body={"media_id": "17900000001", "text": "  \n "})
        assert r.status_code == 422 and r.json()["detail"] == EMPTY_TEXT
    assert graph.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("auth", AUTHS)
async def test_permission_pending(pg_session, client, service, monkeypatch, auth):
    graph = FakeGraph.install(monkeypatch)
    monkeypatch.setattr(actions, "reply_limiter", FullLimiter())      # les permissions passent avant la limite
    monkeypatch.setattr(settings, "INSTAGRAM_EXTRA_SCOPES", "")
    a = await make_user(pg_session, "a@t.dev")
    routine = await _routine(pg_session, a)
    no_messages = await ig_account(pg_session, a, messages=False)
    no_comments = await _no_comments(pg_session, a)
    h = _as(client, a, auth, monkeypatch)
    cases = [(route, routine, "routine_dm") for route in (DM_SEND, CONV_SEND, LOOKUP)]
    cases += [(route, no_messages, "messages_ig") for route in (DM_SEND, CONV_SEND, LOOKUP)]
    cases += [(MEDIA, routine, "routine_api"), (MEDIA, no_comments, "comments_ig")]
    for route, acc, code in cases:
        r = await _call(h, route, acc.id)
        assert r.status_code == 403 and r.json()["detail"] == cm_inbox.pending(code).detail, (route[1], code, r.text)
    # Permission des commentaires demandée par l'app mais pas encore donnée : il suffit de reconnecter.
    monkeypatch.setattr(settings, "INSTAGRAM_EXTRA_SCOPES", ig.SCOPE_COMMENTS)
    r = await _call(h, MEDIA, no_comments.id)
    assert r.status_code == 403 and r.json()["detail"] == cm_inbox.pending("reconnect_ig").detail, r.text
    assert graph.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("auth", AUTHS)
async def test_rate_limit_is_429(pg_session, client, service, monkeypatch, auth):
    graph = FakeGraph.install(monkeypatch)
    a = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, a)
    graph.conversations["555"] = {"id": "conv-1", "messages": [message("m1", "555", 30, "SHEET")]}
    h = _as(client, a, auth, monkeypatch)
    monkeypatch.setattr(actions, "reply_limiter", FullLimiter())
    for route, text in ((DM_SEND, TOO_MANY_MESSAGES), (CONV_SEND, TOO_MANY_MESSAGES), (MEDIA, TOO_MANY_REPLIES)):
        r = await _call(h, route, acc.id)
        assert r.status_code == 429 and r.json()["detail"] == text, (route[1], r.text)
    assert graph.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("auth", AUTHS)
async def test_guard_order(pg_session, client, service, monkeypatch, auth):
    """Droit d'écrire avant le compte (404), pièce jointe avant la limite (429), droit d'écrire avant la pièce
    jointe (400) et avant le mode du compte (`routine_api`)."""
    graph = FakeGraph.install(monkeypatch)
    toto = await make_user(pg_session, "toto@t.dev")
    tata = await make_user(pg_session, "tata@t.dev")
    page = await _page(pg_session, toto)
    routine = await _routine(pg_session, toto)
    attachment = {"recipient_id": "555", "attachment": {"type": "file", "url": "https://x.fr/p.pdf"}}
    monkeypatch.setattr(actions, "reply_limiter", FullLimiter())
    r = await _call(_as(client, toto, auth, monkeypatch), CONV_SEND, page.id, "&platform=facebook", attachment)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "attachment_unsupported", r.text
    shared = [{"platform": "facebook", "account_id": page.id}, {"platform": "instagram", "account_id": routine.id}]
    org = await _share_read_only(client, monkeypatch, toto, tata, shared)
    h = _as(client, tata, auth, monkeypatch)
    for route in (DM_SEND, CONV_SEND):
        r = await _call(h, route, 999999, org)
        assert _edit_refused(r), (route[1], r.text)
    r = await _call(h, CONV_SEND, page.id, f"{org}&platform=facebook", attachment)
    assert _edit_refused(r), r.text
    r = await _call(h, MEDIA, routine.id, org)
    assert _edit_refused(r) and r.json()["detail"] != cm_inbox.pending("routine_api").detail, r.text
    assert graph.calls == []


# --------------------------------------------------------------------------
# Erreurs Instagram des routes d'envoi
# --------------------------------------------------------------------------
# Comportement HTTP des routes (codes, `detail`, état du compte), pas celui de l'adaptateur.

def _answer(monkeypatch, graph: FakeGraph, method: str, suffix: str, response: httpx.Response) -> None:
    """Requêtes `method` dont le chemin finit par `suffix` : `response` ; le reste à `graph`."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == method and request.url.path.endswith(suffix):
            graph.calls.append((request.method, request.url.path, dict(request.url.params), {}))
            return response
        return graph.handler(request)
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_send_conversation_read_errors(pg_session, client, service, monkeypatch):
    graph = FakeGraph.install(monkeypatch)
    a = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, a)
    h = _as(client, a, "service", monkeypatch)
    no_scope = graph_error(403, 10, "(#10) Application does not have permission")
    _answer(monkeypatch, graph, "GET", "/conversations", no_scope)
    r = await _call(h, DM_SEND, acc.id)
    assert r.status_code == 403 and r.json()["detail"] == cm_inbox.pending("messages_ig").detail, r.text
    _answer(monkeypatch, graph, "GET", "/conversations", graph_error(500, 2, "Service temporarily unavailable"))
    r = await _call(h, DM_SEND, acc.id)
    assert r.status_code == 502 and r.json()["detail"]["code"] == "platform_error", r.text
    await pg_session.refresh(acc)
    assert acc.needs_reconnect is not True and acc.access_token_enc is not None
    _answer(monkeypatch, graph, "GET", "/conversations",
            graph_error(400, 190, "Error validating access token: The session has been invalidated"))
    r = await _call(h, DM_SEND, acc.id)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "reconnect_required", r.text
    await pg_session.refresh(acc)
    assert acc.needs_reconnect is True and acc.access_token_enc is None
    assert graph.sent() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_send_refusal_message_is_exact(pg_session, client, service, monkeypatch):
    graph = FakeGraph.install(monkeypatch)
    a = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, a)
    graph.conversations["555"] = {"id": "conv-1", "messages": [message("m1", "555", 30, "SHEET")]}
    _answer(monkeypatch, graph, "POST", f"/{IG_ID}/messages", graph_error(400, 551, NOT_AVAILABLE))
    r = await _call(_as(client, a, "cookie", monkeypatch), DM_SEND, acc.id)
    assert r.status_code == 502, r.text
    message_text = f"Erreur Instagram : {NOT_AVAILABLE} {ig_adapter.MESSAGE_REQUEST_HINT}"
    assert r.json()["detail"] == {"code": "platform_error", "message": message_text}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_conversation_send_with_refused_token_stays_502(pg_session, client, service, monkeypatch):
    graph = FakeGraph.install(monkeypatch)
    a = await make_user(pg_session, "a@t.dev")
    acc = await ig_account(pg_session, a)
    in_window = httpx.Response(200, json={"messages": {"data": [message("m1", "555", 30, "SHEET")]}})
    refused = graph_error(400, 190, "Error validating access token: The session has been invalidated")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith("/conv-1"):
            return in_window
        if request.method == "POST" and request.url.path.endswith(f"/{IG_ID}/messages"):
            return refused
        return graph.handler(request)
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))
    r = await _call(_as(client, a, "cookie", monkeypatch), CONV_SEND, acc.id)
    assert r.status_code == 502, r.text
    assert r.json()["detail"] == {"code": "platform_error", "message": ig.ERROR_MESSAGES["invalid_token"]}
    await pg_session.refresh(acc)
    assert acc.needs_reconnect is not True and acc.access_token_enc is not None
