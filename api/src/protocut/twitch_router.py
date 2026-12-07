"""Routes Twitch de Clip Maker : /api/cm/admin/proto-cut/twitch/… (incluses par router.py ;
règles dans twitch.py et twitch_copies.py).

Accès : celui de l'import d'un fichier (`clip_person` : app Clip ou admin de CM, sinon 403 `clip_off`) ; projets
soumis aux limites des invités comme un fichier importé (429 `clip_quota`). Seulement les chaînes de la personne
(celle d'une autre : 404 `twitch_not_found`, comme un id inexistant).

- `GET  /twitch/clips?account_id=&period=7d|30d|all&after=`  → `{items, cursor}` : clips de la chaîne, tous auteurs.
- `GET  /twitch/videos?account_id=&type=all|archive|highlight|upload&after=` → `{items, cursor}` : streams.
- `POST /twitch/clips/jobs {account_id, clip_ids: [1 à 10], …options}` → `{items: [projet], refused}`.
- `POST /twitch/videos/{video_id}/jobs {account_id, start, end, …options}` → projet d'un passage du stream.
- `GET  /twitch/storage` · `PUT /twitch/storage/{account_id} {fetch}` : copies des streams, interrupteur par chaîne
  (`fetch_auto` faux pour qui n'est pas admin de CM : ses streams ne sont pas copiés).

Erreurs `{code, message}` dans `detail` : 404 `twitch_not_found`, `twitch_clip_not_found`, `twitch_video_not_found`,
409 `twitch_reconnect`, `twitch_vod_expired`, 422 `twitch_too_many_clips`, `twitch_bad_clip`, `twitch_bad_passage`,
429 `twitch_rate_limited`, `clip_quota`, 502 `twitch_unavailable`, 503 `twitch_disabled`.
"""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.models.twitch import TwitchAccount
from src.services import twitch_service as tw

from . import config, kpis, notify, pipeline, store, twitch, twitch_copies
from .router import Options, Person, _auto_schedule, _job_out, _options, _quota, clip_person

router = APIRouter(prefix="/twitch")

MESSAGES = {
    "twitch_disabled": "La connexion Twitch n'est pas encore disponible.",
    "twitch_not_found": "Chaîne Twitch introuvable.",
    "twitch_clip_not_found": "Clip introuvable sur cette chaîne Twitch.",
    "twitch_video_not_found": "Stream introuvable sur cette chaîne Twitch.",
    "twitch_vod_expired": "Ce stream a été effacé par Twitch et le serveur n'en a pas de copie.",
    "twitch_reconnect": "L'autorisation Twitch a expiré ou a été retirée : reconnectez la chaîne.",
    "twitch_rate_limited": "Trop de requêtes vers Twitch. Réessayez dans quelques minutes.",
    "twitch_unavailable": "Twitch ne répond pas pour le moment. Réessayez dans quelques minutes.",
    "twitch_too_many_clips": f"{twitch.CLIPS_PER_LAUNCH} clips au plus par lancement.",
    "twitch_bad_clip": "Identifiant de clip Twitch invalide.",
}


def refused(status: int, code: str, message: Optional[str] = None) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message or MESSAGES[code]})


def twitch_http(e: Exception) -> HTTPException:
    """Erreur du client Twitch -> réponse ; jamais de 401 (le site y lirait une session expirée)."""
    if isinstance(e, tw.ReconnectRequired):
        return refused(409, "twitch_reconnect")
    if getattr(e, "code", "") == "rate_limited":
        return refused(429, "twitch_rate_limited")
    return refused(502, "twitch_unavailable")


async def _account(db: AsyncSession, p: Person, account_id: int, need_twitch: bool = True) -> TwitchAccount:
    acc = await tw.get_account(db, p.id, account_id)
    if acc is None:
        raise refused(404, "twitch_not_found")
    if need_twitch and not tw.is_enabled():
        raise refused(503, "twitch_disabled")
    return acc


@router.get("/clips")
async def clips(account_id: int = Query(..., ge=1), period: Literal["7d", "30d", "all"] = "30d",
                after: Optional[str] = Query(None, max_length=300), p: Person = Depends(clip_person),
                db: AsyncSession = Depends(get_db)):
    acc = await _account(db, p, account_id)
    try:
        return await twitch.list_clips(db, acc, period, after, p.id)
    except (tw.TwitchError, tw.ReconnectRequired) as e:
        raise twitch_http(e) from None


@router.get("/videos")
async def videos(account_id: int = Query(..., ge=1), type: Literal["all", "archive", "highlight", "upload"] = "all",
                 after: Optional[str] = Query(None, max_length=300), p: Person = Depends(clip_person),
                 db: AsyncSession = Depends(get_db)):
    acc = await _account(db, p, account_id)
    try:
        return await twitch.list_videos(db, acc, type, after, p.id)
    except (tw.TwitchError, tw.ReconnectRequired) as e:
        raise twitch_http(e) from None


class ClipJobsIn(Options):
    account_id: int = Field(..., ge=1)
    clip_ids: list[str] = Field(..., min_length=1, max_length=50)


class VodJobIn(Options):
    account_id: int = Field(..., ge=1)
    start: float = Field(..., ge=0)
    end: float = Field(..., gt=0)


async def _launch_options(body: Options, p: Person, db: AsyncSession) -> dict:
    """Options du lancement, comme POST /jobs (réglages par défaut, réglages choisis par l'IA, programmation)."""
    opts = _options(Options.model_validate(body.model_dump(include=set(Options.model_fields))), p)
    await _auto_schedule(db, p.user, opts, body.auto_schedule)
    return opts


async def _start(db: AsyncSession, p: Person, job_ids: list[str]) -> list[dict]:
    """Repères de vues, lancement et avis « Projet lancé » de chaque projet créé, comme POST /jobs."""
    baselines = await kpis.baselines(db, user_id=p.id)
    out = []
    for job_id in job_ids:
        store.patch_job(job_id, baselines=baselines)
        pipeline.launch(job_id)
        notify.send(store.raw_job(job_id) or {}, "started")
        out.append(await _job_out(db, store.read_job(job_id), p))
    return out


@router.post("/clips/jobs")
async def clip_jobs(body: ClipJobsIn, p: Person = Depends(clip_person), db: AsyncSession = Depends(get_db)):
    """Un projet par clip. Une personne limitée qui atteint une limite en route garde les projets déjà créés :
    `refused` dit combien de clips n'ont pas été lancés, et pourquoi ; aucun projet créé : 429."""
    ids = list(dict.fromkeys(body.clip_ids))
    if len(ids) > twitch.CLIPS_PER_LAUNCH:
        raise refused(422, "twitch_too_many_clips")
    if not all(twitch.CLIP_ID.match(i) for i in ids):
        raise refused(422, "twitch_bad_clip")
    acc = await _account(db, p, body.account_id)
    opts = await _launch_options(body, p, db)
    try:
        sources = await twitch.clip_sources(db, acc, ids)
    except twitch.NotFound:
        raise refused(404, "twitch_clip_not_found") from None
    except (tw.TwitchError, tw.ReconnectRequired) as e:
        raise twitch_http(e) from None
    created, quota = [], None
    for source in sources:
        try:
            created.append(store.new_job(source, dict(opts), owner_user_id=p.id, limits=p.limits(),
                                         duration=source["duration"] or None)["id"])
        except store.QuotaError as e:
            quota = e
            break
    if not created:
        raise _quota(quota)
    rest = len(sources) - len(created)
    return {"items": await _start(db, p, created),
            "refused": {"count": rest, "code": "clip_quota", "message": quota.message, "limit": quota.limit}
            if quota else None}


@router.post("/videos/{video_id}/jobs")
async def video_job(video_id: str, body: VodJobIn, p: Person = Depends(clip_person),
                    db: AsyncSession = Depends(get_db)):
    if not twitch.VIDEO_ID.match(video_id):
        raise refused(404, "twitch_video_not_found")
    max_min = int(store.raw_settings().get("max_source_min") or config.MAX_SOURCE_MIN_DEFAULT)
    try:
        twitch.check_passage(body.start, body.end, max_min)
    except twitch.Invalid as e:
        raise refused(422, "twitch_bad_passage", str(e)) from None
    acc = await _account(db, p, body.account_id)
    opts = await _launch_options(body, p, db)
    try:
        source = await twitch.vod_source(db, acc, video_id, body.start, body.end)
    except twitch.NotFound:
        raise refused(404, "twitch_video_not_found") from None
    except twitch.Gone:
        raise refused(409, "twitch_vod_expired") from None
    except twitch.Invalid as e:
        raise refused(422, "twitch_bad_passage", str(e)) from None
    except (tw.TwitchError, tw.ReconnectRequired) as e:
        raise twitch_http(e) from None
    try:
        job = store.new_job(source, opts, owner_user_id=p.id, limits=p.limits(), duration=source["duration"])
    except store.QuotaError as e:
        raise _quota(e) from None
    return (await _start(db, p, [job["id"]]))[0]


def _storage_out(acc: TwitchAccount, p: Person) -> dict:
    """`fetch_auto` : la récupération automatique ne copie que les streams des chaînes d'un admin de CM."""
    copies, used = twitch_copies.account_usage(acc.id)
    return {"account_id": acc.id, "fetch": store.twitch_fetch_on(acc.id), "fetch_auto": p.admin, "copies": copies,
            "used_bytes": used}


@router.get("/storage")
async def storage(p: Person = Depends(clip_person), db: AsyncSession = Depends(get_db)):
    """Copies des streams des chaînes de la personne ; plafond et conservation valent pour tout le serveur."""
    accounts = [_storage_out(a, p) for a in await tw.list_accounts(db, p.id)]
    return {"max_bytes": config.TWITCH_MAX_BYTES, "keep_days": config.TWITCH_KEEP_DAYS,
            "used_bytes": sum(a["used_bytes"] for a in accounts), "accounts": accounts}


class FetchIn(BaseModel):
    fetch: bool


@router.put("/storage/{account_id}")
async def set_fetch(account_id: int, body: FetchIn, p: Person = Depends(clip_person),
                    db: AsyncSession = Depends(get_db)):
    """Éteindre garde les copies déjà faites (effacées à la fin de leur conservation)."""
    acc = await _account(db, p, account_id, need_twitch=False)
    store.set_twitch_fetch(acc.id, body.fetch)
    return _storage_out(acc, p)


twitch_copies.start_fetcher()
