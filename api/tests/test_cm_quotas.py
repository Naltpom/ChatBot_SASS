"""Natures de publication ouvertes par personne et quotas par compte (services/cm_quotas.py) : catalogue des
fonctionnalités par app et par nature, `post_kinds` de GET /config, 403 `feature_off` et 429 `quota_reached` sur
POST /posts et POST /posts/{id}/targets, règle la plus précise, règles globales sans effet sur un superadmin. Vraie
base jetable pour les routes ; Meta et TikTok simulés."""
from datetime import timedelta

import pytest
from sqlalchemy import update as sa_update

from src.services.crypto import encrypt_secret
from src.core.time import utcnow
from src.main import app  # noqa: F401  (briques de Chain enregistrées)
from src.models.cm import KIND_PLATFORMS, POST_KIND_VIDEO, POST_KINDS, POST_READY, CmPost, InstagramAccount
from src.models.cm_admin import CmQuota
from src.routers import cm as cm_router
from src.services import cm_features, cm_quotas
from src.services import instagram_service as ig

from test_cm import _ig_api, _ig_target, _tt_target, cmenv, meta  # noqa: F401  (fixtures)
from test_tiktok import Client, _user, tiktok  # noqa: F401  (fixture)
from test_tiktok import _account as _tt_account


def _rule(platform: str, kind: str, n: int, user_id=None) -> CmQuota:
    return CmQuota(user_id=user_id, platform=platform, kind=kind, max_posts=n)


def test_every_feature_and_brick_has_an_app_and_a_kind():
    feats = [*cm_features.REGISTRY, *cm_features.dynamic()]
    assert cm_features.dynamic()
    assert all(f.app in ("content", "community", "clip", "chain") and f.kind in ("access", "feature") for f in feats)
    by = {f.key: (f.app, f.kind) for f in cm_features.REGISTRY}
    assert by["app_content"] == ("content", "access") and by["flags"] == ("community", "feature")
    assert by["clip_relay"] == ("clip", "feature") and by["app_chain"] == ("chain", "access")
    assert all(f.app == "chain" and f.kind == "feature" for f in cm_features.dynamic())
    with pytest.raises(ValueError):
        cm_features.Feature(key="x", label="x", description="x", auto_text="x", auto=lambda u: True, app="music")


def test_every_kind_but_video_has_its_feature_open_to_everyone():
    assert set(cm_features.POST_KIND_FEATURES) == set(POST_KINDS) - {POST_KIND_VIDEO}
    for key in set(cm_features.POST_KIND_FEATURES.values()):
        f = cm_features.get(key)
        assert f.app == "content" and f.kind == "feature" and f.auto(None)


def test_closed_kind_is_an_empty_list_not_a_missing_key():
    everything = cm_router._post_kinds()
    closed = cm_router._post_kinds({"image", "poll"})
    assert list(closed) == list(everything)
    assert closed["image"] == [] and closed["poll"] == []
    assert {k: v for k, v in closed.items() if k not in ("image", "poll")} == {
        k: v for k, v in everything.items() if k not in ("image", "poll")}
    assert set(everything["story"]) <= set(KIND_PLATFORMS["story"])


def test_most_precise_rule_wins():
    glob_all, glob_ig = _rule("*", "*", 9), _rule("instagram", "*", 5)
    glob_story, glob_ig_story = _rule("*", "story", 4), _rule("instagram", "story", 3)
    mine = _rule("*", "*", 7, user_id=1)
    assert cm_quotas.pick([], "instagram", "story") is None
    assert cm_quotas.pick([glob_all, glob_ig, glob_story, glob_ig_story], "instagram", "story") is glob_ig_story
    assert cm_quotas.pick([glob_all, glob_ig, glob_story], "instagram", "story") is glob_ig
    assert cm_quotas.pick([glob_all, glob_story], "instagram", "story") is glob_story
    assert cm_quotas.pick([glob_all, glob_ig_story, mine], "instagram", "story") is mine
    assert cm_quotas.pick([glob_ig_story], "instagram", "image") is None
    assert cm_quotas.pick([glob_ig_story], "facebook", "story") is None


# --------------------------------------------------------------------------
# Routes (vraie base)
# --------------------------------------------------------------------------

async def _ig_other(db, owner) -> InstagramAccount:
    acc = InstagramAccount(owner_user_id=owner.id, mode="api", ig_user_id="17841400000000002", username="kiwi.signal",
                           scopes=ig.SCOPES, access_token_enc=encrypt_secret("IGlong"),
                           access_token_expires_at=utcnow() + timedelta(days=50))
    db.add(acc)
    await db.flush()
    return acc


async def _post(db, h, kind: str, targets: list):
    """POST /posts ; créée, la publication passe READY : trois envois en cours bloqueraient la suivante."""
    r = await h.post("/api/cm/posts", json={"title": "Coulisses", "kind": kind, "file_name": "media",
                                            "video_size": 2048, "targets": targets})
    if r.status_code == 200:
        await db.execute(sa_update(CmPost).where(CmPost.id == r.json()["post_id"]).values(status=POST_READY))
        await db.commit()
    return r


def _story(acc_id) -> dict:
    return {"platform": "instagram", "account_id": acc_id, "options": {}}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_closed_kind_is_hidden_and_refused(pg_session, cmenv, meta):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    boss = await _user(db, "boss@t.dev", is_superadmin=True)
    acc = await _ig_api(db, anna)
    await db.commit()
    async with Client(db) as c:
        before = (await c.as_(anna).get("/api/cm/config")).json()
        routine = (await c.as_(boss).get("/api/cm/config")).json()["post_kinds"]
        assert routine == before["post_kinds"] and all(routine.values())
        r = await _post(db, c.as_(anna), "image", [_story(acc.id)])
        assert r.status_code == 200, r.text
        post_id = r.json()["post_id"]

        await cm_features.set_user(db, anna.id, "kind_image", False)
        after = (await c.as_(anna).get("/api/cm/config")).json()
        assert after["post_kinds"]["image"] == [] and list(after["post_kinds"]) == list(before["post_kinds"])
        assert {k: v for k, v in after.items() if k != "post_kinds"} == {
            k: v for k, v in before.items() if k != "post_kinds"}
        r = await _post(db, c.as_(anna), "image", [_story(acc.id)])
        assert r.status_code == 403 and r.json()["detail"]["code"] == "feature_off"
        r = await c.as_(anna).post(f"/api/cm/posts/{post_id}/targets", json={"targets": [_story(acc.id)]})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "feature_off"
        assert (await _post(db, c.as_(anna), "video", [_ig_target(acc.id)])).status_code == 200
        assert (await c.as_(boss).get("/api/cm/config")).json()["post_kinds"] == routine


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_personal_quota_per_account_and_kind(pg_session, cmenv, meta, tiktok):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    acc, other = await _ig_api(db, anna), await _ig_other(db, anna)
    tacc = await _tt_account(db, owner=anna)
    db.add(_rule("instagram", "story", 2, user_id=anna.id))
    await db.commit()
    async with Client(db) as c:
        h = c.as_(anna)
        for _ in range(2):
            assert (await _post(db, h, "story", [_story(acc.id)])).status_code == 200
        r = await _post(db, h, "story", [_story(acc.id)])
        assert r.status_code == 429
        detail = r.json()["detail"]
        assert (detail["code"], detail["platform"], detail["kind"], detail["limit"]) == (
            "quota_reached", "instagram", "story", 2)
        assert (await _post(db, h, "story", [_story(other.id)])).status_code == 200
        assert (await _post(db, h, "image", [_story(acc.id)])).status_code == 200

        db.add(_rule("instagram", "*", 3, user_id=anna.id))
        await db.commit()
        r = await _post(db, h, "video", [_tt_target(tacc.id)])
        assert r.status_code == 200, r.text
        r = await h.post(f"/api/cm/posts/{r.json()['post_id']}/targets", json={"targets": [_ig_target(acc.id)]})
        assert r.status_code == 429 and r.json()["detail"]["code"] == "quota_reached"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_global_quota_spares_superadmins_but_not_their_own_rule(pg_session, cmenv, meta):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    boss = await _user(db, "boss@t.dev", is_superadmin=True)
    acc_a, acc_b = await _ig_api(db, anna), await _ig_other(db, boss)
    db.add(_rule("instagram", "story", 1))
    await db.commit()
    async with Client(db) as c:
        assert (await _post(db, c.as_(anna), "story", [_story(acc_a.id)])).status_code == 200
        assert (await _post(db, c.as_(anna), "story", [_story(acc_a.id)])).status_code == 429
        for _ in range(2):
            assert (await _post(db, c.as_(boss), "story", [_story(acc_b.id)])).status_code == 200
        db.add(_rule("*", "*", 2, user_id=boss.id))
        await db.commit()
        r = await _post(db, c.as_(boss), "story", [_story(acc_b.id)])
        assert r.status_code == 429 and r.json()["detail"]["limit"] == 2
