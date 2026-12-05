"""Briques de Content : publication tirée du registre des plateformes (voir `_platform_made`), déclencheurs
`content.target.<quoi>` lus dans `cm_events` et conditions sur une publication ou une cible.

Une condition lit son sujet dans les variables du déclencheur : `ctx.vars["trigger"]["post.id"]` ou
`["target.id"]`.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select

from src.models.cm import T_CANCELLED, T_FAILED, T_FINAL, T_PUBLISHED, CmGroup, CmGroupAccount, CmPost, CmTarget
from src.services import cm_access
from src.services import cm_bricks as b
from src.services.bricks._platform_made import Adapters, platform_param, producer, unavailable
from src.services.bricks.content_sources import account_value
from src.services.platforms.base import KNOWN_KINDS


def _publish(adapters: Adapters) -> Optional[b.Brick]:
    if not adapters:
        return None
    kinds = [k for k in KNOWN_KINDS if any(k in a.kinds for a in adapters)]
    return b.Brick(
        key="content.post.publish", kind="action", version=1, provider="content",
        label="Publier", label_en="Publish",
        summary="publier sur {platform}", summary_en="publish on {platform}",
        params={"type": "object", "required": ["platform", "kind"], "properties": {
            "platform": {**platform_param(adapters), "x-kinds": {a.name: list(a.kinds) for a in adapters}},
            "kind": {"type": "string", "enum": kinds}}},
        outputs={"post.id": "post", "target.id": "target", "target.platform": "platform"},
        effect="publish", available=unavailable,
    )


@producer
def _made(adapters: Adapters) -> tuple[Optional[b.Brick], ...]:
    return (_publish(adapters),)


def subject(ctx: b.RunContext, name: str) -> Optional[int]:
    return (ctx.vars.get("trigger") or {}).get(name)


async def _groups_of(ctx: b.RunContext, platform: str, account_id: int) -> list[int]:
    ids = (await ctx.db.execute(
        select(CmGroupAccount.group_id).join(CmGroup, CmGroup.id == CmGroupAccount.group_id)
        .where(CmGroupAccount.platform == platform, CmGroupAccount.account_id == account_id,
               ctx.tenant.where(CmGroup))
        .order_by(CmGroupAccount.group_id))).scalars()
    return [g for g in ids if cm_access.group_allowed(ctx.tenant, g)]


async def _target_matches(ctx: b.RunContext, params: dict, event: b.Emitted) -> bool:
    platform, account_id = event.data.get("platform"), event.data.get("account_id")
    if not cm_access.account_allowed(ctx.tenant, platform, account_id):
        return False
    if params.get("platforms") and platform not in params["platforms"]:
        return False
    if params.get("accounts") and account_value(platform, account_id) not in params["accounts"]:
        return False
    return not params.get("groups") or bool(set(params["groups"]) & set(await _groups_of(ctx, platform, account_id)))


async def _target_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    """Plateforme, compte, publication, lien et raison d'échec de l'événement ; titre, nature, statut et message
    d'erreur lus sur la cible et sa publication."""
    d = event.data
    t = await ctx.db.get(CmTarget, event.subject[1])
    post = await ctx.db.get(CmPost, d.get("post_id"))
    groups = await _groups_of(ctx, d["platform"], d["account_id"])
    if params.get("groups"):
        groups = [g for g in groups if g in params["groups"]]
    return {
        "post.id": d.get("post_id"), "post.ref": d.get("ref"),
        "post.title": post.title if post else None, "post.kind": post.kind if post else None,
        "target.id": event.subject[1], "target.platform": d["platform"],
        "target.account": account_value(d["platform"], d["account_id"]),
        "target.status": t.status if t else None, "target.url": d.get("url") or (t.url if t else None),
        "target.error_message": t.error_message if t else None,
        "target.fail_reason": d.get("fail_reason") or (t.fail_reason if t else None),
        "group": groups[0] if groups else None,
    }


_FILTERS = {
    "platforms": {"type": "array", "items": {"type": "string"}, "x-source": "platforms"},
    "accounts": {"type": "array", "items": {"type": "string"}, "x-source": "accounts"},
    "groups": {"type": "array", "items": {"type": "integer"}, "x-source": "groups"},
}
_TARGET_OUTPUTS = {
    "post.id": "post", "post.ref": "text", "post.title": "text", "post.kind": "text",
    "target.id": "target", "target.platform": "platform", "target.account": "account", "target.status": "text",
    "target.url": "url", "target.error_message": "text", "target.fail_reason": "text", "group": "group",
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
        params={"type": "object", "properties": dict(_FILTERS)},
        outputs=dict(_TARGET_OUTPUTS), needs=("post", "target"), source=b.Outbox(),
        evaluate=_target_matches, run=_target_vars,
    )


async def _on_platform(ctx: b.RunContext, params: dict) -> bool:
    post_id = subject(ctx, "post.id")
    present_on = set((await ctx.db.execute(
        select(CmTarget.platform).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(CmTarget.post_id == post_id, CmTarget.status != T_CANCELLED, ctx.tenant.where(CmPost)))).scalars())
    return (params["platform"] in present_on) == params.get("present", True)


STATUSES = {
    "failed": lambda s: s == T_FAILED,
    "published": lambda s: s == T_PUBLISHED,
    "cancelled": lambda s: s == T_CANCELLED,
    "pending": lambda s: s not in T_FINAL,
}


async def _target_status(ctx: b.RunContext, params: dict) -> bool:
    status = (await ctx.db.execute(
        select(CmTarget.status).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(CmTarget.id == subject(ctx, "target.id"), ctx.tenant.where(CmPost)))).scalar_one_or_none()
    return status is not None and STATUSES[params["status"]](status)


b.condition(
    "content.post.on_platform", version=1, provider="content",
    label="Publication déjà sur une plateforme", label_en="Post already on a platform",
    summary="si la publication est déjà sur {platform}", summary_en="if the post is already on {platform}",
    params={"type": "object", "required": ["platform"], "properties": {
        "platform": {"type": "string", "x-source": "platforms"},
        "present": {"type": "boolean", "default": True}}},
    outputs={}, needs=("post",), evaluate=_on_platform,
)

b.condition(
    "content.target.status", version=1, provider="content",
    label="État d'une publication", label_en="Post status",
    summary="si la publication est {status}", summary_en="if the post is {status}",
    params={"type": "object", "required": ["status"], "properties": {
        "status": {"type": "string", "enum": list(STATUSES), "default": "failed"}}},
    outputs={}, needs=("target",), evaluate=_target_status,
)
