import asyncio
import json
import re
import logging
from collections import Counter
import os
import uuid
from datetime import timedelta
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import (
    POST_KIND_AUDIO,
    POST_KIND_CAROUSEL,
    POST_READY,
    T_CANCELLED,
    T_EDITABLE,
    T_FINAL,
    T_PUBLISHED,
    TEXT_POST_KINDS,
    CmAsset,
    CmGoogleIdentity,
    CmPost,
    CmSource,
    CmTarget,
)
from src.models.cm_podcast import CmPodcastEpisode
from src.models.user import User
from src.services import cm_events
from src.cm.apps.content.posts import store as cm_post_store
from src.services import cm_service as cm
from src.services import gdrive_service as gd
from src.cm.platforms.base import release_connection
from src.services.rate_limit import Reservation
from src.services.video_probe import ProbeError, probe

logger = logging.getLogger(__name__)

VIDEO_MIME_PREFIX = "video/"
SIDECAR_EXT = (".txt",)
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")
COVER_NAMES = {"couverture", "cover", "miniature", "thumbnail", "vignette"}
INFOS_NAME = "infos.json"
RESERVE_DIRS = {"réserves", "reserves", "réserve", "reserve"}
LINK_KEYS = ("lien", "permalink", "url", "media_id", "video_id")
PUBLISHED = {"publiee", "publiée", "published", "publie", "publié"}
PLANNED = {"prete", "prête", "programmee", "programmée", "planifiee", "planifiée", "scheduled", "ready"}
PART_RE = re.compile(r"partie\s*(\d+)", re.I)
# Téléchargement d'une vidéo de la bibliothèque réservé par publication, tous process confondus : prolongé tant que
# le téléchargement avance, la réservation expire en FETCH_TTL si le process tombe.
FETCH_TTL = timedelta(minutes=3)
FETCH_RENEW_SECONDS = 60.0
FETCH_WAIT_SECONDS = 2.0
_fetching = Reservation("rl:cmmedia:", int(FETCH_TTL.total_seconds()))


def infos_for(meta: Optional[dict], video_name: str) -> Optional[dict]:
    """infos.json d'un dossier ; s'il décrit plusieurs vidéos (« parties » d'un conte), celle-ci."""
    if not isinstance(meta, dict):
        return None
    parts = meta.get("parties")
    if isinstance(parts, dict) and parts:
        m = PART_RE.search(video_name or "")
        key = m.group(1) if m else ("longue" if "longue" in (video_name or "").lower() else None)
        sub = parts.get(key) if key else None
        return {**{k: v for k, v in meta.items() if k != "parties"}, **sub} if isinstance(sub, dict) else meta
    return meta


def classify(meta: Optional[dict], path: str) -> tuple[Optional[str], Optional[str]]:
    segs = {x.strip().lower() for x in (path or "").split("/") if x.strip()}
    ref = None
    kind = "reserve" if segs & RESERVE_DIRS else None
    if isinstance(meta, dict):
        managed = bool(meta.get("compte") and meta.get("id"))
        if managed:
            ref = f"{meta['compte']}/{meta['id']}"[:200]
        statut = str(meta.get("statut") or "").strip().lower()
        plats = meta.get("plateformes") if isinstance(meta.get("plateformes"), dict) else {}
        linked = any(isinstance(v, dict) and any(v.get(k) for k in LINK_KEYS) for v in plats.values())
        if statut in PUBLISHED or linked:
            kind = "published"
        elif statut in PLANNED and (meta.get("heure") or not (kind == "reserve" or meta.get("reserve") is True)):
            kind = "routine"   # une réserve « prete » sans heure reste une réserve
        elif meta.get("reserve") is True or kind == "reserve":
            kind = "reserve"
        elif managed:
            kind = "waiting"
    return kind, ref


def _stem(name: str) -> str:
    return os.path.splitext(name)[0].strip().lower()


def _mask(email: Optional[str]) -> Optional[str]:
    if not email or "@" not in email:
        return email
    local, domain = email.split("@", 1)
    return f"{local[:2]}{'•' * max(1, len(local) - 2)}@{domain}"


# --------------------------------------------------------------------------
# Sorties
# --------------------------------------------------------------------------

def source_out(s: CmSource, counts: Optional[dict] = None) -> dict:
    c = counts or {}
    return {
        "id": s.id, "provider": s.provider, "folder_id": s.folder_id, "name": s.name,
        "url": f"https://drive.google.com/drive/folders/{s.folder_id}",
        "role": s.role, "can_organize": s.role == "writer", "can_upload": s.can_upload, "shared_by": _mask(s.shared_by), "verified": s.verified,
        "group_id": s.group_id, "move_published": s.move_published,
        "auto_drafts": s.auto_drafts, "recipe": s.recipe,
        "last_scan_at": cm.iso(s.last_scan_at), "last_error": s.last_error,
        "videos": c.get("videos", 0), "new": c.get("new", 0), "created_at": cm.iso(s.created_at),
    }


def _links(a: CmAsset) -> dict:
    """Liens de publication lus dans infos.json : {plateforme: url}."""
    inf = infos_for(a.meta, a.name) or {}
    out = {}
    for p, v in (inf.get("plateformes") or {}).items():
        if isinstance(v, dict):
            url = v.get("lien") or v.get("permalink") or v.get("url")
            # Littéral gardé (contrat du registre, cm_library:131) : vieux infos.json YouTube sans lien, rebâti en Short.
            if not url and p == "youtube" and v.get("video_id"):
                url = f"https://youtube.com/shorts/{v['video_id']}"
            if url and str(url).startswith("https://"):
                out[p] = url
    return out


def asset_out(a: CmAsset, source: Optional[CmSource], usage: Optional[dict] = None) -> dict:
    u = usage or {}
    return {
        "id": a.id, "source_id": a.source_id, "source_name": source.name if source else None,
        "group_id": source.group_id if source else None,
        "name": a.name, "title": a.title or os.path.splitext(a.name)[0][:200], "caption": a.caption,
        "caption_from": a.caption_from, "folder": a.folder_path or None, "mime_type": a.mime_type, "size": a.size,
        "duration_sec": a.duration_sec, "width": a.width, "height": a.height,
        "drive_created_at": cm.iso(a.drive_created_at),
        "thumbnail": f"/api/cm/assets/{a.id}/thumbnail" if a.thumbnail_link else None,
        "drive_url": f"https://drive.google.com/file/d/{a.file_id}/view", "has_cover": bool(a.cover_file_id),
        "kind": a.kind, "ref": a.origin_ref, "links": _links(a),
        "folder_url": f"https://drive.google.com/drive/folders/{a.parent_id}" if a.parent_id else None,
        "stream": f"/api/cm/assets/{a.id}/stream",
        "removed": a.removed_at is not None, "moved_published": a.moved_published_at is not None,
        "scheduled": u.get("scheduled", 0), "published": u.get("published", 0),
        "last_published_at": cm.iso(u.get("last_published_at")),
    }


async def usage_of(db: AsyncSession, asset_ids: list[int]) -> dict[int, dict]:
    out: dict[int, dict] = {}
    if not asset_ids:
        return out
    rows = (await db.execute(
        select(CmPost.asset_id, CmTarget.status, func.count(), func.max(CmTarget.published_at))
        .join(CmTarget, CmTarget.post_id == CmPost.id)
        .where(CmPost.asset_id.in_(asset_ids)).group_by(CmPost.asset_id, CmTarget.status)
    )).all()
    for asset_id, st, n, last in rows:
        u = out.setdefault(asset_id, {"scheduled": 0, "published": 0, "last_published_at": None})
        if st == T_PUBLISHED:
            u["published"] += n
            if last and (u["last_published_at"] is None or last > u["last_published_at"]):
                u["last_published_at"] = last
        elif st not in T_FINAL:
            u["scheduled"] += n
    return out


async def source_counts(db: AsyncSession, source_ids: list[int]) -> dict[int, dict]:
    out: dict[int, dict] = {sid: {"videos": 0, "new": 0} for sid in source_ids}
    if not source_ids:
        return out
    rows = (await db.execute(
        select(CmAsset.source_id, func.count()).where(CmAsset.source_id.in_(source_ids), CmAsset.removed_at.is_(None))
        .group_by(CmAsset.source_id))).all()
    for sid, n in rows:
        out[sid]["videos"] = n
    used = select(CmPost.asset_id).where(CmPost.asset_id.is_not(None))
    rows = (await db.execute(
        select(CmAsset.source_id, func.count()).where(CmAsset.source_id.in_(source_ids), CmAsset.removed_at.is_(None),
                                                      CmAsset.id.not_in(used)).group_by(CmAsset.source_id))).all()
    for sid, n in rows:
        out[sid]["new"] = n
    return out


# --------------------------------------------------------------------------
# Relier un dossier
# --------------------------------------------------------------------------

async def _tenant_emails(db: AsyncSession, tenant, user: User) -> set[str]:
    """Adresses de confiance pour un dossier relié : celles du propriétaire du tiroir et des personnes qui ont accepté
    un partage de l'un de ses groupes, avec leurs adresses Google."""
    user_ids = [user.id]
    if tenant.owner_user_id:
        from src.models.cm import CmGroup, CmGroupShare
        user_ids = [user.id, tenant.owner_user_id] + list((await db.execute(
            select(CmGroupShare.user_id).join(CmGroup, CmGroup.id == CmGroupShare.group_id).where(
                CmGroup.owner_user_id == tenant.owner_user_id, CmGroup.organization_id.is_(None),
                CmGroupShare.status == "accepted", CmGroupShare.user_id.is_not(None)))).scalars())
    emails = {e.lower() for e in (await db.execute(select(User.email).where(
        User.id.in_(user_ids), User.email_verified.is_(True)))).scalars() if e}
    emails |= set((await db.execute(select(CmGoogleIdentity.email).where(CmGoogleIdentity.user_id.in_(user_ids)))).scalars())
    return emails | ({user.email.lower()} if user.email_verified else set())


def _same_tenant(src: CmSource, tenant) -> bool:
    return bool((tenant.org_id and src.organization_id == tenant.org_id)
                or (not tenant.org_id and src.owner_user_id == tenant.owner_user_id))


async def link_source(db: AsyncSession, tenant, user: User, link: str, group_id: Optional[int]) -> CmSource:
    if not gd.is_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, gd.DriveError("disabled").describe())
    try:
        folder_id = gd.folder_id_from_link(link)
        meta = await gd.get_folder(folder_id)
    except gd.DriveError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST if e.code != "rate_limited" else 429, e.describe())
    taken = (await db.execute(select(CmSource).where(CmSource.folder_id == folder_id, CmSource.revoked_at.is_(None))
                              )).scalars().all()
    mine = next((s for s in taken if _same_tenant(s, tenant)), None)
    if mine is not None:
        return mine
    if taken:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Ce dossier est déjà relié à d'autres comptes Chapote. Retirez-le d'abord de là-bas.")
    # Le robot lit les sous-dossiers d'un dossier qu'on lui partage : sans ce contrôle, un autre tiroir pourrait relier
    # un sous-dossier d'un dossier relié ailleurs et en lire les vidéos.
    try:
        above = await gd.ancestors(folder_id)
    except gd.DriveError as e:
        raise HTTPException(429, e.describe())
    if above and any(not _same_tenant(s, tenant) for s in (await db.execute(select(CmSource).where(
            CmSource.folder_id.in_(above), CmSource.revoked_at.is_(None)))).scalars()):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Ce dossier est dans un dossier relié à d'autres comptes Chapote.")
    sharer = ((meta.get("sharingUser") or {}).get("emailAddress") or "").lower()
    owners = [(o.get("emailAddress") or "").lower() for o in meta.get("owners") or []]
    known = await _tenant_emails(db, tenant, user)
    verified = bool(({sharer} | set(owners)) & known - {""})
    caps = meta.get("capabilities") or {}
    src = CmSource(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id, created_by_user_id=user.id,
                   provider="gdrive", folder_id=folder_id, name=meta.get("name"), drive_id=meta.get("driveId"),
                   role="writer" if caps.get("canEdit") else "reader", shared_by=sharer or (owners[0] if owners else None),
                   verified=verified, group_id=group_id)
    db.add(src)
    try:
        await db.commit()
    except IntegrityError:                # relié au même moment (détection automatique ou double clic)
        await db.rollback()
        again = (await db.execute(select(CmSource).where(CmSource.folder_id == folder_id,
                                                         CmSource.revoked_at.is_(None)))).scalar_one()
        if not _same_tenant(again, tenant):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "Ce dossier est déjà relié à d'autres comptes Chapote. Retirez-le d'abord de là-bas.")
        return again
    return src


# --------------------------------------------------------------------------
# Détection automatique : dossiers partagés avec le robot
# --------------------------------------------------------------------------

async def owner_of_email(db: AsyncSession, email: str) -> Optional[User]:
    """Personne dont le tiroir reçoit un dossier partagé depuis cette adresse : adresse Google associée (prouvée par
    Google) en priorité, sinon adresse confirmée du compte Chapote. None si inconnue."""
    email = (email or "").strip().lower()
    if not email:
        return None
    ident = (await db.execute(select(CmGoogleIdentity).where(CmGoogleIdentity.email == email))).scalar_one_or_none()
    if ident is not None:
        user = await db.get(User, ident.user_id)
    else:
        user = (await db.execute(select(User).where(func.lower(User.email) == email,
                                                    User.email_verified.is_(True)))).scalar_one_or_none()
    return user if user is not None and user.is_active else None


async def detect_shared(db: AsyncSession, batch: int = 10) -> int:
    """Relie tout seul les dossiers nouvellement partagés avec le robot, au tiroir de la
    personne qui les a partagés (adresse prouvée). Un dossier déjà relié une fois (même retiré
    depuis) n'est jamais relié de nouveau automatiquement. Renvoie le nombre de dossiers reliés."""
    if not gd.is_enabled():
        return 0
    try:
        folders = await gd.shared_folders()
    except gd.DriveError as e:
        logger.info("cm : lecture des dossiers partagés en échec (%s)", e.code)
        return 0
    if not folders:
        return 0
    known = set((await db.execute(select(CmSource.folder_id).where(
        CmSource.folder_id.in_([f["id"] for f in folders])))).scalars())
    linked = 0
    for f in folders:
        if f["id"] in known or linked >= batch:
            continue
        sharer = ((f.get("sharingUser") or {}).get("emailAddress") or "").lower()
        owners = [(o.get("emailAddress") or "").lower() for o in f.get("owners") or []]
        user = None
        for email in [sharer] + owners:
            user = await owner_of_email(db, email)
            if user:
                break
        if not user:
            continue
        caps = f.get("capabilities") or {}
        src = CmSource(owner_user_id=user.id, created_by_user_id=user.id,
                       provider="gdrive", folder_id=f["id"], name=f.get("name"), drive_id=f.get("driveId"),
                       role="writer" if caps.get("canEdit") else "reader", shared_by=sharer or (owners[0] if owners else None),
                       verified=True)
        db.add(src)
        try:
            await db.commit()
        except IntegrityError:            # relié au même moment par une autre détection
            await db.rollback()
            known.add(f["id"])
            continue
        known.add(f["id"])
        linked += 1
        logger.info("cm : dossier Drive relié automatiquement (source %s)", src.id)
        await scan_source(db, src)
    return linked


# --------------------------------------------------------------------------
# Relecture d'un dossier
# --------------------------------------------------------------------------

async def scan_source(db: AsyncSession, src: CmSource) -> dict:
    """Relit le dossier. Ne lève pas : l'erreur est notée sur la source."""
    now = utcnow()
    try:
        meta = await gd.get_folder(src.folder_id)
        # Un dossier de compte rangé dans un autre dossier relié (ex. kiwi/ dans le dossier d'archives) : lu une fois.
        others = set((await db.execute(select(CmSource.folder_id).where(
            CmSource.revoked_at.is_(None), CmSource.id != src.id,
            (CmSource.organization_id == src.organization_id) if src.organization_id
            else ((CmSource.owner_user_id == src.owner_user_id) & CmSource.organization_id.is_(None))))).scalars())
        files = await gd.walk(src.folder_id, others)
    except gd.DriveError as e:
        src.last_scan_at = now
        src.last_error = e.describe()
        await db.commit()
        logger.info("cm : relecture du dossier %s en échec (%s)", src.id, e.code)
        return {"ok": False, "error": src.last_error}
    src.name = meta.get("name") or src.name
    caps = meta.get("capabilities") or {}
    src.role = "writer" if caps.get("canEdit") else "reader"

    by_folder_stem: dict[tuple[str, str], dict] = {}
    images: dict[str, list[dict]] = {}             # dossier -> images (couvertures possibles)
    infos_files: dict[str, dict] = {}              # dossier -> infos.json
    videos: list[tuple[str, dict]] = []
    for path, f in files:
        name = f.get("name") or ""
        if (f.get("mimeType") or "").startswith(VIDEO_MIME_PREFIX):
            videos.append((path, f))
        elif name.lower() == INFOS_NAME:
            infos_files[path] = f
        elif name.lower().endswith(SIDECAR_EXT):
            by_folder_stem[(path, _stem(name))] = f
        elif name.lower().endswith(IMAGE_EXT) or (f.get("mimeType") or "").startswith("image/"):
            images.setdefault(path, []).append(f)
    per_folder = Counter(path for path, _ in videos)

    existing = {a.file_id: a for a in (await db.execute(select(CmAsset).where(CmAsset.source_id == src.id))).scalars()}
    seen = set()
    added = 0
    first_scan = src.last_scan_at is None         # dossier qui vient d'être lié : ses vidéos ne sont pas « ajoutées »
    for path, f in videos:
        seen.add(f["id"])
        a = existing.get(f["id"])
        if a is None:
            a = CmAsset(source_id=src.id, file_id=f["id"], name=f.get("name") or f["id"])
            db.add(a)
            added += 1
            if not first_scan:
                cm_events.emit_sync(a, "library.asset.added", kind="asset", drawer=src, dedup="asset:{id}:added",
                                    data={"source_id": src.id, "file_id": f["id"], "name": a.name})
        vm = f.get("videoMediaMetadata") or {}
        a.name = (f.get("name") or a.name)[:500]
        a.mime_type = f.get("mimeType")
        a.size = int(f["size"]) if f.get("size") else a.size
        a.md5 = f.get("md5Checksum") or a.md5
        if vm.get("durationMillis"):
            a.duration_sec = round(int(vm["durationMillis"]) / 1000, 2)
        a.width, a.height = vm.get("width") or a.width, vm.get("height") or a.height
        a.folder_path = path[:500] or None
        a.parent_id = (f.get("parents") or [None])[0]
        a.thumbnail_link = f.get("thumbnailLink") or a.thumbnail_link
        a.drive_created_at = gd.parse_time(f.get("createdTime")) or a.drive_created_at
        a.drive_modified_at = gd.parse_time(f.get("modifiedTime")) or a.drive_modified_at
        a.removed_at = None
        # infos.json du dossier : déjà publiée (liens), programmée par l'outil, réserve.
        inf = infos_files.get(path)
        if inf is None:
            a.meta = a.meta_file_id = a.meta_modified_at = None
        else:
            modified = gd.parse_time(inf.get("modifiedTime"))
            if a.meta_file_id != inf["id"] or a.meta_modified_at != modified:
                try:
                    raw = json.loads(await gd.read_text(inf["id"], max_bytes=200_000))
                    a.meta = raw if isinstance(raw, dict) else None
                    a.meta_file_id, a.meta_modified_at = inf["id"], modified
                except (gd.DriveError, ValueError) as e:
                    logger.info("cm : infos.json %s illisible (%s)", inf["id"], getattr(e, "code", type(e).__name__))
        a.kind, a.origin_ref = classify(infos_for(a.meta, a.name), path)
        # Couverture : image du même nom, sinon la seule image d'un dossier à une seule vidéo.
        imgs = images.get(path, [])
        same = next((i for i in imgs if _stem(i.get("name") or "") == _stem(a.name)), None)
        named = next((i for i in imgs if _stem(i.get("name") or "").lower() in COVER_NAMES), None)
        cover = same or (named or (imgs[0] if len(imgs) == 1 else None) if per_folder[path] == 1 else None)
        a.cover_file_id = cover["id"] if cover else None
        side = by_folder_stem.get((path, _stem(a.name)))
        if side is None and per_folder[path] == 1:
            texts = [v for (pth, _), v in by_folder_stem.items() if pth == path]
            side = texts[0] if len(texts) == 1 else None
        if side and a.caption_from != "user":
            modified = gd.parse_time(side.get("modifiedTime"))
            if a.sidecar_file_id != side["id"] or a.sidecar_modified_at != modified:
                try:
                    a.caption = (await gd.read_text(side["id"]))[:5000] or None
                    a.caption_from = "txt"
                    a.sidecar_file_id, a.sidecar_modified_at = side["id"], modified
                except gd.DriveError as e:
                    logger.info("cm : légende %s illisible (%s)", side["id"], e.code)
    for file_id, a in existing.items():
        if file_id not in seen and a.removed_at is None:
            a.removed_at = now
    src.last_scan_at = now
    src.last_error = None
    await db.commit()
    await sync_refs(db, src)
    proposed = 0
    try:
        from src.cm.apps.content.recipe import service as cm_recipe
        proposed = await cm_recipe.propose(db, src)
    except Exception:
        logger.exception("cm : brouillons automatiques du dossier %s en échec", src.id)
        await db.rollback()
    return {"ok": True, "videos": len(videos), "added": added, "proposed": proposed}


async def sync_refs(db: AsyncSession, src: CmSource) -> None:
    """Vidéos du dossier décrites par infos.json : (1) une publication arrivée par l'API avec la même
    référence (« compte/id ») est rattachée à la vidéo ; (2) les brouillons « à valider » d'une vidéo
    publiée, programmée par l'outil ou en réserve sont rangés en archive (jamais publiés)."""
    from src.models.cm import CmProposal
    tenant = (CmPost.organization_id == src.organization_id) if src.organization_id else (
        (CmPost.owner_user_id == src.owner_user_id) & CmPost.organization_id.is_(None))
    rows = (await db.execute(select(CmAsset).where(CmAsset.source_id == src.id, CmAsset.origin_ref.is_not(None),
                                                   CmAsset.removed_at.is_(None)))).scalars().all()
    by_ref = {a.origin_ref: a for a in rows}
    if by_ref:
        posts = (await db.execute(select(CmPost).where(tenant, CmPost.ref.in_(list(by_ref)), CmPost.asset_id.is_(None)))).scalars().all()
        for p in posts:
            p.asset_id = by_ref[p.ref].id
    done = select(CmAsset.id).where(CmAsset.source_id == src.id,
                                    CmAsset.kind.in_(("published", "routine", "reserve", "waiting")))
    await db.execute(update(CmProposal).where(CmProposal.source_id == src.id, CmProposal.status == "open",
                                              CmProposal.asset_id.in_(done)).values(status="archived"))
    has_post = select(CmPost.asset_id).where(CmPost.asset_id.is_not(None))
    await db.execute(update(CmProposal).where(CmProposal.source_id == src.id, CmProposal.status == "open",
                                              CmProposal.asset_id.in_(has_post)).values(status="used"))
    await db.commit()


async def scan_due(db: AsyncSession, batch: int = 10) -> None:
    if not gd.is_enabled():
        return
    every = timedelta(minutes=max(1, settings.GDRIVE_SCAN_MINUTES))
    rows = (await db.execute(select(CmSource).where(CmSource.revoked_at.is_(None)).order_by(CmSource.last_scan_at.nullsfirst())
                             .limit(batch * 3))).scalars().all()
    done = 0
    for src in rows:
        if done >= batch:
            return
        if src.last_scan_at and utcnow() - src.last_scan_at < every:
            continue
        await scan_source(db, src)
        done += 1


# --------------------------------------------------------------------------
# Publication depuis la bibliothèque
# --------------------------------------------------------------------------

class MediaError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


async def media_refusal(db: AsyncSession, post: CmPost) -> Optional[MediaError]:
    """Pourquoi la vidéo de la publication ne pourra pas être obtenue, sans la télécharger (None : sur le serveur,
    ou téléchargeable par `ensure_media`)."""
    if cm.has_file(post.media_path) or (not post.asset_id and (post.archive or {}).get("video_id")):
        return None
    if not post.asset_id:
        return MediaError("media_missing", "La vidéo n'est plus disponible : recréez la publication.")
    asset = await db.get(CmAsset, post.asset_id)
    src = await db.get(CmSource, asset.source_id) if asset else None
    if asset is None or src is None or src.revoked_at is not None:
        return MediaError("source_removed", "Le dossier Drive de cette vidéo a été retiré de Chapote.")
    if asset.removed_at is not None:
        return MediaError("asset_removed", "La vidéo n'est plus dans le dossier Drive.")
    return None


async def ensure_media(db: AsyncSession, post_id: int) -> CmPost:
    """Télécharge la vidéo de la bibliothèque si la publication n'a pas encore son fichier. Une seule copie pour tous
    les comptes de la publication : un appel qui trouve le téléchargement réservé ailleurs attend qu'il finisse. Aucune
    connexion ni verrou tenu pendant le téléchargement."""
    key, owner = str(post_id), uuid.uuid4().hex
    while True:
        post = (await db.execute(select(CmPost).where(CmPost.id == post_id)
                                 .execution_options(populate_existing=True))).scalar_one()
        if cm.has_file(post.media_path):
            await db.commit()
            return post
        if await _fetching.claim(key, owner):
            break
        await release_connection(db)
        while await _fetching.is_held(key):
            await asyncio.sleep(FETCH_WAIT_SECONDS)
    renewing = asyncio.create_task(_keep_reserved(key, owner))
    try:
        return await _fetch_media(db, post)
    finally:
        renewing.cancel()
        await _fetching.release(key, owner)


async def _keep_reserved(key: str, owner: str) -> None:
    while True:
        await asyncio.sleep(FETCH_RENEW_SECONDS)
        await _fetching.renew(key, owner)


async def _fetch_media(db: AsyncSession, post: CmPost) -> CmPost:
    archived = (post.archive or {}).get("video_id")
    if not post.asset_id and archived:
        # Vidéo archivée par cm dans le Drive de l'espace (le robot y a accès en lecture).
        await release_connection(db)
        return await _keep_media(db, post.id, await _download_video(db, archived, post.video_size or 0), None)
    refused = await media_refusal(db, post)
    if refused is not None:
        await db.commit()
        raise refused
    asset = await db.get(CmAsset, post.asset_id)
    await release_connection(db)
    video = await _download_video(db, asset.file_id, asset.size or 0)
    # Couverture du dossier (image à côté de la vidéo), si la publication n'en a pas déjà une.
    cover = await _download_cover(asset.cover_file_id) if asset.cover_file_id and not post.cover_path else None
    return await _keep_media(db, post.id, video, cover)


async def _download_cover(file_id: str) -> Optional[str]:
    cover = str(cm.media_dir() / f"{uuid.uuid4().hex}.jpg")
    try:
        await gd.download(file_id, cover, cm.COVER_MAX_BYTES)
    except gd.DriveError as e:
        _unlink(cover)
        logger.info("cm : couverture %s illisible (%s)", file_id, e.code)
        return None
    with open(cover, "rb") as f:
        kind = cm.image_kind(f.read(16))
    if kind is None:
        _unlink(cover)
        return None
    if kind == "png":
        os.replace(cover, cover[:-4] + ".png")
        cover = cover[:-4] + ".png"
    os.chmod(cover, 0o600)
    return cover


async def _keep_media(db: AsyncSession, post_id: int, video: tuple, cover: Optional[str]) -> CmPost:
    """Fichiers téléchargés rattachés à la publication, sous la réservation du téléchargement ; transaction close
    avant leur envoi au magasin de médias. Fichier déjà là : la copie en trop est effacée."""
    post = (await db.execute(select(CmPost).where(CmPost.id == post_id)
                             .execution_options(populate_existing=True))).scalar_one()
    await release_connection(db)
    if cm.has_file(post.media_path):
        for path in (video[0], cover):
            if path:
                _unlink(path)
        return post
    if cover:
        if post.cover_path:
            _unlink(cover)
        else:
            post.cover_path = cover
    _set_media(post, *video)
    await _commit_stored(db, post)
    return post


async def ensure_cover(db: AsyncSession, post: CmPost) -> None:
    """Couverture rangée dans le Drive par cm (archive) mais plus sur le serveur : recopiée avant l'envoi
    à Instagram. Sans effet si le fichier est là, s'il n'y a pas de couverture archivée ou si le Drive refuse."""
    if cm.has_file(post.cover_path):
        return
    file_id = (post.archive or {}).get("cover_id")
    if not file_id or not gd.is_enabled():
        return
    cover = None
    try:
        cover = await _download_cover(file_id)
        if cover is None:
            return
        post.cover_path = cover
        stored = await cm_post_store.store_cover(db, post, source=cm_post_store.SOURCE_LIBRARY)
        await db.commit()
        cm_post_store.drop_sources(stored)
    except Exception as e:   # la couverture ne doit jamais bloquer la publication
        if cover:
            _unlink(cover)
        logger.info("cm : couverture archivée %s illisible (%s)", file_id, getattr(e, "code", e))


def _set_media(post: CmPost, path: str, size: int, video) -> None:
    post.media_path = path
    post.video_size = post.received_bytes = size
    post.mime_type = video.mime_type
    post.duration_sec = round(video.duration_sec, 2)


async def _download_video(db: AsyncSession, file_id: str, size: int):
    """Vidéo du Drive copiée sur le serveur (place vérifiée, format vérifié) : (chemin, taille, vidéo).
    Sur erreur : MediaError (la transaction en cours est close)."""
    try:
        cm.check_space(size)
    except HTTPException as e:
        await db.commit()
        raise MediaError("no_space", str(e.detail))
    path = str(cm.media_dir() / f"{uuid.uuid4().hex}.mp4")
    try:
        got = await gd.download(file_id, path, cm.max_upload_bytes())
        video = probe(path)
    except gd.DriveError as e:
        _unlink(path)
        await db.commit()
        if e.code == "not_shared":
            raise MediaError("drive_access", "Le robot n'a plus accès à cette vidéo : vérifiez le partage du dossier Drive.")
        if e.code == "too_large":
            raise MediaError("too_large", f"Vidéo trop volumineuse ({settings.CM_MAX_UPLOAD_MB} Mo maximum).")
        raise MediaError("drive_error", e.describe())
    except ProbeError as e:
        _unlink(path)
        await db.commit()
        raise MediaError("invalid_video", f"Vidéo refusée : {e}.")
    os.chmod(path, 0o600)
    return path, got, video


def _drive_refusal(e: "gd.DriveError") -> MediaError:
    if e.code == "not_shared":
        return MediaError("drive_access", "Le robot n'a plus accès à ce fichier : vérifiez le partage du dossier Drive.")
    if e.code == "too_large":
        return MediaError("too_large", f"Fichier trop volumineux ({settings.CM_MAX_UPLOAD_MB} Mo maximum).")
    return MediaError("drive_error", e.describe())


# Fichiers d'une publication, quelle que soit sa nature : fichier principal et diapos d'un carrousel, relus depuis
# l'archive du Drive (`archive.video_id`, `archive.items` = [{id, ours, bytes}] dans l'ordre de `items`) quand ils
# ne sont plus sur le serveur. Lecture seule : la relance d'une publication passe par ensure_media.

FILE_EXT = {"video/mp4": "mp4", "video/quicktime": "mov", "image/jpeg": "jpg", "image/png": "png",
            "image/webp": "webp", "image/gif": "gif", "audio/mpeg": "mp3", "audio/x-m4a": "m4a",
            "application/pdf": "pdf"}


def file_ext(mime: Optional[str]) -> str:
    """Extension d'un fichier servi d'après son type (MP4 par défaut, comme le reste de cm)."""
    return FILE_EXT.get(mime or "", "mp4")


def _on_disk(path: Optional[str]) -> bool:
    return cm.has_file(path)


def _archived_item(post: CmPost, index: int) -> dict:
    items = (post.archive or {}).get("items") or []
    it = items[index] if index < len(items) else None
    return it if isinstance(it, dict) else {}


def items_out(post: CmPost) -> list[dict]:
    """Diapos d'un carrousel pour les clients, sans chemin serveur ; `available` : sur le serveur, ou archivée dans
    le Drive (Drive configuré). [] pour toute autre nature."""
    if post.kind != POST_KIND_CAROUSEL:
        return []
    ready, drive = post.status == POST_READY, gd.is_enabled()
    out = []
    for i, it in enumerate(post.items or []):
        it = it if isinstance(it, dict) else {}
        readable = _on_disk(it.get("path")) or (drive and bool(_archived_item(post, i).get("id")))
        out.append({"index": i, "mime": it.get("mime"), "duration_sec": it.get("duration"), "available": ready and readable})
    return out


def media_available(post: CmPost) -> bool:
    """Fichier principal lisible, d'après la publication seule : sur le serveur, ou dans la bibliothèque ou l'archive
    du Drive (Drive configuré) ; carrousel : au moins une diapo lisible ; texte, sondage, texte long, fil : jamais.
    `availability` complète avec ce que seule la base sait."""
    if post.status != POST_READY or post.kind in TEXT_POST_KINDS:
        return False
    if post.kind == POST_KIND_CAROUSEL:
        return any(it["available"] for it in items_out(post))
    if _on_disk(post.media_path):
        return True
    return gd.is_enabled() and bool(post.asset_id or (post.archive or {}).get("video_id"))


async def availability(db: AsyncSession, posts: list[CmPost]) -> dict[int, bool]:
    """`media_available` de chaque publication, corrigé par la base : vidéo d'un dossier retiré de Chapote ou sortie
    de son dossier, illisible ; son effacé mais encore dans son épisode de podcast, lisible."""
    out = {p.id: media_available(p) for p in posts}
    library = [p.id for p in posts if out[p.id] and p.asset_id and not _on_disk(p.media_path)]
    if library:
        lost = (await db.execute(
            select(CmPost.id).join(CmAsset, CmAsset.id == CmPost.asset_id).join(CmSource, CmSource.id == CmAsset.source_id)
            .where(CmPost.id.in_(library), CmAsset.removed_at.is_not(None) | CmSource.revoked_at.is_not(None)))).scalars()
        out.update({pid: False for pid in lost})
    sounds = [p.id for p in posts if not out[p.id] and p.kind == POST_KIND_AUDIO and p.status == POST_READY]
    if sounds:
        rows = (await db.execute(
            select(CmTarget.post_id, CmPodcastEpisode.audio_path).join(CmPodcastEpisode, CmPodcastEpisode.target_id == CmTarget.id)
            .where(CmTarget.post_id.in_(sounds), CmPodcastEpisode.audio_path.is_not(None)))).all()
        out.update({pid: True for pid, path in rows if _on_disk(path)})
    return out


async def episode_audio(db: AsyncSession, post_id: int) -> Optional[tuple[str, str]]:
    """(chemin, type) du son de l'épisode de podcast né de la publication, s'il est sur le serveur : il reste lisible
    après l'effacement du fichier de la publication."""
    rows = (await db.execute(
        select(CmPodcastEpisode.audio_path, CmPodcastEpisode.audio_mime)
        .join(CmTarget, CmTarget.id == CmPodcastEpisode.target_id)
        .where(CmTarget.post_id == post_id, CmPodcastEpisode.audio_path.is_not(None))
        .order_by(CmPodcastEpisode.id))).all()
    return next(((path, mime or "audio/mpeg") for path, mime in rows if _on_disk(path)), None)


def _check_kind(path: str, mime: Optional[str]) -> None:
    """Fichier relu du Drive du type attendu (le propriétaire du Drive peut le remplacer) ; sinon ValueError."""
    family = (mime or "").split("/")[0]
    if family == "image":
        with open(path, "rb") as f:
            if f"image/{cm.media_image_kind(f.read(16))}" != mime:
                raise ValueError("type d'image inattendu")
    elif family == "video":
        try:
            probe(path)
        except ProbeError as e:
            raise ValueError(str(e))
    elif os.path.getsize(path) == 0:
        raise ValueError("fichier vide")


async def _download_file(db: AsyncSession, file_id: str, size: int, mime: Optional[str]) -> str:
    """Fichier du Drive copié sur le serveur (place et type vérifiés) ; sur erreur : MediaError, transaction close."""
    try:
        cm.check_space(size)
    except HTTPException as e:
        await db.commit()
        raise MediaError("no_space", str(e.detail))
    path = str(cm.media_dir() / f"{uuid.uuid4().hex}.{file_ext(mime)}")
    try:
        await gd.download(file_id, path, cm.max_upload_bytes())
        _check_kind(path, mime)
    except gd.DriveError as e:
        _unlink(path)
        await db.commit()
        raise _drive_refusal(e)
    except (ValueError, OSError) as e:
        _unlink(path)
        await db.commit()
        logger.info("cm : fichier archivé %s illisible (%s)", file_id, e)
        raise MediaError("invalid_file", "Le fichier archivé dans le Drive est illisible.")
    os.chmod(path, 0o600)
    return path


async def ensure_file(db: AsyncSession, post_id: int) -> CmPost:
    """Fichier principal de la publication sur le serveur, quelle que soit sa nature : vidéo par `ensure_media`
    (bibliothèque ou archive) ; image, story en photo ou son relus depuis l'archive du Drive. Lève MediaError."""
    post = (await db.execute(select(CmPost).where(CmPost.id == post_id).with_for_update())).scalar_one()
    if _on_disk(post.media_path):
        await db.commit()
        return post
    if post.asset_id or (post.mime_type or "video/").startswith("video/"):
        return await ensure_media(db, post_id)
    file_id = (post.archive or {}).get("video_id")
    if not file_id or not gd.is_enabled():
        await db.commit()
        raise MediaError("media_missing", "Le fichier n'est plus disponible.")
    post.media_path = await _download_file(db, file_id, post.video_size or 0, post.mime_type)
    await _commit_stored(db, post)
    return post


async def ensure_item(db: AsyncSession, post_id: int, index: int) -> tuple[str, Optional[str]]:
    """(chemin, type) de la diapo `index` (0 = la première) d'un carrousel, relue depuis l'archive du Drive si elle
    n'est plus sur le serveur. Lève MediaError (`item_missing` : hors bornes ou perdue partout)."""
    post = (await db.execute(select(CmPost).where(CmPost.id == post_id).with_for_update())).scalar_one()
    items = [it if isinstance(it, dict) else {} for it in (post.items or [])]
    if post.kind != POST_KIND_CAROUSEL or not 0 <= index < len(items):
        await db.commit()
        raise MediaError("item_missing", "Cet élément du carrousel n'existe pas.")
    it = items[index]
    if _on_disk(it.get("path")):
        await db.commit()
        return it["path"], it.get("mime")
    file_id = _archived_item(post, index).get("id")
    if not file_id or not gd.is_enabled():
        await db.commit()
        raise MediaError("item_missing", "Cet élément du carrousel n'est plus disponible.")
    path = await _download_file(db, file_id, it.get("size") or 0, it.get("mime"))
    items[index] = {**it, "path": path}
    post.items = items
    await _commit_stored(db, post)
    return post.items[index]["path"], it.get("mime")


async def _commit_stored(db: AsyncSession, post: CmPost) -> None:
    """Fichiers relus du Drive versés dans le magasin de médias (CM_MEDIA_STORE=s3), puis commit."""
    stored = await cm_post_store.store_post_files(db, post, source=cm_post_store.SOURCE_LIBRARY)
    try:
        await db.commit()
    except BaseException:
        await cm_post_store.undo_store(stored)
        raise
    cm_post_store.drop_sources(stored)


def _unlink(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


async def organize_published(db: AsyncSession) -> None:
    """Range dans « Publié » les vidéos dont toutes les publications sont terminées (au moins une
    publiée), si le dossier est relié en Éditeur avec l'option activée. Au mieux : un échec est
    noté sur la source et retenté plus tard."""
    if not gd.is_enabled():
        return
    rows = (await db.execute(
        select(CmAsset, CmSource).join(CmSource, CmSource.id == CmAsset.source_id)
        .where(CmSource.revoked_at.is_(None), CmSource.move_published.is_(True), CmSource.role == "writer",
               CmAsset.moved_published_at.is_(None), CmAsset.removed_at.is_(None),
               CmAsset.id.in_(select(CmPost.asset_id).join(CmTarget, CmTarget.post_id == CmPost.id)
                              .where(CmTarget.status == T_PUBLISHED)))
        .limit(20)
    )).all()
    for asset, src in rows:
        pending = (await db.execute(select(func.count()).select_from(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id)
                                    .where(CmPost.asset_id == asset.id, CmTarget.status.not_in(T_FINAL)))).scalar() or 0
        if pending:
            continue
        try:
            folder = await gd.ensure_published_folder(src.folder_id, src.published_folder_id)
            src.published_folder_id = folder
            if asset.parent_id != folder:
                await gd.move(asset.file_id, folder, asset.parent_id)
                asset.parent_id = folder
                asset.folder_path = gd.PUBLISHED_FOLDER
            asset.moved_published_at = utcnow()
        except gd.DriveError as e:
            src.last_error = f"Rangement dans « {gd.PUBLISHED_FOLDER} » impossible : {e.describe()}"
            logger.info("cm : rangement de la vidéo %s en échec (%s)", asset.id, e.code)
        await db.commit()


async def cancel_pending_of_source(db: AsyncSession, source_id: int) -> None:
    """Dossier retiré : les publications pas encore parties de ses vidéos sont annulées."""
    post_ids = select(CmPost.id).where(CmPost.asset_id.in_(select(CmAsset.id).where(CmAsset.source_id == source_id)),
                                       CmPost.media_path.is_(None))
    await db.execute(update(CmTarget).where(CmTarget.post_id.in_(post_ids), CmTarget.status.in_(T_EDITABLE))
                     .values(status=T_CANCELLED, updated_at=utcnow()))

