"""Briques de Clip Maker (fournisseur `clip`, fonctionnalité `app_clip`) : lancer un projet depuis un lien
(`_clip_start`), attendre ses clips (`_clip_wait`), programmer un clip (`_clip_schedule`), et les déclencheurs
`clip.job.review|done|blocked` lus dans `cm_events` (`Outbox`, événements écrits par `protocut.notify`). Contrat :
docs/CM_CHAIN_CLIP.md.

Les déclencheurs ne lisent que l'événement (sujet `clip_job`, `data`) et, pour le filtre d'origine, le projet : un
événement d'un projet lancé par la règle R ne redéclenche pas R (objet produit `("clip_job", job.id)`)."""
from __future__ import annotations

from typing import Optional

from src.protocut import jobs, store
from src.services import cm_bricks as b
from src.services.bricks import _clip_schedule as schedule
from src.services.bricks import _clip_start as start
from src.services.bricks import _clip_wait as wait

FEATURE = "app_clip"
# Estimation du coût de Claude d'un projet (sélection, montage, relecture) : affichée, jamais facturée ici.
CLAUDE_EUR_PER_JOB = 1.0
ORIGINS = {"any": ("Tous les projets", "All projects"),
           "automation": ("Lancés par une automatisation", "Started by an automation"),
           "manual": ("Lancés à la main", "Started by hand")}
JOB_OUTPUTS = {"job.id": "clip_job", "job.key": "text", "job.title": "text", "job.url": "url", "count": "integer"}

b.action(
    "clip.job.start", version=1, provider="clip", feature=FEATURE,
    label="Lancer Clip Maker", label_en="Start Clip Maker",
    summary="lancer Clip Maker sur {url}", summary_en="start Clip Maker on {url}",
    params={"type": "object", "required": ["url"], "properties": {
        "url": {"type": "string", "maxLength": start.URL_MAX, "title": "Lien de la vidéo", "title_en": "Video link"},
        "review": {"type": "string", "enum": ["with", "without"], "default": "with",
                   "title": "Relecture", "title_en": "Review",
                   "x-labels": ["Je valide les moments avant le rendu", "Sans relecture"],
                   "x-labels_en": ["I approve the moments before rendering", "No review"]},
        "clips": {"type": "integer", "minimum": 0, "maximum": 15, "default": 0,
                  "title": "Nombre de clips (0 = auto)", "title_en": "Number of clips (0 = auto)"},
        "instructions": {"type": "string", "maxLength": 1000, "title": "Consignes", "title_en": "Instructions"}}},
    outputs={"job.id": "clip_job", "job.key": "text", "job.url": "url", "review": "bool"},
    effect="external", cost=b.Cost({"clip_job": 1, "claude_eur": CLAUDE_EUR_PER_JOB}),
    run=start.run, dry_run=start.dry_run,
)

b.action(
    "clip.job.wait", version=1, provider="clip", feature=FEATURE,
    label="Attendre les clips prêts", label_en="Wait for the clips",
    summary="attendre les clips de {job} ({minutes} min au plus)",
    summary_en="wait for the clips of {job} ({minutes} min at most)",
    params={"type": "object", "required": ["job"], "properties": {
        "job": {"type": "integer", "x-var": "clip_job", "title": "Projet", "title_en": "Project"},
        "minutes": {"type": "integer", "minimum": wait.MINUTES_MIN, "maximum": wait.MINUTES_MAX,
                    "default": wait.MINUTES_DEFAULT, "title": "Délai (minutes)", "title_en": "Timeout (minutes)"}}},
    outputs={"job.id": "clip_job", "job.key": "text", "clips": "json", "count": "integer"},
    run=wait.run, dry_run=wait.dry_run,
)

b.action(
    "clip.clip.schedule", version=1, provider="clip", feature=FEATURE,
    label="Programmer le clip", label_en="Schedule the clip",
    summary="programmer {clip} sur {accounts}", summary_en="schedule {clip} on {accounts}",
    params={"type": "object", "required": ["clip", "accounts"], "properties": {
        "clip": {"type": "object", "title": "Clip", "title_en": "Clip"},
        "accounts": {"type": "array", "items": {"type": "string"}, "x-source": "accounts",
                     "title": "Comptes (TikTok en brouillon)", "title_en": "Accounts (TikTok as a draft)"},
        "per_day": {"type": "integer", "minimum": 1, "maximum": 24, "default": schedule.PER_DAY_DEFAULT,
                    "title": "Clips par jour", "title_en": "Clips per day"},
        "from": {"type": "string", "maxLength": 5, "default": schedule.FROM_DEFAULT,
                 "title": "De (HH:MM, heure de Paris)", "title_en": "From (HH:MM, Paris time)"},
        "to": {"type": "string", "maxLength": 5, "default": schedule.TO_DEFAULT,
               "title": "À (HH:MM, heure de Paris)", "title_en": "To (HH:MM, Paris time)"},
        "caption": {"type": "string", "maxLength": schedule.CAPTION_MAX,
                    "title": "Légende (vide : textes du clip)", "title_en": "Caption (empty: the clip's texts)"}}},
    outputs={"clip.key": "text", "post.id": "post", "post.ref": "text", "state": "text",
             "scheduled_at": "datetime"},
    effect="publish", cost=b.Cost({"ig_publish": 1, "youtube_upload": 1}),
    run=schedule.run, dry_run=schedule.dry_run, validate=schedule.validate,
)


def _origin_param() -> dict:
    return {"type": "string", "enum": list(ORIGINS), "default": "any", "title": "Projets", "title_en": "Projects",
            "x-labels": [fr for fr, _ in ORIGINS.values()], "x-labels_en": [en for _, en in ORIGINS.values()]}


def _job_of(event: b.Emitted) -> Optional[dict]:
    job_id = event.data.get("job_id")
    try:
        return store.read_job(str(job_id)) if job_id else None
    except KeyError:
        return None


def _subject_ok(event: b.Emitted) -> bool:
    job_id = event.data.get("job_id")
    return bool(job_id) and event.subject == (start.SUBJECT, jobs.subject_id(str(job_id)))


async def _matches(ctx: b.RunContext, params: dict, event: b.Emitted) -> bool:
    if not b.in_drawer(ctx.tenant, event) or not _subject_ok(event):
        return False
    if params.get("min_count") and int(event.data.get("count") or 0) < params["min_count"]:
        return False
    origin = params.get("origin") or "any"
    if origin == "any":
        return True
    job = _job_of(event)
    return job is not None and bool(job.get("chain")) == (origin == "automation")


def _vars(event: b.Emitted) -> dict:
    job_id = str(event.data.get("job_id") or "")
    return {"job.id": event.subject[1] if event.subject else None, "job.key": job_id,
            "job.title": event.data.get("title"), "job.url": start.job_url(job_id) if job_id else None,
            "count": event.data.get("count")}


async def _review_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    return _vars(event)


async def _done_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    return {**_vars(event), "clips": list(event.data.get("clips") or [])}


async def _blocked_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    return {**_vars(event), "job.error": event.data.get("error")}


def _trigger(key: str, label: tuple[str, str], summary: tuple[str, str], outputs: dict, run, extra: dict) -> b.Brick:
    return b.trigger(key, version=1, provider="clip", feature=FEATURE, label=label[0], label_en=label[1],
                     summary=summary[0], summary_en=summary[1], source=b.Outbox(),
                     params={"type": "object", "properties": {"origin": _origin_param(), **extra}},
                     outputs=outputs, evaluate=_matches, run=run)


_trigger("clip.job.review", ("Moments à valider", "Moments to approve"),
         ("quand un projet Clip Maker attend la validation de ses moments",
          "when a Clip Maker project waits for its moments to be approved"),
         dict(JOB_OUTPUTS), _review_vars, {})
_trigger("clip.job.done", ("Clips prêts", "Clips ready"),
         ("quand les clips d'un projet Clip Maker sont prêts", "when the clips of a Clip Maker project are ready"),
         {**JOB_OUTPUTS, "clips": "json"}, _done_vars,
         {"min_count": {"type": "integer", "minimum": 0, "maximum": 15, "title": "Au moins N clips",
                        "title_en": "At least N clips"}})
_trigger("clip.job.blocked", ("Projet Clip Maker bloqué", "Clip Maker project blocked"),
         ("quand un projet Clip Maker est bloqué", "when a Clip Maker project is blocked"),
         {**JOB_OUTPUTS, "job.error": "text"}, _blocked_vars, {})
