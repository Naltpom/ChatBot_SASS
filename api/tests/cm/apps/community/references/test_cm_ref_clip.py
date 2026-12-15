"""cm.chapote.fr : référence d'une publication. Une référence `proto-cut/…` (clip de Clip Maker) est libérée quand
une personne retire ou annule sa publication ; toute autre référence reste gardée par un retrait."""
from datetime import timedelta

import pytest
from fastapi import HTTPException

from src.core.time import utcnow
from src.models.cm import (POST_CANCELLED, POST_READY, T_CANCELLED, T_DRAFT, T_FAILED, T_SCHEDULED, CmPost,
                           CmTarget)
from src.models.user import User
from src.cm.apps.content.posts import router as cm_posts_router

CLIP_REF = "proto-cut/j/c1"


async def _person(db) -> User:
    u = User(email="clip@t.dev", hashed_password="x", is_active=True, email_verified=True, name="clip")
    db.add(u)
    await db.flush()
    return u


async def _post(db, owner: User, ref: str, *targets: dict, status: str = POST_READY) -> int:
    post = CmPost(owner_user_id=owner.id, user_id=owner.id, title="Clip", video_size=1, received_bytes=1,
                  ref=ref, status=status)
    db.add(post)
    await db.flush()
    for i, t in enumerate(targets):
        db.add(CmTarget(post_id=post.id, platform="tiktok", account_id=i + 1,
                        scheduled_at=utcnow() + timedelta(days=1), options={}, **t))
    await db.commit()
    return post.id


async def _free(db, owner: User, ref: str, post_id=None) -> None:
    tenant = await cm_posts_router._tenant(db, owner, None)
    await cm_posts_router._check_ref_free(db, tenant, ref, post_id)


async def _taken(db, owner: User, ref: str, post_id: int) -> None:
    with pytest.raises(HTTPException) as e:
        await _free(db, owner, ref)
    assert e.value.status_code == 409
    assert e.value.detail["code"] == "duplicate_ref" and e.value.detail["post_id"] == post_id


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_clip_ref_is_released_by_a_person_removal(pg_session):
    u = await _person(pg_session)
    await _post(pg_session, u, CLIP_REF, {"status": T_CANCELLED, "removed_at": utcnow()})
    await _free(pg_session, u, CLIP_REF)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_clip_ref_is_released_when_removed_from_calendar_after_publishing(pg_session):
    u = await _person(pg_session)
    now = utcnow()
    await _post(pg_session, u, CLIP_REF, {"status": T_CANCELLED, "removed_at": now, "published_at": now})
    await _free(pg_session, u, CLIP_REF)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_clip_ref_is_released_by_a_cancellation(pg_session):
    u = await _person(pg_session)
    await _post(pg_session, u, CLIP_REF, {"status": T_CANCELLED})
    await _free(pg_session, u, CLIP_REF)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_clip_ref_is_released_by_a_cancelled_post(pg_session):
    u = await _person(pg_session)
    await _post(pg_session, u, CLIP_REF, {"status": T_SCHEDULED}, status=POST_CANCELLED)
    await _free(pg_session, u, CLIP_REF)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("target_status", [T_SCHEDULED, T_DRAFT, T_FAILED])
async def test_clip_ref_is_kept_by_a_live_target(pg_session, target_status):
    u = await _person(pg_session)
    pid = await _post(pg_session, u, CLIP_REF, {"status": target_status})
    await _taken(pg_session, u, CLIP_REF, pid)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_clip_ref_is_kept_while_one_target_is_still_scheduled(pg_session):
    u = await _person(pg_session)
    pid = await _post(pg_session, u, CLIP_REF, {"status": T_CANCELLED, "removed_at": utcnow()}, {"status": T_SCHEDULED})
    await _taken(pg_session, u, CLIP_REF, pid)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("ref", ["kiwi/2026-12-02", "kiwi/proto-cut/x"])
async def test_other_refs_stay_kept_by_a_person_removal(pg_session, ref):
    u = await _person(pg_session)
    pid = await _post(pg_session, u, ref, {"status": T_CANCELLED, "removed_at": utcnow()})
    await _taken(pg_session, u, ref, pid)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_clip_ref_does_not_block_its_own_post(pg_session):
    u = await _person(pg_session)
    pid = await _post(pg_session, u, CLIP_REF, {"status": T_SCHEDULED})
    await _free(pg_session, u, CLIP_REF, pid)
