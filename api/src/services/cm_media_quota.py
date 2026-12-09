"""Quota des tiroirs, rotation, plafond global et ménage du magasin des médias de cm (CM_MEDIA_STORE=s3).

- État d'un tiroir : ok | almost_full (90 % du quota) | full (quota atteint) ; sans quota, toujours ok. Quota relu
  en base à chaque contrôle (services/cm_media_store.quota_bytes).
- Dépôt (`check_deposit`, appelé par cm_storage.check_create) : plafond global CM_MEDIA_GLOBAL_MAX_GB dépassé →
  507 storage_unavailable ; fichier plus grand que le quota entier → 409 storage_full (reason file_too_large, message
  qui parle de l'espace du propriétaire pour un dépôt `owner_only`) ;
  dépôt d'une autre personne dans un tiroir partagé avec elle (`owner_only`) → 409 storage_full (reason owner_only),
  sans liste ni rotation ; rotation insuffisante → 409 storage_full (reason scheduled), rien retiré ; rotation
  suffisante (`rotation_plan`) → rotation des médias les plus anciens jusqu'à la place, automatique sans accord
  demandé (`consent` None : jeton de service, client qui n'envoie pas l'accord), sinon limitée aux publications
  acceptées (`consent`) : un plan qui en sort donne 409 rotation_required avec le plan du moment, rien retiré. Un
  média encore utile n'est jamais retiré pour faire de la place.
- Rotation : publication dont toutes les cibles sont terminées, sans cible en échec depuis moins de 30 jours
  (relançable), dernière publication il y a plus de 72 h. Fichier principal et diapos retirés ; couverture,
  légende, chiffres, liens et planning gardés ; `media_removed_at` et `media_removed_reason` = rotation.
- Conservation choisie (`cm_media_storage.retention_days` : 7, 30 ou 90 jours, nul = jamais) : au ménage horaire,
  médias des publications publiées retirés comme par la rotation (mêmes garde-fous) dès que leur dernière publication
  dépasse la durée, sans attendre que le tiroir soit plein ; une publication jamais publiée (annulée) n'est pas touchée ; `media_removed_reason` = retention.
- Ménage horaire (`housekeeping`) : objets dont la ligne n'a plus de publication depuis 24 h effacés
  (orphan_cleanup), rotation des tiroirs au-delà de leur quota (quota baissé dans l'administration) seulement après
  30 jours à l'état plein (préavis donné par l'alerte `storage.media.full`), état et alerte de chaque tiroir (`storage.media.almost_full` puis `storage.media.full`, une fois par passage, push par
  cm_push), e-mail aux admins de cm à 80 % puis à 100 % du plafond global (une fois par passage) ; une fois par
  jour, objets du bucket de plus de 24 h sans ligne de registre effacés (sans ligne, pas d'événement au journal).
- Une fois par jour aussi (`compact_journal`) : les lignes du journal antérieures au jour de Paris d'il y a 24 mois
  deviennent des totaux par jour (`cm_media_daily`, ajouts et retraits à part) puis sont supprimées, par lots, chaque
  lot dans une transaction ; les totaux de plus de 5 ans sont supprimés et repris dans un report par tiroir
  (`carry_over`, sans personne ni type, au premier jour gardé) : la somme du journal et des totaux d'un tiroir ne
  change pas.
"""
import asyncio
import calendar
import logging
from datetime import date, datetime, time, timedelta, timezone
from time import monotonic as time_monotonic
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import Date, and_, cast, delete, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.cm import POST_RECEIVING, T_FAILED, T_FINAL, CmPost, CmTarget
from src.models.cm_media import (
    KIND_CARRY_OVER,
    KIND_ORPHAN_CLEANUP,
    KIND_ROTATE,
    SETTINGS_ROW_ID,
    STATE_ALMOST_FULL,
    STATE_FULL,
    STATE_OK,
    CmMediaDaily,
    CmMediaEvent,
    CmMediaObject,
    CmMediaSettings,
    CmMediaStorage,
    CmMediaUserQuota,
)
from src.models.user import Organization
from src.services import cm_events
from src.services import cm_media_store as store
from src.services import email_service, memberships

logger = logging.getLogger(__name__)

GB = 1024 ** 3
ALMOST = 0.9
CEILING_WARN = 0.8
ROTATION_MARGIN = timedelta(hours=72)
RETRY_WINDOW = timedelta(days=30)
ORPHAN_AGE = timedelta(hours=24)
FULL_NOTICE = timedelta(days=30)
BUCKET_CHECK_EVERY = timedelta(days=1)
REASON_ROTATION = "rotation"
REASON_ORPHAN = "orphan"
REASON_RETENTION = "retention"
RETENTION_CHOICES = (7, 30, 90)
PLAN_CHUNK = 50
ORPHAN_BATCH = 200
CANDIDATES_SHOWN = 20
ORPHAN_BUDGET = timedelta(minutes=5)
LIST_CHUNK = 500
PARIS = ZoneInfo("Europe/Paris")
JOURNAL_DETAIL_MONTHS = 24
DAILY_KEEP_MONTHS = 60
JOURNAL_BATCH = 5000
JOURNAL_MAX_BATCHES = 200
_RANK = {None: 0, STATE_ALMOST_FULL: 1, STATE_FULL: 2}
STORAGE_FULL_MESSAGE = ("Quota de stockage atteint : ce qui reste est programmé, en cours, publié récemment ou encore "
                        "relançable, rien ne peut être supprimé pour faire de la place. Supprimez des publications dont "
                        "vous n'avez plus besoin, ou demandez plus d'espace.")
OWNER_ONLY_MESSAGE = ("Le stockage de ce tiroir est plein : seul son propriétaire peut libérer de la place, depuis la "
                      "page Stockage de cm.chapote.fr.")

# Session à part pour la rotation d'un dépôt : elle commite ses retraits sans toucher à la transaction de la
# requête qui contrôle le dépôt.
session_factory = AsyncSessionLocal


def enabled() -> bool:
    return settings.CM_MEDIA_STORE == "s3"


def human_size(n: Optional[int]) -> str:
    if n is None:
        return "?"
    return f"{n / GB:.1f} Go".replace(".", ",") if n >= GB / 10 else f"{max(1, n // (1024 * 1024))} Mo"


def state_of(used: int, quota: Optional[int]) -> str:
    if not quota:
        return STATE_OK
    if used >= quota:
        return STATE_FULL
    return STATE_ALMOST_FULL if used >= ALMOST * quota else STATE_OK


def _drawer(org_id: Optional[int], owner_id: Optional[int]) -> tuple[Optional[int], Optional[int]]:
    return (org_id, None) if org_id else (None, owner_id)


def _of_drawer(model, org_id: Optional[int], owner_id: Optional[int]):
    return (model.organization_id == org_id) if org_id else (model.owner_user_id == owner_id)


# --------------------------------------------------------------------------
# Rotation
# --------------------------------------------------------------------------

def _last_activity():
    """Dernière publication de la publication (ou dernier changement d'une cible jamais publiée)."""
    return select(func.max(func.coalesce(CmTarget.published_at, CmTarget.updated_at))) \
        .where(CmTarget.post_id == CmPost.id).scalar_subquery()


def _last_publication():
    """Dernière publication réelle de la publication ; nulle si aucune cible n'a été publiée."""
    return select(func.max(CmTarget.published_at)).where(CmTarget.post_id == CmPost.id).scalar_subquery()


def _eligible(org_id: Optional[int], owner_id: Optional[int], now: datetime, margin: timedelta = ROTATION_MARGIN,
              only: Optional[list[int]] = None, published: bool = False):
    """Publications dont la rotation peut retirer le média ; `published` : seulement celles qui ont été publiées,
    mesurées depuis leur dernière publication (conservation choisie)."""
    live = select(CmMediaObject.post_id).where(
        _of_drawer(CmMediaObject, org_id, owner_id), CmMediaObject.deleted_at.is_(None),
        CmMediaObject.post_id.is_not(None), CmMediaObject.role != "cover")
    active = select(CmTarget.post_id).where(CmTarget.status.not_in(T_FINAL))
    retryable = select(CmTarget.post_id).where(CmTarget.status == T_FAILED,
                                               CmTarget.updated_at >= now - RETRY_WINDOW)
    last = _last_publication() if published else _last_activity()
    q = select(CmPost).where(
        CmPost.id.in_(live), CmPost.media_removed_at.is_(None), CmPost.status != POST_RECEIVING,
        exists().where(CmTarget.post_id == CmPost.id), CmPost.id.not_in(active), CmPost.id.not_in(retryable),
        last < now - margin)
    if only is not None:
        q = q.where(CmPost.id.in_(only))
    return q.order_by(last, CmPost.id)


async def _locked_eligible(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int], now: datetime,
                           post_id: int, margin: timedelta = ROTATION_MARGIN,
                           only: Optional[list[int]] = None, published: bool = False) -> Optional[CmPost]:
    """Publication relue sous verrou : une cible ajoutée entre-temps (POST /posts/{id}/targets) la rend inéligible ;
    None (transaction annulée) si elle ne l'est plus ou si une autre tâche la tient."""
    post = (await db.execute(_eligible(org_id, owner_id, now, margin, only, published).where(CmPost.id == post_id)
                             .with_for_update(skip_locked=True, of=CmPost))).scalar_one_or_none()
    if post is None:
        await db.rollback()
    return post


async def _media_sizes(db: AsyncSession, post_ids: list[int]) -> dict[int, int]:
    """Octets que la rotation retirerait de chaque publication (fichier principal et diapos, pas la couverture)."""
    if not post_ids:
        return {}
    rows = (await db.execute(select(CmMediaObject.post_id, func.sum(CmMediaObject.bytes)).where(
        CmMediaObject.post_id.in_(post_ids), CmMediaObject.deleted_at.is_(None),
        CmMediaObject.role != "cover").group_by(CmMediaObject.post_id))).all()
    return {pid: int(size or 0) for pid, size in rows}


async def eligible_bytes(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int],
                         now: Optional[datetime] = None) -> int:
    """Octets que la rotation pourrait libérer en tout dans le tiroir, en une requête."""
    now = now or utcnow()
    ids = _eligible(org_id, owner_id, now).with_only_columns(CmPost.id).order_by(None)
    return int((await db.execute(select(func.coalesce(func.sum(CmMediaObject.bytes), 0)).where(
        CmMediaObject.post_id.in_(ids), CmMediaObject.deleted_at.is_(None),
        CmMediaObject.role != "cover"))).scalar() or 0)


async def rotation_plan(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int], needed: int,
                        now: Optional[datetime] = None, only: Optional[list[int]] = None) -> tuple[list[dict], int]:
    """Publications que la rotation retirerait pour libérer `needed` octets, dans son ordre, et octets libérés ;
    toutes les éligibles si elles ne suffisent pas ; `only` : parmi ces publications seulement. Sert à la fois à la
    réponse rotation_required et à la rotation."""
    now = now or utcnow()
    published = _last_publication()
    out: list[dict] = []
    freed, offset = 0, 0
    while freed < needed:
        rows = (await db.execute(_eligible(org_id, owner_id, now, only=only).with_only_columns(
            CmPost.id, CmPost.title, CmPost.kind, published).offset(offset).limit(PLAN_CHUNK))).all()
        sizes = await _media_sizes(db, [r[0] for r in rows])
        for pid, title, kind, published_at in rows:
            size = sizes.get(pid, 0)
            out.append({"post_id": pid, "title": title, "kind": kind, "size_bytes": size,
                        "published_at": published_at.isoformat() + "Z" if published_at else None})
            freed += size
            if freed >= needed:
                break
        if len(rows) < PLAN_CHUNK:
            break
        offset += PLAN_CHUNK
    return out, freed


async def _rotate_post(db: AsyncSession, post: CmPost, now: datetime, reason: str = REASON_ROTATION) -> int:
    objs = (await db.execute(select(CmMediaObject).where(
        CmMediaObject.post_id == post.id, CmMediaObject.deleted_at.is_(None),
        CmMediaObject.role != "cover"))).scalars().all()
    freed = 0
    for obj in objs:
        await store.delete_object(db, obj, reason=reason, kind=KIND_ROTATE)
        freed += int(obj.bytes)
    if store.is_stored(post.media_path):
        post.media_path = None
    if post.items:
        post.items = [{**it, "path": None} if isinstance(it, dict) and store.is_stored(it.get("path")) else it
                      for it in post.items]
    post.media_removed_at, post.media_removed_reason = now, reason
    logger.info("cm : média de la publication %s retiré du magasin (%s, %s octets)", post.id, reason, freed)
    return freed


async def rotate(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int], needed: int,
                 now: Optional[datetime] = None, only: Optional[list[int]] = None) -> int:
    """Retire les médias du plan de rotation du tiroir jusqu'à libérer `needed` octets, parmi `only` s'il est
    donné ; commit après chaque publication. Un plan devenu faux entre-temps est refait selon les mêmes règles. Rend
    les octets libérés."""
    now = now or utcnow()
    freed = 0
    while freed < needed:
        candidates, _ = await rotation_plan(db, org_id, owner_id, needed - freed, now, only)
        rotated = False
        for c in candidates:
            post = await _locked_eligible(db, org_id, owner_id, now, c["post_id"], only=only)
            if post is None:
                continue
            freed += await _rotate_post(db, post, now)
            await db.commit()
            rotated = True
            if freed >= needed:
                break
        if not rotated:
            break
    return freed


async def rotation_next(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int], limit: int = 5,
                        now: Optional[datetime] = None) -> list[dict]:
    """Médias qui partiraient en premier, dans l'ordre de la rotation : publication, titre, dernière publication,
    octets retirés (fichier principal et diapos)."""
    now = now or utcnow()
    last = _last_activity().label("last")
    rows = (await db.execute(_eligible(org_id, owner_id, now).with_only_columns(CmPost.id, CmPost.title, last)
                             .limit(limit))).all()
    sizes = await _media_sizes(db, [r[0] for r in rows])
    return [{"post_id": pid, "title": title, "at": last_at.isoformat() + "Z", "bytes": sizes.get(pid, 0)}
            for pid, title, last_at in rows]


async def drawer_storage(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int]) -> dict:
    """Stockage chapote d'un tiroir tel que le lisent le site et l'app : état, octets, quota, prochains médias de la
    rotation (seulement presque plein ou plein), début de la rotation passive d'un tiroir au-delà de son quota
    (`rotation_after`), durée de conservation choisie (`retention_days`, nul = jamais). Sans magasin S3, aucun quota
    n'est appliqué au dépôt : sans limite."""
    quota = await store.quota_bytes(db, org_id, owner_id) if enabled() else None
    used = await store.used_bytes(db, org_id, owner_id)
    state = state_of(used, quota)
    row = (await db.execute(select(CmMediaStorage).where(
        _of_drawer(CmMediaStorage, org_id, owner_id)))).scalar_one_or_none()
    return {"state": state, "used_bytes": used, "quota_bytes": quota, "unlimited": quota is None,
            "rotation_next": await rotation_next(db, org_id, owner_id) if state != STATE_OK else [],
            "rotation_after": _rotation_after(row, used, quota) if row is not None else None,
            "retention_days": row.retention_days if row is not None else None}


async def set_retention(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int],
                        days: Optional[int]) -> None:
    """Durée de conservation du tiroir (une de RETENTION_CHOICES, None = jamais) ; commit fait."""
    if days is not None and days not in RETENTION_CHOICES:
        raise ValueError(days)
    o, u = _drawer(org_id, owner_id)
    ins = pg_insert(CmMediaStorage).values(organization_id=o, owner_user_id=u, state=STATE_OK, retention_days=days)
    if o:
        ins = ins.on_conflict_do_update(index_elements=["organization_id"],
                                        index_where=CmMediaStorage.organization_id.is_not(None),
                                        set_={"retention_days": days})
    else:
        ins = ins.on_conflict_do_update(index_elements=["owner_user_id"],
                                        index_where=CmMediaStorage.owner_user_id.is_not(None),
                                        set_={"retention_days": days})
    await db.execute(ins)
    await db.commit()


# --------------------------------------------------------------------------
# Dépôt
# --------------------------------------------------------------------------

async def check_deposit(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int], needed: int,
                        consent: Optional[list[int]] = None, owner_only: bool = False) -> None:
    """Avant un dépôt de `needed` octets dans le magasin : plafond global, puis quota du tiroir. `consent` : None,
    rotation automatique ; sinon publications dont la personne a accepté le retrait du média (vide : aucune encore).
    `owner_only` : la personne dépose dans le tiroir d'une autre, rien ne lui est montré ni retiré."""
    if not enabled() or needed <= 0:
        return
    ceiling = store.global_max_bytes()
    if ceiling is not None and await store.total_used_bytes(db) + needed > ceiling:
        logger.warning("cm : plafond global du magasin atteint, dépôt de %s octets refusé", needed)
        raise HTTPException(status.HTTP_507_INSUFFICIENT_STORAGE, {
            "code": "storage_unavailable",
            "message": "Capacité de stockage temporairement atteinte : réessayez plus tard."})
    quota = await store.quota_bytes(db, org_id, owner_id)
    if quota is None:
        return
    used = await store.used_bytes(db, org_id, owner_id)
    if used + needed <= quota:
        return
    if needed > quota:
        message = (f"Ce fichier fait {human_size(needed)}, plus que tout l'espace de stockage du propriétaire de ce "
                   f"tiroir ({human_size(quota)}) : réduisez-le." if owner_only else
                   f"Ce fichier fait {human_size(needed)}, plus que tout votre espace de stockage "
                   f"({human_size(quota)}) : réduisez-le ou demandez plus d'espace.")
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "code": "storage_full", "reason": "file_too_large", "needed_bytes": needed, "quota_bytes": quota,
            "free_bytes": max(0, quota - used), "message": message})
    if owner_only:
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "code": "storage_full", "reason": "owner_only", "needed_bytes": needed,
            "free_bytes": max(0, quota - used), "message": OWNER_ONLY_MESSAGE})
    missing = used + needed - quota
    if await eligible_bytes(db, org_id, owner_id) >= missing:
        candidates, freed = await rotation_plan(db, org_id, owner_id, missing)
        if freed >= missing:
            if consent is not None and not {c["post_id"] for c in candidates} <= set(consent):
                raise _rotation_required(needed, max(0, quota - used), freed, candidates)
            async with session_factory() as s:
                await rotate(s, org_id, owner_id, missing, only=consent)
            used = await store.used_bytes(db, org_id, owner_id)
            if used + needed <= quota:
                return
            if consent is not None:
                missing = used + needed - quota
                candidates, freed = await rotation_plan(db, org_id, owner_id, missing)
                if freed >= missing:
                    raise _rotation_required(needed, max(0, quota - used), freed, candidates)
    raise HTTPException(status.HTTP_409_CONFLICT, {
        "code": "storage_full", "reason": "scheduled", "needed_bytes": needed, "free_bytes": max(0, quota - used),
        "message": STORAGE_FULL_MESSAGE})


def _rotation_required(needed: int, free: int, freed: int, candidates: list[dict]) -> HTTPException:
    """409 rotation_required : les CANDIDATES_SHOWN premières publications du plan à montrer, et tous les
    identifiants du plan (`candidate_ids`) que le client renvoie en `confirm_rotation` une fois l'accord donné."""
    return HTTPException(status.HTTP_409_CONFLICT, {
        "code": "rotation_required", "needed_bytes": needed, "free_bytes": free, "freed_bytes": freed,
        "candidates": candidates[:CANDIDATES_SHOWN], "candidates_count": len(candidates),
        "candidate_ids": [c["post_id"] for c in candidates],
        "message": f"Stockage Chapote plein : ce fichier fait {human_size(needed)}, il reste "
                   f"{human_size(free)}. Confirmez la suppression du média de {len(candidates)} "
                   "publication(s) déjà publiée(s) pour faire de la place."})


# --------------------------------------------------------------------------
# Ménage
# --------------------------------------------------------------------------

async def clean_orphans(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Objets dont la ligne n'a plus de publication depuis 24 h (publication supprimée, envoi abandonné), par lots
    commités jusqu'à épuisement ; au-delà de ORPHAN_BUDGET, la suite attend le passage suivant."""
    now = now or utcnow()
    deadline = time_monotonic() + ORPHAN_BUDGET.total_seconds()
    done, after = 0, 0
    while True:
        objs = (await db.execute(select(CmMediaObject).where(
            CmMediaObject.post_id.is_(None), CmMediaObject.deleted_at.is_(None), CmMediaObject.id > after,
            CmMediaObject.created_at < now - ORPHAN_AGE).order_by(CmMediaObject.id)
            .limit(ORPHAN_BATCH))).scalars().all()
        for obj in objs:
            await store.delete_object(db, obj, reason=REASON_ORPHAN, kind=KIND_ORPHAN_CLEANUP)
        after = objs[-1].id if objs else after
        await db.commit()
        done += len(objs)
        if len(objs) < ORPHAN_BATCH or time_monotonic() > deadline:
            return done


async def apply_retention(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Médias retirés des publications publiées et éligibles à la rotation dont la dernière publication dépasse la
    conservation choisie par leur tiroir, par lots commités ; au-delà de ORPHAN_BUDGET, la suite attend le passage suivant. Rend
    le nombre de publications touchées."""
    now = now or utcnow()
    deadline = time_monotonic() + ORPHAN_BUDGET.total_seconds()
    drawers = (await db.execute(select(CmMediaStorage.organization_id, CmMediaStorage.owner_user_id,
                                       CmMediaStorage.retention_days)
                                .where(CmMediaStorage.retention_days.is_not(None))
                                .order_by(CmMediaStorage.id))).all()
    done = 0
    for org_id, owner_id, days in drawers:
        margin = timedelta(days=days)
        while True:
            ids = list((await db.execute(_eligible(org_id, owner_id, now, margin, published=True)
                                         .with_only_columns(CmPost.id)
                                         .limit(ORPHAN_BATCH))).scalars())
            removed = 0
            for pid in ids:
                post = await _locked_eligible(db, org_id, owner_id, now, pid, margin, published=True)
                if post is None:
                    continue
                await _rotate_post(db, post, now, REASON_RETENTION)
                await db.commit()
                removed += 1
            done += removed
            if time_monotonic() > deadline:
                return done
            if len(ids) < ORPHAN_BATCH or not removed:
                break
    return done


async def _settings_row(db: AsyncSession) -> CmMediaSettings:
    row = await db.get(CmMediaSettings, SETTINGS_ROW_ID)
    if row is None:
        await db.execute(pg_insert(CmMediaSettings).values(id=SETTINGS_ROW_ID, updated_at=utcnow())
                         .on_conflict_do_nothing(index_elements=["id"]))
        await db.commit()
        row = await db.get(CmMediaSettings, SETTINGS_ROW_ID)
    return row


async def _claim_settings(db: AsyncSession, cond, **values) -> bool:
    """Écrit sur la ligne des réglages si `cond` tient encore : une seule tâche gagne quand deux passages se
    croisent. La date du dernier réglage de l'admin ne bouge pas."""
    res = await db.execute(update(CmMediaSettings).where(CmMediaSettings.id == SETTINGS_ROW_ID, cond)
                           .values(**values, updated_at=CmMediaSettings.updated_at)
                           .execution_options(synchronize_session=False))
    await db.commit()
    return bool(res.rowcount)


async def check_bucket(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Une fois par jour : objets du bucket de plus de 24 h sans ligne vivante au registre, effacés."""
    now = now or utcnow()
    row = await _settings_row(db)
    last = row.bucket_checked_at
    if last is not None and now - last < BUCKET_CHECK_EVERY:
        return 0
    cond = CmMediaSettings.bucket_checked_at.is_(None) if last is None else CmMediaSettings.bucket_checked_at == last
    if not await _claim_settings(db, cond, bucket_checked_at=now):
        return 0
    backend = store.backend()
    listed = await asyncio.to_thread(lambda: list(backend.list_objects(store.KEY_PREFIX + "/")))
    removed = 0
    for i in range(0, len(listed), LIST_CHUNK):
        chunk = [x for x in listed[i:i + LIST_CHUNK] if x[2] < now - ORPHAN_AGE]
        if not chunk:
            continue
        live = set((await db.execute(select(CmMediaObject.key).where(
            CmMediaObject.key.in_([k for k, _, _ in chunk]), CmMediaObject.deleted_at.is_(None)))).scalars())
        for key, size, _ in chunk:
            if key in live:
                continue
            try:
                await asyncio.to_thread(backend.delete, key)
            except Exception as e:  # noqa: BLE001 — réessayé au contrôle suivant
                logger.warning("cm : objet sans ligne de registre pas retiré (%s)", type(e).__name__)
                continue
            removed += 1
            logger.info("cm : objet sans ligne de registre retiré du magasin (%s octets)", size)
    await db.rollback()
    return removed


def _months_before(now: datetime, months: int) -> date:
    """Même jour de Paris `months` mois plus tôt (le dernier du mois s'il est plus court)."""
    today = now.replace(tzinfo=timezone.utc).astimezone(PARIS).date()
    y, m = divmod(today.year * 12 + today.month - 1 - months, 12)
    return date(y, m + 1, min(today.day, calendar.monthrange(y, m + 1)[1]))


def journal_cutoff(now: datetime) -> tuple[date, datetime]:
    """Premier jour de Paris gardé en détail (24 mois plus tôt) et son minuit en UTC sans fuseau : le journal résumé
    ne coupe jamais un jour en deux."""
    first = _months_before(now, JOURNAL_DETAIL_MONTHS)
    return first, datetime.combine(first, time(0), PARIS).astimezone(timezone.utc).replace(tzinfo=None)


def daily_cutoff(now: datetime) -> date:
    """Premier jour de Paris dont les totaux sont gardés (5 ans plus tôt)."""
    return _months_before(now, DAILY_KEEP_MONTHS)


async def _carry_over(db: AsyncSession, first: date) -> int:
    """Totaux antérieurs à `first` supprimés, leur somme reprise par tiroir au jour `first` (un report déjà fait
    y est repris aussi). Rend le nombre de totaux supprimés, reports non comptés. Dans une transaction."""
    old = (CmMediaDaily.day < first,)
    groups = (await db.execute(select(CmMediaDaily.organization_id, CmMediaDaily.owner_user_id,
                                      func.sum(CmMediaDaily.bytes), func.sum(CmMediaDaily.events_count),
                                      func.count().filter(CmMediaDaily.kind != KIND_CARRY_OVER)).where(*old)
                               .group_by(CmMediaDaily.organization_id, CmMediaDaily.owner_user_id))).all()
    if not groups:
        return 0
    await db.execute(delete(CmMediaDaily).where(*old))
    removed = 0
    for org, owner, size, events, rows in groups:
        await _merge_daily(db, {"day": first, "organization_id": org, "owner_user_id": owner, "user_id": None,
                                "media_type": "other", "kind": KIND_CARRY_OVER}, int(size), int(events))
        removed += int(rows)
    await db.commit()
    return removed


async def _merge_daily(db: AsyncSession, key: dict, size: int, count: int) -> None:
    """Ajoute un total au jour existant de même clé et de même sens (ajout ou retrait), sinon crée la ligne."""
    same = [getattr(CmMediaDaily, k).is_not_distinct_from(v) for k, v in key.items()]
    res = await db.execute(update(CmMediaDaily).where(*same, (CmMediaDaily.bytes >= 0) == (size >= 0))
                           .values(bytes=CmMediaDaily.bytes + size, events_count=CmMediaDaily.events_count + count)
                           .execution_options(synchronize_session=False))
    if not res.rowcount:
        db.add(CmMediaDaily(**key, bytes=size, events_count=count))


async def compact_journal(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Une fois par jour : journal antérieur à `journal_cutoff` résumé par jour puis supprimé. Rend le nombre de
    lignes résumées."""
    now = now or utcnow()
    row = await _settings_row(db)
    last = row.journal_compacted_at
    if last is not None and now - last < BUCKET_CHECK_EVERY:
        return 0
    cond = CmMediaSettings.journal_compacted_at.is_(None) if last is None \
        else CmMediaSettings.journal_compacted_at == last
    if not await _claim_settings(db, cond, journal_compacted_at=now):
        return 0
    _, cutoff = journal_cutoff(now)
    day = cast(func.timezone(PARIS.key, func.timezone("UTC", CmMediaEvent.created_at)), Date).label("day")
    positive = (CmMediaEvent.bytes >= 0).label("positive")
    done = 0
    for _ in range(JOURNAL_MAX_BATCHES):
        ids = list((await db.execute(select(CmMediaEvent.id).where(CmMediaEvent.created_at < cutoff)
                                     .order_by(CmMediaEvent.id).limit(JOURNAL_BATCH))).scalars())
        if not ids:
            break
        groups = (await db.execute(
            select(day, CmMediaEvent.organization_id, CmMediaEvent.owner_user_id, CmMediaEvent.user_id,
                   CmMediaEvent.media_type, CmMediaEvent.kind, positive, func.sum(CmMediaEvent.bytes), func.count())
            .where(CmMediaEvent.id.in_(ids))
            .group_by(day, CmMediaEvent.organization_id, CmMediaEvent.owner_user_id, CmMediaEvent.user_id,
                      CmMediaEvent.media_type, CmMediaEvent.kind, positive))).all()
        for d, org, owner, user_id, media, kind, _pos, size, count in groups:
            await _merge_daily(db, {"day": d, "organization_id": org, "owner_user_id": owner, "user_id": user_id,
                                    "media_type": media, "kind": kind}, int(size), int(count))
        await db.execute(delete(CmMediaEvent).where(CmMediaEvent.id.in_(ids)))
        await db.commit()
        done += len(ids)
    if done:
        logger.info("cm : %s lignes du journal des médias résumées par jour", done)
    carried = await _carry_over(db, daily_cutoff(now))
    if carried:
        logger.info("cm : %s totaux par jour de plus de 5 ans repris dans le report des tiroirs", carried)
    return done


# --------------------------------------------------------------------------
# États et alertes
# --------------------------------------------------------------------------

async def _drawers(db: AsyncSession) -> list[tuple[Optional[int], Optional[int]]]:
    """Tiroirs qui ont des objets dans le magasin, ou un état ou une alerte à remettre à zéro."""
    out = {(o, u) for o, u in (await db.execute(select(
        CmMediaObject.organization_id, CmMediaObject.owner_user_id).where(
        CmMediaObject.deleted_at.is_(None)).distinct())).all()}
    out |= {(o, u) for o, u in (await db.execute(select(
        CmMediaStorage.organization_id, CmMediaStorage.owner_user_id).where(
        or_(CmMediaStorage.state != STATE_OK, CmMediaStorage.alerted_state.is_not(None))))).all()}
    # Tiroir anonyme (compte supprimé) : ni quota, ni état, ni alerte.
    return sorted((d for d in out if d[0] or d[1]), key=lambda d: (d[0] or 0, d[1] or 0))


async def _storage_row(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int]) -> CmMediaStorage:
    row = (await db.execute(select(CmMediaStorage).where(
        _of_drawer(CmMediaStorage, org_id, owner_id)))).scalar_one_or_none()
    if row is None:
        o, u = _drawer(org_id, owner_id)
        row = CmMediaStorage(organization_id=o, owner_user_id=u, state=STATE_OK)
        db.add(row)
    return row


def lowers(old: Optional[int], new: Optional[int]) -> bool:
    """Le quota effectif baisse (None = sans limite)."""
    return new is not None and (old is None or new < old)


async def restart_notice(db: AsyncSession, user_id: Optional[int], now: Optional[datetime] = None) -> int:
    """Quota baissé : préavis de la rotation passive repris à zéro pour les tiroirs pleins qui le suivent, et alerte
    « plein » renvoyée au passage suivant avec la nouvelle date. Tiroirs d'une personne (`user_id` : le sien et ceux
    des équipes dont elle est propriétaire), sinon ceux qui suivent le quota par défaut (personne sans exception).
    À commiter par l'appelant ; rend le nombre de tiroirs touchés."""
    now = now or utcnow()
    if user_id is not None:
        teams = select(Organization.id).where(Organization.owner_user_id == user_id)
        cond = or_(CmMediaStorage.owner_user_id == user_id, CmMediaStorage.organization_id.in_(teams))
    else:
        exceptions = select(CmMediaUserQuota.user_id)
        teams = select(Organization.id).where(or_(Organization.owner_user_id.is_(None),
                                                  Organization.owner_user_id.not_in(exceptions)))
        cond = or_(and_(CmMediaStorage.owner_user_id.is_not(None), CmMediaStorage.owner_user_id.not_in(exceptions)),
                   CmMediaStorage.organization_id.in_(teams))
    res = await db.execute(update(CmMediaStorage).where(CmMediaStorage.state == STATE_FULL, cond)
                           .values(state_changed_at=now, alerted_state=None)
                           .execution_options(synchronize_session=False))
    return res.rowcount or 0


def overdue_since(row: CmMediaStorage, now: datetime) -> bool:
    """Tiroir plein depuis le préavis : sa rotation passive peut commencer."""
    return row.state == STATE_FULL and row.state_changed_at is not None and row.state_changed_at <= now - FULL_NOTICE


async def refresh_drawer(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int],
                         now: Optional[datetime] = None) -> str:
    """État et alerte du tiroir (à son passage à 90 % puis au quota) ; au-delà de son quota (quota baissé), rotation
    seulement une fois l'état plein tenu pendant le préavis, que l'alerte « plein » annonce."""
    now = now or utcnow()
    quota = await store.quota_bytes(db, org_id, owner_id)
    used = await store.used_bytes(db, org_id, owner_id)
    row = await _storage_row(db, org_id, owner_id)
    if quota and used > quota and overdue_since(row, now):
        await rotate(db, org_id, owner_id, used - quota, now)
        used = await store.used_bytes(db, org_id, owner_id)
        row = await _storage_row(db, org_id, owner_id)
    state = state_of(used, quota)
    if row.state != state or row.state_changed_at is None:
        row.state, row.state_changed_at = state, now
    if state != STATE_OK:
        if row.alerted_state != state:
            row.alerted_state, row.alerted_at = state, now
            await db.flush()
            await cm_events.emit(db, f"storage.media.{state}", drawer=_drawer(org_id, owner_id),
                                 data={"state": state, "used_bytes": used, "quota_bytes": quota,
                                       "rotation_after": _rotation_after(row, used, quota)},
                                 dedup=f"media:{row.id}:{state}:{int(now.timestamp())}")
    elif row.alerted_state is not None:
        row.alerted_state = None
    await db.commit()
    return state


def _rotation_after(row: CmMediaStorage, used: int, quota: Optional[int]) -> Optional[str]:
    """Début de la rotation passive d'un tiroir au-delà de son quota ; None s'il ne le dépasse pas."""
    if not quota or used <= quota or row.state != STATE_FULL or row.state_changed_at is None:
        return None
    return (row.state_changed_at + FULL_NOTICE).isoformat() + "Z"


async def refresh_drawers(db: AsyncSession, now: Optional[datetime] = None) -> None:
    for org_id, owner_id in await _drawers(db):
        try:
            await refresh_drawer(db, org_id, owner_id, now)
        except Exception as e:  # noqa: BLE001 — les autres tiroirs passent quand même ; message SQL non loggé
            logger.error("cm : état du stockage d'un tiroir en échec (%s)", type(e).__name__)
            await db.rollback()


def _ceiling_mail(state: str, used: int, ceiling: int) -> tuple[str, str]:
    percent = round(100 * used / ceiling)
    if state == STATE_FULL:
        subject = "Magasin des médias de cm : plafond atteint"
        effect = ("Les nouveaux dépôts sont refusés (507 storage_unavailable) ; les publications déjà programmées "
                  "partent.")
    else:
        subject = f"Magasin des médias de cm : {percent} % du plafond"
        effect = "À 100 %, les nouveaux dépôts seront refusés ; les publications déjà programmées partiront."
    body = "\n".join([
        subject + ".", "",
        f"Utilisé : {human_size(used)} sur {human_size(ceiling)} ({percent} %).",
        effect,
        "Pour l'éviter : relever CM_MEDIA_GLOBAL_MAX_GB, ou baisser les quotas des tiroirs dans l'administration."])
    return subject, body


async def watch_ceiling(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """E-mail aux admins de cm au passage à 80 % puis à 100 % du plafond global ; rend le nombre d'e-mails."""
    ceiling = store.global_max_bytes()
    if ceiling is None:
        return 0
    now = now or utcnow()
    used = await store.total_used_bytes(db)
    state = STATE_FULL if used >= ceiling else STATE_ALMOST_FULL if used >= CEILING_WARN * ceiling else None
    row = await _settings_row(db)
    current = row.ceiling_alerted_state
    if state is None:
        if current is not None:
            await _claim_settings(db, CmMediaSettings.ceiling_alerted_state == current, ceiling_alerted_state=None)
        return 0
    if _RANK[state] <= _RANK.get(current, 0):
        return 0
    cond = CmMediaSettings.ceiling_alerted_state.is_(None) if current is None else \
        CmMediaSettings.ceiling_alerted_state == current
    if not await _claim_settings(db, cond, ceiling_alerted_state=state, ceiling_alerted_at=now):
        return 0
    emails = [u.email for u in await memberships.admins(db, "cm") if u.email]
    if not emails:
        logger.warning("cm : plafond du magasin à %s sans admin à prévenir", state)
    subject, body = _ceiling_mail(state, used, ceiling)
    for to in emails:
        await email_service.send_email([to], subject, body)
    return len(emails)


async def media_storage(db: AsyncSession) -> dict:
    """Espace total du magasin, pour le bilan d'audience de cm."""
    used, objects = (await db.execute(select(func.coalesce(func.sum(CmMediaObject.bytes), 0), func.count())
                                      .where(CmMediaObject.deleted_at.is_(None)))).one()
    return storage_summary(int(used), int(objects))


def storage_summary(used: int, objects: int) -> dict:
    ceiling = store.global_max_bytes()
    return {"used_bytes": used, "objects": objects, "ceiling_bytes": ceiling,
            "percent": round(100 * used / ceiling, 1) if ceiling else None}


async def housekeeping(db: AsyncSession, now: Optional[datetime] = None) -> None:
    """Passage horaire du ménage ; chaque étape à part, un échec n'empêche pas les suivantes."""
    if not enabled():
        return
    now = now or utcnow()
    for step in (clean_orphans, apply_retention, refresh_drawers, watch_ceiling, check_bucket, compact_journal):
        try:
            await step(db, now)
        except Exception as e:  # noqa: BLE001 — message SQL ou S3 non loggé
            logger.error("cm : ménage du magasin, %s en échec (%s)", step.__name__, type(e).__name__)
            await db.rollback()
