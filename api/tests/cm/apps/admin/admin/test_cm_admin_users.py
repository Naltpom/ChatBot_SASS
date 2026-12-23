"""Administration → profil d'une personne, liste des personnes (tri, filtre par app, comptes, exceptions) et page
Quotas (cm/apps/admin/admin/users.py, règles de services/cm_quotas.py). Vraie base jetable."""
from datetime import timedelta

import pytest

from src.core.time import utcnow
from src.models.cm import T_CANCELLED, CmPost, CmTarget, ThreadsAccount
from src.models.cm_admin import CmQuota
from src.services import cm_quotas
from src.cm.core import features as cm_features

from helpers.cm import _ig_api
from helpers.cm_admin import _client, _user, db_app  # noqa: F401  (fixture)
from helpers.tiktok import _account as _tt_account

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


async def _target(db, acc, platform: str, kind: str, *, ago=timedelta(minutes=5), status="SCHEDULED") -> None:
    when = utcnow() - ago
    post = CmPost(owner_user_id=acc.owner_user_id, title="x", video_size=1, kind=kind, created_at=when)
    db.add(post)
    await db.flush()
    db.add(CmTarget(post_id=post.id, platform=platform, account_id=acc.id, scheduled_at=when, status=status,
                    options={}, created_at=when))
    await db.flush()


def _kind(account: dict, kind: str) -> dict:
    return next(k for k in account["kinds"] if k["kind"] == kind)


async def test_admin_user_and_quota_routes_are_for_admins(db_app):
    db = db_app
    member = await _user(db, "member@t.dev")
    await db.commit()
    async with _client(member) as c:
        for method, path, body in [("GET", f"/api/cm/admin/users/{member.id}", None),
                                   ("PUT", f"/api/cm/admin/users/{member.id}/quotas", {"rules": []}),
                                   ("GET", "/api/cm/admin/quotas", None),
                                   ("PUT", "/api/cm/admin/quotas", {"rules": []})]:
            assert (await c.request(method, path, json=body)).status_code == 403, path


async def test_profile_apps_accounts_and_personal_quotas(db_app):
    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    anna = await _user(db, "anna@t.dev")
    ig = await _ig_api(db, anna)
    await _tt_account(db, owner=anna)
    db.add(ThreadsAccount(owner_user_id=anna.id, threads_user_id="th-1", username="old", revoked_at=utcnow()))
    await _target(db, ig, "instagram", "story")
    await _target(db, ig, "instagram", "image")
    await _target(db, ig, "instagram", "story", status=T_CANCELLED)
    await _target(db, ig, "instagram", "story", ago=timedelta(hours=25))
    db.add(CmQuota(platform="instagram", kind="*", max_posts=5))
    await db.commit()
    await cm_features.set_user(db, anna.id, "kind_image", False)
    async with _client(boss) as c:
        assert (await c.get("/api/cm/admin/users/999999")).status_code == 404
        r = await c.put(f"/api/cm/admin/users/{anna.id}/quotas",
                        json={"rules": [{"platform": "instagram", "kind": "story", "max_posts": 2}]})
        assert r.status_code == 200, r.text
        prof = r.json()
        assert prof["email"] == "anna@t.dev" and prof["status"] == "active" and prof["role"] == "member"
        assert prof["overrides"] == 2
        apps = {a["app"]: a for a in prof["apps"]}
        assert list(apps) == ["content", "community", "clip", "chain"]
        assert apps["content"]["access"]["key"] == "app_content" and apps["content"]["access"]["on"] is True
        assert apps["clip"]["access"]["on"] is False and apps["clip"]["access"]["source"] == "auto"
        image = next(f for f in apps["content"]["features"] if f["key"] == "kind_image")
        assert (image["on"], image["source"], image["override"], image["default"]) == (False, "user", False, None)
        assert apps["chain"]["features"] and all(f["key"].startswith("brick.") for f in apps["chain"]["features"])
        assert [(a["platform"], a["name"]) for a in prof["accounts"]] == [("tiktok", "studio.demo"),
                                                                          ("instagram", "@ghosthands.music")]
        acc = prof["accounts"][1]
        assert [k["kind"] for k in acc["kinds"]] == ["video", "image", "carousel", "story"]
        story = _kind(acc, "story")
        assert (story["used"], story["used_kind"], story["limit"], story["source"], story["personal"]) == (
            1, 1, 2, "personal", 2)
        assert story["ratio"] == 0.5
        image = _kind(acc, "image")
        assert (image["used"], image["used_kind"], image["limit"], image["source"], image["rule"]) == (
            2, 1, 5, "global", {"platform": "instagram", "kind": "*"})
        assert _kind(prof["accounts"][0], "video")["limit"] is None
        assert prof["quota_rules"][0]["max_posts"] == 2
        assert "exempt" not in acc and "quota_exempt" not in prof

        r = await c.put(f"/api/cm/admin/users/{anna.id}/quotas",
                        json={"rules": [{"platform": "instagram", "kind": "story", "max_posts": None},
                                        {"platform": "tiktok", "kind": "story", "max_posts": 1}]})
        assert r.status_code == 422
        assert len((await c.get(f"/api/cm/admin/users/{anna.id}")).json()["quota_rules"]) == 1
        r = await c.put(f"/api/cm/admin/users/{anna.id}/quotas",
                        json={"rules": [{"platform": "instagram", "kind": "story", "max_posts": -1}]})
        assert r.status_code == 422
        r = await c.put(f"/api/cm/admin/users/{anna.id}/quotas",
                        json={"rules": [{"platform": "instagram", "kind": "story", "max_posts": None}]})
        assert r.json()["quota_rules"] == [] and _kind(r.json()["accounts"][1], "story")["limit"] == 5


async def test_users_list_sort_app_filter_and_row_counts(db_app):
    db = db_app
    now = utcnow()
    boss = await _user(db, "boss@t.dev", superadmin=True, created=now - timedelta(days=3),
                       last_login=now - timedelta(days=2))
    anna = await _user(db, "anna@t.dev", created=now - timedelta(days=1), last_login=now)
    zoe = await _user(db, "zoe@t.dev", created=now)
    await _ig_api(db, anna)
    await _tt_account(db, owner=anna)
    db.add(CmQuota(user_id=zoe.id, platform="*", kind="*", max_posts=3))
    await db.commit()
    async with _client(boss) as c:
        async def emails(**params):
            r = await c.get("/api/cm/admin/users", params={"q": "t.dev", **params})
            assert r.status_code == 200, r.text
            return [u["email"] for u in r.json()["items"]]
        assert await emails() == ["zoe@t.dev", "anna@t.dev", "boss@t.dev"]
        assert await emails(sort="seen") == ["anna@t.dev", "boss@t.dev", "zoe@t.dev"]
        assert await emails(sort="name") == ["anna@t.dev", "boss@t.dev", "zoe@t.dev"]
        assert await emails(app="clip") == ["boss@t.dev"]
        assert await emails(app="content") == ["zoe@t.dev", "anna@t.dev", "boss@t.dev"]
        assert await emails(filter="override") == ["zoe@t.dev"]
        rows = {u["email"]: u for u in (await c.get("/api/cm/admin/users", params={"q": "t.dev"})).json()["items"]}
        assert rows["anna@t.dev"]["accounts"] == {"count": 2, "platforms": ["tiktok", "instagram"]}
        assert rows["zoe@t.dev"]["accounts"] == {"count": 0, "platforms": []} and rows["zoe@t.dev"]["overrides"] == 1

        await c.put(f"/api/cm/admin/users/{anna.id}/features/app_clip", json={"enabled": True})
        await c.put(f"/api/cm/admin/users/{boss.id}/features/app_content", json={"enabled": False})
        assert await emails(app="clip") == ["anna@t.dev", "boss@t.dev"]
        assert await emails(app="content") == ["zoe@t.dev", "anna@t.dev"]
        await c.put("/api/cm/admin/features/app_clip", json={"default": False})
        assert await emails(app="clip") == ["anna@t.dev"]
        await c.put("/api/cm/admin/features/app_clip", json={"default": True})
        assert await emails(app="clip") == ["zoe@t.dev", "anna@t.dev", "boss@t.dev"]
        assert (await c.get("/api/cm/admin/users", params={"sort": "nope"})).status_code == 422
    for app in cm_features.APPS:
        for u in (boss, anna, zoe):
            on = await cm_features.has(db, u, next(f.key for f in cm_features.REGISTRY
                                                   if f.app == app and f.kind == cm_features.ACCESS))
            async with _client(boss) as c:
                listed = await c.get("/api/cm/admin/users", params={"q": u.email, "app": app})
                assert (listed.json()["total"] == 1) is on, (app, u.email)


async def test_quotas_page_lists_every_connected_account(db_app):
    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    anna = await _user(db, "anna@t.dev")
    bob = await _user(db, "bob@t.dev")
    ig = await _ig_api(db, anna)
    tt = await _tt_account(db, owner=bob)
    boss_tt = await _tt_account(db, owner=boss, open_id="oid-boss")
    for _ in range(4):
        await _target(db, tt, "tiktok", "video")
        await _target(db, boss_tt, "tiktok", "video")
    await db.commit()
    async with _client(boss) as c:
        r = await c.put("/api/cm/admin/quotas", json={"rules": [{"platform": "tiktok", "kind": "video", "max_posts": 5},
                                                                {"platform": "instagram", "kind": "story",
                                                                 "max_posts": 0},
                                                                {"platform": "instagram", "kind": "image",
                                                                 "max_posts": 5}]})
        assert r.status_code == 200, r.text
        conf = r.json()
        assert "accounts" not in conf and len(conf["rules"]) == 3 and conf["personal_rules"] == []
        plats = {p["platform"]: p for p in conf["platforms"]}
        assert plats["tiktok"]["kinds"] == ["video", "image", "carousel"] and plats["threads"]["known_limit"]["per"] == "checked_on_send"
        assert plats["youtube"]["known_limit"]["max"] > 0 and conf["cm_daily_posts"]["max"] > 0
        assert (await c.put("/api/cm/admin/quotas", json={"rules": [{"platform": "nope", "kind": "*",
                                                                     "max_posts": 1}]})).status_code == 422
        await c.put(f"/api/cm/admin/users/{anna.id}/quotas",
                    json={"rules": [{"platform": "instagram", "kind": "image", "max_posts": 9}]})

        page = (await c.get("/api/cm/admin/quotas")).json()
        assert page["personal_rules"][0]["user"]["email"] == "anna@t.dev"
        items = page["accounts"]["items"]
        assert [(i["platform"], i["owner"]["email"]) for i in items] == [
            ("instagram", "anna@t.dev"), ("tiktok", "bob@t.dev"), ("tiktok", "boss@t.dev")]
        assert page["accounts"]["total"] == 3
        story = _kind(items[0], "story")
        assert (story["limit"], story["source"], story["ratio"]) == (0, "global", 1.0)
        image = _kind(items[0], "image")
        assert (image["limit"], image["source"], image["personal"]) == (5, "global", 9)
        bob_video = _kind(items[1], "video")
        assert (bob_video["used"], bob_video["limit"], bob_video["ratio"]) == (4, 5, 0.8)
        boss_video = _kind(items[2], "video")
        assert (boss_video["used"], boss_video["limit"]) == (4, 5)

        async def listed(**params):
            got = (await c.get("/api/cm/admin/quotas", params=params)).json()["accounts"]
            return [(i["platform"], i["owner"]["email"]) for i in got["items"]]
        assert await listed(platform="tiktok") == [("tiktok", "bob@t.dev"), ("tiktok", "boss@t.dev")]
        assert await listed(near=1) == [("instagram", "anna@t.dev"), ("tiktok", "bob@t.dev"), ("tiktok", "boss@t.dev")]
        assert await listed(personal=1) == [("instagram", "anna@t.dev")]
        assert await listed(q="bob") == [("tiktok", "bob@t.dev")]
        assert await listed(q="ghosthands") == [("instagram", "anna@t.dev")]
        assert await listed(q="%") == [] and await listed(q="_") == []
        assert await listed(offset=2) == [("tiktok", "boss@t.dev")]
        assert (await c.get("/api/cm/admin/quotas", params={"platform": "nope"})).status_code == 422
    assert await cm_quotas.used_by_account(db, [("instagram", ig.id), ("tiktok", tt.id)]) == {
        ("tiktok", tt.id): {"video": 4}}
    assert await cm_quotas.used_by_account(db, []) == {}
