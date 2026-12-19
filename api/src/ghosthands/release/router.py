from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.release.models import GhRelease
from src.services import memberships

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-release"])
admin_router = APIRouter(prefix="/api/admin/music/release", tags=["admin-ghosthands-release"],
                         dependencies=[Depends(memberships.require_admin("music"))])
Platform = Literal["android", "ios"]


class ReleaseIn(BaseModel):
    build: int = Field(..., ge=1, le=1_000_000)
    version: str = Field("", max_length=20, pattern=r"^[0-9.]*$")


async def releases(db: AsyncSession) -> dict:
    rows = (await db.execute(select(GhRelease))).scalars().all()
    return {r.platform: {"build": r.build, "version": r.version} for r in rows}


@router.get("/release")
async def latest(response: Response, db: AsyncSession = Depends(get_db)):
    response.headers["Cache-Control"] = "public, max-age=300"
    return await releases(db)


@admin_router.get("")
async def admin_latest(db: AsyncSession = Depends(get_db)):
    return await releases(db)


@admin_router.put("/{platform}")
async def publish(platform: Platform, body: ReleaseIn, db: AsyncSession = Depends(get_db)):
    return await save(db, platform, body)


async def save(db: AsyncSession, platform: str, body: ReleaseIn) -> dict:
    row = await db.get(GhRelease, platform)
    if row is None:
        db.add(GhRelease(platform=platform, build=body.build, version=body.version))
    else:
        row.build, row.version = body.build, body.version
    await db.commit()
    return await releases(db)
