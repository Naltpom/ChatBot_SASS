"""Exécution de `clip.job.start` : un projet Clip Maker lancé depuis un lien, au nom de la personne de la règle.

Contrôles dans l'ordre, le premier qui refuse donne le résultat :
1. adresse jugée sans réseau (`safe_fetch.check_download_url`) : failed `url_refused:<raison>` ;
2. projet déjà créé par cette étape (référence `chain/<règle>/<exécution>/<chemin>` dans `job.chain.ref`) : ok avec
   ce projet, rien de relancé ;
3. plafonds par personne, sous `pg_advisory_xact_lock` : `CHAIN_JOBS_DAY_MAX` projets automatiques par jour de Paris,
   `UNREVIEWED_WEEK_MAX` projets sans relecture sur 7 jours glissants (skipped quota), puis `clip_jobs_month` du plan
   de la personne sur le mois civil de Paris (skipped plan_limit, cm_chain_limits). Une réservation immuable
   (`clip.job.reserved` dans cm_events, clé `clip_job:<référence>`) est posée et validée dans une session à part : une
   étape rejouée retrouve la sienne au lieu d'en poser une 2ᵉ ;
4. résolution DNS hors de toute transaction (`safe_fetch.resolve_public_ip`) : failed `url_refused:<raison>`,
   réservation retirée ;
5. `protocut.jobs.start` : projet de la personne, bloc `chain` (tiroir de la règle), `options.review` ; une erreur
   retire la réservation si aucun projet n'a été créé ; sorties `job.id` (empreinte entière), `job.key`, `job.url`,
   `review` ; objet produit `("clip_job", job.id)`.

L'essai fait les contrôles 1 et 3 en lecture seule : rien n'est réservé ni créé."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.cm_events import CmEvent
from src.protocut import jobs
from src.services import cm_bricks as b
from src.services import cm_chain_limits, cm_events, safe_fetch
from src.services.bricks.content_publish import step_ref

R = b.Reason
SUBJECT = "clip_job"
RESERVED = "clip.job.reserved"
CHAIN_JOBS_DAY_MAX = 10
UNREVIEWED_WEEK_MAX = 10
WEEK = timedelta(days=7)
LOCK_CLASS = 0x63436C70        # pg_advisory_xact_lock(classe, personne) : « cClp »
URL_MAX = 2000
PARIS = ZoneInfo("Europe/Paris")
DAY_FULL = f"{CHAIN_JOBS_DAY_MAX} projets Clip Maker lancés par vos automatisations aujourd'hui : de nouveau " \
           "possible demain."
WEEK_FULL = f"{UNREVIEWED_WEEK_MAX} projets sans relecture sur les 7 derniers jours : choisissez la relecture, ou " \
            "attendez quelques jours."
MONTH_FULL = "{} projets Clip Maker lancés par vos automatisations ce mois-ci : plafond de votre plan atteint, de " \
             "nouveau possible le mois prochain."
NO_STEP = "Lancement hors d'une exécution : rien ne retrouverait le projet si l'étape était rejouée."


def job_url(job_id: str) -> str:
    return f"{settings.CM_URL.rstrip('/')}/clip-maker/{job_id}"


def output_of(job: dict) -> dict:
    return {"job.id": jobs.subject_id(job["id"]), "job.key": job["id"], "job.url": job_url(job["id"]),
            "review": bool((job.get("options") or {}).get("review"))}


def _reviewed(params: dict) -> bool:
    return params.get("review", "with") != "without"


def _url(params: dict) -> str:
    return str(params.get("url") or "").strip()


def _url_refused(url: str) -> Optional[b.Outcome]:
    reason = safe_fetch.check_download_url(url) if len(url) <= URL_MAX else "url"
    return b.Outcome("failed", f"url_refused:{reason}", attempts=0) if reason else None


def _paris_midnight(now: datetime) -> datetime:
    local = now.replace(tzinfo=timezone.utc).astimezone(PARIS)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(timezone.utc).replace(tzinfo=None)


def _dedup(ref: str) -> str:
    return f"clip_job:{ref}"


async def _count(db, user_id: int, since: datetime, unreviewed: bool = False) -> int:
    q = select(func.count()).select_from(CmEvent).where(
        CmEvent.key == RESERVED, CmEvent.organization_id.is_(None), CmEvent.owner_user_id == user_id,
        CmEvent.occurred_at >= since)
    if unreviewed:
        q = q.where(CmEvent.data["review"].as_string() == "false")
    return (await db.execute(q)).scalar_one()


async def _over(db, user_id: int, reviewed: bool) -> Optional[b.Outcome]:
    now = utcnow()
    if await _count(db, user_id, _paris_midnight(now)) >= CHAIN_JOBS_DAY_MAX:
        return b.Outcome("skipped", R.QUOTA, {"message": DAY_FULL}, attempts=0)
    if not reviewed and await _count(db, user_id, now - WEEK, unreviewed=True) >= UNREVIEWED_WEEK_MAX:
        return b.Outcome("skipped", R.QUOTA, {"message": WEEK_FULL}, attempts=0)
    limit = await cm_chain_limits.clip_jobs_limit(db, user_id)
    if limit is not None:
        return b.Outcome("skipped", R.PLAN_LIMIT, {"message": MONTH_FULL.format(limit)}, attempts=0)
    return None


async def _lock(db, user_id: int) -> None:
    await db.execute(select(func.pg_advisory_xact_lock(LOCK_CLASS, user_id)))


async def _reserve(ctx: b.RunContext, ref: str, reviewed: bool) -> Optional[b.Outcome]:
    """Réservation de l'étape relue, sinon plafonds puis réservation posée, sous le verrou de la personne ; refus
    rendu, None si l'étape peut créer son projet."""
    user_id = ctx.owner.id
    async with AsyncSessionLocal() as db:
        await _lock(db, user_id)
        held = (await db.execute(select(CmEvent.id).where(CmEvent.dedup == _dedup(ref)))).first()
        if held is None:
            refused = await _over(db, user_id, reviewed)
            if refused is not None:
                await db.commit()
                return refused
            await cm_events.emit(db, RESERVED, drawer=(None, user_id), dedup=_dedup(ref),
                                 data={"rule_id": ctx.rule_id, "run_id": ctx.run_id, "ref": ref, "review": reviewed})
        await db.commit()
    return None


async def _withdraw(user_id: int, ref: str) -> None:
    async with AsyncSessionLocal() as db:
        await _lock(db, user_id)
        await cm_events.withdraw(db, _dedup(ref))
        await db.commit()


def _resolve_refusal(e: safe_fetch.FetchError) -> str:
    return f"url_refused:{e.reason if e.reason != 'error' else 'url'}"


def _options(params: dict, reviewed: bool) -> dict:
    opts = jobs.defaults()
    opts["review"] = reviewed
    opts["clips"] = int(params.get("clips") or 0)
    if params.get("instructions"):
        opts["instructions"] = str(params["instructions"])
    return opts


async def run(ctx: b.RunContext, params: dict) -> b.Outcome:
    url = _url(params)
    refused = _url_refused(url)
    if refused:
        return refused
    ref = step_ref(ctx)
    if ref is None:
        return b.Outcome("failed", R.INVALID, {"message": NO_STEP}, attempts=0)
    found = jobs.find_by_ref(ctx.owner.id, ref)
    if found:
        return b.Outcome("ok", None, output_of(found), produced=((SUBJECT, jobs.subject_id(found["id"])),),
                         attempts=0)
    reviewed = _reviewed(params)
    refused = await _reserve(ctx, ref, reviewed)
    if refused:
        return refused
    try:
        await safe_fetch.resolve_public_ip(url)
    except safe_fetch.FetchError as e:
        await _withdraw(ctx.owner.id, ref)
        return b.Outcome("failed", _resolve_refusal(e))
    # Tiroir de la règle tel que l'API l'émet pour la personne : null (le sien) ou -P (celui de la personne P).
    chain = {"rule_id": ctx.rule_id, "run_id": ctx.run_id, "org_id": ctx.tenant.space_id, "ref": ref}
    try:
        job = await jobs.start(ctx.db, {"kind": "url", "url": url}, _options(params, reviewed), ctx.owner.id,
                               chain=chain)
    except Exception:
        if jobs.find_by_ref(ctx.owner.id, ref) is None:
            await _withdraw(ctx.owner.id, ref)
        raise
    return b.Outcome("ok", None, output_of(job), produced=((SUBJECT, jobs.subject_id(job["id"])),))


async def dry_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    refused = _url_refused(_url(params))
    if refused:
        return refused
    reviewed = _reviewed(params)
    refused = await _over(ctx.db, ctx.owner.id, reviewed)
    return refused or b.Outcome("ok", None, {"review": reviewed})
