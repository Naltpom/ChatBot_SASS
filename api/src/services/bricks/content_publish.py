"""Paramètres et exécution de `content.post.publish`, produite dans `content` : une cible par bloc, sur un compte de
la plateforme du bloc, dans une nouvelle publication créée par `cm_post_ready` avec les règles de POST /posts depuis
une vidéo de la bibliothèque (`source=asset`) ou un texte (`source=text`), ou ajoutée par `cm_posts.add_targets` à une
publication existante (`source=post`, règles de POST /posts/{id}/targets) ; `source=url` : `content_publish_url`.

- Publication d'une vidéo de la bibliothèque : miniature en base lancée en tâche de fond après sa création, sans
  l'attendre.
- Options de la cible : `options_from_params`, restreintes par `unattended_options` (TikTok : brouillon seulement).
- `when` : `draft` (brouillon à valider, page Brouillons, à l'heure du prochain créneau libre), `next_slot`, `delay`
  (`delay_minutes`), `at` (`scheduled_at`). Une cible ajoutée suit l'état de sa publication : en brouillon si elle
  l'est, sinon programmée ou à programmer à sa réception, ce que `draft` refuse (`not_draft`).
- Référence `chain/<règle>/<exécution>/<chemin de l'étape>` : une étape rejouée retrouve sa publication (409
  `duplicate_ref` du service) au lieu d'en créer une 2ᵉ ; sans cible non annulée sur la plateforme : `no_target` ;
  créée par une autre personne ou sur un compte qu'elle ne peut plus modifier : `access_removed`.
- `source=post` : la publication garde sa référence ; la cible ajoutée est notée dans les objets produits de
  l'exécution dans la transaction de l'ajout, et une étape rejouée ne retrouve que celle-là, rendue par aucune étape
  du journal (`content.post.add_platforms` compris). Publication introuvable,
  d'un autre tiroir ou sans cible que la personne voit : `not_found`, comme la route ; annulée : le message de la
  route ; plateforme déjà présente (`already_present`) ou retirée du planning par une personne (`removed`) : skipped ;
  format différent de celui de la publication : `invalid`.
- Refus : compte d'une autre plateforme, texte dans un autre format (`validate`, à l'enregistrement),
  `access_removed` et `no_free_slot` (skipped), `options_refused`, `storage_required`, limite de publications par
  24 h (`quota`, skipped), sinon le message du service ou de l'adaptateur, gardé entier dans la sortie `message`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from fastapi import HTTPException
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import POST_CANCELLED, POST_KIND_TEXT, POST_KIND_VIDEO, T_CANCELLED, CmPost, CmTarget
from src.models.cm_chain import CmChainProduced, CmChainStep
from src.services import cm_access, cm_post_preview, cm_post_ready, cm_posts, platforms
from src.services import cm_bricks as b
from src.services import cm_service as cm
from src.services.bricks._platform_made import options_from_params
from src.services.bricks.content_sources import account_value, parse_account
from src.services.cm_chain_vars import VAR_RE, is_to_fill, parse_iso
from src.services.cm_post_create import CAPTION_MAX, TITLE_MAX, TargetSpec

R = b.Reason
KEY = "content.post.publish"
CONTENT_SOURCES = ("asset", "text")
SOURCES = (*CONTENT_SOURCES, "post", "url")
WHENS = ("draft", "next_slot", "delay", "at")
MAX_DELAY_MINUTES = 30 * 24 * 60
# Une cible au plus par plateforme et par exécution : une unité au plus de la ressource de chacune.
PUBLISH_COST = b.Cost({"ig_publish": 1, "youtube_upload": 1})

PARAMS = {
    "account": {"type": "string", "x-source": "accounts", "x-filter": "platform", "title": "Compte",
                "title_en": "Account"},
    "source": {"type": "string", "enum": list(SOURCES), "default": "asset", "title": "Contenu", "title_en": "Content",
               "x-labels": ["vidéo de la bibliothèque", "texte", "publication existante", "adresse d'un fichier"],
               "x-labels_en": ["library video", "text", "existing post", "file URL"]},
    "asset": {"type": "integer", "x-var": "file", "title": "Vidéo de la bibliothèque", "title_en": "Library video",
              "x-show-if": {"source": "asset"}},
    "post": {"type": "integer", "x-var": "post", "title": "Publication", "title_en": "Post",
             "x-show-if": {"source": "post"}},
    "title": {"type": "string", "maxLength": TITLE_MAX, "title": "Titre", "title_en": "Title",
              "x-show-if": {"source": [*CONTENT_SOURCES, "url"]}},
    "caption": {"type": "string", "maxLength": CAPTION_MAX, "title": "Légende", "title_en": "Caption",
                "x-show-if": {"source": [*CONTENT_SOURCES, "url"]}},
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
SAME_KIND = "Choisissez le format de la publication à compléter."
NOT_A_DRAFT = "Cette publication n'est pas un brouillon : choisissez quand publier sur cette plateforme."
CANCELLED = "Cette publication est annulée : recréez-la."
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


def step_ref(ctx: b.RunContext) -> Optional[str]:
    if ctx.rule_id is None or ctx.run_id is None or not ctx.path:
        return None
    return f"chain/{ctx.rule_id}/{ctx.run_id}/{'.'.join(map(str, ctx.path))}"


def _message(e: HTTPException) -> str:
    return str(e.detail.get("message") or e.detail) if isinstance(e.detail, dict) else str(e.detail)


def refusal(e: HTTPException, platform: str) -> b.Outcome:
    output = {"target.platform": platform, "message": _message(e)}
    if isinstance(e.detail, dict) and e.detail.get("code") == R.STORAGE_REQUIRED:
        return b.Outcome("failed", R.STORAGE_REQUIRED, output)
    if e.status_code == 429:
        return b.Outcome("skipped", R.QUOTA, output)
    return b.Outcome("failed", output["message"], output)


def output_of(post: Optional[CmPost], ref: Optional[str], t: Optional[CmTarget], platform: str, account_id: int,
              at: Optional[datetime], options: Any) -> dict:
    return {"post.id": post.id if post else None, "post.ref": ref, "target.id": t.id if t else None,
            "target.platform": platform, "target.account": account_value(platform, account_id),
            "target.scheduled_at": cm.iso(at), "target.options": options}


def _integer(value: Any) -> Optional[int]:
    try:
        return int(value) if not isinstance(value, bool) else None
    except (TypeError, ValueError):
        return None


async def editable_account(ctx: b.RunContext, platform: str, value: Any) -> tuple[Optional[int], Optional[b.Outcome]]:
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


async def target_spec(ctx: b.RunContext, params: dict,
                      account_id: int) -> tuple[Optional[TargetSpec], Optional[b.Outcome]]:
    """Cible du bloc sur ce compte : options à plat mises en forme, heure selon `when`."""
    platform = params["platform"]
    try:
        options = options_from_params(platform, params)
    except ValueError as e:
        return None, b.Outcome("failed", R.OPTIONS_REFUSED, {"target.platform": platform, "message": str(e)})
    at, refused = await _when(ctx, params, platform, account_id)
    if refused:
        return None, refused
    return TargetSpec(platform=platform, account_id=account_id, scheduled_at=at, options=options), None


async def _check(ctx: b.RunContext, params: dict) -> tuple[Optional[_Checked], Optional[b.Outcome]]:
    """Contrôles de la brique avant ceux de `cm_post_ready`, sans rien écrire."""
    platform, source = params.get("platform"), params.get("source")
    invalid = b.Outcome("failed", R.INVALID, {"target.platform": platform})
    if source not in CONTENT_SOURCES:
        return None, invalid
    account_id, refused = await editable_account(ctx, platform, params.get("account"))
    if refused:
        return None, refused
    spec, refused = await target_spec(ctx, params, account_id)
    if refused:
        return None, refused
    title, caption = str(params.get("title") or ""), str(params.get("caption") or "")
    if len(title) > TITLE_MAX or len(caption) > CAPTION_MAX:
        return None, invalid
    asset_id = _integer(params.get("asset")) if source == "asset" else None
    if source == "asset" and asset_id is None:
        return None, b.Outcome("failed", R.NOT_FOUND, {"target.platform": platform})
    return _Checked(spec, title, caption, asset_id, (params.get("when") or "draft") == "draft"), None


def _text_only(params: dict) -> Optional[b.Outcome]:
    """Contrôlé après `cm_post_ready` : un refus de l'adaptateur pour cette nature (story d'un compte en routine)
    l'emporte."""
    if params.get("source") == "text" and params.get("kind") != POST_KIND_TEXT:
        return b.Outcome("failed", R.INVALID, {"target.platform": params.get("platform"), "message": TEXT_ONLY})
    return None


async def dry_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    """`cm_post_ready.verify` avec la nature du bloc, ou les refus d'`add_targets` pour `source=post` : rien n'est
    écrit."""
    if params.get("source") == "post":
        return await _dry_on_post(ctx, params)
    checked, refused = await _check(ctx, params)
    if refused:
        return refused
    try:
        plan = await cm_post_ready.verify(ctx.db, ctx.tenant, ctx.owner, title=checked.title, caption=checked.caption,
                                          targets=[checked.spec], asset_id=checked.asset_id, kind=params.get("kind"))
    except HTTPException as e:
        return refusal(e, params["platform"])
    wrong = _text_only(params)
    if wrong:
        return wrong
    t, options, at = plan.planned[0]
    return b.Outcome("ok", None, output_of(None, None, None, t.platform, t.account_id, at, options))


async def reused_post(ctx: b.RunContext, ref: str, platform: str) -> Optional[b.Outcome]:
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
    return b.Outcome("ok", None, output_of(post, ref, t, t.platform, t.account_id, t.scheduled_at, t.options),
                     produced=produced)


async def run(ctx: b.RunContext, params: dict) -> b.Outcome:
    if params.get("source") == "post":
        return await _run_on_post(ctx, params)
    platform = params.get("platform")
    ref = step_ref(ctx)
    if ref:
        reused = await reused_post(ctx, ref, platform)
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
        return refusal(e, platform)
    wrong = _text_only(params)
    if wrong:
        return wrong
    try:
        if plan.asset is not None:
            post, targets = await cm_post_ready.create_from_library(
                ctx.db, ctx.tenant, ctx.owner, plan.asset, plan.title, checked.caption, plan.planned, ref=plan.ref,
                draft=checked.draft)
            cm_post_preview.refresh_later(getattr(ctx.db, "bind", None), post.id)    # couverture du dossier Drive
        else:
            post, targets = await cm_post_ready.create_text(ctx.db, ctx.tenant, ctx.owner, plan.title,
                                                            checked.caption, plan.planned, ref=plan.ref,
                                                            draft=checked.draft)
    except HTTPException as e:
        return refusal(e, platform)
    t = targets[0]
    return b.Outcome("ok", None, output_of(post, post.ref, t, t.platform, t.account_id, t.scheduled_at, t.options),
                     produced=(("post", post.id), ("target", t.id)))


@dataclass
class _Adding:
    """Cible à ajouter à une publication existante (`spec`), ou déjà ajoutée par cette étape (`done`)."""
    post: CmPost
    spec: Optional[TargetSpec] = None
    done: Optional[CmTarget] = None


def _post_output(platform: Any, post: CmPost, **extra: Any) -> dict:
    return {"target.platform": platform, "post.id": post.id, "post.ref": post.ref, **extra}


async def _post_targets(ctx: b.RunContext, post: CmPost) -> list[CmTarget]:
    return list((await ctx.db.execute(select(CmTarget).where(CmTarget.post_id == post.id).order_by(CmTarget.id)
                                      .execution_options(populate_existing=True))).scalars())


async def _post_to_complete(ctx: b.RunContext, platform: Any,
                            post_id: int) -> tuple[Optional[CmPost], list[CmTarget], Optional[b.Outcome]]:
    """Publication du tiroir et toutes ses cibles. Sans cible que la personne voit, elle est introuvable comme pour
    la route : rien ne dit qu'elle existe ailleurs."""
    post = (await ctx.db.execute(select(CmPost).where(CmPost.id == post_id, ctx.tenant.where(CmPost)))
            ).scalar_one_or_none()
    targets = [] if post is None else await _post_targets(ctx, post)
    visible = [t for t in targets if cm_access.account_allowed(ctx.tenant, t.platform, t.account_id)]
    if not visible:
        return None, [], b.Outcome("failed", R.NOT_FOUND, {"target.platform": platform})
    if not any(cm_access.can_edit_account(ctx.tenant, t.platform, t.account_id) for t in visible):
        return None, [], b.Outcome("skipped", R.ACCESS_REMOVED, _post_output(platform, post))
    return post, targets, None


def noting(ctx: b.RunContext) -> bool:
    return ctx.run_id is not None and ctx.rule_id is not None


def _note(ctx: b.RunContext) -> Optional[Callable[[list[CmTarget]], None]]:
    """Trace des cibles ajoutées, écrite par `add_targets` dans la transaction de l'ajout : la reprise ne prend que
    ce que l'étape a ajouté, et l'anti-boucle le voit même si l'exécution s'arrête avant son journal."""
    if not noting(ctx):
        return None

    def note(added: list[CmTarget]) -> None:
        ctx.db.add_all([CmChainProduced(object_kind="target", object_id=t.id, run_id=ctx.run_id, rule_id=ctx.rule_id)
                        for t in added])
    return note


def _target_ids(output: dict) -> list:
    added = output.get("added")
    return [output.get("target.id"),
            *(a.get("target_id") for a in (added if isinstance(added, list) else []) if isinstance(a, dict))]


async def _added_here(ctx: b.RunContext, targets: list[CmTarget], platform: str,
                      account_id: int) -> Optional[CmTarget]:
    """Cible de la plateforme et du compte du bloc que cette étape a déjà ajoutée : notée dans les objets produits de
    l'exécution et rendue par aucune étape de son journal, quelle que soit sa brique (`target.id`, `added[].target_id`
    de `content.post.add_platforms` ; une étape journalisée n'est pas rejouée). Une cible ajoutée par une personne n'y
    est jamais, même pendant une longue attente de l'exécution."""
    mine = [t for t in targets if t.platform == platform and t.account_id == account_id]
    if not noting(ctx) or not mine:
        return None
    noted = set((await ctx.db.execute(select(CmChainProduced.object_id).where(
        CmChainProduced.run_id == ctx.run_id, CmChainProduced.object_kind == "target",
        CmChainProduced.object_id.in_([t.id for t in mine])))).scalars())
    if not noted:
        return None
    outputs = (await ctx.db.execute(select(CmChainStep.output).where(CmChainStep.run_id == ctx.run_id))).scalars()
    claimed = {target_id for out in outputs if isinstance(out, dict) for target_id in _target_ids(out)}
    return next((t for t in reversed(mine) if t.id in noted and t.id not in claimed), None)


def _closed_to(post: CmPost, targets: list[CmTarget], params: dict) -> Optional[b.Outcome]:
    """Refus d'`add_targets` lisibles sur la publication seule, et ceux propres au bloc (format, brouillon)."""
    platform = params.get("platform")
    if post.status == POST_CANCELLED:
        return b.Outcome("failed", CANCELLED, _post_output(platform, post, message=CANCELLED))
    present = next((t for t in targets if t.platform == platform and t.status != T_CANCELLED), None)
    if present is not None:
        return b.Outcome("skipped", R.ALREADY_PRESENT, _post_output(platform, post, **{"target.id": present.id}))
    if any(t.platform == platform and t.removed_at is not None for t in targets):
        return b.Outcome("skipped", R.REMOVED, _post_output(platform, post))
    if params.get("kind") != (post.kind or POST_KIND_VIDEO):
        return b.Outcome("failed", R.INVALID, _post_output(platform, post, message=SAME_KIND))
    if (params.get("when") or "draft") == "draft" and post.draft_at is None:
        return b.Outcome("failed", R.NOT_DRAFT, _post_output(platform, post, message=NOT_A_DRAFT))
    if sum(t.status != T_CANCELLED for t in targets) >= cm_posts.MAX_TARGETS:
        message = f"{cm_posts.MAX_TARGETS} comptes au plus par publication."
        return b.Outcome("failed", message, _post_output(platform, post, message=message))
    return None


async def _spec(ctx: b.RunContext, params: dict, post: CmPost,
                account_id: int) -> tuple[Optional[TargetSpec], Optional[b.Outcome]]:
    """Cible du bloc, puis ce que l'heure et `cm_posts.target_refusal` refuseraient ; rien n'est écrit."""
    spec, refused = await target_spec(ctx, params, account_id)
    if refused:
        return None, refused
    try:
        cm.check_schedule(spec.scheduled_at)
        message = await cm_posts.target_refusal(ctx.db, ctx.tenant, post, spec.platform,
                                                await cm.get_account(ctx.db, ctx.tenant, spec.platform, account_id),
                                                spec.options)
    except HTTPException as e:
        message = _message(e)
    if message:
        return None, b.Outcome("failed", message, _post_output(spec.platform, post, message=message))
    return spec, None


async def _post_plan(ctx: b.RunContext, params: dict, post_id: int) -> tuple[Optional[_Adding], Optional[b.Outcome]]:
    platform = params.get("platform")
    post, targets, refused = await _post_to_complete(ctx, platform, post_id)
    if refused:
        return None, refused
    account_id, refused = await editable_account(ctx, platform, params.get("account"))
    if refused:
        return None, refused
    done = await _added_here(ctx, targets, platform, account_id)
    if done is not None and done.status == T_CANCELLED:
        return None, b.Outcome("failed", R.NO_TARGET, _post_output(platform, post))
    if done is not None:
        return _Adding(post, done=done), None
    refused = _closed_to(post, targets, params)
    if refused:
        return None, refused
    spec, refused = await _spec(ctx, params, post, account_id)
    return (None, refused) if refused else (_Adding(post, spec=spec), None)


async def _dry_on_post(ctx: b.RunContext, params: dict) -> b.Outcome:
    """Sans publication (créée par une étape précédente, qu'un essai ne crée pas) : compte, options et heure
    seulement."""
    post_id = _integer(params.get("post"))
    if post_id is None:
        account_id, refused = await editable_account(ctx, params.get("platform"), params.get("account"))
        spec, refused = (None, refused) if refused else await target_spec(ctx, params, account_id)
        if refused:
            return refused
        return b.Outcome("ok", None, output_of(None, None, None, spec.platform, account_id, spec.scheduled_at,
                                             spec.options))
    adding, refused = await _post_plan(ctx, params, post_id)
    if refused:
        return refused
    if adding.done is not None:
        t = adding.done
        return b.Outcome("ok", None, output_of(adding.post, adding.post.ref, t, t.platform, t.account_id,
                                             t.scheduled_at, t.options))
    spec = adding.spec
    return b.Outcome("ok", None, output_of(adding.post, adding.post.ref, None, spec.platform, spec.account_id,
                                         spec.scheduled_at, spec.options))


async def _run_on_post(ctx: b.RunContext, params: dict) -> b.Outcome:
    platform = params.get("platform")
    post_id = _integer(params.get("post"))
    if post_id is None:
        return b.Outcome("skipped", R.NO_POST, {"target.platform": platform})
    adding, refused = await _post_plan(ctx, params, post_id)
    if refused:
        return refused
    post = adding.post
    if adding.done is not None:
        t = adding.done
        return b.Outcome("ok", None, output_of(post, post.ref, t, t.platform, t.account_id, t.scheduled_at, t.options))
    # Verrou pris seulement pour l'ajout : la publication relue a pu changer depuis les contrôles.
    post = (await ctx.db.execute(select(CmPost).where(CmPost.id == post.id).with_for_update()
                                 .execution_options(populate_existing=True))).scalar_one()
    refused = _closed_to(post, await _post_targets(ctx, post), params)
    if refused:
        return refused
    try:
        rows, ignored, _ = await cm_posts.add_targets(ctx.db, ctx.tenant, post, [adding.spec], user=ctx.owner,
                                                      skip_removed=True, on_added=_note(ctx))
    except HTTPException as e:
        return refusal(e, platform)
    if not rows:
        reason = R.REMOVED if ignored and ignored[0]["status"] == "REMOVED" else R.ALREADY_PRESENT
        return b.Outcome("skipped", reason, _post_output(platform, post))
    t = rows[0]
    return b.Outcome("ok", None, output_of(post, post.ref, t, t.platform, t.account_id, t.scheduled_at, t.options),
                     produced=() if noting(ctx) else (("target", t.id),))
