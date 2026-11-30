"""Parcours d'inscription cachés de cm.chapote.fr (règles : services/cm_journeys.py, cm_provisional.py,
cm_temp_storage.py ; docs/CM.md « Parcours d'inscription »).

- `POST /api/cm/journeys/{parcours}/start` : départ, limité par adresse IP. Déjà connecté (compte normal) :
  `{"redirect": "/planning"}`. « classique » : marqueur signé pour l'inscription (`{"next": "/inscription"}`).
  « planifier » / « discussion » : compte provisoire + sa session (cookie) ; déjà provisoire : on reprend.
- `GET /me` : l'état du compte provisoire (temps restant, vidéo, comptes connectés, ce qui manque).
  `DELETE /me` : tout effacer tout de suite (« Recommencer »).
- `POST /video`, `PATCH /video` : la vidéo (une seule, zone temporaire), son titre, sa légende, son heure ; les
  octets passent par `PUT /api/cm/posts/{id}/parts/{n}` comme toute publication.
- `POST /schedule` : les comptes choisis, puis programmation (format vérifié) ; le temps laissé pour finaliser
  commence (« planifier » : CM_JOURNEY_WINDOW_MINUTES). « discussion » : la publication de test, dans 3 minutes,
  un seul compte, une seule fois (cm_discussion.test_time) ; ses 15 minutes commencent à son envoi.
- `/discussion/…` (routers/cm_journeys_discussion.py) : la conversation du parcours « discussion ».
- `POST /account` (e-mail + mot de passe) et `POST /account/google` : le compte provisoire prend son adresse.
- `POST /finalise` : finalise si plus rien ne manque (aussi fait tout seul à la connexion du Drive).
- `GET /admin` (superadmin) : les chiffres de chaque parcours pour « Bêta et lancement ».
"""
from datetime import datetime
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import clear_auth_cookie, get_current_user, get_optional_user, require_superadmin
from src.core.time import utcnow
from src.models.cm import POST_CANCELLED, POST_RECEIVING, T_DRAFT, CmPost, CmTarget
from src.models.cm_journey import CmProvisional
from src.models.user import User
from src.routers.cm import get_cm_user
from src.services import cm_discussion as discussion
from src.services import cm_journeys as journeys
from src.services import cm_provisional as provisional
from src.services import cm_service as cm
from src.services import cm_temp_storage as temp
from src.services.cm_launch import gate as cm_launch_gate
from src.services.rate_limit import RateLimiter, auth_limiter
from src.services.user_apps import client_ip

router = APIRouter(prefix="/api/cm/journeys", tags=["cm-journeys"], dependencies=[Depends(cm_launch_gate)])

# Départs par adresse IP : tous parcours confondus, et comptes provisoires créés (plus strict).
start_limiter = RateLimiter("rl:cmjourney:", 30, 3600)
provisional_limiter = RateLimiter("rl:cmjourneyprov:", 5, 3600)

Journey = Literal["classique", "planifier", "discussion"]


def _z(d: Optional[datetime]) -> Optional[str]:
    return cm.iso(d)


async def _prov(db: AsyncSession, user: User, *, live: bool = True, lock: bool = False) -> CmProvisional:
    """Le compte provisoire de la session (409 sinon). `live` : temps pas écoulé (410 `journey_expired` : plus rien
    ne se prépare ni ne se prolonge, le ménage passe). `lock` : ligne verrouillée jusqu'au commit (deux envois de
    vidéo simultanés du même compte passent l'un après l'autre : jamais deux vidéos)."""
    prov = await (provisional.locked(db, user.id) if lock else provisional.of(db, user.id))
    if prov is None:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "not_provisional",
                                                       "message": "Votre inscription est déjà terminée."})
    if live and provisional.is_expired(prov):
        raise provisional.expired_response()
    return prov


async def _state(db: AsyncSession, user: User, prov: CmProvisional) -> dict:
    from src.routers.tiktok import _tenant
    from src.services import facebook_service as fb
    from src.services import instagram_service as ig
    from src.services import threads_service as th
    from src.services import tiktok_service as tt
    from src.services import youtube_service as yt

    tenant = await _tenant(db, user, None)
    accounts = await cm.tenant_accounts(db, tenant)
    names = {(p, a.id): cm.account_name(p, a) for p, a in accounts}
    post = await temp.video_of(db, user.id)
    video = None
    if post is not None:
        targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id).order_by(CmTarget.id))).scalars().all()
        video = {"post_id": post.id, "title": post.title, "caption": post.caption, "file_name": post.file_name,
                 "video_size": post.video_size, "received_bytes": post.received_bytes, "status": post.status,
                 "duration_sec": post.duration_sec, "scheduled": post.status != POST_RECEIVING,
                 "targets": [{"platform": t.platform, "account_id": t.account_id,
                              "account_name": names.get((t.platform, t.account_id)), "status": t.status,
                              "scheduled_at": _z(t.scheduled_at)} for t in targets]}
    lead = provisional.MIN_LEAD.get(prov.journey)
    return {
        "provisional": True, "journey": prov.journey, "now": _z(utcnow()),
        "expires_at": _z(prov.expires_at), "window_started_at": _z(prov.window_started_at),
        "window_minutes": int(provisional.window().total_seconds() // 60),
        "planned_at": _z(prov.planned_at),
        "claimed": not provisional.is_placeholder(user.email),
        "email": None if provisional.is_placeholder(user.email) else user.email,
        "missing": await provisional.missing_steps(db, user),
        "limits": {"max_upload_bytes": cm.max_upload_bytes(), "part_size": cm.PART_SIZE,
                   "min_lead_minutes": int(lead.total_seconds() // 60) if lead else 0},
        "platforms": {"tiktok": tt.is_enabled(), "youtube": yt.is_enabled(), "instagram": ig.is_enabled(),
                      "threads": th.is_enabled(), "facebook": fb.is_enabled()},
        "video": video,
        "accounts": [cm.account_view(p, a) for p, a in accounts],
    }


# ----------------------------------------------------------------- départ ---

@router.post("/{journey}/start")
async def start(journey: Journey, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    user = await get_optional_user(request, db)
    if user is not None:
        prov = await provisional.of(db, user.id)
        if prov is None:
            return {"redirect": "/planning"}
        if prov.journey != journey:              # déjà dans un autre parcours provisoire : on y retourne
            return {"journey": prov.journey}
        return {"journey": prov.journey, "state": await _state(db, user, prov)}
    if settings.CM_APP_MAINTENANCE:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Chapote CM est en maintenance. Revenez un peu plus tard.",
                            headers={"X-Cm-Access": "maintenance"})
    ip = client_ip(request)
    if not await start_limiter.check(ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de départs depuis cette connexion : réessayez dans une heure.")
    if journey == journeys.CLASSIQUE:
        visitor = journeys.new_visitor()
        journeys.set_marker(response, journey, visitor)
        await journeys.record_anonymous(db, journey, journeys.STARTED, visitor)
        return {"journey": journey, "next": "/inscription"}
    if not await provisional_limiter.check(ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop d'essais depuis cette connexion : réessayez dans une heure.")
    user, prov = await provisional.create(db, journey, request, response)
    return {"journey": journey, "state": await _state(db, user, prov)}


@router.get("/me")
async def me(response: Response, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Ouvert aussi sous l'âge minimum (get_cm_user répondrait `age_blocked`) : l'écran dit pourquoi l'inscription
    ne peut pas aboutir, et « Recommencer » reste possible."""
    response.headers["Cache-Control"] = "no-store"
    prov = await provisional.of(db, user.id)
    if prov is None:
        return {"provisional": False, "journey": user.cm_signup_journey}
    return await _state(db, user, prov)


@router.delete("/me")
async def abandon(response: Response, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """« Recommencer » : le compte provisoire et tout ce qu'il a préparé sont effacés tout de suite."""
    await _prov(db, user, live=False)
    await provisional.delete_user(db, user.id, expired=False)
    clear_auth_cookie(response)
    return {"ok": True}


# ------------------------------------------------------------------ vidéo ---

class VideoIn(BaseModel):
    file_name: str = Field(default="", max_length=255)
    video_size: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    caption: str = Field(default="", max_length=5000)
    scheduled_at: Optional[datetime] = None


@router.post("/video")
async def create_video(body: VideoIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """La vidéo du parcours, dans la zone temporaire. En choisir une autre remplace la précédente (pas encore
    programmée)."""
    import os

    prov = await _prov(db, user, lock=True)
    title = body.title.strip()
    if not title:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Donnez un titre à la publication.")
    when = cm.to_utc_naive(body.scheduled_at)
    if when is not None:
        provisional.check_lead(prov.journey, when)
    old = await temp.video_of(db, user.id)
    if old is not None:
        if old.status != POST_RECEIVING:
            raise HTTPException(status.HTTP_409_CONFLICT, "Votre vidéo est déjà programmée.")
        old.status = POST_CANCELLED          # sa place est rendue dans la même transaction
        await db.execute(delete(CmTarget).where(CmTarget.post_id == old.id))
    path = await temp.reserve(db, body.video_size, ip_hash=prov.ip_hash)
    try:
        post = CmPost(organization_id=None, owner_user_id=user.id, user_id=user.id, title=title,
                      caption=body.caption or None, file_name=os.path.basename(body.file_name)[:255] or None,
                      video_size=body.video_size, received_bytes=0, media_path=str(path), status=POST_RECEIVING)
        db.add(post)
        prov.planned_at = when or prov.planned_at
        await db.commit()
    except Exception:
        cm.unlink_quiet(str(path))
        raise
    if old is not None:
        temp.discard(old)                    # refus (zone pleine…) : l'ancienne vidéo serait restée intacte
    return {"post_id": post.id, "part_size": cm.PART_SIZE, "part_count": -(-body.video_size // cm.PART_SIZE)}


class VideoPatch(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    caption: Optional[str] = Field(None, max_length=5000)
    scheduled_at: Optional[datetime] = None


@router.patch("/video")
async def update_video(body: VideoPatch, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    prov = await _prov(db, user)
    post = await temp.video_of(db, user.id)
    if post is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Choisissez d'abord une vidéo.")
    if post.status != POST_RECEIVING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Votre vidéo est déjà programmée.")
    if body.title is not None and body.title.strip():
        post.title = body.title.strip()
    if body.caption is not None:
        post.caption = body.caption or None
    if body.scheduled_at is not None:
        when = cm.to_utc_naive(body.scheduled_at)
        provisional.check_lead(prov.journey, when)
        prov.planned_at = when
    await db.commit()
    return await _state(db, user, prov)


# ---------------------------------------------------------- programmation ---

class JourneyTargetIn(BaseModel):
    platform: Literal["tiktok", "youtube", "instagram", "threads", "facebook"]
    account_id: int
    options: dict[str, Any] = Field(default_factory=dict)


class ScheduleIn(BaseModel):
    targets: list[JourneyTargetIn] = Field(min_length=1, max_length=12)
    scheduled_at: Optional[datetime] = None


@router.post("/schedule")
async def schedule(body: ScheduleIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Comptes choisis et heure : mêmes règles que toute publication (routers/cm._plan_targets, puis la vérification
    du format de submit), plus l'heure minimale du parcours. Lance le temps laissé pour finaliser."""
    from src.routers import cm as cm_router
    from src.routers.tiktok import _tenant

    # Ligne verrouillée jusqu'au premier commit : deux « Planifier » simultanés passent l'un après l'autre (au
    # parcours « discussion », le second trouve la publication de test déjà posée : une seule).
    prov = await _prov(db, user, lock=True)
    post = await temp.video_of(db, user.id)
    if post is None or post.status != POST_RECEIVING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Choisissez d'abord une vidéo." if post is None
                            else "Votre vidéo est déjà programmée.")
    if post.received_bytes != post.video_size:
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo n'a pas été entièrement reçue.")
    when = cm.to_utc_naive(body.scheduled_at) or prov.planned_at
    if prov.journey == journeys.DISCUSSION:      # publication de test : dans 3 minutes, un compte, une seule fois
        when = discussion.test_time(prov, len(body.targets), cm.to_utc_naive(body.scheduled_at))
    if when is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez le jour et l'heure de la publication.")
    provisional.check_lead(prov.journey, when)
    tenant = await _tenant(db, user, None)
    wanted = [cm_router.TargetIn(platform=t.platform, account_id=t.account_id, options=t.options, scheduled_at=when)
              for t in body.targets]
    planned = await cm_router._plan_targets(db, tenant, wanted, post.title, post.caption or "", None, None,
                                            post.video_size)
    await db.execute(delete(CmTarget).where(CmTarget.post_id == post.id))
    for t, options, at in planned:
        db.add(CmTarget(post_id=post.id, platform=t.platform, account_id=t.account_id, scheduled_at=at,
                        options=options, status=T_DRAFT))
    prov.planned_at = when
    if prov.journey == journeys.DISCUSSION:      # la seule publication que publish_refusal laissera partir
        prov.test_post_id = post.id
    await db.commit()
    try:
        await cm_router.submit_post(post.id, db, user)     # format et durée vérifiés pour chaque compte, programmée
    except Exception:
        if prov.journey == journeys.DISCUSSION:  # refusée (format, durée) : l'essai reste à faire
            await db.rollback()
            again = await provisional.locked(db, user.id)
            if again is not None:
                again.test_post_id = None
                await db.commit()
        raise
    prov = await _prov(db, user, live=False)
    if prov.journey == journeys.PLANIFIER:
        provisional.start_window(prov)
    await db.commit()
    return await _state(db, user, prov)


# ----------------------------------------------------------- finalisation ---

class AccountIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class GoogleIn(BaseModel):
    credential: str = Field(min_length=1, max_length=8000)


async def _auth_rate(request: Request) -> None:
    if not await auth_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de tentatives, réessayez dans quelques minutes")


@router.post("/account")
async def claim_account(body: AccountIn, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    await _auth_rate(request)
    prov = await _prov(db, user)
    await provisional.claim_password(db, user, body.email, body.password)
    return await _state(db, user, prov)


@router.post("/account/google")
async def claim_google(body: GoogleIn, request: Request, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    await _auth_rate(request)
    prov = await _prov(db, user)
    await provisional.claim_google(db, user, body.credential)
    return await _state(db, user, prov)


@router.post("/finalise")
async def finalise(request: Request, response: Response, db: AsyncSession = Depends(get_db),
                   user: User = Depends(get_cm_user)):
    prov = await provisional.of(db, user.id)
    if prov is None:
        return {"finalised": True}
    if await provisional.finalise(db, user, request, response):
        return {"finalised": True}
    return {"finalised": False, "missing": await provisional.missing_steps(db, user)}


# ---------------------------------------------------------------- chiffres ---

@router.get("/admin")
async def admin(days: Optional[int] = Query(None, ge=1, le=365), db: AsyncSession = Depends(get_db),
                _: User = Depends(require_superadmin)):
    """Entonnoir de chaque parcours (visiteurs à chaque étape), comptes créés par parcours, comptes provisoires en
    cours."""
    created = dict((await db.execute(select(User.cm_signup_journey, func.count()).where(
        User.cm_signup_journey.isnot(None)).group_by(User.cm_signup_journey))).all())
    pending = dict((await db.execute(select(CmProvisional.journey, func.count()).group_by(CmProvisional.journey))).all())
    out = []
    for row in await journeys.funnel(db, days):
        j = row["journey"]
        # Comptes du parcours encore provisoires : comptés à part (pas encore des comptes Chapote).
        out.append({**row, "accounts": int(created.get(j, 0)) - int(pending.get(j, 0)), "in_progress": int(pending.get(j, 0))})
    return {"journeys": out, "temp": {"used_bytes": await temp.used_bytes(db), "pool_bytes": temp.pool_bytes()}}
