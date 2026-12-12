"""Outils de lecture du MCP utilisateur (cm_user_mcp_read_content, cm_user_mcp_read_community) : chaque outil rend les
éléments de sa route de l'app pour la même personne et les mêmes filtres ; comptes partagés vus par l'invité (dont le
propriétaire n'a pas le MCP) ; app Community fermée au canal mcp ; consentement Content seul ; aucun champ d'identifiant
de personne ou d'espace dans les schémas ; journal ; nature fermée au canal mcp absente des natures permises.

Vraie base jetable (real_db)."""
import asyncio
import json
import secrets
from datetime import timedelta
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
from src.models.cm import (POST_KIND_TEXT, POST_READY, T_DRAFT, T_SCHEDULED, CmAsset, CmComment, CmGroup,
                           CmGroupAccount, CmGroupShare, CmKeywordRule, CmPost, CmSource, CmTarget, CmVideo,
                           ThreadsAccount)
from src.models.emails import McpAuditLog
from src.models.user import User
from src.services import cm_ai_connections, cm_features, cm_user_mcp, mcp_oauth, rate_limit
from src.services import instagram_service as ig
from src.services import threads_service as th
from src.services.crypto import encrypt_secret

from messages_helpers import ig_account

BASE = "https://cm.chapote.fr"
P = "/api/cm/user-mcp"
CLAUDE = "https://claude.ai/api/mcp/auth_callback"
ALL_SCOPES = "content:read content:write community:read community:write"
LIMITERS = ("cm_user_mcp_limiter", "cm_user_mcp_anon_limiter")
FORBIDDEN_FIELDS = {"user_id", "org_id", "owner", "space"}


@pytest_asyncio.fixture
async def env(pg_engine, pg_session, monkeypatch):
    await cm_ai_connections.set_global(pg_session, True, None, None)
    monkeypatch.setattr(settings, "CM_URL", BASE)
    monkeypatch.setattr(cm_user_mcp, "SessionFactory",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    for name in LIMITERS:
        async def ok(key, _name=name):
            return True
        monkeypatch.setattr(getattr(rate_limit, name), "check", ok)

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
    """Jeton d'accès comme au bout du consentement (inscription, code PKCE, échange)."""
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


async def tool_names(c, token: str) -> set[str]:
    r = await rpc(c, token, "tools/list")
    assert r.status_code == 200, r.text
    return {t["name"] for t in r.json()["result"]["tools"]}


async def route(c, user: User, path: str, **query):
    c.cookies.clear()
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    r = await c.get(path, params=query)
    c.cookies.clear()
    assert r.status_code == 200, (path, r.text)
    return r


def ids(rows) -> list:
    return [r["id"] for r in rows]


@pytest_asyncio.fixture
async def world(env):
    """titi (sans MCP) : un compte Instagram dans le groupe « Musique », partagé avec toto (« Peut publier ») et vivi
    (« Lecture seule ») ; un compte Threads hors partage. toto : son propre compte Threads. Publications, brouillon,
    vidéos, commentaires, bibliothèque, règles de mots-clés dans les deux tiroirs."""
    db = env
    titi = await _user(db, "titi@t.dev", mcp=False)
    toto = await _user(db, "toto@t.dev")
    vivi = await _user(db, "vivi@t.dev")
    for u in (titi, toto):
        await cm_features.set_user(db, u.id, "flags", True)
    insta = await ig_account(db, titi)
    hidden = ThreadsAccount(owner_user_id=titi.id, threads_user_id="th-titi", username="titi.threads", name="Titi",
                            scopes=th.SCOPES, access_token_enc=encrypt_secret("t1"),
                            access_token_expires_at=utcnow() + timedelta(days=50))
    mine = ThreadsAccount(owner_user_id=toto.id, threads_user_id="th-toto", username="toto.threads", name="Toto",
                          scopes=th.SCOPES, access_token_enc=encrypt_secret("t2"),
                          access_token_expires_at=utcnow() + timedelta(days=50))
    db.add_all([hidden, mine])
    await db.flush()
    group = CmGroup(owner_user_id=titi.id, name="Musique", color="blue")
    db.add(group)
    await db.flush()
    db.add(CmGroupAccount(group_id=group.id, platform="instagram", account_id=insta.id))
    db.add_all([CmGroupShare(group_id=group.id, email=toto.email, user_id=toto.id, role="editor", status="accepted"),
                CmGroupShare(group_id=group.id, email=vivi.email, user_id=vivi.id, role="viewer", status="accepted")])
    now = utcnow()
    posts = {}
    for key, owner, platform, acc, status, draft in (
            ("titi_ig", titi, "instagram", insta, T_SCHEDULED, False),
            ("titi_hidden", titi, "threads", hidden, T_SCHEDULED, False),
            ("toto", toto, "threads", mine, T_SCHEDULED, False),
            ("draft", titi, "instagram", insta, T_DRAFT, True)):
        p = CmPost(owner_user_id=owner.id, user_id=owner.id, title=f"Annonce {key}", caption="Concert samedi " * 60,
                   video_size=0, kind=POST_KIND_TEXT, status=POST_READY, draft_at=now if draft else None)
        db.add(p)
        await db.flush()
        db.add(CmTarget(post_id=p.id, platform=platform, account_id=acc.id, scheduled_at=now + timedelta(days=1),
                        status=status, options={}))
        posts[key] = p
    videos = [CmVideo(platform="instagram", account_id=insta.id, external_id="m1", title="Clair de lune",
                      published_at=now - timedelta(days=2), views=100, likes=10),
              CmVideo(platform="threads", account_id=mine.id, external_id="m2", title="Gymnopédie",
                      published_at=now - timedelta(days=3), views=40, likes=4),
              CmVideo(platform="threads", account_id=hidden.id, external_id="m3", title="Privé",
                      published_at=now - timedelta(days=3), views=1)]
    db.add_all(videos)
    comments = [CmComment(owner_user_id=titi.id, platform="instagram", account_id=insta.id, external_id="c1",
                          media_id="m1", author="fan", text="Bravo", status="new",
                          published_at=now - timedelta(hours=5)),
                CmComment(owner_user_id=titi.id, platform="instagram", account_id=insta.id, external_id="c2",
                          parent_external_id="c1", media_id="m1", author="titi", text="Merci", status="new",
                          published_at=now - timedelta(hours=4)),
                CmComment(owner_user_id=titi.id, platform="threads", account_id=hidden.id, external_id="c3",
                          author="x", text="Hors partage", status="new", published_at=now - timedelta(hours=3))]
    db.add_all(comments)
    shared_src = CmSource(owner_user_id=titi.id, folder_id="f-titi", name="Vidéos de titi", group_id=group.id)
    private_src = CmSource(owner_user_id=titi.id, folder_id="f-prive", name="Privé")
    toto_src = CmSource(owner_user_id=toto.id, folder_id="f-toto", name="Vidéos de toto")
    db.add_all([shared_src, private_src, toto_src])
    await db.flush()
    assets = {}
    for key, src, n in (("titi", shared_src, 2), ("private", private_src, 1), ("toto", toto_src, 2)):
        for i in range(n):
            a = CmAsset(source_id=src.id, file_id=f"{key}-{i}", name=f"{key}-{i}.mp4", caption="Légende " * 100,
                        drive_created_at=now - timedelta(days=i))
            db.add(a)
            await db.flush()
            assets.setdefault(key, []).append(a)
    db.add_all([CmKeywordRule(owner_user_id=titi.id, words=["sheet"], messages=["Voici"],
                              accounts=[f"instagram:{insta.id}"], auto=False),
                CmKeywordRule(owner_user_id=toto.id, words=["merci"], messages=["Avec plaisir"],
                              accounts=[], auto=False)])
    await db.commit()
    return {"titi": titi, "toto": toto, "vivi": vivi, "insta": insta, "hidden": hidden, "mine": mine,
            "group": group, "posts": posts, "videos": videos, "comments": comments, "assets": assets}


def test_schemas_never_carry_identity_fields():
    def names(schema) -> set:
        found = set()
        if isinstance(schema, dict):
            found |= set((schema.get("properties") or {}).keys())
            for v in schema.values():
                found |= names(v)
        elif isinstance(schema, list):
            for v in schema:
                found |= names(v)
        return found

    tools = cm_user_mcp.mcp._tool_manager.list_tools()
    assert {"content_list_accounts", "community_list_comments", "content_post_kinds"} <= {t.name for t in tools}
    for t in tools:
        assert not names(t.parameters) & FORBIDDEN_FIELDS, t.name
        spec = cm_user_mcp.TOOLS[t.name]
        if spec.app is not None:
            assert t.name.startswith(f"{spec.app}_") and len(t.name) <= cm_user_mcp.TOOL_NAME_MAX


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_guest_sees_shared_accounts_of_owner_without_mcp(world, env):
    w = world
    async with http() as c:
        for who, role in (("toto", "editor"), ("vivi", "viewer")):
            at = await _token(env, w[who])
            data = await ok(c, at, "content_list_accounts")
            by_key = {a["account"]: a for a in data["accounts"]}
            shared = by_key[f"instagram:{w['insta'].id}"]
            assert shared["name"] == "@ghosthands.music" and shared["platform"] == "instagram"
            assert shared["status"] == "connected" and shared["role"] == role and shared["owner"] == "titi"
            assert shared["mine"] is False
            assert f"threads:{w['hidden'].id}" not in by_key
            app_rows = (await route(c, w[who], "/api/cm/accounts", scope="all")).json()
            assert list(by_key) == [f"{a['platform']}:{a['id']}" for a in app_rows]
        at = await _token(env, w["toto"])
        mine = {a["account"]: a for a in (await ok(c, at, "content_list_accounts"))["accounts"]}
        assert mine[f"threads:{w['mine'].id}"]["role"] == "admin" and mine[f"threads:{w['mine'].id}"]["mine"]
        one = await ok(c, at, "content_list_accounts", account=f"instagram:{w['insta'].id}")
        assert [a["account"] for a in one["accounts"]] == [f"instagram:{w['insta'].id}"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_content_tools_match_their_routes(world, env):
    w, toto = world, world["toto"]
    titi_drawer = -w["titi"].id
    async with http() as c:
        at = await _token(env, toto)

        groups = await ok(c, at, "content_list_groups")
        assert ids(groups["groups"]) == ids((await route(c, toto, "/api/cm/groups", scope="all")).json())
        assert groups["groups"][0]["accounts"] == [f"instagram:{w['insta'].id}"]

        cal = await ok(c, at, "content_calendar")
        app_cal = (await route(c, toto, "/api/cm/calendar", scope="all")).json()
        assert [(i["kind"], i["id"]) for i in cal["items"]] == [(i["kind"], i["id"]) for i in app_cal["items"]]
        assert len(cal["days"]) == len(app_cal["days"])

        posts = await ok(c, at, "content_list_posts")
        app_posts = (await route(c, toto, "/api/cm/posts", scope="all")).json()
        assert ids(posts["posts"]) == ids(app_posts)
        assert set(ids(posts["posts"])) == {w["posts"]["titi_ig"].id, w["posts"]["toto"].id}
        assert len(posts["posts"][0]["caption"]) < len(app_posts[0]["caption"])
        page1 = await ok(c, at, "content_list_posts", limit=1)
        page2 = await ok(c, at, "content_list_posts", limit=1, cursor=page1["next_cursor"])
        assert ids(page1["posts"]) + ids(page2["posts"]) == ids(app_posts)

        pid = w["posts"]["titi_ig"].id
        one = await ok(c, at, "content_get_post", post_id=pid)
        app_one = (await route(c, toto, f"/api/cm/posts/{pid}")).json()
        assert one["caption"] == app_one["caption"] and ids(one["targets"]) == ids(app_one["targets"])
        assert one["hidden_targets"] == app_one["hidden_targets"]
        done, text = await tool(c, at, "content_get_post", post_id=w["posts"]["titi_hidden"].id)
        assert not done and "introuvable" in text

        drafts = await ok(c, at, "content_list_drafts")
        assert ids(drafts["drafts"]) == ids((await route(c, toto, "/api/cm/drafts", scope="all")).json()["items"])
        assert ids(drafts["drafts"]) == [w["posts"]["draft"].id]

        assets = await ok(c, at, "content_list_assets")
        app_assets = (await route(c, toto, "/api/cm/assets")).json() \
            + (await route(c, toto, "/api/cm/assets", org_id=titi_drawer)).json()
        assert ids(assets["assets"]) == ids(app_assets)
        assert {a.id for a in w["assets"]["private"]}.isdisjoint(ids(assets["assets"]))
        seen, cursor = [], None
        while True:
            page = await ok(c, at, "content_list_assets", limit=1, **({"cursor": cursor} if cursor else {}))
            seen += ids(page["assets"])
            cursor = page["next_cursor"]
            if not cursor:
                break
        assert seen == ids(app_assets)
        theirs = w["assets"]["titi"][0].id
        asset = await ok(c, at, "content_get_asset", asset_id=theirs)
        app_asset = (await route(c, toto, f"/api/cm/assets/{theirs}", org_id=titi_drawer)).json()
        assert asset["caption"] == app_asset["caption"] and asset["owner"] == "titi" and asset["mine"] is False
        done, _ = await tool(c, at, "content_get_asset", asset_id=w["assets"]["private"][0].id)
        assert not done

        stats = await ok(c, at, "content_stats")
        app_stats = (await route(c, toto, "/api/cm/stats", scope="all")).json()
        app_keys = [f"{a['platform']}:{a['id']}" for a in app_stats["accounts"]]
        assert [a["account"] for a in stats["accounts"]] == app_keys
        assert stats["totals"]["views"] == app_stats["totals"]["views"] == 140

        overview = await ok(c, at, "content_overview")
        app_overview = (await route(c, toto, "/api/cm/overview", scope="all")).json()
        assert overview["totals"] == app_overview["totals"]
        assert ids(overview["top_videos"]) == ids(app_overview["top_videos"])

        videos = await ok(c, at, "content_list_videos")
        app_videos = (await route(c, toto, "/api/cm/videos", scope="all")).json()
        assert ids(videos["videos"]) == ids(app_videos) and len(app_videos) == 2
        vid = w["videos"][0].id
        sheet = await ok(c, at, "content_video_sheet", video_id=vid)
        app_sheet = (await route(c, toto, f"/api/cm/videos/{vid}/sheet", scope="all")).json()
        assert ids(sheet["videos"]) == ids(app_sheet["videos"]) and sheet["totals"] == app_sheet["totals"]
        filtered = await ok(c, at, "content_list_videos", account=f"threads:{w['mine'].id}")
        assert ids(filtered["videos"]) == ids((await route(c, toto, "/api/cm/videos",
                                                           scope=f"acc:threads:{w['mine'].id}")).json())


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_community_tools_match_their_routes(world, env, monkeypatch):
    w, toto = world, world["toto"]
    titi_drawer = -w["titi"].id
    convs = [{"id": "conv-1", "updated_time": "2026-12-01T10:00:00+0000",
              "participants": {"data": [{"id": "555", "username": "fan"}, {"id": w["insta"].ig_user_id}]},
              "messages": {"data": [{"id": "mid.1", "message": "Salut", "from": {"id": "555"}}]}}]

    async def conversations(token, me, limit=25):
        return convs

    async def conversation_messages(token, conversation_id, limit=30):
        assert conversation_id == "conv-1"
        return [{"id": "mid.1", "message": "Salut", "from": {"id": "555", "username": "fan"},
                 "created_time": "2026-12-01T10:00:00+0000"}]
    monkeypatch.setattr(ig, "conversations", conversations)
    monkeypatch.setattr(ig, "conversation_messages", conversation_messages)
    async with http() as c:
        at = await _token(env, toto)

        inbox = await ok(c, at, "community_list_accounts")
        app_inbox = (await route(c, toto, "/api/cm/inbox/accounts", scope="all")).json()
        assert [a["account"] for a in inbox["accounts"]] == [f"{a['platform']}:{a['id']}" for a in app_inbox]

        comments = await ok(c, at, "community_list_comments")
        app_comments = (await route(c, toto, "/api/cm/inbox/comments", scope="all")).json()
        assert ids(comments["comments"]) == ids(app_comments)
        assert set(ids(comments["comments"])) == {w["comments"][0].id, w["comments"][1].id}
        by_video = await ok(c, at, "community_list_comments", video_id=w["videos"][0].id, limit=1)
        assert by_video["next_cursor"] and len(by_video["comments"]) == 1

        cid = w["comments"][0].id
        thread = await ok(c, at, "community_comment_thread", comment_id=cid)
        app_thread = (await route(c, toto, f"/api/cm/inbox/comments/{cid}/thread", org_id=titi_drawer)).json()
        assert ids(thread["comments"]) == ids(app_thread) == [w["comments"][0].id, w["comments"][1].id]
        done, text = await tool(c, at, "community_comment_thread", comment_id=w["comments"][2].id)
        assert not done and "introuvable" in text

        account = f"instagram:{w['insta'].id}"
        listed = await ok(c, at, "community_list_conversations", account=account)
        app_listed = (await route(c, toto, "/api/cm/inbox/conversations", account_id=w["insta"].id,
                                  platform="instagram", org_id=titi_drawer)).json()
        assert listed["conversations"] == app_listed
        msgs = await ok(c, at, "community_get_conversation", account=account, conversation_id="conv-1")
        app_msgs = (await route(c, toto, "/api/cm/inbox/conversations/conv-1", account_id=w["insta"].id,
                                platform="instagram", org_id=titi_drawer)).json()
        assert msgs["messages"] == app_msgs["messages"] and msgs["can_write"] == app_msgs["can_write"]
        done, _ = await tool(c, at, "community_list_conversations", account=f"instagram:{w['insta'].id + 99}")
        assert not done

        flags = await ok(c, at, "community_list_flags")
        app_flags = (await route(c, toto, "/api/cm/flags")).json() \
            + (await route(c, toto, "/api/cm/flags", org_id=titi_drawer)).json()
        assert sorted({f["key"] for f in flags["flags"]}) == sorted({f["key"] for f in app_flags})
        assert len(flags["flags"]) == len({f["key"] for f in flags["flags"]})
        scoped = await ok(c, at, "community_list_flags", account=account)
        app_scoped = (await route(c, toto, "/api/cm/flags", org_id=titi_drawer, account=account)).json()
        assert ids(scoped["flags"]) == ids(app_scoped)

        rules = await ok(c, at, "community_list_keyword_rules")
        app_rules = (await route(c, toto, "/api/cm/inbox/keyword-rules")).json() \
            + (await route(c, toto, "/api/cm/inbox/keyword-rules", org_id=titi_drawer)).json()
        assert ids(rules["rules"]) == ids(app_rules) and len(app_rules) == 2
        assert [(r["owner"], r["mine"]) for r in rules["rules"]] == [("toto", True), ("titi", False)]
        app_targets = [{**(await route(c, toto, "/api/cm/inbox/keyword-targets")).json(), "owner": "toto", "mine": True},
                       {**(await route(c, toto, "/api/cm/inbox/keyword-targets", org_id=titi_drawer)).json(),
                        "owner": "titi", "mine": False}]
        assert rules["targets"] == app_targets
        mine = rules["targets"][0]
        assert f"threads:{w['mine'].id}" in mine["accounts"]
        assert mine["platforms"]["threads"] == {"triggers": ["comment"], "replies": {"comment": ["public"]}}
        assert mine["platforms"]["instagram"]["triggers"] == ["comment", "dm"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_kinds_hide_kinds_closed_to_mcp(world, env):
    toto = world["toto"]
    async with http() as c:
        at = await _token(env, toto)
        app_kinds = (await route(c, toto, "/api/cm/config")).json()["post_kinds"]
        kinds = (await ok(c, at, "content_post_kinds"))["kinds"]
        assert set(kinds) == {k for k, v in app_kinds.items() if v} and "story" in kinds

        await cm_features.set_user(env, toto.id, "kind_story", False, channel=cm_features.MCP)
        await cm_features.set_user(env, toto.id, "platform_threads", False, channel=cm_features.MCP)
        data = await ok(c, at, "content_post_kinds")
        assert "story" not in data["kinds"] and data["platforms"]["threads"] is False
        assert all("threads" not in nets for nets in data["kinds"].values())
        app_kinds = (await route(c, toto, "/api/cm/config")).json()["post_kinds"]
        assert app_kinds["story"] and any("threads" in nets for nets in app_kinds.values())


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_community_closed_on_mcp_channel_and_content_only_consent(world, env):
    toto = world["toto"]
    async with http() as c:
        at = await _token(env, toto)
        names = await tool_names(c, at)
        assert {"content_list_accounts", "community_list_comments", "community_list_flags"} <= names

        await cm_features.set_user(env, toto.id, "app_community", False, channel=cm_features.MCP)
        names = await tool_names(c, at)
        assert not {n for n in names if n.startswith("community_")}
        assert "content_list_posts" in names
        done, text = await tool(c, at, "community_list_comments")
        assert not done and "pas ouverte aux assistants IA" in text
        assert (await tool(c, at, "content_list_posts"))[0]
        await cm_features.set_user(env, toto.id, "app_community", None, channel=cm_features.MCP)

        read_only = await _token(env, toto, "content:read")
        names = await tool_names(c, read_only)
        assert names == {"my_access"} | {n for n, s in cm_user_mcp.TOOLS.items()
                                         if s.app == "content" and s.level == "read"}
        done, text = await tool(c, read_only, "community_list_keyword_rules")
        assert not done and "pas été confiée" in text

    rows = (await env.execute(select(McpAuditLog).where(McpAuditLog.app == "cm")
                              .order_by(McpAuditLog.id))).scalars().all()
    logged = [(r.tool, r.status, r.error_code) for r in rows]
    assert ("content_list_posts", "ok", None) in logged
    assert ("community_list_comments", "denied", "app_off") in logged
    assert ("community_list_keyword_rules", "denied", "scope") in logged
    posts_row = next(r for r in rows if r.tool == "content_list_posts")
    assert posts_row.user_id == toto.id and posts_row.items == 2 and posts_row.client_pk is not None
