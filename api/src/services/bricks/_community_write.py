"""Écritures de Community sur un commentaire par une automatisation : étiqueter, retirer une étiquette, changer le
statut. Le sujet est le commentaire du déclencheur (`trigger.comment.id`), relu dans le tiroir de l'exécution.

- droit « edit » retiré sur le compte du commentaire : `access_removed` ;
- étiqueter, retirer : porte des étiquettes fermée pour le tiroir du commentaire : `flags_off` ; poses en source
  « rule » (`cm_flags.set_flags`, `cm_flags.remove_flag`) ; changer le statut : `cm_inbox_actions.perform`, au nom de
  la règle (via « chain:<règle> »). L'essai rend les mêmes refus sans rien écrire, hors la mise à jour des étiquettes
  système que peut valider la lecture du catalogue (`cm_flags.ensure_system_flags`)."""
from __future__ import annotations

from typing import Optional

from fastapi import HTTPException
from sqlalchemy import or_, select

from src.models.cm import CmComment, CmCommentFlag, CmFlag
from src.services import cm_bricks as b
from src.services import cm_flags
from src.services import cm_inbox as inbox
from src.services import cm_inbox_actions as actions
from src.services.bricks._community_common import Run, can_edit, trigger_comment

R = b.Reason
REMOVED_BY_PERSON = "Étiquette retirée par une personne : une automatisation ne la repose pas."
OTHER_ACCOUNTS = "Étiquette réservée à d'autres comptes"
DONE = "Déjà traité : seul un commentaire à traiter change de statut."
FLAG_LOCKED = ("Étiquette posée par une personne ou une IA, ou confirmée : une automatisation ne retire que les "
               "étiquettes non confirmées posées par une automatisation.")
MARK_KINDS = {"ignored": "ignore", "contacted": "contacted"}


def _written(comment_id: Optional[int], message: Optional[str] = None) -> dict:
    return {"comment.id": comment_id, "message": message} if message else {"comment.id": comment_id}


def _w_skipped(comment_id: Optional[int], reason: str, message: Optional[str] = None) -> b.Outcome:
    return b.Outcome("skipped", reason, _written(comment_id, message), attempts=0)


def _w_failed(comment_id: int, reason: str, message: str) -> b.Outcome:
    return b.Outcome("failed", reason, _written(comment_id, message))


def _w_ok(comment_id: int, message: Optional[str] = None) -> b.Outcome:
    return b.Outcome("ok", None, _written(comment_id, message), produced=(("comment", comment_id),))


async def _writable(ctx: b.RunContext, flags: bool) -> tuple[Optional[CmComment], Optional[b.Outcome]]:
    """Commentaire du déclencheur et droit d'agir sur son compte ; `flags` : porte des étiquettes de son tiroir."""
    c = await trigger_comment(ctx)
    if c is None:
        return None, _w_skipped((ctx.vars.get("trigger") or {}).get("comment.id"), R.NOT_FOUND)
    if not can_edit(ctx, c):
        return c, _w_skipped(c.id, R.ACCESS_REMOVED)
    if flags and not await cm_flags.drawer_open(ctx.db, cm_flags.row_drawer(c)):
        return c, _w_skipped(c.id, R.FLAGS_OFF)
    return c, None


def _keys(params: dict) -> list[str]:
    return list(dict.fromkeys(str(k or "").strip().lower() for k in params.get("flags") or [] if str(k or "").strip()))


async def _poses(ctx: b.RunContext, c: CmComment, keys: list[str]) -> dict[str, CmCommentFlag]:
    """{clé: pose} des étiquettes `keys` sur `c`, pierres tombales comprises (étiquettes système ou de son tiroir)."""
    here = or_(CmFlag.created_by == "system", cm_flags.drawer_where(CmFlag, cm_flags.row_drawer(c)))
    stmt = (select(CmFlag.key, CmCommentFlag).join(CmFlag, CmFlag.id == CmCommentFlag.flag_id)
            .where(CmCommentFlag.comment_id == c.id, CmFlag.key.in_(keys), here))
    return {key: pose for key, pose in (await ctx.db.execute(stmt.execution_options(populate_existing=True))).all()}


async def _flag_plan(ctx: b.RunContext, params: dict) -> tuple[Optional[CmComment], dict, Optional[b.Outcome]]:
    """(commentaire, arguments de `cm_flags.set_flags`, refus), sans rien écrire. Étiquettes du tiroir réservées à
    d'autres comptes : écartées (toutes : `not_supported`). Toutes les autres déjà posées, ou retirées par une personne
    (jamais reposées) : `already_present`, ou `removed` si l'une est une pierre tombale ; seules les autres sont posées
    (une pose d'une autre règle garde son client)."""
    c, refused = await _writable(ctx, flags=True)
    if refused is not None:
        return c, {}, refused
    idents = await cm_flags.own_identities(ctx.db, cm_flags.row_drawer(c))
    if cm_flags.is_own(c.platform, c.author, c.author_id, idents):
        return c, {}, _w_skipped(c.id, R.OWN_COMMENT)
    keys = _keys(params)
    if not keys:
        return c, {}, _w_failed(c.id, R.INVALID, "Choisissez au moins une étiquette.")
    cat = await cm_flags.comment_catalog(ctx.db, c)
    unknown = [k for k in keys if k not in cat or cat[k].status not in cm_flags.LIVE]
    # `community.flags` propose tout le tiroir : une étiquette ciblée sur un autre compte n'est pas une erreur.
    live = {f.key for f in await cm_flags.drawer_flags(ctx.db, cm_flags.row_drawer(c))} if unknown else set()
    bad = [k for k in unknown if k not in live]
    if bad:
        return c, {}, _w_failed(c.id, R.INVALID, f"{cm_flags.MESSAGES['unknown_flag']} ({bad[0][:40]})")
    elsewhere = f"{OTHER_ACCOUNTS} ({', '.join(unknown)})" if unknown else None
    keys = [k for k in keys if k not in unknown]
    if not keys:
        return c, {}, _w_skipped(c.id, R.NOT_SUPPORTED, elsewhere)
    poses = await _poses(ctx, c, keys)
    removed = sorted(k for k, p in poses.items() if p.removed_at is not None)
    note = "; ".join(filter(None, [f"{REMOVED_BY_PERSON} ({', '.join(removed)})" if removed else None, elsewhere]))
    if all(k in poses for k in keys):
        return c, {}, _w_skipped(c.id, R.REMOVED if removed else R.ALREADY_PRESENT, note or None)
    items = [{"key": k, "value": params.get("value")} for k in keys if k not in poses]
    return c, {"items": items, "cat": cat, "idents": idents, "note": note or None}, None


async def _flag_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    """Pose en source « rule » (client « chain:<règle> ») : ne remplace jamais une pose d'une personne ou d'une IA."""
    c, plan, refused = await _flag_plan(ctx, params)
    if refused is not None:
        return refused
    await cm_flags.set_flags(ctx.db, c, plan["items"], source="rule", client=f"chain:{ctx.rule_id}",
                             user_id=ctx.owner.id, cat=plan["cat"], idents=plan["idents"])
    # Pas de validation ici : l'événement « étiqueté » et la trace du commentaire produit (anti-boucle) sont validés
    # ensemble par le moteur ; validé seul, l'événement pourrait redéclencher cette règle depuis un autre worker.
    return _w_ok(c.id, plan["note"])


async def _flag_dry(ctx: b.RunContext, params: dict) -> b.Outcome:
    c, plan, refused = await _flag_plan(ctx, params)
    return refused or _w_ok(c.id, plan["note"])


def _kept(locked: list[str], other: Optional[list[str]] = None) -> Optional[str]:
    parts = ([f"{FLAG_LOCKED} ({', '.join(sorted(locked))})"] if locked else []) + (other or [])
    return "; ".join(parts) or None


async def _unflag_plan(ctx: b.RunContext, params: dict
                       ) -> tuple[Optional[CmComment], list[str], list[str], Optional[b.Outcome]]:
    """(commentaire, clés à retirer, clés gardées, refus), sans rien écrire. Seule une pose non confirmée
    d'une automatisation se retire ; aucune : `flag_locked` si l'une des étiquettes est posée autrement, sinon
    `already_present` (rien à retirer)."""
    c, refused = await _writable(ctx, flags=True)
    if refused is not None:
        return c, [], [], refused
    keys = _keys(params)
    if not keys:
        return c, [], [], _w_failed(c.id, R.INVALID, "Choisissez au moins une étiquette.")
    active = {k: p for k, p in (await _poses(ctx, c, keys)).items() if p.removed_at is None}
    removable = [k for k, p in active.items() if p.source == "rule" and p.confirmed_at is None]
    locked = sorted(set(active) - set(removable))
    if not removable:
        return c, [], locked, _w_skipped(c.id, R.FLAG_LOCKED if locked else R.ALREADY_PRESENT, _kept(locked))
    return c, removable, locked, None


async def _unflag_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    c, removable, locked, refused = await _unflag_plan(ctx, params)
    if refused is not None:
        return refused
    comment_id, done, other = c.id, [], []
    for key in removable:
        try:
            await cm_flags.remove_flag(ctx.db, c, key, source="rule", user_id=ctx.owner.id)
            done.append(key)
        except cm_flags.FlagError as e:
            # Confirmée par une personne ou étiquette supprimée entre la lecture et le retrait : les retraits déjà
            # faits restent.
            if e.code == "flag_locked":
                locked.append(key)
            else:
                other.append(f"{cm_flags.MESSAGES.get(e.code, e.code)} ({key})")
    await ctx.db.commit()
    if not done:
        return _w_skipped(comment_id, R.FLAG_LOCKED if locked else R.ALREADY_PRESENT, _kept(locked, other))
    return _w_ok(comment_id, _kept(locked, other))


async def _unflag_dry(ctx: b.RunContext, params: dict) -> b.Outcome:
    c, _, locked, refused = await _unflag_plan(ctx, params)
    return refused or _w_ok(c.id, _kept(locked))


async def _mark_plan(ctx: b.RunContext, params: dict) -> tuple[Optional[CmComment], Optional[str], Optional[b.Outcome]]:
    c, refused = await _writable(ctx, flags=False)
    if refused is not None:
        return c, None, refused
    kind = MARK_KINDS.get(str(params.get("status") or ""))
    if kind is None:
        return c, None, _w_failed(c.id, R.INVALID, "Choisissez le statut.")
    if c.status != "new" or c.pending_action:
        return c, None, _w_skipped(c.id, R.ALREADY_PRESENT, DONE)
    return c, kind, None


async def _mark_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    """Statut changé comme par une règle de mot-clé : « Lu » sans « Traité MCP » ; « contacté » aussi pour les autres
    commentaires « à traiter » de la même personne sur ce compte."""
    c, kind, refused = await _mark_plan(ctx, params)
    if refused is not None:
        return refused
    comment_id = c.id
    acc = await inbox.account_of(ctx.db, c.platform, c.account_id)
    try:
        await actions.perform(ctx.db, ctx.tenant, c, acc, kind, None, actor=ctx.owner.id, via=f"chain:{ctx.rule_id}")
    except HTTPException:
        return _w_skipped(comment_id, R.ACCESS_REMOVED)
    return _w_ok(comment_id)


async def _mark_dry(ctx: b.RunContext, params: dict) -> b.Outcome:
    c, _, refused = await _mark_plan(ctx, params)
    return refused or _w_ok(c.id)


WRITES: dict[str, dict[str, Run]] = {
    "flag": {"run": _flag_run, "dry_run": _flag_dry},
    "unflag": {"run": _unflag_run, "dry_run": _unflag_dry},
    "mark": {"run": _mark_run, "dry_run": _mark_dry},
}
