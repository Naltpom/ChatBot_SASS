"""Exécution de `community.media.comment` : commentaire d'appel du compte sous sa publication, par
`cm_inbox_auto_messages.call_comment`.

La publication est la cible du déclencheur (`trigger.target.id`), relue dans le tiroir de l'exécution ; le compte est
celui de la cible. Contrôles propres à la brique, dans l'ordre, sans aucun appel à la plateforme, le premier qui refuse
donne le résultat :
1. déclencheur sans cible : skipped no_target ; cible hors du tiroir : skipped not_found ;
2. plateforme autre que celle de `call_comment` (Instagram), ou qui ne commente pas sous sa publication, ou story :
   skipped not_supported ;
3. cible retirée du planning ou pas au statut publié : skipped not_found ; cible sans `external_id` (pas encore en
   ligne) : skipped not_found ;
4. texte rendu vide ou de plus de `cm_inbox_auto_messages.MAX_COMMENT` caractères : failed invalid.
Puis `call_comment` (droits, mode du compte, permission, un seul commentaire par cible, limite de débit, un seul
appel). L'essai s'arrête à `call_comment_refusal` : rien n'est écrit, appelé ni compté."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select

from src.models.cm import POST_KIND_STORY, T_PUBLISHED, CmPost, CmTarget
from src.services import cm_bricks as b
from src.services import cm_inbox_auto_messages as auto
from src.services import platforms
from src.services.bricks._community_common import Run

R = b.Reason
NO_TEXT = "Écrivez le commentaire."
TOO_LONG = f"Commentaire trop long : {auto.MAX_COMMENT} caractères au plus."
NOT_PUBLISHED = "Cette publication n'est pas en ligne : rien à commenter."


def _output(comment_id: Optional[int] = None, pinned: bool = False, message: Optional[str] = None) -> dict:
    out = {"comment.id": comment_id, "pinned": pinned}
    return {**out, "message": message} if message else out


def _skipped(reason: str, message: Optional[str] = None) -> b.Outcome:
    return b.Outcome("skipped", reason, {"message": message} if message else {}, attempts=0)


def _failed(reason: str, message: Optional[str] = None) -> b.Outcome:
    return b.Outcome("failed", reason, {"message": message} if message else {})


def _comments_media(platform: str) -> bool:
    # `call_comment` ne commente que depuis un compte Instagram : une autre plateforme capable n'y passe pas.
    adapter = platforms.find(platform)
    return platform == auto.PLATFORM and adapter is not None and adapter.supports_media_comment


async def _target(ctx: b.RunContext) -> tuple[Optional[CmTarget], Optional[b.Outcome]]:
    """(cible, refus) : contrôles 1 à 3."""
    target_id = (ctx.vars.get("trigger") or {}).get("target.id")
    if not isinstance(target_id, int) or isinstance(target_id, bool):
        return None, _skipped(R.NO_TARGET)
    stmt = select(CmTarget, CmPost.kind).join(CmPost, CmPost.id == CmTarget.post_id).where(
        CmTarget.id == target_id, ctx.tenant.where(CmPost))
    # La session du moteur peut garder une copie périmée de la cible, sans son `external_id` : relue en base.
    row = (await ctx.db.execute(stmt.execution_options(populate_existing=True))).one_or_none()
    if row is None:
        return None, _skipped(R.NOT_FOUND)
    t, kind = row
    if not _comments_media(t.platform) or kind == POST_KIND_STORY:
        return None, _skipped(R.NOT_SUPPORTED)
    if t.status != T_PUBLISHED or t.removed_at is not None:
        return None, _skipped(R.NOT_FOUND, NOT_PUBLISHED)
    if not t.external_id:
        return None, _skipped(R.NOT_FOUND, auto.NO_MEDIA)
    return t, None


def _text(params: dict) -> tuple[str, Optional[b.Outcome]]:
    text = str(params.get("text") or "").strip()
    if not text:
        return "", _failed(R.INVALID, NO_TEXT)
    if len(text) > auto.MAX_COMMENT:
        return "", _failed(R.INVALID, TOO_LONG)
    return text, None


async def _checked(ctx: b.RunContext, params: dict) -> tuple[Optional[CmTarget], str, Optional[b.Outcome]]:
    t, refused = await _target(ctx)
    if refused is not None:
        return None, "", refused
    text, refused = _text(params)
    return (None, "", refused) if refused is not None else (t, text, None)


def _outcome(got: auto.AutoResult) -> b.Outcome:
    if got.status == "skipped":
        return _skipped(got.reason, got.message)
    return _failed(got.reason, got.message)


async def _run(ctx: b.RunContext, params: dict) -> b.Outcome:
    t, text, refused = await _checked(ctx, params)
    if refused is not None:
        return refused
    got = await auto.call_comment(ctx.db, ctx.tenant, t.account_id, t.id, t.external_id, text,
                                  pin=bool(params.get("pin")), rule_id=ctx.rule_id, run_id=ctx.run_id)
    if got.result.status != "ok":
        return _outcome(got.result)
    return b.Outcome("ok", None, _output(got.comment_id, got.pinned, got.result.message),
                     produced=(("comment", got.comment_id),) if got.comment_id is not None else ())


async def _dry_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    t, _, refused = await _checked(ctx, params)
    if refused is not None:
        return refused
    got = await auto.call_comment_refusal(ctx.db, ctx.tenant, t.account_id, t.id, t.external_id)
    return b.Outcome("ok", None, _output()) if got is None else _outcome(got)


FUNCTIONS: dict[str, Run] = {"run": _run, "dry_run": _dry_run}
