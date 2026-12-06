"""Briques de Content : publication tirée du registre des plateformes (paramètres communs et exécution dans
`content_publish`, ceux de `source=url` dans `content_publish_url`, aiguillés ici pour que `content_publish_url`
importe `content_publish` sans boucle ; options de chaque plateforme à plat dans `_platform_made`), déclencheurs
`content.target.<quoi>` lus dans `cm_events` et conditions sur une publication ou une cible.

Une condition ou une action lit son sujet par `subject` : `post.id` de la dernière action jouée qui en rend un, à
tout niveau (`last_post` de l'exécution : une publication créée ou complétée plus tôt, même dans un `if` ou une
boucle), sinon celui du déclencheur ; `target.id` du déclencheur.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select

from src.models.cm import T_CANCELLED, T_FAILED, T_FINAL, T_PUBLISHED, CmPost, CmTarget
from src.services import cm_bricks as b
from src.services import cm_service as cm
from src.services.bricks import content_publish as publish
from src.services.bricks import content_publish_url as by_url
from src.services.bricks._platform_made import Adapters, platform_options, platform_param, producer, publish_kinds
from src.services.bricks.content_sources import FILTERS, account_value, groups_of, matches
from src.services.platforms.base import KNOWN_KINDS


KIND_LABELS = {"video": ("vidéo", "video"), "image": ("image", "image"), "text": ("texte", "text"),
               "carousel": ("carrousel", "carousel"), "story": ("story", "story")}


def _publish(adapters: Adapters) -> Optional[b.Brick]:
    if not adapters:
        return None
    kinds = [k for k in KNOWN_KINDS if any(k in publish_kinds(a) for a in adapters)]
    options, required = platform_options(adapters)
    common = ["platform", "kind", *publish.REQUIRED, *by_url.REQUIRED]
    return b.Brick(
        key=publish.KEY, kind="action", version=1, provider="content",
        label="Publier", label_en="Publish",
        summary="publier sur {platform}", summary_en="publish on {platform}",
        params={"type": "object", "required": [*common, *required], "properties": {
            "platform": {**platform_param(adapters), "x-kinds": {a.name: list(publish_kinds(a)) for a in adapters}},
            "kind": {"type": "string", "enum": kinds, "title": "Format", "title_en": "Format",
                     "x-labels": [KIND_LABELS.get(k, (k, k))[0] for k in kinds],
                     "x-labels_en": [KIND_LABELS.get(k, (k, k))[1] for k in kinds]},
            **publish.PARAMS, **by_url.PARAMS, **options}},
        outputs=dict(publish.OUTPUTS), effect="publish", cost=publish.PUBLISH_COST,
        run=_run, dry_run=_dry_run, validate=_validate,
    )


def _by_url(params: dict) -> bool:
    return params.get("source") == by_url.SOURCE


async def _run(ctx: b.RunContext, params: dict) -> b.Outcome:
    return await (by_url.run if _by_url(params) else publish.run)(ctx, params)


async def _dry_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    return await (by_url.dry_run if _by_url(params) else publish.dry_run)(ctx, params)


def _validate(params: dict) -> Optional[tuple[str, str]]:
    return (by_url.validate if _by_url(params) else publish.validate)(params)


@producer
def _made(adapters: Adapters) -> tuple[Optional[b.Brick], ...]:
    return (_publish(adapters),)


def subject(ctx: b.RunContext, name: str) -> Optional[int]:
    """Une étape qui rend `post.id` sans valeur (essai d'une publication qui n'est pas créée) le garde vide : il ne
    revient pas à la publication du déclencheur. Sans `last_post`, les étapes de premier niveau."""
    if name == "post.id" and "last_post" in ctx.vars:
        return ctx.vars["last_post"]
    if name == "post.id":
        played = [out for out in ctx.vars.get("steps") or [] if isinstance(out, dict) and "post.id" in out]
        if played:
            return played[-1]["post.id"]
    return (ctx.vars.get("trigger") or {}).get(name)


async def target_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    """Variables `TARGET_OUTPUTS` d'un événement de cible : plateforme, compte, lien, raison d'échec et heure lus
    dans l'événement, sinon sur la cible ; publication et cible lues dans le tiroir."""
    d = event.data
    row = (await ctx.db.execute(select(CmTarget, CmPost).join(CmPost, CmPost.id == CmTarget.post_id).where(
        CmTarget.id == event.subject[1], ctx.tenant.where(CmPost)))).one_or_none()
    t, post = row if row else (None, None)
    groups = await groups_of(ctx, d["platform"], d["account_id"])
    if params.get("groups"):
        groups = [g for g in groups if g in params["groups"]]
    return {
        "post.id": d.get("post_id"), "post.ref": d.get("ref") or (post.ref if post else None),
        "post.title": post.title if post else None, "post.kind": post.kind if post else None,
        "target.id": event.subject[1], "target.platform": d["platform"],
        "target.account": account_value(d["platform"], d["account_id"]),
        "target.status": t.status if t else None, "target.url": d.get("url") or (t.url if t else None),
        "target.error_message": t.error_message if t else None,
        "target.fail_reason": d.get("fail_reason") or (t.fail_reason if t else None),
        "target.scheduled_at": d.get("scheduled_at") or (cm.iso(t.scheduled_at) if t else None),
        "group": groups[0] if groups else None,
    }


TARGET_OUTPUTS = {
    "post.id": "post", "post.ref": "text", "post.title": "text", "post.kind": "text",
    "target.id": "target", "target.platform": "platform", "target.account": "account", "target.status": "text",
    "target.url": "url", "target.error_message": "text", "target.fail_reason": "text",
    "target.scheduled_at": "datetime", "group": "group",
}
_TARGET_EVENTS = {
    "scheduled": ("Une publication est programmée", "A post is scheduled",
                  "quand une publication est programmée", "when a post is scheduled"),
    "published": ("Une publication est en ligne", "A post is published",
                  "quand une publication est en ligne", "when a post is published"),
    "failed": ("Une publication échoue", "A post fails",
               "quand une publication échoue", "when a post fails"),
    "cancelled": ("Une publication est annulée", "A post is cancelled",
                  "quand une publication est annulée", "when a post is cancelled"),
    "removed": ("Une publication est retirée", "A post is removed",
                "quand une publication en ligne est retirée du planning",
                "when a live post is removed from the planner"),
}

for _what, (_label, _label_en, _summary, _summary_en) in _TARGET_EVENTS.items():
    b.trigger(
        f"content.target.{_what}", version=1, provider="content",
        label=_label, label_en=_label_en, summary=_summary, summary_en=_summary_en,
        params={"type": "object", "properties": dict(FILTERS)},
        outputs=dict(TARGET_OUTPUTS), needs=("post", "target"), source=b.Outbox(),
        evaluate=matches, run=target_vars,
    )


async def _on_platform(ctx: b.RunContext, params: dict) -> bool:
    post_id = subject(ctx, "post.id")
    if post_id is None:
        return False
    present_on = set((await ctx.db.execute(
        select(CmTarget.platform).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(CmTarget.post_id == post_id, CmTarget.status != T_CANCELLED, ctx.tenant.where(CmPost)))).scalars())
    return (params["platform"] in present_on) == params.get("present", True)


_TARGET_STATES = {
    "failed": lambda s: s == T_FAILED,
    "published": lambda s: s == T_PUBLISHED,
    "cancelled": lambda s: s == T_CANCELLED,
    "pending": lambda s: s not in T_FINAL,
}


async def _target_status(ctx: b.RunContext, params: dict) -> bool:
    status = (await ctx.db.execute(
        select(CmTarget.status).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(CmTarget.id == subject(ctx, "target.id"), ctx.tenant.where(CmPost)))).scalar_one_or_none()
    return status is not None and _TARGET_STATES[params["status"]](status)


b.condition(
    "content.post.on_platform", version=1, provider="content",
    label="Publication déjà sur une plateforme", label_en="Post already on a platform",
    summary="si la publication est déjà sur {platform}", summary_en="if the post is already on {platform}",
    params={"type": "object", "required": ["platform"], "properties": {
        "platform": {"type": "string", "x-source": "platforms", "title": "Plateforme", "title_en": "Platform"},
        "present": {"type": "boolean", "default": True, "title": "Déjà présente", "title_en": "Already there"}}},
    outputs={}, needs=("post",), evaluate=_on_platform,
)

b.condition(
    "content.target.status", version=1, provider="content",
    label="État d'une publication", label_en="Post status",
    summary="si la publication est {status}", summary_en="if the post is {status}",
    params={"type": "object", "required": ["status"], "properties": {
        "status": {"type": "string", "enum": list(_TARGET_STATES), "default": "failed", "title": "État",
                   "title_en": "Status", "x-labels": ["en échec", "en ligne", "annulée", "en attente"],
                   "x-labels_en": ["failed", "published", "cancelled", "pending"]}}},
    outputs={}, needs=("target",), evaluate=_target_status,
)
