"""Paramètres et exécution de `content.post.publish` (brique produite dans `content`) : une publication par bloc, sur
un compte de la plateforme du bloc, depuis une vidéo de la bibliothèque (`source=asset`) ou un texte (`source=text`),
créée par `cm_post_ready` avec les règles de POST /posts.

- Options de la cible : `options_from_params`, restreintes par `unattended_options` (TikTok : brouillon seulement).
- `when` : `draft` (brouillon à valider, page Brouillons, à l'heure du prochain créneau libre), `next_slot`, `delay`
  (`delay_minutes`), `at` (`scheduled_at`).
- Référence `chain/<règle>/<exécution>/<chemin de l'étape>` : une étape rejouée retrouve sa publication (409
  `duplicate_ref` du service) au lieu d'en créer une 2ᵉ ; sans cible non annulée sur la plateforme : `no_target` ;
  créée par une autre personne ou sur un compte qu'elle ne peut plus modifier : `access_removed`.
- Refus : compte d'une autre plateforme, texte dans un autre format (`validate`, à l'enregistrement),
  `access_removed` et `no_free_slot` (skipped), `options_refused`, `storage_required`, limite de publications par
  24 h (`quota`, skipped), sinon le message du service ou de l'adaptateur, gardé entier dans la sortie `message`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import POST_KIND_TEXT, T_CANCELLED, CmPost, CmTarget
from src.services import cm_access, cm_post_ready, cm_posts, platforms
from src.services import cm_bricks as b
from src.services import cm_service as cm
from src.services.bricks._platform_made import options_from_params
from src.services.bricks.content_sources import account_value, parse_account
from src.models.cm_chain import CmChainProduced
from src.services.cm_chain_vars import VAR_RE, is_to_fill, parse_iso
from src.services.cm_post_create import CAPTION_MAX, TITLE_MAX, TargetSpec

R = b.Reason
SOURCES = ("asset", "text")
WHENS = ("draft", "next_slot", "delay", "at")
MAX_DELAY_MINUTES = 30 * 24 * 60
# Une cible au plus par plateforme et par exécution : une unité au plus de la ressource de chacune.
PUBLISH_COST = b.Cost({"ig_publish": 1, "youtube_upload": 1})

PARAMS = {
    "account": {"type": "string", "x-source": "accounts", "x-filter": "platform", "title": "Compte",
                "title_en": "Account"},
    "source": {"type": "string", "enum": list(SOURCES), "default": "asset", "title": "Contenu", "title_en": "Content",
               "x-labels": ["vidéo de la bibliothèque", "texte"], "x-labels_en": ["library video", "text"]},
    "asset": {"type": "integer", "x-var": "file", "title": "Vidéo de la bibliothèque", "title_en": "Library video",
              "x-show-if": {"source": "asset"}},
    "post": {"type": "integer", "x-var": "post", "title": "Publication", "title_en": "Post",
             "x-show-if": {"source": "post"}},
    "title": {"type": "string", "maxLength": TITLE_MAX, "title": "Titre", "title_en": "Title",
              "x-show-if": {"source": list(SOURCES)}},
    "caption": {"type": "string", "maxLength": CAPTION_MAX, "title": "Légende", "title_en": "Caption",
                "x-show-if": {"source": list(SOURCES)}},
    "when": {"type": "string", "enum": list(WHENS), "default": "draft", "title": "Quand", "title_en": "When",
             "x-labels": ["en brouillon à valider", "au prochain créneau libre", "après un délai", "à une date"],
             "x-labels_en": ["as a draft to approve", "at the next free slot", "after a delay", "at a date"]},
    "delay_minutes": {"type": "integer", "minimum": 0, "maximum": MAX_DELAY_MINUTES, "default": 0,
                      "title": "Délai en minutes", "title_en": "Delay in minutes", "x-show-if": {"when": "delay"}},
    "scheduled_at": {"type": "string", "format": "date-time", "title": "Date de publication",
                     "title_en": "Publication date", "x-show-if": {"when": "at"}},
}
REQUIRED = ["account", "source", "asset", "post", "title", "when", "scheduled_at"]
TEXT_ONLY = "Un texte se publie au format texte."
OUTPUTS = {"post.id": "post", "post.ref": "text", "target.id": "target", "target.platform": "platform",
           "target.account": "account", "target.scheduled_at": "datetime", "target.options": "json"}


@dataclass
class _Checked:
    """Contrôles propres à la brique passés : cible et contenu à vérifier par `cm_post_ready`."""
    spec: TargetSpec
    title: str
    caption: str
    asset_id: Optional[int]
    draft: bool


def _account_label(platform: Any) -> str:
    if not isinstance(platform, str):
        return "Choisissez un compte."
    adapter = platforms.find(platform)
    return f"Choisissez un compte {adapter.label if adapter else platform}."


def validate(params: dict) -> Optional[tuple[str, str]]:
    """Compte d'une autre plateforme que `platform`, ou qui n'est pas un compte ; texte publié dans un autre format.
    Une variable ou un champ à compléter n'est pas contrôlé."""
    value, platform = params.get("account"), params.get("platform")
    if value is not None and not isinstance(value, str) and not is_to_fill(value):
        return "account", _account_label(platform)
    if isinstance(value, str) and not VAR_RE.search(value) and isinstance(platform, str):
        found = parse_account(value)
        if found is None or found[0] != platform:
            return "account", _account_label(platform)
    kind = params.get("kind")
    if params.get("source") == "text" and isinstance(kind, str) and kind != POST_KIND_TEXT:
        return "kind", TEXT_ONLY
    return None


def _ref(ctx: b.RunContext) -> Optional[str]:
    if ctx.rule_id is None or ctx.run_id is None or not ctx.path:
        return None
    return f"chain/{ctx.rule_id}/{ctx.run_id}/{'.'.join(map(str, ctx.path))}"


def _message(e: HTTPException) -> str:
    return str(e.detail.get("message") or e.detail) if isinstance(e.detail, dict) else str(e.detail)


def _refused(e: HTTPException, platform: str) -> b.Outcome:
    output = {"target.platform": platform, "message": _message(e)}
    if isinstance(e.detail, dict) and e.detail.get("code") == R.STORAGE_REQUIRED:
        return b.Outcome("failed", R.STORAGE_REQUIRED, output)
    if e.status_code == 429:
        return b.Outcome("skipped", R.QUOTA, output)
    return b.Outcome("failed", output["message"], output)


def _output(post: Optional[CmPost], ref: Optional[str], t: Optional[CmTarget], platform: str, account_id: int,
            at: Optional[datetime], options: Any) -> dict:
    return {"post.id": post.id if post else None, "post.ref": ref, "target.id": t.id if t else None,
            "target.platform": platform, "target.account": account_value(platform, account_id),
            "target.scheduled_at": cm.iso(at), "target.options": options}


def _integer(value: Any) -> Optional[int]:
    try:
        return int(value) if not isinstance(value, bool) else None
    except (TypeError, ValueError):
        return None


async def _account(ctx: b.RunContext, platform: str, value: Any) -> tuple[Optional[int], Optional[b.Outcome]]:
    """Id du compte, s'il est encore du tiroir et modifiable par la personne."""
    found = parse_account(value)
    if found is None or found[0] != platform:
        return None, b.Outcome("failed", R.INVALID, {"target.platform": platform})
    owned = {(p, acc.id) for p, acc in await cm.tenant_accounts(ctx.db, ctx.tenant)}
    editor = cm_access.LEVEL.get(getattr(ctx.tenant, "cm_role", "admin"), 0) >= 1
    if found not in owned or not editor or not cm_access.can_edit_account(ctx.tenant, *found):
        return None, b.Outcome("skipped", R.ACCESS_REMOVED, {"target.platform": platform})
    return found[1], None


async def _when(ctx: b.RunContext, params: dict, platform: str,
                account_id: int) -> tuple[Optional[datetime], Optional[b.Outcome]]:
    """Heure de la cible ; un brouillon prend le prochain créneau libre pour que sa programmation à l'heure prévue
    reste possible (maintenant s'il n'y en a pas)."""
    when = params.get("when") or "draft"
    if when == "delay":
        return utcnow() + timedelta(minutes=_integer(params.get("delay_minutes")) or 0), None
    if when == "at":
        try:
            return parse_iso(str(params.get("scheduled_at"))), None
        except ValueError:
            return None, b.Outcome("failed", R.INVALID, {"target.platform": platform})
    slot = await cm_posts.next_free_slot(ctx.db, platform, account_id, after=utcnow())
    if slot is None and when == "next_slot":
        return None, b.Outcome("skipped", R.NO_FREE_SLOT, {"target.platform": platform})
    return slot, None


async def _check(ctx: b.RunContext, params: dict) -> tuple[Optional[_Checked], Optional[b.Outcome]]:
    """Contrôles de la brique avant ceux de `cm_post_ready`, sans rien écrire."""
    platform, source = params.get("platform"), params.get("source")
    invalid = b.Outcome("failed", R.INVALID, {"target.platform": platform})
    if source not in SOURCES:
        return None, invalid
    account_id, refused = await _account(ctx, platform, params.get("account"))
    if refused:
        return None, refused
    try:
        options = options_from_params(platform, params)
    except ValueError as e:
        return None, b.Outcome("failed", R.OPTIONS_REFUSED, {"target.platform": platform, "message": str(e)})
    at, refused = await _when(ctx, params, platform, account_id)
    if refused:
        return None, refused
    title, caption = str(params.get("title") or ""), str(params.get("caption") or "")
    if len(title) > TITLE_MAX or len(caption) > CAPTION_MAX:
        return None, invalid
    asset_id = _integer(params.get("asset")) if source == "asset" else None
    if source == "asset" and asset_id is None:
        return None, b.Outcome("failed", R.NOT_FOUND, {"target.platform": platform})
    spec = TargetSpec(platform=platform, account_id=account_id, scheduled_at=at, options=options)
    return _Checked(spec, title, caption, asset_id, (params.get("when") or "draft") == "draft"), None


def _text_only(params: dict) -> Optional[b.Outcome]:
    """Contrôlé après `cm_post_ready` : un refus de l'adaptateur pour cette nature (story d'un compte en routine)
    l'emporte."""
    if params.get("source") == "text" and params.get("kind") != POST_KIND_TEXT:
        return b.Outcome("failed", R.INVALID, {"target.platform": params.get("platform"), "message": TEXT_ONLY})
    return None


async def dry_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    """`cm_post_ready.verify` avec la nature du bloc : rien n'est écrit."""
    checked, refused = await _check(ctx, params)
    if refused:
        return refused
    try:
        plan = await cm_post_ready.verify(ctx.db, ctx.tenant, ctx.owner, title=checked.title, caption=checked.caption,
                                          targets=[checked.spec], asset_id=checked.asset_id, kind=params.get("kind"))
    except HTTPException as e:
        return _refused(e, params["platform"])
    wrong = _text_only(params)
    if wrong:
        return wrong
    t, options, at = plan.planned[0]
    return b.Outcome("ok", None, _output(None, None, None, t.platform, t.account_id, at, options))


async def _reused(ctx: b.RunContext, ref: str, platform: str) -> Optional[b.Outcome]:
    """Publication déjà créée par cette étape (même référence), si elle est encore de la personne de l'automatisation,
    avec sa cible non annulée sur la plateforme du bloc et un compte qu'elle peut encore modifier. Les objets produits
    sont rendus tant qu'ils ne sont pas notés pour l'exécution : une étape interrompue avant de les noter les
    retrouve."""
    try:
        await cm_post_ready.check_ref_free(ctx.db, ctx.tenant, ref)
        return None
    except HTTPException as e:
        post_id = e.detail["post_id"]
    post = await ctx.db.get(CmPost, post_id)
    mine = list((await ctx.db.execute(select(CmTarget).where(CmTarget.post_id == post_id,
                                                             CmTarget.platform == platform,
                                                             CmTarget.status != T_CANCELLED)
                                      .order_by(CmTarget.id))).scalars())
    if not mine:
        return b.Outcome("failed", R.NO_TARGET, {"target.platform": platform, "post.id": post_id, "post.ref": ref})
    t = mine[0]
    if post.user_id != ctx.owner.id or not cm_access.can_edit_account(ctx.tenant, t.platform, t.account_id):
        return b.Outcome("skipped", R.ACCESS_REMOVED, {"target.platform": platform})
    noted = (await ctx.db.execute(select(CmChainProduced.id).where(
        CmChainProduced.run_id == ctx.run_id, CmChainProduced.object_kind == "post",
        CmChainProduced.object_id == post.id).limit(1))).first()
    produced = () if noted else (("post", post.id), ("target", t.id))
    return b.Outcome("ok", None, _output(post, ref, t, t.platform, t.account_id, t.scheduled_at, t.options),
                     produced=produced)


async def run(ctx: b.RunContext, params: dict) -> b.Outcome:
    platform = params.get("platform")
    ref = _ref(ctx)
    if ref:
        reused = await _reused(ctx, ref, platform)
        if reused:
            return reused
    checked, refused = await _check(ctx, params)
    if refused:
        return refused
    try:
        asset = await cm_post_ready.library_asset(ctx.db, ctx.tenant, checked.asset_id) \
            if checked.asset_id is not None else None
        plan = await cm_post_ready.plan(ctx.db, ctx.tenant, ctx.owner, title=checked.title, caption=checked.caption,
                                        targets=[checked.spec], kind=params.get("kind"), asset=asset, ref=ref)
    except HTTPException as e:
        return _refused(e, platform)
    wrong = _text_only(params)
    if wrong:
        return wrong
    try:
        if plan.asset is not None:
            post, targets = await cm_post_ready.create_from_library(
                ctx.db, ctx.tenant, ctx.owner, plan.asset, plan.title, checked.caption, plan.planned, ref=plan.ref,
                draft=checked.draft)
        else:
            post, targets = await cm_post_ready.create_text(ctx.db, ctx.tenant, ctx.owner, plan.title,
                                                            checked.caption, plan.planned, ref=plan.ref,
                                                            draft=checked.draft)
    except HTTPException as e:
        return _refused(e, platform)
    t = targets[0]
    return b.Outcome("ok", None, _output(post, post.ref, t, t.platform, t.account_id, t.scheduled_at, t.options),
                     produced=(("post", post.id), ("target", t.id)))
