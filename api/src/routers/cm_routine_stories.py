"""User stories de l'administration pour la routine Claude (jeton de service d'un superadmin)."""
from typing import Literal, Optional

from fastapi import Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.models.user import User
from src.services import memberships
from src.cm.apps.admin.user_stories import service as cm_user_stories
from src.services.cm_deps import cm_router, get_routine_user

router = cm_router()


@router.get("/routine/user-stories")
async def routine_user_stories(q: Optional[str] = None, db: AsyncSession = Depends(get_db),
                               user: User = Depends(get_routine_user)):
    """Carnet des user stories (/admin/user-stories) en lecture seule pour la routine Claude : mêmes données et même
    ordre que GET /admin/user-stories (priorité, puis modification la plus récente). Écrire reste réservé à
    l'administration (superadmin, second facteur)."""
    return [cm_user_stories.out(s) for s in await cm_user_stories.all_stories(db, q)]


# Tickets des user stories pour la routine Claude (docs/CM_ROUTINES.md « User stories (routine) ») : mêmes
# règles que l'administration (cm/apps/admin/user_stories/service.py), auteur « service » dans l'historique. Le compte du
# jeton doit être superadmin (sinon 403), comme une session de l'administration.
ROUTINE_STORIES_BASE = "/api/cm/routine/user-stories"


async def get_routine_superadmin(user: User = Depends(get_routine_user), db: AsyncSession = Depends(get_db)) -> User:
    # Admin de cm, ou le compte de service de la routine (superadmin de chapote.fr depuis toujours).
    if not (user.is_superadmin or await memberships.is_admin_db(db, user, "cm")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
    return user


class RoutineStoryIn(BaseModel):
    title: Optional[str] = Field(None, max_length=cm_user_stories.MAX_TITLE)
    story: Optional[str] = Field(None, max_length=cm_user_stories.MAX_STORY)
    details: Optional[str] = Field(None, max_length=cm_user_stories.MAX_DETAILS)
    area: Optional[str] = Field(None, max_length=cm_user_stories.MAX_AREA)
    status: Optional[Literal["idea", "planned", "in_progress", "done", "dropped"]] = None
    priority: Optional[Literal["high", "medium", "low"]] = None


class RoutineStoryCommentIn(BaseModel):
    body: str = Field(..., max_length=cm_user_stories.MAX_COMMENT)


def _story_error(err: "cm_user_stories.StoryError") -> HTTPException:
    return HTTPException(err.status, str(err))


async def _routine_story(db: AsyncSession, story_id: int):
    try:
        return await cm_user_stories.get_story(db, story_id)
    except cm_user_stories.StoryError as err:
        raise _story_error(err)


@router.get("/routine/user-stories/history")
async def routine_stories_history(since: Optional[str] = None, story_id: Optional[int] = None,
                                  after_id: Optional[int] = None, before_id: Optional[int] = None,
                                  limit: int = Query(100, ge=1, le=cm_user_stories.HISTORY_LIMIT),
                                  db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_superadmin)):
    try:
        return await cm_user_stories.history(db, since=cm_user_stories.parse_since(since), story_id=story_id,
                                             after_id=after_id, before_id=before_id, limit=limit)
    except cm_user_stories.StoryError as err:
        raise _story_error(err)


@router.post("/routine/user-stories", status_code=status.HTTP_201_CREATED)
async def routine_create_story(body: RoutineStoryIn, db: AsyncSession = Depends(get_db),
                               user: User = Depends(get_routine_superadmin)):
    try:
        s = await cm_user_stories.create_story(db, body.model_dump(exclude_unset=True), cm_user_stories.service(user))
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    await db.commit()
    await db.refresh(s)
    return cm_user_stories.out(s)


@router.get("/routine/user-stories/{story_id}")
async def routine_story_detail(story_id: int, db: AsyncSession = Depends(get_db),
                               user: User = Depends(get_routine_superadmin)):
    return await cm_user_stories.detail(db, await _routine_story(db, story_id), ROUTINE_STORIES_BASE)


@router.patch("/routine/user-stories/{story_id}")
async def routine_update_story(story_id: int, body: RoutineStoryIn, db: AsyncSession = Depends(get_db),
                               user: User = Depends(get_routine_superadmin)):
    s = await _routine_story(db, story_id)
    try:
        await cm_user_stories.update_story(db, s, body.model_dump(exclude_unset=True), cm_user_stories.service(user))
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    await db.commit()
    await db.refresh(s)
    return cm_user_stories.out(s)


@router.post("/routine/user-stories/{story_id}/comments", status_code=status.HTTP_201_CREATED)
async def routine_story_comment(story_id: int, body: RoutineStoryCommentIn, db: AsyncSession = Depends(get_db),
                                user: User = Depends(get_routine_superadmin)):
    s = await _routine_story(db, story_id)
    try:
        c = await cm_user_stories.add_comment(db, s, body.body, cm_user_stories.service(user))
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    await db.commit()
    return await cm_user_stories.comment_out(db, c)


@router.post("/routine/user-stories/{story_id}/media", status_code=status.HTTP_201_CREATED)
async def routine_story_media(story_id: int, file: UploadFile = File(...), caption: Optional[str] = Form(None),
                              comment_id: Optional[int] = Form(None), db: AsyncSession = Depends(get_db),
                              user: User = Depends(get_routine_superadmin)):
    s = await _routine_story(db, story_id)
    try:
        data = await cm_user_stories.read_upload(file)
        m = await cm_user_stories.add_media(db, s, file.filename, data, cm_user_stories.service(user),
                                            caption=caption, comment_id=comment_id)
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    await cm_user_stories.commit_media(db, m)
    return await cm_user_stories.media_out(db, m, ROUTINE_STORIES_BASE)


@router.get("/routine/user-stories/{story_id}/media/{media_id}")
async def routine_story_media_file(story_id: int, media_id: int, db: AsyncSession = Depends(get_db),
                                   user: User = Depends(get_routine_superadmin)):
    s = await _routine_story(db, story_id)
    try:
        m = await cm_user_stories.get_media(db, s, media_id)
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    return cm_user_stories.media_response(m)


@router.delete("/routine/user-stories/{story_id}/media/{media_id}")
async def routine_story_media_delete(story_id: int, media_id: int, db: AsyncSession = Depends(get_db),
                                     user: User = Depends(get_routine_superadmin)):
    s = await _routine_story(db, story_id)
    try:
        keys = await cm_user_stories.delete_media(db, s, await cm_user_stories.get_media(db, s, media_id),
                                                  cm_user_stories.service(user))
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    await db.commit()
    cm_user_stories.remove_files(keys)
    return {"ok": True}
