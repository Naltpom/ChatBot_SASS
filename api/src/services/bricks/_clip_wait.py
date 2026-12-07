"""Exécution de `clip.job.wait` : attend que le projet Clip Maker `job` (empreinte entière, sortie `job.id` de
`clip.job.start`) ait ses clips, en relisant `job.json` toutes les `POLL`.

- Projet d'une autre personne : skipped not_found ; projet introuvable au premier passage : skipped not_found, disparu
  pendant l'attente : skipped removed.
- En file, en cours, interrompu (repris tout seul) ou à valider : waiting, prochaine lecture à `POLL` au plus tard.
- Terminé : ok, sorties `clips` (clips rendus seulement : `{job_id, clip_id, title, score, duration}`) et `count`.
- En erreur : failed `clip_blocked:<message>` tout de suite, sans attendre le délai.
- Délai (`minutes`) écoulé : skipped timeout et une notification « chain » à la personne de la règle (une seule par
  exécution : `ref chain:<règle>:clip_timeout:<exécution>`).

L'essai lit le projet tel qu'il est, sans attendre ni prévenir."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from src.core.time import utcnow
from src.i18n import tr, trf
from src.models.cm_chain import CmChainRule
from src.protocut import jobs, store
from src.services import cm_bricks as b
from src.services import cm_push
from src.services.bricks.chain import NOTIFY_TITLE
from src.services.cm_chain_vars import iso, parse_iso

R = b.Reason
POLL = timedelta(seconds=60)
MINUTES_DEFAULT, MINUTES_MIN, MINUTES_MAX = 360, 10, 10_080
MESSAGE_MAX = 300
WAITING = ("queued", "running", "interrupted", "review")
TIMEOUT_TEXT = "Les clips du projet Clip Maker n'étaient pas prêts dans le délai : l'automatisation s'est arrêtée."


def _find(ctx: b.RunContext, subject: object, key: object = None) -> Optional[dict]:
    """Projet de l'empreinte `subject` : relu par son id texte `key` gardé au premier passage, sinon cherché parmi
    les projets de la personne."""
    if not isinstance(subject, int) or isinstance(subject, bool):
        return None
    if isinstance(key, str) and jobs.subject_id(key) == subject:
        return store.read_job(key)
    return next((j for j in store.list_jobs(ctx.owner.id) if jobs.subject_id(j["id"]) == subject), None)


def clips_of(job: dict) -> list[dict]:
    return [{"job_id": job["id"], "clip_id": c.get("id"), "title": c.get("title"), "score": c.get("score"),
             "duration": round(float(c.get("end") or 0) - float(c.get("start") or 0), 1)}
            for c in job.get("clips") or [] if c.get("status") == "done"]


def _done(job: dict) -> b.Outcome:
    clips = clips_of(job)
    return b.Outcome("ok", None, {"job.id": jobs.subject_id(job["id"]), "job.key": job["id"], "clips": clips,
                                  "count": len(clips)}, attempts=0)


def _blocked(job: dict) -> b.Outcome:
    message = str(job.get("error") or job.get("message") or "erreur")[:MESSAGE_MAX]
    return b.Outcome("failed", f"{R.CLIP_BLOCKED}:{message}", {"job.key": job["id"], "message": message},
                     attempts=0)


def _minutes(params: dict) -> int:
    return min(max(int(params.get("minutes") or MINUTES_DEFAULT), MINUTES_MIN), MINUTES_MAX)


async def _notify_timeout(ctx: b.RunContext) -> None:
    if ctx.rule_id is None or ctx.run_id is None:
        return
    rule = await ctx.db.get(CmChainRule, ctx.rule_id)
    name = rule.title if rule else ""
    await cm_push.notify_person(
        ctx.db, ctx.owner.id, "chain", title=lambda lg: trf(NOTIFY_TITLE, lg, name),
        body=lambda lg: tr(TIMEOUT_TEXT, lg), data={"rule_id": ctx.rule_id, "run_id": ctx.run_id},
        link=f"/chain/{ctx.rule_id}", ref=f"chain:{ctx.rule_id}:clip_timeout:{ctx.run_id}",
        group=f"chain:{ctx.rule_id}")


def _state(job: Optional[dict], ctx: b.RunContext, seen: bool) -> Optional[b.Outcome]:
    """Refus ou fin lus dans le projet, None s'il faut encore attendre."""
    if job is None:
        return b.Outcome("skipped", R.REMOVED if seen else R.NOT_FOUND, attempts=0)
    if job.get("owner_user_id") != ctx.owner.id:
        return b.Outcome("skipped", R.NOT_FOUND, attempts=0)
    if job["status"] == "done":
        return _done(job)
    if job["status"] == "error":
        return _blocked(job)
    if job["status"] not in WAITING:
        return b.Outcome("failed", f"{R.CLIP_BLOCKED}:{job['status']}", {"job.key": job["id"]}, attempts=0)
    return None


async def run(ctx: b.RunContext, params: dict) -> b.Outcome:
    again = ctx.again or {}
    now = utcnow()
    deadline: datetime = parse_iso(again["deadline"]) if again.get("deadline") else now + timedelta(
        minutes=_minutes(params))
    job = _find(ctx, params.get("job"), again.get("key"))
    ended = _state(job, ctx, seen=bool(again))
    if ended is not None:
        return ended
    if now >= deadline:
        await _notify_timeout(ctx)
        return b.Outcome("skipped", R.TIMEOUT, {"job.key": job["id"], "status": job["status"]}, attempts=0)
    return b.Outcome("waiting", None, {"until": iso(min(now + POLL, deadline)), "job.key": job["id"],
                                       "status": job["status"]},
                     again={"deadline": iso(deadline), "key": job["id"]}, attempts=0)


async def dry_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    job = _find(ctx, params.get("job"))
    ended = _state(job, ctx, seen=False)
    if ended is not None:
        return ended
    return _done(job)
