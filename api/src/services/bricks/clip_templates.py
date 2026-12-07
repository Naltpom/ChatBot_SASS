"""Modèle d'automatisation de Clip Maker : un lien de vidéo reçu par le webhook signé devient des clips programmés.

Les comptes sont à choisir : aucun compte proposé ne peut savoir où la personne publie ses clips. La relecture des
moments reste demandée, et TikTok part en brouillon (`clip.clip.schedule`)."""
from __future__ import annotations

from src.services import cm_bricks as b

b.template(
    "clip.clipper", provider="clip", jobs=("clipper",),
    title="Lien reçu → clips programmés", title_en="Link received → scheduled clips",
    description="Quand une autre application appelle le webhook signé avec le lien d'une vidéo, lancer Clip Maker, "
                "attendre que je valide les moments et que les clips soient prêts (6 h au plus), puis programmer "
                "chaque clip sur les comptes choisis aux prochains créneaux de clips libres, TikTok en brouillon.",
    description_en="When another app calls the signed webhook with a video link, start Clip Maker, wait for me to "
                   "approve the moments and for the clips to be ready (6 h at most), then schedule each clip on the "
                   "chosen accounts at the next free clip slots, TikTok as a draft.",
    gain="Une vidéo longue devient des clips au planning sans rien télécharger ni découper.",
    gain_en="A long video becomes clips in the planner without downloading or cutting anything.",
    definition={
        "trigger": {"key": "chain.hook.received", "version": 1, "params": {"url_vars": ["video_url"]}},
        "steps": [
            {"key": "clip.job.start", "version": 1, "params": {"url": "{{hook.video_url}}", "review": "with"}},
            {"key": "clip.job.wait", "version": 1, "params": {"job": "{{steps.1.job.id}}", "minutes": 360}},
            {"key": "chain.flow.for_each", "version": 1, "params": {"items": "{{steps.2.clips}}"}, "steps": [
                {"key": "clip.clip.schedule", "version": 1, "params": {
                    "clip": "{{steps.3.item}}", "accounts": b.to_fill(), "per_day": 3, "from": "09:00",
                    "to": "21:00"}},
            ]},
        ],
    },
)
