"""Exécution des actions de Community sur un commentaire : répondre, répondre en privé, masquer, réafficher ;
étiqueter, retirer une étiquette et changer le statut passent par `_community_write`. Le sujet est le commentaire du
déclencheur (`trigger.comment.id`), relu dans le tiroir de l'exécution.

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
  cette action). L'essai rend les mêmes refus sans rien écrire.

Gardes de l'envoi (`auto_guard`) avant le plafond YouTube : un commentaire déjà traité n'est pas compté en `quota`.
Une action faite, mise en file ou à l'issue incertaine déclare le commentaire produit : aucun événement sur ce
commentaire ne redéclenche la règle. Si la validation qui suit un envoi incertain échoue, l'exécution échoue (erreur
interne du moteur, session annulée) ; la réservation de l'envoi reste : aucune automatisation ne le refait."""
from __future__ import annotations

from datetime import timedelta
from typing import Optional

from sqlalchemy import and_, func, or_, select, update

from src.core.time import utcnow
from src.models.cm import CmComment
from src.models.cm_chain import CmChainRun, CmChainStep
from src.services import cm_bricks as b
from src.services import cm_inbox as inbox
from src.services import cm_inbox_actions as actions
from src.services import platforms
from src.services.bricks._community_common import Run, can_edit, trigger_comment
from src.services.bricks._community_write import DONE, FLAG_LOCKED, OTHER_ACCOUNTS, REMOVED_BY_PERSON, WRITES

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
ROUTINE_UNHIDE = "Réafficher passe par l'API de la plateforme : réaffichez ce commentaire depuis la plateforme."

# Lus par les tests et par `community` sur ce module, quel que soit celui qui les définit.
__all__ = ["CHAIN_YOUTUBE_WRITES_PER_DAY", "DONE", "FLAG_LOCKED", "HIDDEN_ELSEWHERE", "HIDING", "KEYS",
           "OTHER_ACCOUNTS", "REMOVED_BY_PERSON", "WRITES", "functions", "youtube_writes"]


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
    c = await trigger_comment(ctx)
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
    if not can_edit(ctx, c):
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
        if not can_edit(ctx, c):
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


def functions(kind: str) -> dict[str, Run]:
    """`run` et `dry_run` de l'action `kind` (clé de `KEYS` ou de `WRITES`), à passer à la brique."""
    if kind in WRITES:
        return dict(WRITES[kind])
    return {"run": _run(kind), "dry_run": _dry_run(kind)}
