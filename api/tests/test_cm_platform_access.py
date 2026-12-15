"""Accès par réseau (services/cm_platform_access.py, fonctionnalités `platform_<réseau>`) : défauts (Twitch fermé pour
tous, les autres ouverts), exception par personne, `platform_access` de GET /config, 403 `platform_off` à la connexion
et à la création de cibles, cible programmée annulée puis reprise, au départ annulée, `can_post` / `blocked_reason` de
GET /accounts, chaînes Twitch dans la liste des comptes, fiche « réseaux » de l'administration. Vraie base jetable."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.main import app  # noqa: F401  (routes et briques enregistrées)
from src.models.cm import (
    POST_KIND_STORY, POST_KIND_VIDEO, POST_READY, T_CANCELLED, T_DRAFT, T_EDITABLE, T_FINAL, T_PAUSED, T_SCHEDULED,
    CmPost, CmTarget,
)
from src.models.cm_admin import CmQuota
from src.models.twitch import TwitchAccount
from src.services import cm_jobs, cm_platform_access
from src.cm.core import account_data as cm_account_data
from src.cm.apps.admin.admin import users as cm_admin_users
from src.cm.core import features as cm_features
from src.cm import platforms

from helpers.cm_chain_publish import _Space
from helpers.cm_chain_publish import _run as _chain_run
from helpers.cm_chain_publish import env  # noqa: F401  (fixture)
from helpers.cm_admin import _client as _admin_client
from helpers.cm_admin import _user as _cm_user
from helpers.cm_admin import db_app  # noqa: F401  (fixture)
from helpers.cm import _ig_api, _ig_target, _service, _tt_target, cmenv, meta  # noqa: F401  (fixtures)
from helpers.tiktok import Client, _shared_group, _user, tiktok  # noqa: F401  (fixture)
from helpers.tiktok import _account as _tt_account

OFF = {"code": "platform_off", "platform": "tiktok", "message": "Ce réseau n'est pas ouvert pour votre compte."}


def test_one_feature_per_platform_open_to_everyone_but_twitch():
    assert list(cm_features.PLATFORM_FEATURES) == [*platforms.NAMES, "twitch"]
    for name, key in cm_features.PLATFORM_FEATURES.items():
        f = cm_features.get(key)
        assert key == f"platform_{name}" and f.app == "content" and f.kind == "feature"
        assert f.auto(object()) is (name != "twitch")
    assert cm_platform_access.feature_key("fake") is None


async def _at(db, owner, acc, *, minutes: int, status: str = T_SCHEDULED, platform: str = "tiktok",
              kind: str = POST_KIND_VIDEO) -> CmTarget:
    post = CmPost(owner_user_id=owner.id, user_id=owner.id, title="Clip", video_size=10, kind=kind,
                  status=POST_READY)
    db.add(post)
    await db.flush()
    t = CmTarget(post_id=post.id, platform=platform, account_id=acc.id, status=status,
                 scheduled_at=utcnow() + timedelta(minutes=minutes), options={})
    db.add(t)
    await db.commit()
    return t


async def _fresh(db, t: CmTarget) -> CmTarget:
    await db.refresh(t)
    return t


async def _set(db, user_id, key, enabled):
    """Réglage par personne suivi de la remise en ordre des cibles, comme la route de l'administration."""
    await cm_features.set_user(db, user_id, key, enabled)
    return await cm_platform_access.on_feature_changed(db, key, [user_id])


async def _set_default(db, key, enabled):
    await cm_features.set_default(db, key, enabled, None)
    return await cm_platform_access.on_feature_changed(db, key)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_defaults_and_personal_exception_in_config(pg_session, cmenv):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    boss = await _user(db, "boss@t.dev", is_superadmin=True)
    await db.commit()
    async with Client(db) as c:
        for u in (anna, boss):
            cfg = (await c.as_(u).get("/api/cm/config")).json()
            assert cfg["platform_access"] == {**{n: True for n in platforms.NAMES}, "twitch": False}
            assert cfg["features"]["platform_tiktok"] is True and cfg["features"]["platform_twitch"] is False
        await cm_features.set_user(db, anna.id, "platform_twitch", True)
        await cm_features.set_user(db, anna.id, "platform_threads", False)
        cfg = (await c.as_(anna).get("/api/cm/config")).json()
        assert cfg["platform_access"]["twitch"] is True and cfg["platform_access"]["threads"] is False
        assert (await c.as_(boss).get("/api/cm/config")).json()["platform_access"]["threads"] is True
        await cm_features.set_default(db, "platform_youtube", False, None)
        assert (await c.as_(boss).get("/api/cm/config")).json()["platform_access"]["youtube"] is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_connection_refused_when_platform_closed(pg_session, cmenv, meta, tiktok):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    await db.commit()
    async with Client(db) as c:
        h = c.as_(anna)
        assert (await h.post("/api/tiktok/oauth/start", json={"app": "cm"})).status_code == 200
        await cm_features.set_user(db, anna.id, "platform_tiktok", False)
        r = await h.post("/api/tiktok/oauth/start", json={"app": "cm"})
        assert r.status_code == 403 and r.json()["detail"] == OFF
        assert (await h.post("/api/tiktok/oauth/start", json={})).status_code == 200    # Espace client chapote.fr
        await cm_features.set_user(db, anna.id, "platform_instagram", False)
        r = await h.post("/api/cm/instagram/oauth/start", json={})
        assert r.status_code == 403 and r.json()["detail"]["platform"] == "instagram"
        await cm_features.set_user(db, anna.id, "platform_podcast", False)
        r = await h.post("/api/cm/podcasts", json={"title": "Contes"})
        assert r.status_code == 403 and r.json()["detail"]["platform"] == "podcast"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_target_creation_refused_for_the_acting_person(pg_session, cmenv, meta, tiktok):
    db = pg_session
    anna = await _user(db, "a@t.dev")
    tacc = await _tt_account(db, owner=anna)
    iacc = await _ig_api(db, anna)
    await db.commit()
    body = {"title": "Clair de lune", "caption": "Debussy", "file_name": "clip.mp4", "video_size": 2048}
    async with Client(db) as c:
        h = c.as_(anna)
        r = await h.post("/api/cm/posts", json={**body, "targets": [_ig_target(iacc.id)]})
        assert r.status_code == 200, r.text
        post_id = r.json()["post_id"]
        await cm_features.set_user(db, anna.id, "platform_tiktok", False)
        r = await h.post("/api/cm/posts", json={**body, "targets": [_tt_target(tacc.id)]})
        assert r.status_code == 403 and r.json()["detail"] == OFF
        r = await h.post(f"/api/cm/posts/{post_id}/targets", json={"targets": [_tt_target(tacc.id)]})
        assert r.status_code == 403 and r.json()["detail"] == OFF
        r = await _service(c.as_(anna)).post("/api/cm/posts", json={**body, "targets": [_tt_target(tacc.id)]})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "platform_off"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_draft_scheduling_refused_when_platform_closed(pg_session, cmenv, tiktok):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    tacc = await _tt_account(db, owner=anna)
    await db.commit()
    t = await _at(db, anna, tacc, minutes=60, status="DRAFT")
    post = await db.get(CmPost, t.post_id)
    post.draft_at = utcnow()
    await db.commit()
    await cm_features.set_user(db, anna.id, "platform_tiktok", False)
    async with Client(db) as c:
        r = await c.as_(anna).post(f"/api/cm/posts/{post.id}/schedule", json={})
        assert r.status_code == 403 and r.json()["detail"] == OFF
        assert (await _fresh(db, t)).status == "DRAFT"
        await cm_features.set_user(db, anna.id, "platform_tiktok", None)
        assert (await c.as_(anna).post(f"/api/cm/posts/{post.id}/schedule", json={})).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_scheduled_target_paused_then_resumed_or_back_to_draft(pg_session, cmenv, tiktok):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    bob = await _user(db, "bob@t.dev")
    tacc = await _tt_account(db, owner=anna)
    other = await _tt_account(db, owner=bob, open_id="oid-2")
    await db.commit()
    later = await _at(db, anna, tacc, minutes=120)
    soon = await _at(db, anna, tacc, minutes=60)
    bobs = await _at(db, bob, other, minutes=120)

    await _set(db, anna.id, "platform_tiktok", False)
    for t in (later, soon):
        t = await _fresh(db, t)
        assert (t.status, t.fail_reason) == (T_PAUSED, "platform_off") and "en pause" in t.error_message
    assert (await _fresh(db, bobs)).status == T_SCHEDULED
    soon.scheduled_at = utcnow() - timedelta(minutes=1)              # son heure passe pendant la pause
    await db.commit()
    async with Client(db) as c:
        items = (await c.as_(anna).get("/api/cm/calendar")).json()["items"]
        assert {(i["id"], i["status"], i["fail_reason"]) for i in items} == {
            (later.id, "PAUSED", "platform_off"), (soon.id, "PAUSED", "platform_off")}
    await cm_jobs.dispatch_due(db)
    assert cmenv == [] and tiktok.launched == []                       # en pause : jamais envoyées

    await _set(db, anna.id, "platform_tiktok", None)
    later = await _fresh(db, later)
    assert (later.status, later.fail_reason, later.error_message) == (T_SCHEDULED, None, None)
    soon = await _fresh(db, soon)
    assert (soon.status, soon.fail_reason, soon.notice) == (
        T_DRAFT, "pause_expired", "L'heure est passée pendant la pause : reprogrammez cette publication.")
    assert (await db.get(CmPost, soon.post_id)).draft_at is not None
    async with Client(db) as c:
        r = await c.as_(anna).post(f"/api/cm/posts/{soon.post_id}/schedule",
                                   json={"scheduled_at": (utcnow() + timedelta(hours=2)).isoformat()})
        assert r.status_code == 200, r.text
    soon = await _fresh(db, soon)
    assert (soon.status, soon.fail_reason, soon.notice) == (T_SCHEDULED, None, None)

    await _set_default(db, "platform_tiktok", False)
    assert (await _fresh(db, later)).status == T_PAUSED and (await _fresh(db, bobs)).status == T_PAUSED
    await _set(db, bob.id, "platform_tiktok", True)
    assert (await _fresh(db, bobs)).status == T_SCHEDULED and (await _fresh(db, later)).status == T_PAUSED


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_kind_removed_pauses_only_that_kind(pg_session, cmenv, meta):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    iacc = await _ig_api(db, anna)
    await db.commit()
    story = await _at(db, anna, iacc, minutes=120, platform="instagram", kind=POST_KIND_STORY)
    video = await _at(db, anna, iacc, minutes=120, platform="instagram")
    paused = await _set(db, anna.id, "kind_story", False)
    assert paused == {anna.id: 1}
    story = await _fresh(db, story)
    assert (story.status, story.fail_reason) == (T_PAUSED, "kind_off")
    assert (await _fresh(db, video)).status == T_SCHEDULED
    await _set(db, anna.id, "platform_instagram", False)
    assert (await _fresh(db, story)).fail_reason == "platform_off"
    await _set(db, anna.id, "platform_instagram", None)
    assert (await _fresh(db, story)).fail_reason == "kind_off"
    await _set(db, anna.id, "kind_story", None)
    assert (await _fresh(db, story)).status == T_SCHEDULED


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_pause_notifies_the_owner_once_per_change(pg_session, cmenv, tiktok, monkeypatch):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    tacc = await _tt_account(db, owner=anna)
    await db.commit()
    for m in (60, 120):
        await _at(db, anna, tacc, minutes=m)
    sent = []

    async def notify_person(db_, user_id, key, **kw):
        sent.append((user_id, key, kw["data"], kw["title"]("fr"), kw["body"]("en")))
        return 0
    monkeypatch.setattr(cm_platform_access.cm_push, "notify_person", notify_person)
    await _set(db, anna.id, "platform_tiktok", False)
    assert sent == [(anna.id, "paused", {"count": 2}, "Publications en pause",
                     "2 scheduled post(s) on hold: a right was removed from your account. They will resume if it "
                     "comes back.")]
    await _set(db, anna.id, "platform_tiktok", False)
    assert len(sent) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_due_target_paused_at_departure_when_owner_lost_a_right(pg_session, cmenv, tiktok, meta):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    tacc = await _tt_account(db, owner=anna)
    iacc = await _ig_api(db, anna)
    await db.commit()
    due = await _at(db, anna, tacc, minutes=-1)
    story = await _at(db, anna, iacc, minutes=-1, platform="instagram", kind=POST_KIND_STORY)
    db.add_all([cm_features.CmUserFeature(user_id=anna.id, key="platform_tiktok", enabled=False),
                cm_features.CmUserFeature(user_id=anna.id, key="kind_story", enabled=False)])
    await db.commit()
    await cm_jobs.dispatch_target(db, due.id)
    await cm_jobs.dispatch_target(db, story.id)
    due, story = await _fresh(db, due), await _fresh(db, story)
    assert (due.status, due.fail_reason, due.attempts) == (T_PAUSED, "platform_off", 0)
    assert (story.status, story.fail_reason) == (T_PAUSED, "kind_off")
    assert tiktok.launched == [] and meta.created == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_paused_media_never_rotated(pg_session, cmenv, tiktok):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    tacc = await _tt_account(db, owner=anna)
    await db.commit()
    t = await _at(db, anna, tacc, minutes=120)
    await _set(db, anna.id, "platform_tiktok", False)
    active = select(CmTarget.post_id).where(CmTarget.status.not_in(T_FINAL))
    assert t.post_id in (await db.execute(active)).scalars().all()
    assert T_PAUSED not in T_FINAL and T_PAUSED in T_EDITABLE


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_shared_account_follows_its_owner_rights(pg_session, cmenv, tiktok):
    db = pg_session
    owner = await _user(db, "owner@t.dev")
    guest = await _user(db, "guest@t.dev")
    tacc = await _tt_account(db, owner=owner)
    await _shared_group(db, owner, guest, tacc, role="editor")
    await db.commit()
    t = await _at(db, guest, tacc, minutes=120)
    await _set(db, guest.id, "platform_tiktok", False)
    assert (await _fresh(db, t)).status == T_SCHEDULED
    await _set(db, owner.id, "platform_tiktok", False)
    assert (await _fresh(db, t)).status == T_PAUSED


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_old_app_sees_a_paused_target_as_cancelled(pg_session, cmenv, tiktok):
    db = pg_session
    anna = await _user(db, "a@t.dev")                                   # = CM_SERVICE_USER_EMAIL
    tacc = await _tt_account(db, owner=anna)
    await db.commit()
    t = await _at(db, anna, tacc, minutes=120)
    await _set(db, anna.id, "platform_tiktok", False)
    async with Client(db) as c:
        h = c.as_(anna)
        path = f"/api/cm/posts/{t.post_id}"
        old = {"X-Chapote-App": "cm-mobile"}
        new = {**old, "X-Chapote-Statuses": "PAUSED"}
        assert (await h.get(path, headers=old)).json()["targets"][0]["status"] == "CANCELLED"
        assert (await h.get(path, headers=old)).json()["targets"][0]["fail_reason"] == "platform_off"
        assert (await h.get(path, headers=new)).json()["targets"][0]["status"] == "PAUSED"
        assert (await h.get(path)).json()["targets"][0]["status"] == "PAUSED"                 # site
        assert (await _service(h).get(path)).json()["targets"][0]["status"] == "PAUSED"       # routines
        h.headers.pop("Authorization", None)
        r = await c.as_(anna).post(f"/api/cm/targets/{t.id}/cancel")
        assert r.status_code == 200 and r.json()["status"] == "CANCELLED"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_accounts_can_post_and_twitch_channels(pg_session, cmenv, meta, tiktok):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    tacc = await _tt_account(db, owner=anna)
    iacc = await _ig_api(db, anna)
    db.add(TwitchAccount(owner_user_id=anna.id, twitch_user_id="4242", login="streamer", display_name="Streamer"))
    await db.commit()
    async with Client(db) as c:
        h = c.as_(anna)
        rows = (await h.get("/api/cm/accounts")).json()
        assert {(r["platform"], r["can_post"], r["blocked_reason"]) for r in rows} == {
            ("tiktok", True, None), ("instagram", True, None)}
        await cm_features.set_user(db, anna.id, "platform_tiktok", False)
        rows = {r["platform"]: r for r in (await h.get("/api/cm/accounts?days=7")).json()}
        assert (rows["tiktok"]["can_post"], rows["tiktok"]["blocked_reason"]) == (False, "platform_off")
        assert rows["tiktok"]["id"] == tacc.id and "stats" in rows["tiktok"]
        assert rows["instagram"]["can_post"] is True and rows["instagram"]["id"] == iacc.id
        assert all(r["platform"] != "twitch" for r in (await h.get("/api/cm/accounts")).json())
        rows = (await h.get("/api/cm/accounts?twitch=1")).json()
        tw_row = next(r for r in rows if r["platform"] == "twitch")
        assert (tw_row["name"], tw_row["slug"], tw_row["can_post"], tw_row["blocked_reason"]) == (
            "Streamer", "twitch:streamer", False, "no_publishing")
        assert tw_row["can_publish"] is False and tw_row["groups"] == [] and tw_row["can_reconnect"] is False
        assert "access_token_enc" not in tw_row
        assert [r["platform"] for r in (await h.get("/api/cm/accounts?twitch=1&q=stream")).json()] == ["twitch"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_platforms_of_a_person(db_app):
    db = db_app
    boss = await _cm_user(db, "boss@t.dev", superadmin=True)
    anna = await _cm_user(db, "anna@t.dev")
    db.add_all([CmQuota(user_id=None, platform="instagram", kind="story", max_posts=5),
                CmQuota(user_id=anna.id, platform="instagram", kind="*", max_posts=3)])
    await db.commit()
    await cm_features.set_user(db, anna.id, "platform_threads", False)
    await cm_features.set_user(db, anna.id, "kind_story", False)
    out = {p["platform"]: p for p in await cm_admin_users.platforms_of(db, anna)}
    assert list(out) == [*platforms.NAMES, "twitch"]
    assert out["threads"]["access"] == {"effective": False, "source": "user", "user_override": False,
                                        "global_default": None, "note": None}
    assert out["twitch"]["access"]["effective"] is False and out["twitch"]["access"]["source"] == "default"
    assert out["twitch"]["kinds"] == [] and out["twitch"]["quotas"] == []
    kinds = {k["kind"]: k for k in out["instagram"]["kinds"]}
    assert kinds["video"] == {"kind": "video", "feature_key": None, "effective": True, "user_override": None}
    assert kinds["story"] == {"kind": "story", "feature_key": "kind_story", "effective": False, "user_override": False}
    quotas = {q["kind"]: q for q in out["instagram"]["quotas"]}
    assert (quotas["story"]["max_posts"], quotas["story"]["scope"]) == (3, "user")
    assert (quotas["image"]["max_posts"], quotas["image"]["scope"]) == (3, "user")
    assert (await cm_admin_users.platforms_of(db, boss))[0]["quotas"][0]["max_posts"] is None
    async with _admin_client(boss) as c:
        r = await c.get(f"/api/cm/admin/users/{anna.id}/platforms")
        assert r.status_code == 200, r.text
        assert [p["platform"] for p in r.json()] == [*platforms.NAMES, "twitch"]
        assert (await c.get("/api/cm/admin/users/999999/platforms")).status_code == 404
    async with _admin_client(anna) as c:
        assert (await c.get(f"/api/cm/admin/users/{anna.id}/platforms")).status_code == 403
    rows = (await db.execute(select(cm_features.CmUserFeature.key).where(
        cm_features.CmUserFeature.user_id == anna.id))).scalars().all()
    assert set(rows) == {"platform_threads", "kind_story"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_chain_block_refused_when_platform_closed_for_its_owner(env):
    space = await _Space().make(env)
    await cm_features.set_user(env, space.user.id, "platform_threads", False)
    closed = await _chain_run(space, space.text())
    assert closed.status == "failed" and "réseau n'est pas ouvert" in closed.reason
    await cm_features.set_user(env, space.user.id, "platform_threads", None)
    assert (await _chain_run(space, space.text())).status == "ok"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reopening_keeps_targets_of_a_disconnected_account_waiting(pg_session, cmenv, tiktok):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    tacc = await _tt_account(db, owner=anna)
    await db.commit()
    t = await _at(db, anna, tacc, minutes=120)
    await _set(db, anna.id, "platform_tiktok", False)
    assert (await _fresh(db, t)).fail_reason == "platform_off"
    tacc.revoked_at = utcnow()
    await db.commit()
    await _set(db, anna.id, "platform_tiktok", None)
    t = await _fresh(db, t)
    assert (t.status, t.fail_reason) == (T_CANCELLED, cm_account_data.DISCONNECTED)
    tacc.revoked_at = None
    await cm_account_data.on_reconnect(db, "tiktok", tacc)
    await db.commit()
    assert (await _fresh(db, t)).status == T_SCHEDULED


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_routes_resync_targets(db_app, tiktok):
    db = db_app
    boss = await _cm_user(db, "boss@t.dev", superadmin=True)
    anna = await _cm_user(db, "anna@t.dev")
    tacc = await _tt_account(db, owner=anna)
    await db.commit()
    t = await _at(db, anna, tacc, minutes=120)
    async with _admin_client(boss) as c:
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/platform_tiktok", json={"enabled": False})
        assert r.status_code == 200, r.text
        assert (await _fresh(db, t)).fail_reason == "platform_off"
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/platform_tiktok", json={"enabled": None})
        assert r.status_code == 200, r.text
        assert (await _fresh(db, t)).status == T_SCHEDULED
        assert (await c.put("/api/cm/admin/features/platform_tiktok", json={"default": False})).status_code == 200
        assert (await _fresh(db, t)).fail_reason == "platform_off"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_quota_gives_the_global_rule_apart(db_app):
    db = db_app
    anna = await _cm_user(db, "anna@t.dev")
    db.add_all([CmQuota(user_id=None, platform="instagram", kind="story", max_posts=5),
                CmQuota(user_id=anna.id, platform="instagram", kind="*", max_posts=3)])
    await db.commit()
    quotas = {q["kind"]: q for q in next(p for p in await cm_admin_users.platforms_of(db, anna)
                                         if p["platform"] == "instagram")["quotas"]}
    story = quotas["story"]
    assert (story["max_posts"], story["scope"], story["global_max_posts"]) == (3, "user", 5)
    assert (quotas["image"]["scope"], quotas["image"]["global_max_posts"]) == ("user", None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_twitch_list_hidden_without_network_nor_channel(pg_session, cmenv):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    bob = await _user(db, "bob@t.dev")
    db.add(TwitchAccount(owner_user_id=bob.id, twitch_user_id="4242", login="streamer", display_name="Streamer"))
    await db.commit()
    async with Client(db) as c:
        r = await c.as_(anna).get("/api/cm/twitch/accounts")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "platform_off"
        assert r.json()["detail"]["platform"] == "twitch"
        r = await c.as_(bob).get("/api/cm/twitch/accounts")
        assert r.status_code == 200 and [a["login"] for a in r.json()["accounts"]] == ["streamer"]
        await cm_features.set_user(db, anna.id, "platform_twitch", True)
        r = await c.as_(anna).get("/api/cm/twitch/accounts")
        assert r.status_code == 200 and r.json()["accounts"] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_twitch_rows_when_restricted_to_one_account(pg_session, cmenv, tiktok):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    tacc = await _tt_account(db, owner=anna)
    db.add(TwitchAccount(owner_user_id=anna.id, twitch_user_id="4242", login="streamer", display_name="Streamer"))
    await db.commit()
    async with Client(db) as c:
        h = c.as_(anna)
        assert {r["platform"] for r in (await h.get("/api/cm/accounts?twitch=1")).json()} == {"tiktok", "twitch"}
        rows = (await h.get(f"/api/cm/accounts?twitch=1&account=tiktok:{tacc.id}")).json()
        assert [r["platform"] for r in rows] == ["tiktok"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_target_actions_refused_when_platform_closed_for_the_actor(pg_session, cmenv, tiktok):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    tacc = await _tt_account(db, owner=anna)
    await db.commit()
    scheduled = await _at(db, anna, tacc, minutes=120)
    failed = await _at(db, anna, tacc, minutes=-5, status="FAILED")
    db.add(cm_features.CmUserFeature(user_id=anna.id, key="platform_tiktok", enabled=False))
    await db.commit()
    async with Client(db) as c:
        h = c.as_(anna)
        later = (utcnow() + timedelta(hours=3)).isoformat()
        r = await h.patch(f"/api/cm/targets/{scheduled.id}", json={"scheduled_at": later})
        assert r.status_code == 403 and r.json()["detail"] == OFF
        r = await h.post(f"/api/cm/targets/{scheduled.id}/publish-now")
        assert r.status_code == 403 and r.json()["detail"] == OFF
        r = await h.post(f"/api/cm/targets/{failed.id}/retry", json={})
        assert r.status_code == 403 and r.json()["detail"] == OFF
    assert (await _fresh(db, failed)).status == "FAILED"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_shared_group_member_with_network_closed(pg_session, cmenv, tiktok):
    db = pg_session
    owner = await _user(db, "owner@t.dev")
    guest = await _user(db, "guest@t.dev")
    tacc = await _tt_account(db, owner=owner)
    await _shared_group(db, owner, guest, tacc, role="editor")
    db.add(cm_features.CmUserFeature(user_id=guest.id, key="platform_tiktok", enabled=False))
    await db.commit()
    body = {"org_id": -owner.id, "title": "Clair de lune", "caption": "Debussy", "file_name": "clip.mp4",
            "video_size": 2048, "targets": [_tt_target(tacc.id)]}
    async with Client(db) as c:
        h = c.as_(guest)
        rows = (await h.get(f"/api/cm/accounts?org_id={-owner.id}")).json()
        assert [(r["id"], r["can_post"], r["blocked_reason"]) for r in rows] == [(tacc.id, False, "platform_off")]
        r = await h.post("/api/cm/posts", json=body)
        assert r.status_code == 403 and r.json()["detail"] == OFF
        rows = (await c.as_(owner).get("/api/cm/accounts")).json()
        assert [(r["id"], r["can_post"]) for r in rows] == [(tacc.id, True)]
