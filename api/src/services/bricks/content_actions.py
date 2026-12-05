"""Actions de Content sur une publication ou une cible : ajout de plateformes, programmation d'un brouillon, relance,
références. Sujet lu dans les variables du déclencheur (`post.id`, `target.id`) ; droits relus sur `ctx.tenant`.
Une écriture refusée par le service (HTTPException) rend un échec avec son message."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.cm import T_CANCELLED, T_DRAFT, T_FAILED, CmPost, CmTarget
from src.models.cm_events import CmEvent
from src.services import cm_access, cm_posts, cm_references
from src.services import cm_bricks as b
from src.services import cm_service as cm
from src.services.bricks.content import subject
from src.services.bricks.content_sources import account_value, parse_account

R = b.Reason
MAX_DELAY_MINUTES = 30 * 24 * 60


@dataclass
class _Wanted:
    """Cible demandée à `cm_posts.add_targets`, mêmes champs que celles de POST /posts/{id}/targets."""
    platform: str
    account_id: int
    scheduled_at: Optional[datetime]
    account: Optional[str] = None
    options: dict = field(default_factory=dict)


def _failed(e: HTTPException) -> b.Outcome:
    return b.Outcome("failed", str(e.detail))


async def _post(ctx: b.RunContext) -> Optional[CmPost]:
    stmt = select(CmPost).where(CmPost.id == subject(ctx, "post.id"), ctx.tenant.where(CmPost))
    if not ctx.dry:
        stmt = stmt.with_for_update()
    return (await ctx.db.execute(stmt)).scalar_one_or_none()


async def _targets(ctx: b.RunContext, post: CmPost) -> list[CmTarget]:
    return list((await ctx.db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars())


def _can_edit_all(ctx: b.RunContext, targets: list[CmTarget]) -> bool:
    return cm_access.LEVEL.get(getattr(ctx.tenant, "cm_role", "admin"), 0) >= 1 and \
        all(cm_access.can_edit_account(ctx.tenant, t.platform, t.account_id) for t in targets)


async def _slot(ctx: b.RunContext, params: dict, platform: str, account_id: int) -> Optional[datetime]:
    if params.get("when", "next_slot") == "delay":
        return utcnow() + timedelta(minutes=params.get("delay_minutes", 0))
    return await cm_posts.next_free_slot(ctx.db, platform, account_id, after=utcnow())


async def _add_plan(ctx: b.RunContext, params: dict) -> tuple[Optional[CmPost], list[_Wanted], list[dict]]:
    """(publication, cibles à ajouter, plateformes ignorées avec leur raison)."""
    post = await _post(ctx)
    if post is None:
        return None, [], []
    existing = await _targets(ctx, post)
    active = {t.platform for t in existing if t.status != T_CANCELLED}
    removed = {t.platform for t in existing if t.removed_at is not None}
    owned = {(p, acc.id) for p, acc in await cm.tenant_accounts(ctx.db, ctx.tenant)}
    wanted: list[_Wanted] = []
    skipped: list[dict] = []
    for value in params["accounts"]:
        acc = parse_account(value)
        platform = acc[0] if acc else str(value)
        if platform in active or any(w.platform == platform for w in wanted):
            reason = R.ALREADY_PRESENT
        elif platform in removed:
            reason = R.REMOVED
        elif acc not in owned or not cm_access.can_edit_account(ctx.tenant, *acc):
            reason = R.ACCESS_REMOVED
        else:
            when = await _slot(ctx, params, *acc)
            if when is not None:
                wanted.append(_Wanted(platform=platform, account_id=acc[1], scheduled_at=when))
                continue
            reason = "no_free_slot"
        skipped.append({"platform": platform, "reason": str(reason)})
    return post, wanted, skipped


def _add_outcome(post: CmPost, added: list[dict], skipped: list[dict], produced=()) -> b.Outcome:
    output = {"post.id": post.id, "added": added, "skipped": skipped}
    if not added:
        return b.Outcome("skipped", skipped[0]["reason"] if skipped else None, output)
    return b.Outcome("ok", None, output, tuple(produced))


async def _add_dry(ctx: b.RunContext, params: dict) -> b.Outcome:
    post, wanted, skipped = await _add_plan(ctx, params)
    if post is None:
        return b.Outcome("failed", "not_found")
    added = [{"platform": w.platform, "account": account_value(w.platform, w.account_id), "target_id": None,
              "scheduled_at": w.scheduled_at.isoformat()} for w in wanted]
    return _add_outcome(post, added, skipped)


async def _add_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    post, wanted, skipped = await _add_plan(ctx, params)
    if post is None:
        return b.Outcome("failed", "not_found")
    rows: list[CmTarget] = []
    if wanted:
        try:
            rows, refused, _ = await cm_posts.add_targets(ctx.db, ctx.tenant, post, wanted, skip_removed=True)
        except HTTPException as e:
            return _failed(e)
        skipped += [{"platform": s["platform"], "reason": str(R.REMOVED if s["status"] == "REMOVED"
                                                              else R.ALREADY_PRESENT)} for s in refused]
    added = [{"platform": t.platform, "account": account_value(t.platform, t.account_id), "target_id": t.id,
              "scheduled_at": t.scheduled_at.isoformat()} for t in rows]
    return _add_outcome(post, added, skipped, [("target", t.id) for t in rows])


async def _draft_plan(ctx: b.RunContext) -> tuple[Optional[CmPost], Optional[b.Outcome]]:
    post = await _post(ctx)
    if post is None:
        return None, b.Outcome("failed", "not_found")
    if post.draft_at is None:
        return post, b.Outcome("skipped", "not_draft", {"post.id": post.id})
    drafts = [t for t in await _targets(ctx, post) if t.status == T_DRAFT]
    if not any(cm_access.can_edit_account(ctx.tenant, t.platform, t.account_id) for t in drafts):
        return post, b.Outcome("skipped", R.ACCESS_REMOVED, {"post.id": post.id})
    return post, None


async def _draft_dry(ctx: b.RunContext, params: dict) -> b.Outcome:
    post, refused = await _draft_plan(ctx)
    return refused or b.Outcome("ok", None, {"post.id": post.id})


async def _draft_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    post, refused = await _draft_plan(ctx)
    if refused:
        return refused
    try:
        await cm_posts.schedule_draft(ctx.db, ctx.tenant, post, immediate=params.get("when") == "now",
                                      scheduled_at=None)
    except HTTPException as e:
        return _failed(e)
    return b.Outcome("ok", None, {"post.id": post.id})


async def _retried(ctx: b.RunContext, target_id: int) -> bool:
    """Vrai si la cible est déjà repartie après son premier échec, d'après `cm_events`."""
    of_target = (CmEvent.subject_kind == "target", CmEvent.subject_id == target_id)
    first_failure = select(func.min(CmEvent.occurred_at)).where(
        CmEvent.key == "content.target.failed", *of_target).scalar_subquery()
    found = await ctx.db.scalar(select(CmEvent.id).where(
        CmEvent.key == "content.target.scheduled", *of_target, CmEvent.occurred_at > first_failure).limit(1))
    return found is not None


async def _retry_plan(ctx: b.RunContext) -> tuple[Optional[CmTarget], Optional[CmPost], Optional[b.Outcome]]:
    stmt = select(CmTarget).where(CmTarget.id == subject(ctx, "target.id"))
    if not ctx.dry:
        stmt = stmt.with_for_update()
    t = (await ctx.db.execute(stmt)).scalar_one_or_none()
    post = await ctx.db.scalar(select(CmPost).where(CmPost.id == t.post_id, ctx.tenant.where(CmPost))) if t else None
    if t is None or post is None:
        return None, None, b.Outcome("failed", "not_found")
    output = {"target.id": t.id}
    if not cm_access.can_edit_account(ctx.tenant, t.platform, t.account_id):
        return t, post, b.Outcome("skipped", R.ACCESS_REMOVED, output)
    if t.status != T_FAILED:
        return t, post, b.Outcome("skipped", "not_failed", output)
    if await _retried(ctx, t.id):
        return t, post, b.Outcome("skipped", "already_retried", output)
    return t, post, None


async def _retry_dry(ctx: b.RunContext, params: dict) -> b.Outcome:
    t, _, refused = await _retry_plan(ctx)
    return refused or b.Outcome("ok", None, {"target.id": t.id})


async def _retry_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    t, post, refused = await _retry_plan(ctx)
    if refused:
        return refused
    try:
        await cm_posts.retry_target(ctx.db, ctx.tenant, t, post, None)
    except HTTPException as e:
        return _failed(e)
    return b.Outcome("ok", None, {"target.id": t.id})


async def _ref_plan(ctx: b.RunContext, refs: dict) -> tuple[Optional[CmPost], Optional[b.Outcome]]:
    post = await _post(ctx)
    if post is None:
        return None, b.Outcome("failed", "not_found")
    if not _can_edit_all(ctx, await _targets(ctx, post)):
        return post, b.Outcome("skipped", R.ACCESS_REMOVED, {"post.id": post.id})
    try:
        await cm_references.check_post_refs(ctx.db, cm_references.row_drawer(post), refs)
    except cm_references.RefError as e:
        return post, b.Outcome("failed", e.code, {"post.id": post.id})
    return post, None


def _ref_action(value_of):
    async def dry(ctx: b.RunContext, params: dict) -> b.Outcome:
        post, refused = await _ref_plan(ctx, {params["key"]: value_of(params)})
        return refused or b.Outcome("ok", None, {"post.id": post.id})

    async def run(ctx: b.RunContext, params: dict) -> b.Outcome:
        refs = {params["key"]: value_of(params)}
        post, refused = await _ref_plan(ctx, refs)
        if refused:
            return refused
        await cm_references.set_post_refs(ctx.db, cm_references.row_drawer(post), post.id, refs, set_by="chain",
                                          user_id=ctx.owner.id)
        await ctx.db.commit()
        return b.Outcome("ok", None, {"post.id": post.id})

    return dry, run


_set_dry, _set_run = _ref_action(lambda params: params["value"])
_clear_dry, _clear_run = _ref_action(lambda params: None)

b.action(
    "content.post.add_platforms", version=1, provider="content",
    label="Ajouter des plateformes", label_en="Add platforms",
    summary="ajouter {accounts} à la publication", summary_en="add {accounts} to the post",
    params={"type": "object", "required": ["accounts"], "properties": {
        "accounts": {"type": "array", "items": {"type": "string"}, "x-source": "accounts"},
        "when": {"type": "string", "enum": ["next_slot", "delay"], "default": "next_slot"},
        "delay_minutes": {"type": "integer", "minimum": 0, "maximum": MAX_DELAY_MINUTES, "default": 0,
                          "x-show-if": {"when": "delay"}}}},
    outputs={"post.id": "post", "added": "json", "skipped": "json"},
    needs=("post",), effect="publish", run=_add_run, dry_run=_add_dry,
)

b.action(
    "content.post.schedule_draft", version=1, provider="content",
    label="Programmer le brouillon", label_en="Schedule the draft",
    summary="programmer le brouillon", summary_en="schedule the draft",
    params={"type": "object", "properties": {
        "when": {"type": "string", "enum": ["planned", "now"], "default": "planned"}}},
    outputs={"post.id": "post"}, needs=("post",), effect="publish", run=_draft_run, dry_run=_draft_dry,
)

b.action(
    "content.target.retry", version=1, provider="content",
    label="Relancer la publication", label_en="Retry the post",
    summary="relancer la publication en échec", summary_en="retry the failed post",
    params={"type": "object", "properties": {}},
    outputs={"target.id": "target"}, needs=("target",), effect="publish", run=_retry_run, dry_run=_retry_dry,
)

b.action(
    "content.post.set_reference", version=1, provider="content",
    label="Poser une référence", label_en="Set a reference",
    summary="poser {key} = {value}", summary_en="set {key} = {value}",
    params={"type": "object", "required": ["key", "value"], "properties": {
        "key": {"type": "string", "x-source": "ref_keys"},
        "value": {"type": "string", "maxLength": cm_references.MAX_VALUE}}},
    outputs={"post.id": "post"}, needs=("post",), effect="write", run=_set_run, dry_run=_set_dry,
)

b.action(
    "content.post.clear_reference", version=1, provider="content",
    label="Effacer une référence", label_en="Clear a reference",
    summary="effacer {key}", summary_en="clear {key}",
    params={"type": "object", "required": ["key"], "properties": {
        "key": {"type": "string", "x-source": "ref_keys"}}},
    outputs={"post.id": "post"}, needs=("post",), effect="write", run=_clear_run, dry_run=_clear_dry,
)
