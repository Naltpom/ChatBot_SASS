"""Exécution des actions de Community sur un commentaire : répondre, répondre en privé, masquer, réafficher,
étiqueter, retirer une étiquette, changer le statut. Le sujet est le commentaire du déclencheur
(`trigger.comment.id`), relu dans le tiroir de l'exécution.

- `platforms` qui ne contient pas la plateforme du commentaire, ou plateforme qui n'offre pas l'action :
  `not_supported` ;
- texte rendu vide ou plus long que `cm_inbox_actions.MAX_TEXT` : `invalid` ;
- écritures YouTube de Chain plafonnées à `CHAIN_YOUTUBE_WRITES_PER_DAY` par tiroir sur 24 h glissantes, comptées sur le
  journal des étapes (chaque écriture coûte 50 unités du quota Google partagé par tout cm) : `quota` ;
- répondre, répondre en privé, masquer : `cm_inbox_actions.auto_perform` (gardes, une seule tentative, envoi réservé) ;
  texte plus long que la limite de la plateforme (`reply_max` de l'adaptateur) : `not_supported` ; permission pas
  accordée (réafficher compris) : `skipped`, rien n'est appelé ;
- réafficher : une seule tentative par l'API de la plateforme, sans réservation (réafficher deux fois ne change rien),
  seulement un commentaire masqué par une automatisation ou le jeton de service (masqué par une personne :
  `already_present`) ; un compte dont les actions reviennent à la routine ne la propose pas (la file ne connaît pas
  cette action) ;
- étiqueter, retirer : porte des étiquettes fermée pour le tiroir du commentaire : `flags_off` ; poses en source
  « rule » (`cm_flags.set_flags`, `cm_flags.remove_flag`) ; changer le statut : `cm_inbox_actions.perform`, au nom de
  la règle (via « chain:<règle> »). L'essai rend les mêmes refus sans rien écrire, hors la mise à jour des étiquettes
  système que peut valider la lecture du catalogue (`cm_flags.ensure_system_flags`).

Gardes de l'envoi (`auto_guard`) avant le plafond YouTube : un commentaire déjà traité n'est pas compté en `quota`.
Une action faite, mise en file ou à l'issue incertaine déclare le commentaire produit : aucun événement sur ce
commentaire ne redéclenche la règle. Si la validation qui suit un envoi incertain échoue, l'exécution échoue (erreur
interne du moteur, session annulée) ; la réservation de l'envoi reste : aucune automatisation ne le refait."""
from __future__ import annotations

from datetime import timedelta
from typing import Awaitable, Callable, Optional

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select, update

from src.core.time import utcnow
from src.models.cm import CmComment, CmCommentFlag, CmFlag
from src.models.cm_chain import CmChainRun, CmChainStep
from src.services import cm_access, cm_flags, platforms
from src.services import cm_bricks as b
from src.services import cm_inbox as inbox
from src.services import cm_inbox_actions as actions

R = b.Reason
CHAIN_YOUTUBE_WRITES_PER_DAY = 40
DAY = timedelta(hours=24)
KEYS = {"reply": "community.comment.reply", "private_reply": "community.comment.private_reply",
        "hide": "community.comment.hide", "unhide": "community.comment.unhide"}
WITH_TEXT = ("reply", "private_reply")
PERMISSION_PENDING = f"{R.PLATFORM_REFUSED}:permission_pending"
# Refus sans appel à la plateforme : hors du plafond YouTube.
NOT_CALLED = (f"{R.PLATFORM_REFUSED}:reconnect_required",)
HIDDEN_ELSEWHERE = ("Masqué hors d'une automatisation, ou action plus récente notée : réaffichez-le depuis la boîte "
                    "de réception.")
HIDING = ("Masquage d'une automatisation en cours ou à l'issue incertaine : réaffichez-le depuis la boîte de "
          "réception.")
REMOVED_BY_PERSON = "Étiquette retirée par une personne : une automatisation ne la repose pas."
OTHER_ACCOUNTS = "Étiquette réservée à d'autres comptes"
DONE = "Déjà traité : seul un commentaire à traiter change de statut."
FLAG_LOCKED = ("Étiquette posée par une personne ou une IA, ou confirmée : une automatisation ne retire que les "
               "étiquettes non confirmées posées par une automatisation.")
MARK_KINDS = {"ignored": "ignore", "contacted": "contacted"}
ROUTINE_UNHIDE = "Réafficher passe par l'API de la plateforme : réaffichez ce commentaire depuis la plateforme."

Run = Callable[[b.RunContext, dict], Awaitable[b.Outcome]]


def _offers(platform: str, kind: str) -> bool:
    known = platforms.find(platform)
    return known is not None and known.has_inbox and (kind != "private_reply" or known.supports_private_reply)


def _output(comment_id: Optional[int], queued: bool = False, message: Optional[str] = None) -> dict:
    out = {"comment.id": comment_id, "queued": queued}
    return {**out, "message": message} if message else out


def _skipped(comment_id: Optional[int], reason: str, message: Optional[str] = None) -> b.Outcome:
    return b.Outcome("skipped", reason, _output(comment_id, message=message), attempts=0)


def _failed(comment_id: int, reason: str, message: Optional[str] = None, produced: bool = False) -> b.Outcome:
    return b.Outcome("failed", reason, _output(comment_id, message=message),
                     produced=(("comment", comment_id),) if produced else ())


def _ok(comment_id: int, queued: bool = False) -> b.Outcome:
    return b.Outcome("ok", None, _output(comment_id, queued), produced=(("comment", comment_id),))


async def _comment(ctx: b.RunContext) -> Optional[CmComment]:
    comment_id = (ctx.vars.get("trigger") or {}).get("comment.id")
    if not isinstance(comment_id, int) or isinstance(comment_id, bool):
        return None
    stmt = select(CmComment).where(CmComment.id == comment_id, ctx.tenant.where(CmComment))
    # La session du moteur peut garder une copie périmée du commentaire : les gardes lisent la ligne en base.
    return (await ctx.db.execute(stmt.execution_options(populate_existing=True))).scalar_one_or_none()


def _text(kind: str, params: dict) -> tuple[Optional[str], Optional[str]]:
    """(texte nettoyé, message du refus)."""
    if kind not in WITH_TEXT:
        return None, None
    text = str(params.get("text") or "").strip()
    if not text:
        return None, "Écrivez la réponse."
    if len(text) > actions.MAX_TEXT:
        return None, f"Réponse trop longue : {actions.MAX_TEXT} caractères au plus."
    return text, None


async def youtube_writes(ctx: b.RunContext) -> int:
    """Écritures YouTube de Chain dans le tiroir sur 24 h glissantes : étapes faites, ou en échec après l'appel."""
    called = or_(CmChainStep.status == "ok", and_(CmChainStep.status == "failed", or_(
        CmChainStep.reason_code == R.SEND_UNCERTAIN,
        and_(CmChainStep.reason_code.like(f"{R.PLATFORM_REFUSED}:%"), CmChainStep.reason_code.not_in(NOT_CALLED)))))
    runs = select(CmChainRun.id).where(ctx.tenant.where(CmChainRun))
    stmt = (select(func.count()).select_from(CmChainStep)
            .join(CmComment, CmComment.id == CmChainStep.output["comment.id"].as_integer())
            .where(CmChainStep.run_id.in_(runs), CmChainStep.brick_key.in_(list(KEYS.values())),
                   CmChainStep.started_at >= utcnow() - DAY, CmComment.platform == "youtube",
                   ctx.tenant.where(CmComment), called))
    return int((await ctx.db.execute(stmt)).scalar_one())


async def _checked(ctx: b.RunContext, kind: str, params: dict
                   ) -> tuple[Optional[CmComment], Optional[str], Optional[b.Outcome]]:
    """(commentaire, texte, refus) : contrôles propres à la brique, sans rien écrire ni compter."""
    c = await _comment(ctx)
    if c is None:
        return None, None, _skipped((ctx.vars.get("trigger") or {}).get("comment.id"), R.NOT_FOUND)
    only = params.get("platforms") or []
    if (only and c.platform not in only) or not _offers(c.platform, kind):
        return c, None, _skipped(c.id, R.NOT_SUPPORTED)
    text, invalid = _text(kind, params)
    if invalid:
        return c, None, _failed(c.id, R.INVALID, invalid)
    return c, text, None


async def _quota(ctx: b.RunContext, c: CmComment) -> Optional[b.Outcome]:
    if c.platform == "youtube" and await youtube_writes(ctx) >= CHAIN_YOUTUBE_WRITES_PER_DAY:
        return _skipped(c.id, R.QUOTA)
    return None


def _outcome(comment_id: int, got: actions.AutoResult) -> b.Outcome:
    if got.status == "ok":
        return _ok(comment_id)
    if got.status == "queued":
        return _ok(comment_id, queued=True)
    if got.status == "skipped":
        return _skipped(comment_id, got.reason, got.message)
    return _failed(comment_id, got.reason, got.message, produced=got.reason == R.SEND_UNCERTAIN)


def _editor(ctx: b.RunContext, c: CmComment) -> bool:
    try:
        cm_access.require(ctx.tenant, "edit")
        cm_access.require_account(ctx.tenant, c.platform, c.account_id, "edit")
    except HTTPException:
        return False
    return True


def _unhide_guard(c: CmComment) -> Optional[b.Outcome]:
    """Rien à réafficher, ou masqué par une personne (statut « masqué » sans « Traité MCP » d'une automatisation ou du
    jeton de service), ou masquage réservé par une automatisation et pas conclu : `already_present`."""
    if c.status != "hidden" and c.agent_action != "hidden":
        return _skipped(c.id, R.ALREADY_PRESENT)
    if c.agent_action == "hidden" and c.agent_note == actions.RESERVED:
        return _skipped(c.id, R.ALREADY_PRESENT, HIDING)
    by = c.agent_processed_by or ""
    if c.agent_action != "hidden" or not (inbox.is_chain(by) or by == inbox.agent_client()):
        return _skipped(c.id, R.ALREADY_PRESENT, HIDDEN_ELSEWHERE)
    return None


def _unhide_refusal(c: CmComment, acc) -> Optional[b.Outcome]:
    guarded = _unhide_guard(c)
    if guarded is not None:
        return guarded
    if acc is None:
        return _skipped(c.id, R.ACCESS_REMOVED)
    caps = inbox.capabilities(c.platform, acc)
    if caps["source"] != "api":
        return _skipped(c.id, R.NOT_SUPPORTED, ROUTINE_UNHIDE)
    if not caps["hide"]:
        code = platforms.get(c.platform).inbox_pending_code("hide")
        return _skipped(c.id, PERMISSION_PENDING, inbox.PENDING[code])
    return None


async def _unhide(ctx: b.RunContext, c: CmComment, acc) -> b.Outcome:
    """Réaffiche `c` : verrouillé pendant les contrôles, puis validé avant l'appel (aucun verrou tenu pendant l'appel
    réseau). Fait : statut « à traiter » s'il est encore « masqué », et « Traité MCP » passé au nom de la règle comme
    « Remettre à traiter » s'il est encore noté « masqué » (une personne a pu changer l'un ou l'autre pendant
    l'appel)."""
    if not _editor(ctx, c):
        return _skipped(c.id, R.ACCESS_REMOVED)
    stmt = select(CmComment).where(CmComment.id == c.id, ctx.tenant.where(CmComment)).with_for_update()
    c = (await ctx.db.execute(stmt.execution_options(populate_existing=True))).scalar_one_or_none()
    if c is None:
        await ctx.db.commit()
        return _skipped(None, R.NOT_FOUND)
    refused = _unhide_refusal(c, acc)
    await ctx.db.commit()
    if refused is not None:
        return refused
    try:
        await platforms.get(c.platform).hide_comment(ctx.db, acc, c, False)
    except Exception as e:  # noqa: BLE001 - toute erreur de l'appel est classée, jamais rejouée
        uncertain, code, message = actions.platform_error(e)
        await ctx.db.commit()
        if uncertain:
            return _failed(c.id, R.SEND_UNCERTAIN, message, produced=True)
        return _failed(c.id, f"{R.PLATFORM_REFUSED}:{code}", message)
    await ctx.db.execute(update(CmComment).where(CmComment.id == c.id, CmComment.status == "hidden")
                         .values(status="new").execution_options(synchronize_session="fetch"))
    await ctx.db.execute(update(CmComment).where(CmComment.id == c.id, CmComment.agent_action == "hidden")
                         .values(agent_processed_at=utcnow(), agent_processed_by=f"chain:{ctx.rule_id}"[:48],
                                 agent_action="skipped", agent_note="unhidden")
                         .execution_options(synchronize_session="fetch"))
    await ctx.db.commit()
    return _ok(c.id)


def _run(kind: str) -> Run:
    async def run(ctx: b.RunContext, params: dict) -> b.Outcome:
        c, text, refused = await _checked(ctx, kind, params)
        if refused is not None:
            return refused
        acc = await inbox.account_of(ctx.db, c.platform, c.account_id)
        if kind == "unhide":
            return _unhide_guard(c) or await _quota(ctx, c) or await _unhide(ctx, c, acc)
        reason = await actions.auto_guard(ctx.db, c, kind)
        if reason is not None:
            return _skipped(c.id, reason)
        refused = await _quota(ctx, c)
        if refused is not None:
            return refused
        # Une validation qui échoue dans auto_perform annule la session et expire `c` : son id est lu avant.
        comment_id = c.id
        return _outcome(comment_id, await actions.auto_perform(ctx.db, ctx.tenant, c, acc, kind, text,
                                                               rule_id=ctx.rule_id))
    return run


def _dry_run(kind: str) -> Run:
    async def dry_run(ctx: b.RunContext, params: dict) -> b.Outcome:
        """Contrôles de la brique et gardes lues sur le commentaire, dans l'ordre de `run` ; rien n'est verrouillé,
        écrit ni appelé, et le plafond des réponses par heure n'est pas consommé."""
        c, text, refused = await _checked(ctx, kind, params)
        if refused is not None:
            return refused
        acc = await inbox.account_of(ctx.db, c.platform, c.account_id)
        if not _editor(ctx, c):
            return _skipped(c.id, R.ACCESS_REMOVED)
        if kind == "unhide":
            return _unhide_guard(c) or await _quota(ctx, c) or _unhide_refusal(c, acc) or _ok(c.id)
        reason = await actions.auto_guard(ctx.db, c, kind)
        if reason is not None:
            return _skipped(c.id, reason)
        refused = await _quota(ctx, c)
        if refused is not None:
            return refused
        got = actions.send_refusal(c, acc, kind, text)
        if got is not None:
            return _outcome(c.id, got)
        return _ok(c.id, queued=inbox.effective_caps(c.platform, acc, kind)["source"] == "routine")
    return dry_run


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
    c = await _comment(ctx)
    if c is None:
        return None, _w_skipped((ctx.vars.get("trigger") or {}).get("comment.id"), R.NOT_FOUND)
    if not _editor(ctx, c):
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


def functions(kind: str) -> dict[str, Run]:
    """`run` et `dry_run` de l'action `kind` (clé de `KEYS` ou de `WRITES`), à passer à la brique."""
    if kind in WRITES:
        return dict(WRITES[kind])
    return {"run": _run(kind), "dry_run": _dry_run(kind)}
