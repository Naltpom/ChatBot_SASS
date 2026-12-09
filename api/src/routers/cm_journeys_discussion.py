"""Parcours d'inscription « discussion » : routes de la conversation guidée (règles : services/cm_discussion.py ;
docs/CM.md « Parcours d'inscription »). Toutes sous /api/cm/journeys/ : ouvertes à la session provisoire
(cm_provisional.path_allowed), rien d'autre à élargir. Le départ, la vidéo, la programmation de la publication de
test et la finalisation sont les routes communes (routers/cm_journeys.py).

- `GET  /discussion/state` : l'état du compte provisoire (comme GET /me) + la conversation gardée, la publication
  de test, les limites des plateformes, « Me prévenir » et la disponibilité de l'aide à l'écriture.
- `PUT  /discussion/chat {step, answers}` : où en est la conversation (reprise après une connexion ou un
  rechargement).
- `POST /discussion/caption {mode, …}` : titre, légende et hashtags (proposer, orthographe seulement, reformuler),
  limité par compte provisoire.
- `GET  /discussion/comments` : les commentaires reçus sous la publication de test (relus par l'API, limité).
- `PUT  /discussion/plan-notify {on}` : « Me prévenir » de la future offre de stockage au Go.
"""
from typing import Literal, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import get_current_user
from src.i18n import lang_of
from src.models.user import User
from src.routers.cm import capture_clients, get_cm_user
from src.routers.cm_journeys import _prov, _state
from src.services import cm_discussion as discussion
from src.services import cm_journeys as journeys
from src.services.cm_launch import gate as cm_launch_gate
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/cm/journeys/discussion", tags=["cm-journeys"],
                   dependencies=[Depends(cm_launch_gate), Depends(capture_clients)])

# Aide à l'écriture : 12 demandes par heure et par compte provisoire (coût du prestataire).
caption_limiter = RateLimiter("rl:cmjourneyai:", 12, 3600)
# Relecture des commentaires de la vidéo de test : l'écran demande toutes les 20 s pendant 10 minutes.
comments_limiter = RateLimiter("rl:cmjourneycom:", 40, 900)


async def _discussion_prov(db: AsyncSession, user: User):
    prov = await _prov(db, user)
    if prov.journey != journeys.DISCUSSION:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "other_journey", "message": "Ce n'est pas ce parcours."})
    return prov


@router.get("/state")
async def state(response: Response, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Ouvert aussi sous l’âge minimum (comme GET /me) : la finalisation dit pourquoi elle ne peut pas aboutir."""
    response.headers["Cache-Control"] = "no-store"
    prov = await _discussion_prov(db, user)
    test = await discussion.test_view(db, prov)          # peut lancer les 15 minutes (filet) : avant l'état
    base = await _state(db, user, prov)
    provider = await discussion.ai_available(db)
    return {**base, "chat": prov.chat, "test": test, "platform_limits": discussion.platform_limits(),
            "plan_notify": user.cm_plan_notify_at is not None,
            "ai": {"available": provider is not None, "provider": provider},
            "test_lead_minutes": int(discussion.TEST_LEAD.total_seconds() // 60),
            "comment_watch_minutes": int(discussion.COMMENT_WATCH.total_seconds() // 60)}


Answer = Union[str, int, float, bool, list[str], None]


class ChatIn(BaseModel):
    step: str = Field(min_length=1, max_length=40)
    answers: dict[str, Answer] = Field(default_factory=dict, max_length=40)


@router.put("/chat")
async def save_chat(body: ChatIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    prov = await _discussion_prov(db, user)
    discussion.save_chat(prov, body.step, body.answers)
    await db.commit()
    return {"ok": True}


class CaptionIn(BaseModel):
    mode: Literal["suggest", "spelling", "reword"]
    description: str = Field(default="", max_length=2000)
    title: str = Field(default="", max_length=300)
    caption: str = Field(default="", max_length=5000)
    hashtags: list[str] = Field(default_factory=list, max_length=40)


@router.post("/caption")
async def caption(body: CaptionIn, request: Request, db: AsyncSession = Depends(get_db),
                  user: User = Depends(get_cm_user)):
    await _discussion_prov(db, user)
    if not await caption_limiter.check(str(user.id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, {"code": "ai_limit", "message":
                            "Vous avez beaucoup demandé d'aide pour cette vidéo : écrivez la suite vous-même, je la "
                            "garde telle quelle."})
    return await discussion.caption_help(db, body.mode, lang_of(request.headers), description=body.description,
                                         title=body.title, caption=body.caption, hashtags=body.hashtags)


@router.get("/comments")
async def comments(response: Response, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    response.headers["Cache-Control"] = "no-store"
    prov = await _discussion_prov(db, user)
    fetch = await comments_limiter.check(str(user.id))
    return await discussion.test_comments(db, user, prov, fetch=fetch)


class PlanNotifyIn(BaseModel):
    on: bool


@router.put("/plan-notify")
async def plan_notify(body: PlanNotifyIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Aussi après la finalisation (réglage du compte, pas du parcours)."""
    await discussion.set_plan_notify(db, user, body.on)
    return {"on": body.on}
