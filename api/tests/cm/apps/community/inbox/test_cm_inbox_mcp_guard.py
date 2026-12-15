"""cm.chapote.fr : gardes des actions sur un commentaire demandées au canal mcp (pont du MCP utilisateur,
services/cm_inbox_actions.perform) : déjà répondu, règle de mot-clé qui envoie, étiquette « never », propre commentaire,
une seule tentative, envoi incertain réservé jamais refait, refus de la plateforme qui rend la réservation. Les mêmes
actions en session et par le jeton de service ne changent pas. Vraie base jetable ; plateforme simulée."""
import uuid
from datetime import timedelta

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.i18n import tr
from src.main import app
from src.models.cm import CmComment, CmKeywordRule, InstagramAccount
from src.models.cm_admin import CmFeatureDefault
from src.models.user import User
from src.cm.apps.community.flags import service as cm_flags
from src.cm.apps.community.inbox import service as inbox
from src.cm.apps.community.inbox import actions
from src.services import cm_user_mcp_bridge as bridge
from src.services import instagram_service as ig
from src.cm.core.tenant import Tenant
from src.services.rate_limit import RateLimiter

ACTION = [("POST", "/api/cm/comments/{comment_id}/{action}")]
GUARD_CODES = ("already_replied", "keyword_rule", "reply_blocked_by_flag", "own_comment", "send_uncertain")


@pytest.fixture
def limiter(monkeypatch):
    """Limiteur neuf à chaque test (préfixe propre : Redis partagé ou mémoire du processus)."""
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    return lim


class _Platform:
    """Appels à la plateforme notés ; `error` levée à chaque appel si posée."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.error = None

    async def __call__(self, db, c, acc, kind, text):
        self.calls.append((c.external_id, kind, text))
        if self.error is not None:
            raise self.error


@pytest.fixture
def platform(monkeypatch):
    fake = _Platform()
    monkeypatch.setattr(inbox, "call_platform", fake)
    return fake


@pytest_asyncio.fixture
async def db(pg_session):
    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    try:
        yield pg_session
    finally:
        app.dependency_overrides.pop(get_db, None)


async def _drawer(db, mode="api"):
    u = User(email=f"{uuid.uuid4().hex[:8]}@t.dev", hashed_password="x", is_active=True, email_verified=True, name="a")
    db.add(u)
    await db.flush()
    acc = InstagramAccount(owner_user_id=u.id, mode=mode, username="ghosthands.music")
    if mode == "api":
        acc.ig_user_id = "17841400000000001"
        acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    db.add(acc)
    await db.commit()
    return u, acc


def _c(u, acc, ext, author="lea", **kw):
    return CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id=ext,
                     text=kw.pop("text", "Bravo"), author=author, author_id=kw.pop("author_id", f"id-{author}"),
                     status=kw.pop("status", "new"), published_at=utcnow() - timedelta(minutes=5), media_id="m1", **kw)


async def _add(db, *rows):
    db.add_all(rows)
    await db.commit()
    return rows


async def _flags_on(db):
    await db.execute(delete(CmFeatureDefault).where(CmFeatureDefault.key == "flags"))
    db.add(CmFeatureDefault(key="flags", enabled=True, updated_at=utcnow()))
    await cm_flags.ensure_system_flags(db)
    await db.commit()


async def _mcp(u, c, action, text=None, lang=None) -> dict:
    r = await bridge.call(u, "POST", f"/api/cm/comments/{c.id}/{action}", allow=ACTION, lang=lang,
                          json={"text": text} if text is not None else None)
    return r.data


async def _mcp_refused(u, c, action, text=None, lang=None) -> bridge.BridgeError:
    with pytest.raises(bridge.BridgeError) as e:
        await _mcp(u, c, action, text, lang)
    return e.value


async def _fresh(db, c) -> CmComment:
    return await db.get(CmComment, c.id, populate_existing=True)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_guards_refuse_with_a_stable_code_and_never_call_the_platform(db, limiter, platform):
    await _flags_on(db)
    u, acc = await _drawer(db)
    noted, queued, thread, _reply, sent, keyword, never, own = await _add(
        db, _c(u, acc, "noted", replied_at=utcnow(), reply_text="Merci", status="replied"),
        _c(u, acc, "queued", pending_action={"type": "reply", "text": "Merci", "via": "service"}),
        _c(u, acc, "thread"), _c(u, acc, "thread-r", author="ghosthands.music", parent_external_id="thread"),
        _c(u, acc, "sent", private_replied_at=utcnow()),
        _c(u, acc, "keyword", text="c'est quoi le prix ?"),
        _c(u, acc, "never"),
        _c(u, acc, "own", author="ghosthands.music", author_id=None))
    await _add(db, CmKeywordRule(owner_user_id=u.id, words=["prix"], messages=["Le lien"],
                                 accounts=[f"instagram:{acc.id}"], auto=True))
    await cm_flags.set_flags(db, never, [{"key": "spam"}], source="human", client=None, user_id=u.id)
    await db.commit()
    before = {r.id: (r.status, r.reply_text, r.private_replied_at, r.pending_action, r.agent_action)
              for r in (noted, queued, thread, sent, keyword, never, own)}
    cases = [(noted, "reply", "already_replied"), (queued, "reply", "already_replied"),
             (thread, "reply", "already_replied"), (sent, "private-reply", "already_replied"),
             (keyword, "reply", "keyword_rule"), (keyword, "private-reply", "keyword_rule"),
             (never, "reply", "reply_blocked_by_flag"), (never, "private-reply", "reply_blocked_by_flag"),
             (own, "reply", "own_comment"), (own, "private-reply", "own_comment"), (own, "hide", "own_comment")]
    for c, action, code in cases:
        e = await _mcp_refused(u, c, action, None if action == "hide" else "Merci")
        assert (e.status, e.code, e.message) == (409, code, actions.MCP_REFUSALS[code]), (c.external_id, action)
    e = await _mcp_refused(u, never, "reply", "Merci", lang="en")
    assert e.code == "reply_blocked_by_flag" and e.message.startswith("A label on this comment")
    assert platform.calls == []
    for r in (noted, queued, thread, sent, keyword, never, own):
        r = await _fresh(db, r)
        assert (r.status, r.reply_text, r.private_replied_at, r.pending_action, r.agent_action) == before[r.id]
    # Masquer n'est pas une réponse : « déjà répondu », mot-clé et « never » ne l'empêchent pas.
    for c in (noted, keyword, never):
        assert (await _mcp(u, c, "hide"))["status"] == "hidden"
    assert [call[1] for call in platform.calls] == ["hide"] * 3


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_done_once_then_already_replied_and_noted_at_the_person(db, limiter, platform):
    u, acc = await _drawer(db)
    (x,) = await _add(db, _c(u, acc, "c1"))
    out = await _mcp(u, x, "reply", "  Merci !  ")
    assert (out["status"], out["reply_text"], out["agent"]["action"], out["agent"]["by"]) == \
        ("replied", "Merci !", "replied", actions.mcp_via(u.id))
    e = await _mcp_refused(u, x, "reply", "Encore")
    assert (e.status, e.code) == (409, "already_replied")
    x = await _fresh(db, x)
    assert (x.replied_by_user_id, x.agent_note) == (u.id, None)
    assert platform.calls == [("c1", "reply", "Merci !")]


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("action, kind, error", [
    ("reply", "reply", ig.InstagramError("http_502", "Bad gateway", 502, transient=True)),
    ("private-reply", "private_reply", TimeoutError()),
    ("hide", "hide", ig.InstagramError("network", "Coupure", 0, transient=True)),
])
async def test_uncertain_send_is_reserved_and_never_sent_again(db, limiter, platform, action, kind, error):
    u, acc = await _drawer(db)
    (x,) = await _add(db, _c(u, acc, "c1"))
    platform.error = error
    text = None if kind == "hide" else "Le lien"
    e = await _mcp_refused(u, x, action, text)
    assert (e.status, e.code, e.message) == (502, "send_uncertain", actions.MCP_REFUSALS["send_uncertain"])
    x = await _fresh(db, x)
    assert (x.agent_action, x.agent_processed_by, x.agent_note) == \
        (inbox.AGENT_OF_KIND[kind], actions.mcp_via(u.id), actions.UNCERTAIN)
    assert x.status == "new" and x.reply_text is None and x.private_replied_at is None
    platform.error = None
    e = await _mcp_refused(u, x, action, text)
    assert (e.status, e.code) == (409, "send_uncertain")
    # Une automatisation ne le refait pas non plus.
    assert await actions.auto_guard(db, x, kind) == "send_uncertain"
    assert len(platform.calls) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_platform_refusal_releases_the_reservation(db, limiter, platform):
    u, acc = await _drawer(db)
    (x,) = await _add(db, _c(u, acc, "c1"))
    platform.error = ig.InstagramError("bad_request", "Texte refusé", http_status=400)
    e = await _mcp_refused(u, x, "reply", "Merci")
    assert (e.status, e.code) == (502, "platform_refused") and e.message
    x = await _fresh(db, x)
    assert (x.agent_action, x.agent_processed_by, x.agent_note, x.reply_text) == (None, None, None, None)
    platform.error = None
    assert (await _mcp(u, x, "reply", "Merci"))["status"] == "replied"
    assert len(platform.calls) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_routine_account_is_queued_once(db, limiter, platform):
    u, acc = await _drawer(db, mode="routine")
    (x,) = await _add(db, _c(u, acc, "c1"))
    out = await _mcp(u, x, "reply", "Merci")
    assert out["pending"] == "reply" and out["agent"]["by"] == actions.mcp_via(u.id)
    x = await _fresh(db, x)
    assert (x.pending_action["via"], x.pending_action["by"]) == (actions.mcp_via(u.id), u.id)
    assert (await _mcp_refused(u, x, "reply", "Merci")).code == "already_replied"
    # Routine en échec : la marque de l'assistant est retirée, rien n'a été fait.
    await inbox.cancel_queued(db, x, "Instagram a refusé")
    await db.commit()
    assert (x.pending_action, x.agent_action, x.agent_processed_by) == (None, None, None)
    assert platform.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_queued_reply_is_cancelled_when_the_comment_turns_never(db, limiter, platform):
    await _flags_on(db)
    u, acc = await _drawer(db, mode="routine")
    x, y = await _add(db, _c(u, acc, "c1"), _c(u, acc, "c2", author="tom"))
    await _mcp(u, x, "private-reply", "Le lien")
    await _mcp(u, y, "hide")
    for row in (x, y):
        await cm_flags.set_flags(db, await _fresh(db, row), [{"key": "spam"}], source="human", client=None,
                                 user_id=u.id)
    await db.commit()
    x, y = await _fresh(db, x), await _fresh(db, y)
    assert (x.pending_action, x.action_error, x.agent_action, x.agent_processed_by) == \
        (None, "reply_blocked_by_flag", None, None)
    # Masquer n'est pas une réponse : la demande reste en file.
    assert y.pending_action["type"] == "hide" and y.agent_action == "hidden"
    assert platform.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_session_and_service_token_unchanged(db, limiter, platform, monkeypatch):
    await _flags_on(db)
    u, acc = await _drawer(db)
    noted, never, svc = await _add(db, _c(u, acc, "noted", replied_at=utcnow(), reply_text="Merci", status="replied"),
                                   _c(u, acc, "never"),
                                   _c(u, acc, "svc", replied_at=utcnow(), reply_text="Merci", status="replied"))
    await cm_flags.set_flags(db, never, [{"key": "spam"}], source="human", client=None, user_id=u.id)
    await db.commit()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as h:
        h.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(u.id))
        for c in (noted, never):
            r = await h.post(f"/api/cm/comments/{c.id}/reply", json={"text": "Encore merci"})
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "replied" and r.json()["agent"] is None
    token = f"svc-{uuid.uuid4().hex}"
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", token)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", u.email)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers={"Authorization": f"Bearer {token}"}) as h:
        r = await h.post(f"/api/cm/comments/{svc.id}/reply", json={"text": "Encore"})
        assert r.status_code == 200 and r.json()["agent"]["by"] == inbox.agent_client()
        r = await h.post(f"/api/cm/comments/{never.id}/reply", json={"text": "Encore"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "reply_blocked_by_flag"
    assert [call[0] for call in platform.calls] == ["noted", "never", "svc"]
    assert not set(GUARD_CODES) - set(actions.MCP_REFUSALS)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_fresh_reservation_of_one_agent_blocks_the_other(db, limiter, platform):
    u, acc = await _drawer(db)
    by_mcp, by_chain = await _add(db, _c(u, acc, "mcp"), _c(u, acc, "chain", author="tom"))
    inbox.mark_agent(by_mcp, "replied", by=actions.mcp_via(u.id), note=actions.RESERVED)
    inbox.mark_agent(by_chain, "replied", by="chain:7", note=actions.RESERVED)
    await db.commit()
    got = await actions.auto_perform(db, Tenant(None, u.id, None), await _fresh(db, by_mcp), acc, "reply", "Merci",
                                     rule_id=7)
    assert (got.status, got.reason, got.called) == ("skipped", "already_replied", False)
    e = await _mcp_refused(u, by_chain, "reply", "Merci")
    assert (e.status, e.code, e.message) == (409, "already_replied", actions.MCP_REFUSALS["already_replied"])
    assert platform.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_hiding_an_already_hidden_comment_is_refused(db, limiter, platform):
    u, acc = await _drawer(db)
    hidden, by_agent = await _add(db, _c(u, acc, "hidden", status="hidden"),
                                  _c(u, acc, "agent", author="tom", agent_action="hidden", agent_processed_by="chain:7",
                                     agent_processed_at=utcnow() - timedelta(hours=1)))
    for c in (hidden, by_agent):
        e = await _mcp_refused(u, c, "hide")
        assert (e.status, e.code, e.message) == (409, "already_present", actions.MCP_REFUSALS["already_present"])
    assert platform.calls == []


@pytest.mark.parametrize("platform_name", ["instagram", "youtube", "tiktok", "facebook"])
def test_account_removed_gives_the_same_neutral_refusal_on_every_platform(platform_name):
    c = CmComment(platform=platform_name, account_id=5, external_id="c1")
    removed = actions.AutoResult("skipped", "access_removed")
    e = actions._mcp_error(removed, c, "reply", Tenant(None, 1, None))
    assert (e.status_code, e.detail) == (403, actions.ACCOUNT_GONE)
    assert tr(e.detail, "en").startswith("This account is no longer accessible.")
    viewer = Tenant(None, 1, None)
    viewer.account_roles = {(platform_name, 5): "viewer"}
    e = actions._mcp_error(removed, c, "hide", viewer)
    assert (e.status_code, e.detail) == (403, "Votre niveau sur ce compte (Lecture seule) ne permet pas de modifier "
                                              "le planning.")
