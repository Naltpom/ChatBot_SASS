"""Outils d'écriture Community du MCP utilisateur (cm_user_mcp_community) : chaque action a le même effet que la route
de l'app pour la même personne (commentaire jumeau traité par sa session) ; invité « Lecture seule » refusé ; `flags`
fermée par les réglages mcp de la personne qui appelle → outils d'étiquettes refusés ; son état app ne compte pas (la
porte app est celle du propriétaire du tiroir), ni les réglages MCP du propriétaire ; garde « never » des routines non appliquée (la personne agit) ; consentement lecture seule.
Plateformes simulées, aucun appel réseau.

Vraie base jetable (real_db)."""
import asyncio
import json
import secrets
from typing import Optional

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmComment, CmCommentFlag, CmGroup, CmGroupAccount, CmGroupShare, CmKeywordRule
from src.models.cm_notifications import CmNotification
from src.models.emails import McpAuditLog
from src.models.user import User
from src.services import cm_ai_connections, cm_features, cm_flags, cm_inbox, cm_user_mcp, mcp_oauth, rate_limit
from src.services import cm_user_mcp_community as community
from src.services import instagram_service as ig

from messages_helpers import FakeGraph, ig_account, message

BASE = "https://cm.chapote.fr"
P = "/api/cm/user-mcp"
CLAUDE = "https://claude.ai/api/mcp/auth_callback"
ALL_SCOPES = "content:read content:write community:read community:write"
LIMITERS = ("cm_user_mcp_limiter", "cm_user_mcp_anon_limiter")
FLAG_TOOLS = ("community_set_flags", "community_remove_flag", "community_confirm_flag", "community_flags_batch")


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


ACTIONS = (("community_reply", "reply", "Merci !", "new"),
           ("community_private_reply", "private-reply", "Voici le lien", "new"),
           ("community_hide", "hide", None, "new"),
           ("community_reopen", "reopen", None, "hidden"),
           ("community_ignore", "ignore", None, "new"),
           ("community_mark_contacted", "contacted", None, "new"))


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_comment_actions_match_app(world, env, sent):
    w, toto = world, world["toto"]
    async with http() as c:
        at = await _token(env, toto)
        for name, action, text, start in ACTIONS:
            mine, theirs = await twins(env, w, action.replace("-", ""), start)
            sent.clear()
            out = await ok(c, at, name, comment_id=mine, **({"text": text} if text else {}))
            by_mcp = list(sent)
            sent.clear()
            app_out = await as_app(c, toto, "POST", f"/api/cm/comments/{theirs}/{action}",
                                   params={"org_id": w["drawer"]}, json={"text": text} if text else None)
            assert out["id"] == mine and view(out) == view(app_out), action
            assert by_mcp == sent, action
        reopened = next(r for r in (await env.execute(select(CmComment).where(CmComment.external_id == "reopen-0")))
                        .scalars())
        await env.refresh(reopened)
        assert reopened.status == "new"

        mine, theirs = await twins(env, w, "lu")
        assert (await ok(c, at, "community_mark_read", comment_ids=[mine])) == {"count": 1}
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/comments/read", params={"scope": "all"},
                               json={"ids": [theirs]})
        assert app_out == {"count": 1}
        rows = (await env.execute(select(CmComment.status).where(CmComment.id.in_([mine, theirs])))).scalars().all()
        assert rows == ["ignored", "ignored"]

    logged = (await env.execute(select(McpAuditLog).where(McpAuditLog.app == "cm", McpAuditLog.tool == "community_reply")
                                )).scalars().one()
    first = (await env.execute(select(CmComment.id).where(CmComment.external_id == "reply-0"))).scalar_one()
    assert logged.status == "ok" and logged.object_ref == f"comment:{first}" and logged.user_id == toto.id


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_viewer_is_refused_with_the_app_message(world, env, sent):
    w, vivi = world, world["vivi"]
    cid, = await twins(env, w, "vue", n=1)
    async with http() as c:
        at = await _token(env, vivi)
        done, text = await tool(c, at, "community_reply", comment_id=cid, text="Coucou")
        app_err = await as_app(c, vivi, "POST", f"/api/cm/comments/{cid}/reply", expect=403,
                               params={"org_id": w["drawer"]}, json={"text": "Coucou"})
        assert not done and text.endswith(app_err["detail"]) and "Lecture seule" in text
        done, text = await tool(c, at, "community_set_flags", comment_id=cid, flags=[{"key": "fan_club"}])
        assert not done and "Lecture seule" in text
    assert sent == []
    row = await env.get(CmComment, cid)
    await env.refresh(row)
    assert row.status == "new" and row.reply_text is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_flag_tools_match_app_and_pose_as_a_person(world, env):
    w, toto = world, world["toto"]
    a, b, c_ai, d_ai, e, f = await twins(env, w, "flag", n=6)
    for cid in (c_ai, d_ai):
        await cm_flags.set_flags(env, await env.get(CmComment, cid), [{"key": "fan_club", "confidence": 0.8}],
                                 source="ai", client="routine", user_id=None)
    await env.commit()
    async with http() as c:
        at = await _token(env, toto)
        out = await ok(c, at, "community_set_flags", comment_id=a, flags=[{"key": "fan_club"}])
        app_out = await as_app(c, toto, "POST", f"/api/cm/inbox/comments/{b}/flags",
                               json={"flags": [{"key": "fan_club"}]})
        assert view(out) == view(app_out) and view(out)["flags"] == [("fan_club", "human", True)]

        out = await ok(c, at, "community_remove_flag", comment_id=a, key="fan_club")
        app_out = await as_app(c, toto, "DELETE", f"/api/cm/inbox/comments/{b}/flags/fan_club")
        assert view(out) == view(app_out) and out["flags"] == []

        out = await ok(c, at, "community_confirm_flag", comment_id=c_ai, key="fan_club")
        app_out = await as_app(c, toto, "POST", f"/api/cm/inbox/comments/{d_ai}/flags/fan_club/confirm")
        assert view(out) == view(app_out) and view(out)["flags"] == [("fan_club", "ai", True)]

        out = await ok(c, at, "community_flags_batch", items=[{"comment_id": e, "flags": [{"key": "fan_club"}]},
                                                              {"comment_id": 99_999_999}])
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/comments/flags/batch",
                               json={"items": [{"id": f, "flags": [{"key": "fan_club"}]}]})
        assert [(r["comment_id"], r["ok"], r["error"]) for r in out["results"]] == [(e, True, None),
                                                                                     (99_999_999, False, "not_found")]
        assert [(x["key"], x["source"]) for x in out["results"][0]["flags"]] \
            == [(x["key"], x["source"]) for x in app_out[0]["flags"]] == [("fan_club", "human")]
    sources = (await env.execute(select(CmCommentFlag.source).where(CmCommentFlag.comment_id == e))).scalars().all()
    assert sources == ["human"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_flags_closed_to_the_caller_on_mcp_refuse_flag_tools(world, env, sent):
    w, toto = world, world["toto"]
    cid, other = await twins(env, w, "porte")
    await cm_features.set_user(env, toto.id, "flags", False, channel=cm_features.MCP)
    async with http() as c:
        at = await _token(env, toto)
        calls = {"community_set_flags": {"comment_id": cid, "flags": [{"key": "fan_club"}]},
                 "community_remove_flag": {"comment_id": cid, "key": "fan_club"},
                 "community_confirm_flag": {"comment_id": cid, "key": "fan_club"},
                 "community_flags_batch": {"items": [{"comment_id": cid, "flags": [{"key": "fan_club"}]}]}}
        assert set(calls) == set(FLAG_TOOLS)
        for name, args in calls.items():
            done, text = await tool(c, at, name, **args)
            assert not done and text.endswith(community.FLAGS_OFF_MCP), name
        assert (await ok(c, at, "community_reply", comment_id=cid, text="Merci"))["status"] == "replied"
        app_out = await as_app(c, toto, "POST", f"/api/cm/inbox/comments/{other}/flags",
                               json={"flags": [{"key": "fan_club"}]})
        assert [f["key"] for f in app_out["flags"]] == ["fan_club"]
    assert (await env.execute(select(CmCommentFlag).where(CmCommentFlag.comment_id == cid))).first() is None
    rows = (await env.execute(select(McpAuditLog.tool, McpAuditLog.status, McpAuditLog.error_code)
                              .where(McpAuditLog.app == "cm", McpAuditLog.tool.in_(FLAG_TOOLS)))).all()
    assert sorted(rows) == sorted((n, "denied", "feature_off") for n in FLAG_TOOLS)


async def _all_flag_tools(c, at: str, env, w) -> None:
    """Les quatre outils d'étiquettes réussissent sur des commentaires du tiroir de titi."""
    cid, ai = await twins(env, w, "outils")
    await cm_flags.set_flags(env, await env.get(CmComment, ai), [{"key": "fan_club", "confidence": 0.8}],
                             source="ai", client="routine", user_id=None)
    await env.commit()
    assert [f["key"] for f in (await ok(c, at, "community_set_flags", comment_id=cid,
                                        flags=[{"key": "fan_club"}]))["flags"]] == ["fan_club"]
    assert (await ok(c, at, "community_remove_flag", comment_id=cid, key="fan_club"))["flags"] == []
    assert view(await ok(c, at, "community_confirm_flag", comment_id=ai, key="fan_club"))["flags"] \
        == [("fan_club", "ai", True)]
    out = await ok(c, at, "community_flags_batch", items=[{"comment_id": cid, "flags": [{"key": "fan_club"}]}])
    assert [(r["comment_id"], r["ok"]) for r in out["results"]] == [(cid, True)]


async def _all_flag_tools_refused(c, at: str, cid: int) -> None:
    calls = {"community_set_flags": {"comment_id": cid, "flags": [{"key": "fan_club"}]},
             "community_remove_flag": {"comment_id": cid, "key": "fan_club"},
             "community_confirm_flag": {"comment_id": cid, "key": "fan_club"},
             "community_flags_batch": {"items": [{"comment_id": cid, "flags": [{"key": "fan_club"}]}]}}
    assert set(calls) == set(FLAG_TOOLS)
    for name, args in calls.items():
        done, text = await tool(c, at, name, **args)
        assert not done and text.endswith(community.FLAGS_OFF_MCP), name


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_guest_flags_closed_in_app_still_uses_the_owner_gate(world, env):
    """toto : étiquettes fermées dans l'app, aucun réglage mcp ; chez titi (ouvertes), les outils d'étiquettes passent."""
    w, toto = world, world["toto"]
    await cm_features.set_user(env, toto.id, "flags", False)
    assert not await cm_features.has(env, toto, "flags", channel=cm_features.APP)
    async with http() as c:
        await _all_flag_tools(c, await _token(env, toto), env, w)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_flags_closed_by_the_global_mcp_setting_refuse_flag_tools(world, env, sent):
    w, toto = world, world["toto"]
    cid, = await twins(env, w, "global", n=1)
    await cm_features.set_default(env, "flags", False, None, channel=cm_features.MCP)
    async with http() as c:
        await _all_flag_tools_refused(c, await _token(env, toto), cid)
    assert (await env.execute(select(CmCommentFlag).where(CmCommentFlag.comment_id == cid))).first() is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_owner_mcp_settings_do_not_close_the_guest(world, env):
    """titi : étiquettes fermées pour ses propres assistants IA, ouvertes dans l'app ; toto chez titi garde les siennes."""
    w, toto = world, world["toto"]
    cid, = await twins(env, w, "chez", n=1)
    await cm_features.set_user(env, w["titi"].id, "flags", False, channel=cm_features.MCP)
    assert await cm_features.has(env, w["titi"], "flags", channel=cm_features.APP)
    async with http() as c:
        at = await _token(env, toto)
        out = await ok(c, at, "community_set_flags", comment_id=cid, flags=[{"key": "fan_club"}])
        assert [f["key"] for f in out["flags"]] == ["fan_club"]
        listed = await ok(c, at, "community_list_flags", account=w["account"])
        assert "fan_club" in {f["key"] for f in listed["flags"]}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_never_flag_does_not_block_the_person(world, env, sent):
    """La garde « never » vise les routines ; le MCP agit comme la personne, qui peut répondre dans l'app."""
    w, toto = world, world["toto"]
    mine, theirs = await twins(env, w, "jamais")
    async with http() as c:
        await as_app(c, w["titi"], "POST", "/api/cm/flags", expect=201,
                     json={"label": "Ne pas répondre", "reply_mode": "never"})
        at = await _token(env, toto)
        for cid in (mine, theirs):
            await as_app(c, toto, "POST", f"/api/cm/inbox/comments/{cid}/flags",
                         json={"flags": [{"key": "ne_pas_repondre"}]})
        out = await ok(c, at, "community_reply", comment_id=mine, text="Merci")
        app_out = await as_app(c, toto, "POST", f"/api/cm/comments/{theirs}/reply", params={"org_id": w["drawer"]},
                               json={"text": "Merci"})
        assert out["reply_mode"] == "never" and view(out) == view(app_out) and out["status"] == "replied"
    assert sent == [("reply", "Merci"), ("reply", "Merci")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_keyword_rules_in_the_drawer_of_their_accounts(world, env):
    w, toto = world, world["toto"]
    async with http() as c:
        at = await _token(env, toto)
        rule = await ok(c, at, "community_create_keyword_rule", words=["sheet"], messages=["Voici {pseudo}"],
                        accounts=[w["account"]])
        assert rule["owner"] == "titi" and rule["mine"] is False and rule["can_edit"] is True
        app_rules = await as_app(c, toto, "GET", "/api/cm/inbox/keyword-rules", params={"org_id": w["drawer"]})
        assert [{k: v for k, v in rule.items() if k not in ("owner", "mine")}] == app_rules

        by_group = await ok(c, at, "community_create_keyword_rule", words=["merci"], messages=["Avec plaisir"],
                            groups=[w["group"].id])
        row = await env.get(CmKeywordRule, by_group["id"])
        assert row.owner_user_id == w["titi"].id and row.groups == [w["group"].id]

        updated = await ok(c, at, "community_update_keyword_rule", rule_id=rule["id"], auto=True, match="exact")
        app_rule = next(r for r in await as_app(c, toto, "GET", "/api/cm/inbox/keyword-rules",
                                                params={"org_id": w["drawer"]}) if r["id"] == rule["id"])
        assert updated["auto"] is app_rule["auto"] is True and app_rule["match"] == "exact"

        assert await ok(c, at, "community_delete_keyword_rule", rule_id=rule["id"]) == {"ok": True}
        assert [r["id"] for r in await as_app(c, toto, "GET", "/api/cm/inbox/keyword-rules",
                                              params={"org_id": w["drawer"]})] == [by_group["id"]]
        done, text = await tool(c, at, "community_delete_keyword_rule", rule_id=rule["id"])
        assert not done and "introuvable" in text

        listed = {t["name"]: t for t in (await rpc(c, at, "tools/list")).json()["result"]["tools"]}
        for name in ("community_hide", "community_delete_keyword_rule"):
            assert listed[name]["annotations"]["destructiveHint"] is True
            assert listed[name]["annotations"]["readOnlyHint"] is False
        assert listed["community_reply"]["annotations"]["destructiveHint"] is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_messages_call_comment_seen_and_sync(world, env, monkeypatch):
    w, toto = world, world["toto"]
    graph = FakeGraph.install(monkeypatch)
    graph.conversations["555"] = {"id": "conv-1", "messages": [message("m1", "555", 30, "SHEET")]}

    async def conversation_messages(token, conversation_id, limit=30):
        return [message("m1", "555", 30, "SHEET")]
    monkeypatch.setattr(ig, "conversation_messages", conversation_messages)
    synced: list = []

    async def sync_account(db, platform, acc, force=False, *, gaps=False, deadline=None):
        synced.append((platform, acc.id))
        return 2
    monkeypatch.setattr(cm_inbox, "sync_account", sync_account)
    account, query = w["account"], {"platform": "instagram", "account_id": w["insta"].id, "org_id": w["drawer"]}
    async with http() as c:
        at = await _token(env, toto)
        out = await ok(c, at, "community_send_dm", account=account, recipient_id="555", text="Voici")
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/dm/send", params=query,
                               json={"recipient_id": "555", "text": "Voici"})
        assert out == app_out == {"message_id": "mid.42"}

        out = await ok(c, at, "community_send_message", account=account, conversation_id="conv-1",
                       recipient_id="555", text="Salut")
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/conversations/conv-1/send", params=query,
                               json={"recipient_id": "555", "text": "Salut"})
        assert out == app_out == {"ok": True, "message_id": "mid.42"}
        assert [m["message"] for m in graph.sent()] == [{"text": "Voici"}] * 2 + [{"text": "Salut"}] * 2

        out = await ok(c, at, "community_comment_media", account=account, media_id="m1", text="Écrivez SHEET")
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/media/comment", params=query,
                               json={"media_id": "m1", "text": "Écrivez SHEET"})
        assert out == app_out and out["id"] == "cta-1"

        env.add_all([CmNotification(user_id=toto.id, kind="messages", title="Message", data={"account_id": aid})
                     for aid in (w["insta"].id, w["insta"].id + 1)])
        await env.commit()
        assert await ok(c, at, "community_messages_seen", account=account) == {"ok": True}
        rows = (await env.execute(select(CmNotification.data, CmNotification.read_at)
                                  .where(CmNotification.user_id == toto.id))).all()
        assert sorted((d["account_id"], at_ is not None) for d, at_ in rows) == [(w["insta"].id, True),
                                                                                  (w["insta"].id + 1, False)]

        out = await ok(c, at, "community_sync")
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/sync", params={"org_id": w["drawer"]})
        assert out == app_out == {"comments": 2, "notices": [], "errors": []}
        assert synced == [("instagram", w["insta"].id)] * 2
    logged = (await env.execute(select(McpAuditLog.object_ref).where(McpAuditLog.tool == "community_send_dm"))).scalar()
    assert logged == f"account:{account}"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_read_only_consent_hides_and_refuses_writes(world, env, sent):
    w, toto = world, world["toto"]
    cid, = await twins(env, w, "lecture", n=1)
    writes = {n for n, s in cm_user_mcp.TOOLS.items() if s.app == "community" and s.level == "write"}
    assert {"community_reply", "community_set_flags", "community_create_keyword_rule"} <= writes
    async with http() as c:
        at = await _token(env, toto, "content:read community:read")
        names = {t["name"] for t in (await rpc(c, at, "tools/list")).json()["result"]["tools"]}
        assert "community_list_comments" in names and not names & writes
        done, text = await tool(c, at, "community_reply", comment_id=cid, text="Merci")
        assert not done and "lecture seule" in text
    assert sent == []
    row = await env.get(CmComment, cid)
    await env.refresh(row)
    assert row.status == "new"
