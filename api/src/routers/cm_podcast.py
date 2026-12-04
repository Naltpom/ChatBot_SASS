"""cm.chapote.fr — podcasts par flux RSS (user story 57 ; services/cm_podcast.py, docs/CM_ROUTINES.md §13).

Gestion (session du site, ou jeton de service des routines : `Authorization: Bearer <CM_SERVICE_TOKEN>`) :
  GET    /api/cm/podcasts                              mes émissions (dans le tiroir demandé)
  POST   /api/cm/podcasts                              créer une émission
  GET    /api/cm/podcasts/stats                        écoutes de toutes mes émissions (page Stats → Podcasts)
  GET    /api/cm/podcasts/{id}                         une émission et ses épisodes
  PATCH  /api/cm/podcasts/{id}                         modifier (dont `listings` : adresses sur les plateformes)
  DELETE /api/cm/podcasts/{id}                         supprimer (flux, épisodes et fichiers)
  PUT    /api/cm/podcasts/{id}/image                   image de l'émission (octets bruts, JPEG ou PNG carré)
  GET    /api/cm/podcasts/{id}/feed-preview            aperçu du flux tel qu'il est servi, et ce qui manque
  GET    /api/cm/podcasts/{id}/stats                   écoutes par jour, par épisode et par appli
  GET    /api/cm/podcasts/{id}/episodes                épisodes (`?ref=` : retrouver celui d'une routine)
  POST   /api/cm/podcasts/{id}/episodes                ajouter un épisode (fichier, vidéo de la bibliothèque ou d'une
                                                       publication) ; `publish_at` le programme comme un post
  GET    /api/cm/podcasts/episodes/{eid}               un épisode
  PATCH  /api/cm/podcasts/episodes/{eid}               modifier, programmer (`publish_at`), dépublier (`publish_at: null`)
  DELETE /api/cm/podcasts/episodes/{eid}               retirer du flux (le guid n'est jamais réutilisé)
  PUT    /api/cm/podcasts/episodes/{eid}/parts/{n}     fichier envoyé par morceaux (comme les vidéos)
  POST   /api/cm/podcasts/episodes/{eid}/complete      fin de l'envoi : préparation du son
  POST   /api/cm/podcasts/episodes/{eid}/retry-audio   relancer une préparation en échec ou interrompue
  GET    /api/cm/podcasts/episodes/{eid}/audio         écouter avant publication (Range)
  PUT    /api/cm/podcasts/episodes/{eid}/image         image de l'épisode (facultative)
  PUT    /api/cm/podcasts/episodes/{eid}/transcript    transcription (?format=vtt|srt|txt|json)

Public (domaine de cm, sans connexion, relayé par le nginx de cm) :
  GET|HEAD /podcast/<slug>.xml                          le flux RSS (cache 5 min, ETag, Last-Modified)
  GET|HEAD /podcast/<slug>/<guid>.mp3|m4a               l'audio d'un épisode publié (Range, Content-Length exact)
  GET|HEAD /podcast/<slug>/cover-<n>.jpg|png            image de l'émission ; <guid>-<n>.jpg|png : de l'épisode
  GET|HEAD /podcast/<slug>/<guid>.vtt|srt|txt|json      transcription
"""
from __future__ import annotations

import logging
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm_podcast import (AUDIO_ERROR, AUDIO_PROCESSING, AUDIO_READY, AUDIO_RECEIVING, CmPodcastEpisode,
                                   CmPodcastShow)
from src.models.user import User
from src.routers.cm import _capture_account_scope, _get_asset, _get_post, _visible_targets, get_cm_user
from src.routers.tiktok import Tenant, _tenant, _tenant_of
from src.services import cm_access
from src.services import cm_podcast as pod
from src.services import cm_podcast_feed as feed
from src.services import cm_podcast_stats as stats
from src.services import cm_service as cm
from src.services.cm_launch import gate as cm_launch_gate
from src.services.user_apps import client_ip

logger = logging.getLogger("cm.podcast")
router = APIRouter(prefix="/api/cm", tags=["cm-podcast"],
                   dependencies=[Depends(cm_launch_gate), Depends(_capture_account_scope)])
public_router = APIRouter(tags=["podcast-public"])

MAX_PUBLISH_AHEAD = timedelta(days=366)
FEED_CACHE = "public, max-age=300"
FILE_CACHE = "public, max-age=86400"
CHUNK = 256 * 1024


def _err(e: pod.PodcastError) -> HTTPException:
    return HTTPException(e.http, {"code": e.code, "message": e.message} if e.code not in ("invalid",) else e.message)


# --------------------------------------------------------------------------
# Accès
# --------------------------------------------------------------------------

async def _show(db: AsyncSession, user: User, show_id: int, *, edit: bool = False,
                lock: bool = False) -> tuple[CmPodcastShow, Tenant]:
    stmt = select(CmPodcastShow).where(CmPodcastShow.id == show_id)
    if lock:
        stmt = stmt.with_for_update()
    show = (await db.execute(stmt)).scalar_one_or_none()
    tenant = await _tenant_of(db, user, show) if show is not None else None
    if tenant is None or not pod.full_tenants(tenant):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Émission introuvable")
    if edit:
        cm_access.require(tenant, "edit")
    return show, tenant


async def _episode(db: AsyncSession, user: User, eid: int, *, edit: bool = False,
                   lock: bool = False) -> tuple[CmPodcastEpisode, CmPodcastShow, Tenant]:
    stmt = select(CmPodcastEpisode).where(CmPodcastEpisode.id == eid)
    if lock:
        stmt = stmt.with_for_update()
    ep = (await db.execute(stmt)).scalar_one_or_none()
    if ep is None or ep.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Épisode introuvable")
    try:
        show, tenant = await _show(db, user, ep.show_id, edit=edit)
    except HTTPException as e:
        if e.status_code == 404:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Épisode introuvable")
        raise
    return ep, show, tenant


async def _episodes_of(db: AsyncSession, show_id: int, *, ref: Optional[str] = None) -> list[CmPodcastEpisode]:
    stmt = select(CmPodcastEpisode).where(CmPodcastEpisode.show_id == show_id, CmPodcastEpisode.deleted_at.is_(None))
    if ref:
        stmt = stmt.where(CmPodcastEpisode.ref == ref)
    return list((await db.execute(stmt.order_by(CmPodcastEpisode.publish_at.desc().nulls_first(),
                                                CmPodcastEpisode.id.desc()))).scalars())


async def _counts(db: AsyncSession, show_ids: list[int]) -> dict[int, dict]:
    if not show_ids:
        return {}
    now = utcnow()
    out = {sid: {"episodes_count": 0, "published": 0, "scheduled": 0} for sid in show_ids}
    rows = (await db.execute(select(CmPodcastEpisode).where(CmPodcastEpisode.show_id.in_(show_ids),
                                                            CmPodcastEpisode.deleted_at.is_(None)))).scalars()
    for ep in rows:
        c = out[ep.show_id]
        c["episodes_count"] += 1
        st = pod.episode_state(ep, now)
        if st == "published":
            c["published"] += 1
        elif st == "scheduled":
            c["scheduled"] += 1
    return out


def _check_publish_at(dt: Optional[datetime]) -> Optional[datetime]:
    dt = cm.to_utc_naive(dt)
    if dt is not None and dt > utcnow() + MAX_PUBLISH_AHEAD:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Date de publication : un an à l'avance au plus.")
    return dt.replace(microsecond=0) if dt else None


# --------------------------------------------------------------------------
# Émissions
# --------------------------------------------------------------------------

class ShowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    org_id: Optional[int] = None
    slug: Optional[str] = Field(None, max_length=60)
    title: Optional[str] = Field(None, max_length=1000)
    subtitle: Optional[str] = Field(None, max_length=1000)
    description: Optional[str] = Field(None, max_length=10000)
    author: Optional[str] = Field(None, max_length=1000)
    owner_name: Optional[str] = Field(None, max_length=1000)
    owner_email: Optional[str] = Field(None, max_length=1000)
    language: Optional[str] = Field(None, max_length=20)
    categories: Optional[list] = Field(None, max_length=10)
    explicit: Optional[bool] = None
    show_type: Optional[str] = Field(None, max_length=20)
    website: Optional[str] = Field(None, max_length=1000)
    copyright: Optional[str] = Field(None, max_length=1000)
    locked: Optional[bool] = None
    listings: Optional[dict] = None


@router.get("/podcasts")
async def list_shows(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    shows = list((await db.execute(select(CmPodcastShow).where(pod.visible(tenant))
                                   .order_by(CmPodcastShow.created_at))).scalars())
    counts = await _counts(db, [s.id for s in shows])
    return [pod.show_out(s, counts.get(s.id), cm_access.space_of(s, user.id)) for s in shows]


@router.post("/podcasts", status_code=status.HTTP_201_CREATED)
async def create_show(body: ShowIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, body.org_id)
    if getattr(tenant, "multi", False) or not pod.full_tenants(tenant):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Créez l'émission dans votre propre espace.")
    cm_access.require(tenant, "edit")
    n = (await db.execute(select(func.count()).select_from(CmPodcastShow).where(tenant.where(CmPodcastShow)))).scalar()
    if n >= pod.SHOWS_MAX:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{pod.SHOWS_MAX} émissions au plus par espace.")
    data = body.model_dump(exclude_unset=True, exclude={"org_id"})
    show = CmPodcastShow(organization_id=tenant.org_id, owner_user_id=None if tenant.org_id else tenant.owner_user_id,
                         user_id=user.id, listings={})
    try:
        pod.apply_show(show, data, creating=True)
        show.slug = pod.check_slug(data.get("slug") or pod.slugify(show.title))
    except pod.PodcastError as e:
        raise _err(e)
    show.guid = pod.guid_for(show.slug)
    db.add(show)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "slug_taken",
                                                      "message": "Cette adresse de flux est déjà prise : choisissez-en une autre."})
    await db.refresh(show)
    return pod.show_out(show, {"episodes_count": 0, "published": 0, "scheduled": 0}, tenant.space_id)


@router.get("/podcasts/stats")
async def all_stats(org_id: Optional[int] = Query(None), days: int = Query(30, ge=7, le=365),
                    db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Écoutes de toutes les émissions visibles (page Stats → Podcasts)."""
    tenant = await _tenant(db, user, org_id)
    shows = list((await db.execute(select(CmPodcastShow).where(pod.visible(tenant))
                                   .order_by(CmPodcastShow.created_at))).scalars())
    out = []
    for s in shows:
        summ = await stats.summary(db, s.id, days)
        eps = await _episodes_of(db, s.id)
        out.append({"show": {"id": s.id, "title": s.title, "slug": s.slug, "image_url": pod.show_image_url(s)},
                    **_stats_out(summ, eps)})
    return {"days": days, "shows": out}


def _stats_out(summ: dict, eps: list[CmPodcastEpisode]) -> dict:
    per = summ["episodes"]
    return {"by_day": summ["days"], "clients": summ["clients"], "total": summ["total"], "period": summ["period"],
            "episodes": [{"id": e.id, "title": e.title, "publish_at": pod._iso(e.publish_at),
                          **per.get(e.id, {"total": 0, "last_7d": 0, "period": 0})} for e in eps]}


@router.get("/podcasts/{show_id}")
async def get_show(show_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    show, tenant = await _show(db, user, show_id)
    eps = await _episodes_of(db, show.id)
    now = utcnow()
    counts = await _counts(db, [show.id])
    return {**pod.show_out(show, counts[show.id], cm_access.space_of(show, user.id)),
            "episodes": [pod.episode_out(show, e, now) for e in eps], "can_edit": _can_edit(tenant)}


def _can_edit(tenant) -> bool:
    return cm_access.LEVEL.get(getattr(tenant, "cm_role", "admin"), 0) >= 1


@router.patch("/podcasts/{show_id}")
async def update_show(show_id: int, body: ShowIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    show, tenant = await _show(db, user, show_id, edit=True, lock=True)
    data = body.model_dump(exclude_unset=True, exclude={"org_id"})
    slug = data.pop("slug", None)
    try:
        pod.apply_show(show, data, creating=False)
        if slug is not None and slug != show.slug:
            new = pod.check_slug(slug)
            now = utcnow()
            if any(pod.in_feed(e, now) for e in await _episodes_of(db, show.id)):
                raise pod.PodcastError("L'adresse du flux ne change plus après la première publication : les "
                                       "plateformes la suivent.", "slug_locked", 409)
            show.slug, show.guid = new, pod.guid_for(new)
    except pod.PodcastError as e:
        raise _err(e)
    show.updated_at = utcnow()
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "slug_taken",
                                                      "message": "Cette adresse de flux est déjà prise : choisissez-en une autre."})
    await db.refresh(show)
    return pod.show_out(show, (await _counts(db, [show.id]))[show.id], cm_access.space_of(show, user.id))


@router.delete("/podcasts/{show_id}")
async def delete_show(show_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    show, tenant = await _show(db, user, show_id, edit=True)
    cm_access.require(tenant, "admin")
    paths = [show.image_path]
    for ep in (await db.execute(select(CmPodcastEpisode).where(CmPodcastEpisode.show_id == show.id))).scalars():
        paths += [ep.audio_path, ep.upload_path, ep.image_path, ep.transcript_path]
    await db.delete(show)
    await db.commit()
    for p in paths:
        pod.unlink(p)
    try:
        os.rmdir(pod.show_dir(show_id))
    except OSError:
        pass
    return {"ok": True}


async def _read_body(request: Request, limit: int) -> bytes:
    size = int(request.headers.get("content-length") or 0)
    if size > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Fichier trop lourd.")
    data = await request.body()
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Fichier trop lourd.")
    return data


@router.put("/podcasts/{show_id}/image")
async def put_show_image(show_id: int, request: Request, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    show, _t = await _show(db, user, show_id, edit=True, lock=True)
    data = await _read_body(request, pod.IMAGE_MAX_BYTES)
    try:
        path, mime, side = pod.save_image(data, pod.show_dir(show.id) / f"cover-{uuid.uuid4().hex[:8]}")
    except pod.PodcastError as e:
        raise _err(e)
    old = show.image_path
    show.image_path, show.image_mime, show.image_size = path, mime, side
    show.image_at = show.updated_at = utcnow()
    await db.commit()
    if old and old != path:
        pod.unlink(old)
    return pod.show_out(show, (await _counts(db, [show.id]))[show.id], cm_access.space_of(show, user.id))


@router.get("/podcasts/{show_id}/feed-preview")
async def feed_preview(show_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    show, _t = await _show(db, user, show_id)
    eps = await _episodes_of(db, show.id)
    now = utcnow()
    body, built = feed.build(show, eps, now)
    return {"feed_url": pod.feed_url(show.slug), "xml": body.decode("utf-8"), "last_build": pod._iso(built),
            "missing": feed.missing(show, eps, now), "published": sum(pod.in_feed(e, now) for e in eps),
            "scheduled": sum(pod.episode_state(e, now) == "scheduled" for e in eps)}


@router.get("/podcasts/{show_id}/stats")
async def show_stats(show_id: int, days: int = Query(30, ge=7, le=365), db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    show, _t = await _show(db, user, show_id)
    summ = await stats.summary(db, show.id, days)
    return {"days": days, **_stats_out(summ, await _episodes_of(db, show.id))}


# --------------------------------------------------------------------------
# Épisodes
# --------------------------------------------------------------------------

class SourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["upload", "asset", "post"]
    file_name: Optional[str] = Field(None, max_length=300)
    size: Optional[int] = Field(None, ge=1)
    id: Optional[int] = None


class EpisodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Optional[str] = Field(None, max_length=1000)
    description: Optional[str] = Field(None, max_length=10000)
    description_html: Optional[str] = Field(None, max_length=20000)
    publish_at: Optional[datetime] = None
    publish_now: Optional[bool] = None
    episode_number: Optional[int] = None
    season_number: Optional[int] = None
    episode_type: Optional[str] = Field(None, max_length=20)
    explicit: Optional[bool] = None
    ref: Optional[str] = Field(None, max_length=300)
    source: Optional[SourceIn] = None


def _episode_data(body: EpisodeIn) -> dict:
    data = body.model_dump(exclude_unset=True, exclude={"source", "publish_now"})
    if body.publish_now:
        data["publish_at"] = utcnow().replace(microsecond=0)
    elif "publish_at" in data:
        data["publish_at"] = _check_publish_at(data["publish_at"])
    return data


async def _check_ref_free(db: AsyncSession, show_id: int, ref: Optional[str], eid: Optional[int] = None) -> None:
    if not ref:
        return
    stmt = select(CmPodcastEpisode.id).where(CmPodcastEpisode.show_id == show_id, CmPodcastEpisode.ref == ref,
                                             CmPodcastEpisode.deleted_at.is_(None))
    if eid is not None:
        stmt = stmt.where(CmPodcastEpisode.id != eid)
    dup = (await db.execute(stmt.limit(1))).scalar_one_or_none()
    if dup:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "duplicate_ref", "episode_id": dup,
                                                      "message": f"Un épisode porte déjà la référence « {ref} »."})


@router.get("/podcasts/{show_id}/episodes")
async def list_episodes(show_id: int, ref: Optional[str] = Query(None, max_length=200), db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    show, _t = await _show(db, user, show_id)
    now = utcnow()
    return [pod.episode_out(show, e, now) for e in await _episodes_of(db, show.id, ref=ref)]


@router.post("/podcasts/{show_id}/episodes", status_code=status.HTTP_201_CREATED)
async def create_episode(show_id: int, body: EpisodeIn, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    show, tenant = await _show(db, user, show_id, edit=True)
    if body.source is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez le son : un fichier, ou une vidéo.")
    data = _episode_data(body)
    ep = CmPodcastEpisode(show_id=show.id, user_id=user.id, guid=str(uuid.uuid4()), received_bytes=0)
    try:
        pod.apply_episode(ep, data, creating=True)
    except pod.PodcastError as e:
        raise _err(e)
    await _check_ref_free(db, show.id, ep.ref)
    src = body.source
    if src.kind == "upload":
        name = (src.file_name or "").strip()
        if not name or not src.size:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Fichier : nom et taille obligatoires.")
        if src.size > cm.max_upload_bytes():
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Fichier trop lourd.")
        try:
            pod.check_disk(src.size)
        except pod.PodcastError as e:
            raise _err(e)
        path = pod.show_dir(show.id) / f".upload-{ep.guid}"
        with open(path, "wb"):
            pass
        os.chmod(path, 0o600)
        ep.source = {"kind": "upload", "file_name": name[:300]}
        ep.upload_path, ep.upload_size, ep.audio_state = str(path), src.size, AUDIO_RECEIVING
    elif src.kind == "asset":
        if not src.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Vidéo de la bibliothèque : id obligatoire.")
        asset = await _get_asset(db, tenant, src.id)
        ep.source = {"kind": "asset", "id": asset.id, "file_name": asset.name}
        ep.audio_state = AUDIO_PROCESSING
    else:
        if not src.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Publication : id obligatoire.")
        post, ptenant = await _get_post(db, user, src.id)
        await _visible_targets(db, ptenant, post)
        if ptenant.key != tenant.key:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
        if post.kind not in ("video", "story") or post.status != "READY":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cette publication n'a pas de vidéo.")
        ep.source = {"kind": "post", "id": post.id, "file_name": post.title}
        ep.audio_state = AUDIO_PROCESSING
    db.add(ep)
    await db.commit()
    await db.refresh(ep)
    if ep.audio_state == AUDIO_PROCESSING:
        pod.start_processing(ep.id)
    return pod.episode_out(show, ep)


@router.get("/podcasts/episodes/{eid}")
async def get_episode(eid: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    ep, show, _t = await _episode(db, user, eid)
    return {**pod.episode_out(show, ep), "stale": pod.stale(ep, utcnow())}


@router.patch("/podcasts/episodes/{eid}")
async def update_episode(eid: int, body: EpisodeIn, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    ep, show, _t = await _episode(db, user, eid, edit=True, lock=True)
    if body.source is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Le son d'un épisode ne change pas : créez un autre épisode.")
    data = _episode_data(body)
    try:
        pod.apply_episode(ep, data, creating=False)
    except pod.PodcastError as e:
        raise _err(e)
    await _check_ref_free(db, show.id, ep.ref, ep.id)
    ep.updated_at = utcnow()
    await db.commit()
    await db.refresh(ep)
    return pod.episode_out(show, ep)


@router.delete("/podcasts/episodes/{eid}")
async def delete_episode(eid: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    ep, show, _t = await _episode(db, user, eid, edit=True, lock=True)
    paths = [ep.audio_path, ep.upload_path, ep.image_path, ep.transcript_path]
    ep.deleted_at = ep.updated_at = utcnow()
    ep.audio_path = ep.upload_path = ep.image_path = ep.transcript_path = None
    show.updated_at = utcnow()                     # le flux change (lastBuildDate)
    await db.commit()
    for p in paths:
        pod.unlink(p)
    return {"ok": True}


@router.put("/podcasts/episodes/{eid}/parts/{index}")
async def upload_part(eid: int, index: int, request: Request, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    ep, _s, _t = await _episode(db, user, eid, edit=True, lock=True)
    if ep.audio_state != AUDIO_RECEIVING or not ep.upload_path or not ep.upload_size:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cet épisode n'attend plus de fichier.")
    start = index * cm.PART_SIZE
    if index < 0 or start >= ep.upload_size:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Morceau hors limites.")
    expected = min(cm.PART_SIZE, ep.upload_size - start)
    content = await request.body()
    if len(content) != expected:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Taille du morceau {index} incorrecte ({len(content)} octets, {expected} attendus).")
    if start + expected <= (ep.received_bytes or 0):
        return {"ok": True, "received_bytes": ep.received_bytes}
    if start != (ep.received_bytes or 0):
        raise HTTPException(status.HTTP_409_CONFLICT, "Morceaux reçus dans le désordre : relancez l'envoi.")
    with open(ep.upload_path, "r+b") as f:
        f.seek(start)
        f.write(content)
    ep.received_bytes = start + expected
    await db.commit()
    return {"ok": True, "received_bytes": ep.received_bytes}


@router.post("/podcasts/episodes/{eid}/complete")
async def complete_upload(eid: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    ep, show, _t = await _episode(db, user, eid, edit=True, lock=True)
    if ep.audio_state != AUDIO_RECEIVING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cet épisode n'attend plus de fichier.")
    if (ep.received_bytes or 0) != ep.upload_size:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Fichier incomplet ({ep.received_bytes or 0} octets reçus sur {ep.upload_size}).")
    ep.audio_state, ep.updated_at = AUDIO_PROCESSING, utcnow()
    await db.commit()
    pod.start_processing(ep.id)
    return pod.episode_out(show, ep)


@router.post("/podcasts/episodes/{eid}/retry-audio")
async def retry_audio(eid: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    ep, show, _t = await _episode(db, user, eid, edit=True, lock=True)
    now = utcnow()
    if ep.audio_state != AUDIO_ERROR and not pod.stale(ep, now):
        raise HTTPException(status.HTTP_409_CONFLICT, "Rien à relancer : le son est prêt ou en préparation.")
    if (ep.source or {}).get("kind") == "upload" and not (ep.upload_path and os.path.exists(ep.upload_path)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Le fichier envoyé n'est plus sur le serveur : créez un autre "
                                                      "épisode.")
    ep.audio_state, ep.audio_error, ep.updated_at = AUDIO_PROCESSING, None, now
    await db.commit()
    pod.start_processing(ep.id)
    return pod.episode_out(show, ep)


@router.api_route("/podcasts/episodes/{eid}/audio", methods=["GET", "HEAD"])
async def private_audio(eid: int, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    ep, _s, _t = await _episode(db, user, eid)
    if ep.audio_state != AUDIO_READY or not ep.audio_path or not os.path.exists(ep.audio_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Son pas encore prêt")
    return serve_file(request, ep.audio_path, ep.audio_mime or "audio/mpeg", cache="private, no-store")


@router.put("/podcasts/episodes/{eid}/image")
async def put_episode_image(eid: int, request: Request, db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_cm_user)):
    ep, show, _t = await _episode(db, user, eid, edit=True, lock=True)
    data = await _read_body(request, pod.IMAGE_MAX_BYTES)
    try:
        path, mime, _side = pod.save_image(data, pod.show_dir(show.id) / f"{ep.guid}-{uuid.uuid4().hex[:8]}")
    except pod.PodcastError as e:
        raise _err(e)
    old = ep.image_path
    ep.image_path, ep.image_mime = path, mime
    ep.image_at = ep.updated_at = utcnow()
    await db.commit()
    if old and old != path:
        pod.unlink(old)
    return pod.episode_out(show, ep)


@router.delete("/podcasts/episodes/{eid}/image")
async def delete_episode_image(eid: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    ep, show, _t = await _episode(db, user, eid, edit=True, lock=True)
    old, ep.image_path, ep.image_mime, ep.updated_at = ep.image_path, None, None, utcnow()
    await db.commit()
    pod.unlink(old)
    return pod.episode_out(show, ep)


@router.put("/podcasts/episodes/{eid}/transcript")
async def put_transcript(eid: int, request: Request, format: str = Query(..., max_length=8),
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    ep, show, _t = await _episode(db, user, eid, edit=True, lock=True)
    data = await _read_body(request, pod.TRANSCRIPT_MAX_BYTES)
    try:
        path, mime = pod.save_transcript(data, format, pod.show_dir(show.id) / f"{ep.guid}-transcript-{uuid.uuid4().hex[:8]}")
    except pod.PodcastError as e:
        raise _err(e)
    old = ep.transcript_path
    ep.transcript_path, ep.transcript_mime, ep.updated_at = path, mime, utcnow()
    await db.commit()
    if old and old != path:
        pod.unlink(old)
    return pod.episode_out(show, ep)


@router.delete("/podcasts/episodes/{eid}/transcript")
async def delete_transcript(eid: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    ep, show, _t = await _episode(db, user, eid, edit=True, lock=True)
    old, ep.transcript_path, ep.transcript_mime, ep.updated_at = ep.transcript_path, None, None, utcnow()
    await db.commit()
    pod.unlink(old)
    return pod.episode_out(show, ep)


# --------------------------------------------------------------------------
# Service des fichiers : HEAD, Range (une plage), Content-Length exact
# --------------------------------------------------------------------------

_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


def parse_range(header: Optional[str], size: int) -> Optional[tuple[int, int]] | str:
    """(début, fin incluse), None (fichier entier) ou "invalid" (416). Une seule plage ; plusieurs : fichier entier."""
    if not header:
        return None
    m = _RANGE.match(header.strip())
    if not m:
        return None
    a, b = m.group(1), m.group(2)
    if a == "" and b == "":
        return None
    if a == "":                                  # « bytes=-N » : les N derniers octets
        n = int(b)
        if n == 0:
            return "invalid"
        return max(0, size - n), size - 1
    start = int(a)
    end = size - 1 if b == "" else min(int(b), size - 1)
    if start >= size or end < start:
        return "invalid"
    return start, end


def _iter(path: str, start: int, end: int):
    with open(path, "rb") as f:
        f.seek(start)
        left = end - start + 1
        while left > 0:
            chunk = f.read(min(CHUNK, left))
            if not chunk:
                break
            left -= len(chunk)
            yield chunk


def serve_file(request: Request, path: str, mime: str, *, cache: str, rng=None) -> Response:
    st = os.stat(path)
    size = st.st_size
    tag = f'"{int(st.st_mtime)}-{size}"'
    headers = {"Accept-Ranges": "bytes", "ETag": tag, "Cache-Control": cache,
               "Last-Modified": format_datetime(datetime.fromtimestamp(int(st.st_mtime), timezone.utc), usegmt=True)}
    if rng is None:
        rng = parse_range(request.headers.get("range"), size)
    if rng == "invalid":
        return Response(status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
                        headers={**headers, "Content-Range": f"bytes */{size}"})
    if rng is None and request.headers.get("if-none-match") == tag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    start, end = rng if rng else (0, size - 1)
    code = status.HTTP_206_PARTIAL_CONTENT if rng else status.HTTP_200_OK
    headers["Content-Length"] = str(end - start + 1 if size else 0)
    headers["Content-Type"] = mime
    if rng:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    if request.method == "HEAD" or size == 0:
        return Response(status_code=code, headers=headers)
    return StreamingResponse(_iter(path, start, end), status_code=code, headers=headers, media_type=mime)


# --------------------------------------------------------------------------
# Public : flux et fichiers (domaine de cm, sans connexion)
# --------------------------------------------------------------------------

async def _public_show(db: AsyncSession, slug: str) -> CmPodcastShow:
    show = (await db.execute(select(CmPodcastShow).where(CmPodcastShow.slug == slug.lower()))).scalar_one_or_none() \
        if pod.SLUG_RE.match(slug.lower()) else None
    if show is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Podcast introuvable")
    return show


@public_router.api_route("/podcast/{slug}.xml", methods=["GET", "HEAD"])
async def public_feed(slug: str, request: Request, db: AsyncSession = Depends(get_db)):
    show = await _public_show(db, slug)
    eps = list((await db.execute(select(CmPodcastEpisode).where(CmPodcastEpisode.show_id == show.id,
                                                                CmPodcastEpisode.deleted_at.is_(None)))).scalars())
    body, built = feed.build(show, eps, utcnow())
    tag = feed.etag(body)
    headers = {"ETag": tag, "Last-Modified": feed.rfc2822(built), "Cache-Control": FEED_CACHE,
               "X-Content-Type-Options": "nosniff"}
    inm = request.headers.get("if-none-match")
    ims = request.headers.get("if-modified-since")
    not_modified = inm == tag if inm else False
    if not inm and ims:
        try:
            not_modified = parsedate_to_datetime(ims).replace(tzinfo=None) >= built
        except (TypeError, ValueError):
            pass
    if not_modified:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    headers["Content-Length"] = str(len(body))
    return Response(content=b"" if request.method == "HEAD" else body, headers=headers,
                    media_type="application/rss+xml; charset=utf-8")


_FILE = re.compile(r"^(?P<guid>[0-9a-f-]{36})(?:-(?P<stamp>\d+))?\.(?P<ext>mp3|m4a|jpg|png|vtt|srt|txt|json)$")
_COVER = re.compile(r"^cover-\d+\.(?:jpg|png)$")


@public_router.api_route("/podcast/{slug}/{name}", methods=["GET", "HEAD"])
async def public_file(slug: str, name: str, request: Request, db: AsyncSession = Depends(get_db)):
    show = await _public_show(db, slug)
    if _COVER.match(name):
        if not show.image_path or not os.path.exists(show.image_path):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Image introuvable")
        return serve_file(request, show.image_path, show.image_mime or "image/jpeg", cache=FILE_CACHE)
    m = _FILE.match(name)
    ep = (await db.execute(select(CmPodcastEpisode).where(CmPodcastEpisode.show_id == show.id,
                                                          CmPodcastEpisode.guid == m.group("guid")))
          ).scalar_one_or_none() if m else None
    now = utcnow()
    if ep is None or not pod.in_feed(ep, now):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Épisode introuvable")
    ext = m.group("ext")
    if ext in ("mp3", "m4a"):
        if m.group("stamp") or pod.AUDIO_EXT.get(ep.audio_mime or "", "mp3") != ext \
                or not ep.audio_path or not os.path.exists(ep.audio_path):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Épisode introuvable")
        size = os.path.getsize(ep.audio_path)
        rng = parse_range(request.headers.get("range"), size)
        if rng != "invalid":
            start, end = rng if rng else (None, None)
            if stats.counts_as_listen(request.method, start, end, size):
                try:
                    await stats.record(db, ep, client_ip(request), request.headers.get("user-agent") or "")
                except Exception:              # une écoute non comptée ne bloque jamais la lecture
                    logger.exception("podcast : écoute non comptée")
                    await db.rollback()
        return serve_file(request, ep.audio_path, ep.audio_mime or "audio/mpeg", cache=FILE_CACHE, rng=rng)
    if ext in ("jpg", "png"):
        if not m.group("stamp") or not ep.image_path or not os.path.exists(ep.image_path):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Image introuvable")
        return serve_file(request, ep.image_path, ep.image_mime or "image/jpeg", cache=FILE_CACHE)
    if m.group("stamp") or not ep.transcript_path or pod.TRANSCRIPT_TYPES.get(ext) != ep.transcript_mime \
            or not os.path.exists(ep.transcript_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transcription introuvable")
    return serve_file(request, ep.transcript_path, f"{ep.transcript_mime}; charset=utf-8", cache=FEED_CACHE)
