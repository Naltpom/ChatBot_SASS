"""Outils d'écriture Content du MCP utilisateur (cm_user_mcp_content) : publication texte visible au planning à l'heure
donnée ; vidéo de la bibliothèque programmée par un invité « Peut publier » sur le compte de son propriétaire (sans
MCP) ; invité « Lecture seule » refusé avec le message de l'app ; chaque action a le même effet que la route de l'app
pour la même personne ; nature et réseau fermés au canal mcp refusés par l'outil, acceptés par la session ;
consentement en lecture seule ; annotations ; tâche de fond de « Publier maintenant » au canal app ; miniature d'une
publication de la bibliothèque faite hors de l'appel ponté.

Vraie base jetable (real_db). Aucun appel à un réseau : l'envoi des cibles dues est remplacé."""
import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select

from src.core.config import settings
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.models.cm import (POST_KIND_TEXT, POST_READY, T_CANCELLED, T_DRAFT, T_FAILED, T_PUBLISHED, T_SCHEDULED,
                           CmAsset, CmGroup, CmGroupAccount, CmGroupShare, CmPost, CmProposal, CmSource, CmTarget,
                           ThreadsAccount)
from src.models.emails import McpAuditLog
from src.models.tiktok import TikTokAccount
from src.services import background, cm_jobs, cm_user_mcp, cm_user_mcp_bridge
from src.cm.core import features as cm_features
from src.cm.apps.content.posts import preview as cm_post_preview
from src.services import instagram_service as ig
from src.services import threads_service as th
from src.services import tiktok_service as tt
from src.services.crypto import encrypt_secret

from messages_helpers import ig_account
from helpers.cm_user_mcp_read import _token, _user, env, http, ok, tool, tool_names  # noqa: F401  (fixture env)

WRITE_TOOLS = {"content_create_post", "content_update_target", "content_publish_now", "content_cancel_target",
               "content_retry_target", "content_remove_published", "content_hold_post", "content_schedule_post",
               "content_add_targets", "content_update_post", "content_delete_post", "content_launch_proposal",
               "content_dismiss_proposal", "content_update_asset"}
DESTRUCTIVE = {"content_cancel_target", "content_remove_published", "content_delete_post", "content_dismiss_proposal"}
TT_OPTIONS = {"mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True}


def _at(days: float = 2, hour: int = 18) -> datetime:
    d = datetime.now(timezone.utc) + timedelta(days=days)
    return d.replace(hour=hour, minute=0, second=0, microsecond=0)


def _naive(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)


async def send(c, user, method: str, path: str, **kw):
    """Route de l'app avec la session de `user`."""
    c.cookies.clear()
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    r = await c.request(method, path, **kw)
    c.cookies.clear()
    return r


@pytest.fixture
def dispatched(monkeypatch, tmp_path):
    """Réseaux configurés mais injoignables (transports simulés qui refusent), envoi des cibles dues remplacé :
    (cible, canal, personne pontée) vus par la tâche de fond."""
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    for name, value in (("THREADS_APP_ID", "th-app"), ("THREADS_APP_SECRET", "th-secret"),
                        ("TIKTOK_CLIENT_KEY", "ck"), ("TIKTOK_CLIENT_SECRET", "cs"),
                        ("INSTAGRAM_CLIENT_ID", "990001"), ("INSTAGRAM_CLIENT_SECRET", "ig-secret")):
        monkeypatch.setattr(settings, name, value)
    refuse = httpx.MockTransport(lambda request: httpx.Response(599))
    for service in (ig, tt):
        monkeypatch.setattr(service, "_transport", refuse)
    seen: list[tuple[int, str, object]] = []

    async def run_dispatch(target_id):
        seen.append((target_id, cm_features.CHANNEL.get(), cm_user_mcp_bridge.PRINCIPAL.get()))
    monkeypatch.setattr(cm_jobs, "run_dispatch", run_dispatch)
    return seen


@pytest_asyncio.fixture
async def world(env, dispatched):
    """titi (sans MCP) : compte Instagram dans le groupe « Musique » partagé avec toto (« Peut publier ») et vivi
    (« Lecture seule »), dossier de la bibliothèque du groupe. toto : deux comptes Threads, un compte TikTok, son
    dossier de la bibliothèque."""
    db = env
    titi = await _user(db, "titi@t.dev", mcp=False)
    toto = await _user(db, "toto@t.dev")
    vivi = await _user(db, "vivi@t.dev")
    insta = await ig_account(db, titi)
    threads = []
    for n in (1, 2):
        acc = ThreadsAccount(owner_user_id=toto.id, threads_user_id=f"th-toto-{n}", username=f"toto{n}",
                             name=f"Toto {n}", scopes=th.SCOPES, access_token_enc=encrypt_secret(f"t{n}"),
                             access_token_expires_at=utcnow() + timedelta(days=50))
        db.add(acc)
        threads.append(acc)
    now = utcnow()
    tiktok = TikTokAccount(owner_user_id=toto.id, connected_by_user_id=toto.id, open_id="oid-toto",
                           display_name="toto.tt", scopes="user.info.basic,video.publish,video.upload",
                           access_token_enc=encrypt_secret("act"), refresh_token_enc=encrypt_secret("rft"),
                           access_token_expires_at=now + timedelta(hours=10),
                           refresh_token_expires_at=now + timedelta(days=300))
    db.add(tiktok)
    group = CmGroup(owner_user_id=titi.id, name="Musique", color="blue")
    db.add(group)
    await db.flush()
    db.add(CmGroupAccount(group_id=group.id, platform="instagram", account_id=insta.id))
    db.add_all([CmGroupShare(group_id=group.id, email=toto.email, user_id=toto.id, role="editor", status="accepted"),
                CmGroupShare(group_id=group.id, email=vivi.email, user_id=vivi.id, role="viewer", status="accepted")])
    titi_src = CmSource(owner_user_id=titi.id, folder_id="f-titi", name="Vidéos de titi", group_id=group.id)
    toto_src = CmSource(owner_user_id=toto.id, folder_id="f-toto", name="Vidéos de toto")
    db.add_all([titi_src, toto_src])
    await db.flush()
    assets = {}
    for key, src in (("titi", titi_src), ("titi2", titi_src), ("toto", toto_src)):
        a = CmAsset(source_id=src.id, file_id=f"file-{key}", name=f"{key}.mp4", title=f"Clip {key}",
                    caption="Clair de lune", mime_type="video/mp4", size=5_000_000, duration_sec=30.0,
                    width=1080, height=1920, drive_created_at=now)
        db.add(a)
        await db.flush()
        assets[key] = a
    await db.commit()
    return {"titi": titi, "toto": toto, "vivi": vivi, "insta": insta, "threads": threads, "tiktok": tiktok,
            "group": group, "titi_src": titi_src, "toto_src": toto_src, "assets": assets}


async def _text_post(db, owner, acc, *, status: str = T_SCHEDULED, **target) -> tuple[CmPost, CmTarget]:
    p = CmPost(owner_user_id=owner.id, user_id=owner.id, title="Annonce", caption="Concert samedi", video_size=0,
               kind=POST_KIND_TEXT, status=POST_READY, draft_at=utcnow() if status == T_DRAFT else None)
    db.add(p)
    await db.flush()
    t = CmTarget(post_id=p.id, platform="threads", account_id=acc.id, status=status,
                 scheduled_at=target.pop("scheduled_at", utcnow() + timedelta(days=1)),
                 options={"text": "Concert samedi", "reply_control": "everyone"}, **target)
    db.add(t)
    await db.commit()
    return p, t


def _state(post: dict) -> dict:
    """Effet visible d'une action dans la publication rendue par l'app (identifiants retirés)."""
    return {"status": post["status"], "rights": post.get("rights"), "references": post.get("references"),
            "draft": post.get("draft_at") is not None,
            "targets": sorted((t["platform"], t["account_id"], t["status"], t["scheduled_at"],
                               t["options"].get("text")) for t in post["targets"])}


async def _post_state(c, user, post_id: int) -> dict:
    r = await send(c, user, "GET", f"/api/cm/posts/{post_id}")
    assert r.status_code == 200, r.text
    return _state(r.json())


async def _removed(db, target_id: int) -> bool:
    t = await db.get(CmTarget, target_id)
    await db.refresh(t)
    return t.removed_at is not None


def test_write_tools_annotations():
    tools = {t.name: t for t in cm_user_mcp.mcp._tool_manager.list_tools()}
    assert WRITE_TOOLS <= set(tools)
    for name in WRITE_TOOLS:
        spec, ann = cm_user_mcp.TOOLS[name], tools[name].annotations
        assert spec.app == "content" and spec.level == "write"
        assert ann.readOnlyHint is False and ann.destructiveHint is (name in DESTRUCTIVE), name
    assert cm_user_mcp.TOOLS["content_list_proposals"].level == "read"
    assert tools["content_publish_now"].annotations.openWorldHint is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_text_post_shows_on_the_calendar_at_the_given_time(world, env):
    w, toto = world, world["toto"]
    when = _at()
    async with http() as c:
        at = await _token(env, toto)
        account = f"threads:{w['threads'][0].id}"
        out = await ok(c, at, "content_create_post", title="Concert", caption="Concert samedi à Lyon",
                       targets=[{"account": account, "scheduled_at": when.isoformat()}])
        post_id = out["post_id"]
        assert out["post"]["targets"][0]["status"] == "SCHEDULED"
        r = await send(c, toto, "GET", "/api/cm/calendar", params={"scope": "all"})
        items = [i for i in r.json()["items"] if i["kind"] == "target" and i.get("post_id") == post_id]
        assert len(items) == 1 and _naive(items[0]["at"]) == when.replace(tzinfo=None)
        assert items[0]["platform"] == "threads" and items[0]["account_id"] == w["threads"][0].id

        poll = await ok(c, at, "content_create_post", title="Sondage", caption="Quel morceau ?", kind="poll",
                        poll_choices=["Debussy", "Satie"], targets=[{"account": account,
                                                                     "scheduled_at": when.isoformat()}])
        assert poll["post"]["kind"] == "poll"
        assert poll["post"]["targets"][0]["options"]["poll_choices"] == ["Debussy", "Satie"]
        done, text = await tool(c, at, "content_create_post", title="x", kind="video",
                                targets=[{"account": account}])
        assert not done and "bibliothèque" in text
    row = (await env.execute(select(McpAuditLog).where(McpAuditLog.tool == "content_create_post",
                                                       McpAuditLog.status == "ok")
                             .order_by(McpAuditLog.id))).scalars().first()
    assert row.object_ref == f"post:{post_id}" and row.user_id == toto.id


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_guest_editor_schedules_owner_library_video_and_viewer_is_refused(world, env):
    w = world
    account = f"instagram:{w['insta'].id}"
    when = _at(3)
    target = {"account": account, "scheduled_at": when.isoformat(), "options": {"caption": "Clair de lune #piano"}}
    async with http() as c:
        at = await _token(env, w["toto"])
        out = await ok(c, at, "content_create_post", title="Clair de lune", asset_id=w["assets"]["titi"].id,
                       targets=[target])
        app_post = (await send(c, w["toto"], "GET", f"/api/cm/posts/{out['post_id']}")).json()
        assert app_post["asset_id"] == w["assets"]["titi"].id and app_post["kind"] == "video"
        assert [(t["platform"], t["account_id"], t["status"]) for t in app_post["targets"]] == \
            [("instagram", w["insta"].id, "SCHEDULED")]
        assert _naive(app_post["targets"][0]["scheduled_at"]) == when.replace(tzinfo=None)
        post = await env.get(CmPost, out["post_id"])
        assert post.owner_user_id == w["titi"].id and post.user_id == w["toto"].id

        mixed = [target, {"account": f"threads:{w['threads'][0].id}", "scheduled_at": when.isoformat()}]
        done, text = await tool(c, at, "content_create_post", title="x", asset_id=w["assets"]["titi2"].id,
                                targets=mixed)
        assert not done and "même propriétaire" in text

        viewer = await _token(env, w["vivi"])
        done, text = await tool(c, viewer, "content_create_post", title="Clair de lune",
                                asset_id=w["assets"]["titi2"].id, targets=[target])
        app = await send(c, w["vivi"], "POST", "/api/cm/posts", json={
            "org_id": -w["titi"].id, "title": "Clair de lune", "asset_id": w["assets"]["titi2"].id,
            "targets": [{"platform": "instagram", "account_id": w["insta"].id, "scheduled_at": when.isoformat(),
                         "options": {"caption": "x"}}]})
        assert app.status_code == 403 and not done and text.endswith(app.json()["detail"])
        assert "Lecture seule" in text
        tid = app_post["targets"][0]["id"]
        done, text = await tool(c, viewer, "content_cancel_target", target_id=tid)
        assert not done and "Lecture seule" in text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_library_post_thumbnail_runs_outside_the_bridged_call(world, env, monkeypatch):
    w, release, seen = world, asyncio.Event(), []

    async def refresh_detached(bind, post_id):
        seen.append((post_id, cm_user_mcp_bridge.PRINCIPAL.get(), cm_features.CHANNEL.get()))
        await release.wait()
    monkeypatch.setattr(cm_post_preview, "refresh_detached", refresh_detached)
    target = {"account": f"instagram:{w['insta'].id}", "scheduled_at": _at(3).isoformat(),
              "options": {"caption": "Clair de lune"}}
    async with http() as c:
        at = await _token(env, w["toto"])
        # La miniature reste bloquée jusqu'à la réponse de l'outil : l'outil répond sans l'attendre.
        out = await asyncio.wait_for(ok(c, at, "content_create_post", title="Clair de lune",
                                        asset_id=w["assets"]["titi"].id, targets=[target]), 20)
    release.set()
    await asyncio.gather(*list(background._background_tasks))
    assert seen == [(out["post_id"], None, cm_features.APP)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_each_action_has_the_same_effect_as_the_app_route(world, env, dispatched):
    w, toto, db = world, world["toto"], env
    acc, other = w["threads"]
    when = _at(4).isoformat()
    later = _at(5).isoformat()
    cases = [
        # (outil, arguments(post, cible), méthode, chemin(post, cible), corps de l'app, statut de départ)
        ("content_update_target", lambda p, t: {"target_id": t.id, "scheduled_at": when, "text": "Nouveau texte"},
         "PATCH", lambda p, t: f"/api/cm/targets/{t.id}", {"scheduled_at": when, "options": {"text": "Nouveau texte"}},
         T_SCHEDULED),
        ("content_cancel_target", lambda p, t: {"target_id": t.id}, "POST",
         lambda p, t: f"/api/cm/targets/{t.id}/cancel", None, T_SCHEDULED),
        ("content_retry_target", lambda p, t: {"target_id": t.id, "scheduled_at": when}, "POST",
         lambda p, t: f"/api/cm/targets/{t.id}/retry", {"scheduled_at": when}, T_FAILED),
        ("content_hold_post", lambda p, t: {"post_id": p.id}, "POST", lambda p, t: f"/api/cm/posts/{p.id}/hold",
         None, T_SCHEDULED),
        ("content_schedule_post", lambda p, t: {"post_id": p.id, "scheduled_at": later}, "POST",
         lambda p, t: f"/api/cm/posts/{p.id}/schedule", {"scheduled_at": later}, T_DRAFT),
        ("content_add_targets", lambda p, t: {"post_id": p.id, "targets": [
            {"account": f"threads:{other.id}", "scheduled_at": when}]}, "POST",
         lambda p, t: f"/api/cm/posts/{p.id}/targets",
         {"targets": [{"platform": "threads", "account_id": other.id, "scheduled_at": when}]}, T_SCHEDULED),
        ("content_update_post", lambda p, t: {"post_id": p.id, "rights": "public_domain", "rights_note": "Debussy"},
         "PATCH", lambda p, t: f"/api/cm/posts/{p.id}", {"rights": "public_domain", "rights_note": "Debussy"},
         T_SCHEDULED),
        ("content_delete_post", lambda p, t: {"post_id": p.id}, "DELETE", lambda p, t: f"/api/cm/posts/{p.id}",
         None, T_SCHEDULED),
        ("content_remove_published", lambda p, t: {"target_id": t.id}, "DELETE",
         lambda p, t: f"/api/cm/targets/{t.id}/published", None, T_PUBLISHED),
    ]
    planned = utcnow() + timedelta(days=1)
    async with http() as c:
        at = await _token(env, toto)
        for name, args, method, path, body, start in cases:
            extra = {"external_id": f"ext-{name}"} if start == T_PUBLISHED else {}
            mine_p, mine_t = await _text_post(db, toto, acc, status=start, scheduled_at=planned, **extra)
            extra = {"external_id": f"app-{name}"} if start == T_PUBLISHED else {}
            twin_p, twin_t = await _text_post(db, toto, acc, status=start, scheduled_at=planned, **extra)
            await ok(c, at, name, **args(mine_p, mine_t))
            r = await send(c, toto, method, path(twin_p, twin_t), **({"json": body} if body is not None else {}))
            assert r.status_code == 200, (name, r.text)
            if start == T_PUBLISHED:
                for t in (mine_t, twin_t):
                    await db.refresh(t)
                    assert t.status == T_CANCELLED and t.removed_at is not None, name
                continue
            assert await _post_state(c, toto, mine_p.id) == await _post_state(c, toto, twin_p.id), name
            assert await _removed(db, mine_t.id) == await _removed(db, twin_t.id), name
            row = (await db.execute(select(McpAuditLog).where(McpAuditLog.tool == name)
                                    .order_by(McpAuditLog.id.desc()))).scalars().first()
            assert row.status == "ok" and row.object_ref in (f"post:{mine_p.id}", f"target:{mine_t.id}"), name

        post, target = await _text_post(db, toto, acc)
        out = await ok(c, at, "content_publish_now", target_id=target.id)
        assert out["id"] == target.id
        for _ in range(50):
            if any(s[0] == target.id for s in dispatched):
                break
            await asyncio.sleep(0.01)
        assert (target.id, cm_features.APP, None) in dispatched
        await db.refresh(target)
        assert target.scheduled_at <= utcnow()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_proposals_and_library_edits_like_the_app(world, env):
    w, toto, db = world, world["toto"], env
    insta_key = f"instagram:{w['insta'].id}"
    when = utcnow().replace(microsecond=0) + timedelta(days=2)
    launch = CmProposal(owner_user_id=w["titi"].id, source_id=w["titi_src"].id, asset_id=w["assets"]["titi"].id,
                        title="Prélude", caption="Prélude #piano", scheduled_at=when, accounts=[insta_key],
                        options={insta_key: {"caption": "Prélude #piano"}})
    dismiss = CmProposal(owner_user_id=w["titi"].id, source_id=w["titi_src"].id, asset_id=w["assets"]["titi2"].id,
                         title="Nocturne", scheduled_at=when, accounts=[insta_key])
    db.add_all([launch, dismiss])
    await db.commit()
    async with http() as c:
        at = await _token(env, toto)
        listed = await ok(c, at, "content_list_proposals")
        assert [p["id"] for p in listed["proposals"]] == [launch.id, dismiss.id]
        assert listed["proposals"][0]["owner"] == "titi" and listed["proposals"][0]["accounts"] == [insta_key]

        out = await ok(c, at, "content_launch_proposal", proposal_id=launch.id)
        app_post = (await send(c, toto, "GET", f"/api/cm/posts/{out['post_id']}")).json()
        assert app_post["asset_id"] == w["assets"]["titi"].id and app_post["title"] == "Prélude"
        assert [(t["account_id"], _naive(t["scheduled_at"]), t["options"]["caption"]) for t in app_post["targets"]] \
            == [(w["insta"].id, when, "Prélude #piano")]

        await ok(c, at, "content_dismiss_proposal", proposal_id=dismiss.id)
        await db.refresh(dismiss)
        assert dismiss.status == "dismissed"
        done, text = await tool(c, at, "content_dismiss_proposal", proposal_id=dismiss.id)
        assert not done and "déjà été programmé ou écarté" in text

        theirs, mine = w["assets"]["titi"].id, w["assets"]["toto"].id
        edited = await ok(c, at, "content_update_asset", asset_id=theirs, title="Prélude (live)", caption="Live")
        assert edited["title"] == "Prélude (live)" and edited["owner"] == "titi" and edited["mine"] is False
        app_asset = (await send(c, toto, "GET", f"/api/cm/assets/{theirs}", params={"org_id": -w["titi"].id})).json()
        assert app_asset["title"] == "Prélude (live)" and app_asset["caption"] == "Live"
        await ok(c, at, "content_update_asset", asset_id=mine, caption="Ma légende")
        a = await db.get(CmAsset, mine)
        await db.refresh(a)
        assert a.caption == "Ma légende" and a.caption_from == "user"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_kind_and_platform_closed_on_mcp_channel_refused_by_tool_accepted_by_session(world, env):
    w, toto = world, world["toto"]
    when = _at(2).isoformat()
    threads_key = f"threads:{w['threads'][0].id}"
    async with http() as c:
        at = await _token(env, toto)
        await cm_features.set_user(env, toto.id, "kind_text", False, channel=cm_features.MCP)
        done, text = await tool(c, at, "content_create_post", title="x", caption="Bonjour",
                                targets=[{"account": threads_key, "scheduled_at": when}])
        assert not done and "nature de publication n'est pas ouverte" in text
        r = await send(c, toto, "POST", "/api/cm/posts", json={
            "title": "x", "caption": "Bonjour", "kind": "text", "video_size": 0,
            "targets": [{"platform": "threads", "account_id": w["threads"][0].id, "scheduled_at": when}]})
        assert r.status_code == 200, r.text

        video = await send(c, toto, "POST", "/api/cm/posts", json={
            "title": "Clip", "asset_id": w["assets"]["toto"].id,
            "targets": [{"platform": "threads", "account_id": w["threads"][0].id, "scheduled_at": when}]})
        assert video.status_code == 200, video.text
        video_id = video.json()["post_id"]
        tt_key = f"tiktok:{w['tiktok'].id}"
        tt = {"account": tt_key, "scheduled_at": when, "options": TT_OPTIONS}
        await cm_features.set_user(env, toto.id, "platform_tiktok", False, channel=cm_features.MCP)
        done, text = await tool(c, at, "content_create_post", title="Clip", asset_id=w["assets"]["toto"].id,
                                targets=[tt])
        assert not done and "réseau n'est pas ouvert" in text
        done, text = await tool(c, at, "content_add_targets", post_id=video_id, targets=[tt])
        assert not done and "réseau n'est pas ouvert" in text
        r = await send(c, toto, "POST", f"/api/cm/posts/{video_id}/targets", json={"targets": [
            {"platform": "tiktok", "account_id": w["tiktok"].id, "scheduled_at": when, "options": TT_OPTIONS}]})
        assert r.status_code == 200 and len(r.json()["added"]) == 1, r.text
        r = await send(c, toto, "POST", "/api/cm/posts", json={
            "title": "Clip", "asset_id": w["assets"]["toto"].id,
            "targets": [{"platform": "tiktok", "account_id": w["tiktok"].id, "scheduled_at": when,
                         "options": TT_OPTIONS}]})
        assert r.status_code == 200, r.text
        assert await cm_features.has(env, toto, "platform_tiktok", channel=cm_features.APP)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_read_only_consent_hides_and_refuses_write_tools(world, env):
    w, toto = world, world["toto"]
    post, target = await _text_post(env, toto, w["threads"][0])
    async with http() as c:
        read_only = await _token(env, toto, "content:read")
        names = await tool_names(c, read_only)
        assert not names & WRITE_TOOLS and "content_list_proposals" in names
        done, text = await tool(c, read_only, "content_cancel_target", target_id=target.id)
        assert not done and "lecture seule" in text
        full = await _token(env, toto)
        assert WRITE_TOOLS <= await tool_names(c, full)
    await env.refresh(target)
    assert target.status == T_SCHEDULED
