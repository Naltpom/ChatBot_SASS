"""Publication prête sans fichier à envoyer (services/cm_post_ready.py) : vidéo de la bibliothèque ou texte, mêmes
contrôles et mêmes refus que POST /posts, essai à blanc sans écriture. Vraie base jetable."""
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmAsset, CmGroup, CmPost, CmProposal, CmSource, CmTarget, ThreadsAccount
from src.models.tiktok import TikTokAccount
from src.models.user import User
from src.services import cm_jobs
from src.services import cm_post_ready as ready
from src.services import threads_service as th
from src.services import tiktok_service as tt
from src.services.cm_post_create import TargetSpec
from src.services.cm_tenant import Tenant
from src.services.crypto import encrypt_secret

EMAIL = "a@t.dev"


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", "svc-ready-token")
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", EMAIL)
    monkeypatch.setattr(settings, "CM_STORAGE_REQUIRED", False)
    monkeypatch.setattr(settings, "TIKTOK_CLIENT_KEY", "ck_test")
    monkeypatch.setattr(settings, "TIKTOK_CLIENT_SECRET", "cs_test")
    monkeypatch.setattr(settings, "THREADS_APP_ID", "th-app")
    monkeypatch.setattr(settings, "THREADS_APP_SECRET", "th-secret")
    launched: list[int] = []
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: launched.append(target_id))
    return launched


async def _owner(db):
    u = User(email=EMAIL, name="a", hashed_password="x", is_active=True, email_verified=True)
    db.add(u)
    await db.flush()
    now = utcnow()
    tk = TikTokAccount(owner_user_id=u.id, connected_by_user_id=u.id, open_id="oid-ready", display_name="studio.demo",
                       scopes=tt.SCOPES, access_token_enc=encrypt_secret("act.1"),
                       refresh_token_enc=encrypt_secret("rft.1"), access_token_expires_at=now + timedelta(hours=10),
                       refresh_token_expires_at=now + timedelta(days=300))
    thr = ThreadsAccount(owner_user_id=u.id, threads_user_id="th-ready", username="ghosthands", scopes=th.SCOPES,
                         access_token_enc=encrypt_secret("THlong"), access_token_expires_at=now + timedelta(days=50))
    src = CmSource(owner_user_id=u.id, folder_id="f-ready", provider="gdrive")
    db.add_all([tk, thr, src])
    await db.flush()
    asset = CmAsset(source_id=src.id, file_id="v-ready", name="clip.mp4", size=10, mime_type="video/mp4",
                    duration_sec=10)
    db.add(asset)
    await db.flush()
    proposal = CmProposal(owner_user_id=u.id, source_id=src.id, asset_id=asset.id, accounts=[f"tiktok:{tk.id}"])
    db.add(proposal)
    await db.commit()
    return u, Tenant(None, u.id, None), tk, thr, asset, proposal


def _tiktok(acc_id, when=None) -> TargetSpec:
    return TargetSpec(platform="tiktok", account_id=acc_id, scheduled_at=when,
                      options={"mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True})


def _threads(acc_id, when=None) -> TargetSpec:
    return TargetSpec(platform="threads", account_id=acc_id, scheduled_at=when, options={})


async def _counts(db) -> tuple[int, int]:
    posts = (await db.execute(select(func.count()).select_from(CmPost))).scalar()
    targets = (await db.execute(select(func.count()).select_from(CmTarget))).scalar()
    return posts, targets


async def _proposal_status(db, proposal_id) -> str:
    return (await db.execute(select(CmProposal.status).where(CmProposal.id == proposal_id))).scalar_one()


@asynccontextmanager
async def _client(db, user):
    async def _get_db():
        yield db
    app.dependency_overrides[get_db] = _get_db
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as h:
            h.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
            yield h
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_library_scheduled_is_ready_and_uses_the_proposal(pg_session, env):
    u, tenant, tk, _, asset, proposal = await _owner(pg_session)
    plan = await ready.plan(pg_session, tenant, u, title="  Clair de lune ", caption="Debussy",
                            targets=[_tiktok(tk.id)], asset=asset, ref="kiwi/clip-1")
    assert plan.title == "Clair de lune" and plan.ref == "kiwi/clip-1" and plan.asset is asset
    post, targets = await ready.create_from_library(pg_session, tenant, u, asset, plan.title, "Debussy",
                                                    plan.planned, ref=plan.ref,
                                                    rights={"rights": "public_domain", "rights_note": None})
    assert post.status == "READY" and post.asset_id == asset.id and post.draft_at is None
    assert post.ref == "kiwi/clip-1" and post.rights == "public_domain" and post.media_path is None
    assert post.file_name == "clip.mp4" and post.video_size == 10 and post.mime_type == "video/mp4"
    rows = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
    assert [t.status for t in rows] == ["SCHEDULED"] and [t.id for t in targets] == [rows[0].id]
    assert env == [rows[0].id]
    assert await _proposal_status(pg_session, proposal.id) == "used"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_library_draft_launches_nothing(pg_session, env):
    u, tenant, tk, _, asset, proposal = await _owner(pg_session)
    plan = await ready.plan(pg_session, tenant, u, title="Brouillon", caption="", targets=[_tiktok(tk.id)], asset=asset)
    post, targets = await ready.create_from_library(pg_session, tenant, u, asset, plan.title, "", plan.planned,
                                                    draft=True)
    assert post.status == "READY" and post.draft_at is not None
    assert [t.status for t in targets] == ["DRAFT"]
    assert env == []
    assert await _proposal_status(pg_session, proposal.id) == "used"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_text_scheduled(pg_session, env):
    u, tenant, _, thr, _, _ = await _owner(pg_session)
    plan = await ready.plan(pg_session, tenant, u, title="Annonce", caption="Nouveau morceau demain !",
                            targets=[_threads(thr.id)], kind="text")
    post, targets = await ready.create_text(pg_session, tenant, u, plan.title, "Nouveau morceau demain !",
                                            plan.planned, rights={"rights": None, "rights_note": None})
    assert post.status == "READY" and post.kind == "text" and post.video_size == 0 and post.draft_at is None
    assert [t.status for t in targets] == ["SCHEDULED"]
    assert env == [targets[0].id]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_text_draft(pg_session, env):
    u, tenant, _, thr, _, _ = await _owner(pg_session)
    plan = await ready.plan(pg_session, tenant, u, title="Annonce", caption="Bientôt", targets=[_threads(thr.id)],
                            kind="text")
    post, targets = await ready.create_text(pg_session, tenant, u, plan.title, "Bientôt", plan.planned, draft=True)
    assert post.kind == "text" and post.draft_at is not None
    assert [t.status for t in targets] == ["DRAFT"]
    assert env == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_library_in_another_kind_is_refused_like_post_posts(pg_session, env):
    u, tenant, tk, _, asset, _ = await _owner(pg_session)
    with pytest.raises(HTTPException) as e:
        await ready.plan(pg_session, tenant, u, title="x", caption="", targets=[_tiktok(tk.id)], kind="image",
                         asset=asset)
    assert e.value.status_code == 400 and e.value.detail == "Une vidéo de la bibliothèque se publie en vidéo."
    async with _client(pg_session, u) as h:
        r = await h.post("/api/cm/posts", json={"title": "x", "kind": "image", "asset_id": asset.id,
                                                "targets": [{"platform": "tiktok", "account_id": tk.id,
                                                             "options": _tiktok(tk.id).options}]})
    assert r.status_code == 400 and r.json()["detail"] == e.value.detail
    assert await _counts(pg_session) == (0, 0)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_ref_taken_is_refused_with_the_first_post(pg_session, env):
    u, tenant, _, thr, _, _ = await _owner(pg_session)
    plan = await ready.plan(pg_session, tenant, u, title="Annonce", caption="Un", targets=[_threads(thr.id)],
                            kind="text", ref="kiwi/annonce")
    first, _ = await ready.create_text(pg_session, tenant, u, plan.title, "Un", plan.planned, ref=plan.ref)
    with pytest.raises(HTTPException) as e:
        await ready.plan(pg_session, tenant, u, title="Annonce", caption="Deux", targets=[_threads(thr.id)],
                         kind="text", ref=" kiwi/annonce ")
    assert e.value.status_code == 409
    assert e.value.detail == {"code": "duplicate_ref", "post_id": first.id,
                              "message": "Une publication active porte déjà la référence « kiwi/annonce »."}
    assert await _counts(pg_session) == (1, 1)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_daily_limit_refuses_before_writing(pg_session, env, monkeypatch):
    u, tenant, _, thr, _, _ = await _owner(pg_session)
    plan = await ready.plan(pg_session, tenant, u, title="Annonce", caption="Un", targets=[_threads(thr.id)],
                            kind="text")
    monkeypatch.setattr(settings, "CM_DAILY_POSTS", 0)
    with pytest.raises(HTTPException) as e:
        await ready.create_text(pg_session, tenant, u, plan.title, "Un", plan.planned)
    assert e.value.status_code == 429 and "Limite de 0 publications" in e.value.detail
    with pytest.raises(HTTPException) as e:
        await ready.verify(pg_session, tenant, u, title="Annonce", caption="Un", targets=[_threads(thr.id)])
    assert e.value.status_code == 429
    assert await _counts(pg_session) == (0, 0) and env == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_drive_is_storage_required(pg_session, env, monkeypatch):
    u, tenant, tk, _, asset, _ = await _owner(pg_session)
    monkeypatch.setattr(settings, "CM_STORAGE_REQUIRED", True)
    with pytest.raises(HTTPException) as e:
        await ready.verify(pg_session, tenant, u, title="Clip", caption="", targets=[_tiktok(tk.id)],
                           asset_id=asset.id)
    assert e.value.status_code == 409 and e.value.detail["code"] == "storage_required"
    assert await _counts(pg_session) == (0, 0)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_verify_writes_nothing(pg_session, env):
    u, tenant, tk, thr, asset, proposal = await _owner(pg_session)
    later = utcnow().replace(microsecond=0) + timedelta(hours=2)
    video = await ready.verify(pg_session, tenant, u, title=" Clip ", caption="", targets=[_tiktok(tk.id, later)],
                               asset_id=asset.id, ref="kiwi/clip-9")
    assert video.title == "Clip" and video.ref == "kiwi/clip-9" and video.asset.id == asset.id
    assert [(t.platform, when) for t, _, when in video.planned] == [("tiktok", later)]
    text = await ready.verify(pg_session, tenant, u, title="Annonce", caption="Bientôt", targets=[_threads(thr.id)])
    assert text.asset is None and [t.platform for t, _, _ in text.planned] == ["threads"]
    await pg_session.commit()
    assert await _counts(pg_session) == (0, 0) and env == []
    assert await _proposal_status(pg_session, proposal.id) == "open"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_verify_with_the_kind_given(pg_session, env):
    u, tenant, tk, thr, asset, _ = await _owner(pg_session)
    with pytest.raises(HTTPException) as e:
        await ready.verify(pg_session, tenant, u, title="Clip", caption="", targets=[_tiktok(tk.id)],
                           asset_id=asset.id, kind="image")
    assert (e.value.status_code, e.value.detail) == (400, "Une vidéo de la bibliothèque se publie en vidéo.")
    video = await ready.verify(pg_session, tenant, u, title="Clip", caption="", targets=[_tiktok(tk.id)],
                               asset_id=asset.id, kind="video")
    text = await ready.verify(pg_session, tenant, u, title="Annonce", caption="Bientôt", targets=[_threads(thr.id)],
                              kind="text")
    assert (video.asset.id, text.asset) == (asset.id, None)
    assert [t.platform for t, _, _ in text.planned] == ["threads"]
    assert await _counts(pg_session) == (0, 0) and env == []


async def _refused_library(db, case, u, tenant, asset):
    """Espace et `asset_id` du cas de refus `case` ; la vidéo de `_owner` est modifiée si besoin."""
    source = await db.get(CmSource, asset.source_id)
    asset_id = asset.id
    if case == "other_owner":
        other = User(email="b@t.dev", name="b", hashed_password="x", is_active=True, email_verified=True)
        db.add(other)
        await db.flush()
        tenant = Tenant(None, other.id, None)
    elif case == "revoked":
        source.revoked_at = utcnow()
    elif case == "unknown":
        asset_id = asset.id + 100000
    elif case == "group":
        mine, other = CmGroup(owner_user_id=u.id, name="Clips"), CmGroup(owner_user_id=u.id, name="Autres")
        db.add_all([mine, other])
        await db.flush()
        source.group_id = mine.id
        tenant.group_ids = [other.id]
    elif case == "removed":
        asset.removed_at = utcnow()
    await db.commit()
    return tenant, asset_id


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("case,code,detail", [
    ("other_owner", 404, "Vidéo introuvable dans la bibliothèque."),
    ("revoked", 404, "Vidéo introuvable dans la bibliothèque."),
    ("unknown", 404, "Vidéo introuvable dans la bibliothèque."),
    ("group", 404, "Vidéo introuvable dans la bibliothèque."),
    ("removed", 409, "Cette vidéo n'est plus dans le dossier Drive."),
])
async def test_library_asset_refusals(pg_session, env, case, code, detail):
    u, tenant, tk, _, asset, proposal = await _owner(pg_session)
    tenant, asset_id = await _refused_library(pg_session, case, u, tenant, asset)
    with pytest.raises(HTTPException) as e:
        await ready.library_asset(pg_session, tenant, asset_id)
    assert (e.value.status_code, e.value.detail) == (code, detail)
    with pytest.raises(HTTPException) as e:
        await ready.verify(pg_session, tenant, u, title="Clip", caption="", targets=[_tiktok(tk.id)],
                           asset_id=asset_id)
    assert (e.value.status_code, e.value.detail) == (code, detail)
    assert await _counts(pg_session) == (0, 0) and env == []
    assert await _proposal_status(pg_session, proposal.id) == "open"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_verify_variant_refused_writes_nothing(pg_session, env):
    u, tenant, tk, thr, asset, proposal = await _owner(pg_session)
    plan = await ready.plan(pg_session, tenant, u, title="Annonce", caption="Un", targets=[_threads(thr.id)],
                            kind="text")
    main, _ = await ready.create_text(pg_session, tenant, u, plan.title, "Un", plan.planned)
    env.clear()
    with pytest.raises(HTTPException) as e:
        await ready.verify(pg_session, tenant, u, title="Clip", caption="", targets=[_tiktok(tk.id)],
                           asset_id=asset.id, variant_of=main.id)
    assert e.value.status_code == 400
    assert e.value.detail == "Une version d'essai part sur un seul compte Instagram, en Reel d'essai."
    await pg_session.commit()
    assert await _counts(pg_session) == (1, 1) and env == []
    assert await _proposal_status(pg_session, proposal.id) == "open"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_library_past_time_becomes_now_and_launches(pg_session, env):
    u, tenant, tk, _, asset, _ = await _owner(pg_session)
    plan = await ready.plan(pg_session, tenant, u, title="Clip", caption="", targets=[_tiktok(tk.id)], asset=asset)
    past = utcnow() - timedelta(hours=1)
    planned = [(t, options, past) for t, options, _ in plan.planned]
    before = utcnow()
    _, targets = await ready.create_from_library(pg_session, tenant, u, asset, plan.title, "", planned)
    assert before <= targets[0].scheduled_at <= utcnow()
    assert targets[0].status == "SCHEDULED" and env == [targets[0].id]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_library_future_time_is_not_launched(pg_session, env):
    u, tenant, tk, _, asset, _ = await _owner(pg_session)
    later = utcnow().replace(microsecond=0) + timedelta(hours=2)
    plan = await ready.plan(pg_session, tenant, u, title="Clip", caption="", targets=[_tiktok(tk.id, later)],
                            asset=asset)
    _, targets = await ready.create_from_library(pg_session, tenant, u, asset, plan.title, "", plan.planned)
    assert targets[0].scheduled_at == later and targets[0].status == "SCHEDULED"
    assert env == []
