"""Exécution de `community.dm.send` : message privé à la personne du déclencheur, par `cm_inbox_auto_messages`.

Le destinataire n'est jamais saisi : l'expéditeur du message déclencheur (`dm.sender_id`, compte `dm.account`), ou
l'auteur du commentaire déclencheur (`comment.author_id`, compte du commentaire relu dans le tiroir). Contrôles
propres à la brique, dans l'ordre, le premier qui refuse donne le résultat :
1. déclencheur sans message ni commentaire : failed invalid ; commentaire introuvable dans le tiroir, expéditeur ou
   auteur absent : skipped not_found ; plateforme autre que celle de `send_dm` (Instagram), qu'elle vienne du compte,
   de `dm.platform` ou du commentaire, ou qui n'envoie pas de message par id de la personne : skipped not_supported ;
2. texte rendu vide ou de plus de `cm_inbox_auto_messages.MAX_TEXT` caractères : failed invalid ;
3. déclencheur commentaire : gardes de la réponse privée (`cm_inbox_actions.auto_guard`).
Puis `send_dm` (droits, mode du compte, permission, fenêtre de 24 h, réservation, limite de débit, conversation, un
seul envoi). Un commentaire n'a pas l'heure d'un message reçu : la fenêtre est lue dans la conversation.

L'essai s'arrête à `dm_refusal` sans heure de message : il rejoue des messages passés, que la fenêtre de 24 h
refuserait tous aujourd'hui. Rien n'est écrit, appelé ni compté."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from src.models.cm import CmComment
from src.services import cm_bricks as b
from src.services import cm_inbox_actions as actions
from src.services import cm_inbox_auto_messages as auto
from src.services import platforms
from src.services.bricks._community_common import Run, trigger_comment
from src.services.bricks.content_sources import parse_account

R = b.Reason
NO_TRIGGER = "Le déclencheur n'est ni un message privé ni un commentaire : rien ne dit à qui écrire."
NO_TEXT = "Écrivez le message."
TOO_LONG = f"Message trop long : {auto.MAX_TEXT} caractères au plus."


@dataclass(frozen=True)
class Recipient:
    account_id: int
    person_id: str
    at: Optional[str]
    comment: Optional[CmComment] = None


def _skipped(reason: str, message: Optional[str] = None) -> b.Outcome:
    return b.Outcome("skipped", reason, {"message": message} if message else {}, attempts=0)


def _failed(reason: str, message: Optional[str] = None) -> b.Outcome:
    return b.Outcome("failed", reason, {"message": message} if message else {})


def _sends_dm(platform: object) -> bool:
    # `send_dm` n'écrit que depuis un compte Instagram : une autre plateforme, même capable d'écrire par id, n'y
    # passe pas.
    adapter = platforms.find(str(platform or ""))
    return platform == auto.PLATFORM and adapter is not None and adapter.supports_dm_by_id


def _from_dm(trigger: dict) -> tuple[Optional[Recipient], Optional[b.Outcome]]:
    account = parse_account(trigger.get("dm.account"))
    sender = trigger.get("dm.sender_id")
    if account is None or not sender:
        return None, _skipped(R.NOT_FOUND)
    platform, account_id = account
    if not _sends_dm(platform) or trigger.get("dm.platform") not in (None, platform):
        return None, _skipped(R.NOT_SUPPORTED)
    return Recipient(account_id, str(sender), trigger.get("dm.received_at")), None


async def _from_comment(ctx: b.RunContext) -> tuple[Optional[Recipient], Optional[b.Outcome]]:
    c = await trigger_comment(ctx)
    if c is None or not c.author_id:
        return None, _skipped(R.NOT_FOUND)
    if not _sends_dm(c.platform):
        return None, _skipped(R.NOT_SUPPORTED)
    return Recipient(c.account_id, str(c.author_id), None, c), None


async def _recipient(ctx: b.RunContext) -> tuple[Optional[Recipient], Optional[b.Outcome]]:
    trigger = ctx.vars.get("trigger") or {}
    if "dm.account" in trigger or "dm.sender_id" in trigger:
        return _from_dm(trigger)
    if trigger.get("comment.id") is not None:
        return await _from_comment(ctx)
    return None, _failed(R.INVALID, NO_TRIGGER)


def _text(params: dict) -> tuple[str, Optional[b.Outcome]]:
    text = str(params.get("text") or "").strip()
    if not text:
        return "", _failed(R.INVALID, NO_TEXT)
    if len(text) > auto.MAX_TEXT:
        return "", _failed(R.INVALID, TOO_LONG)
    return text, None


async def _checked(ctx: b.RunContext, params: dict) -> tuple[Optional[Recipient], str, Optional[b.Outcome]]:
    """(destinataire, texte, refus) : contrôles 1 à 3, sans rien écrire ni appeler."""
    to, refused = await _recipient(ctx)
    if refused is not None:
        return None, "", refused
    text, refused = _text(params)
    if refused is not None:
        return None, "", refused
    if to.comment is not None:
        reason = await actions.auto_guard(ctx.db, to.comment, "private_reply")
        if reason is not None:
            return None, "", _skipped(reason)
    return to, text, None


def _outcome(got: actions.AutoResult) -> b.Outcome:
    if got.status == "ok":
        return b.Outcome("ok")
    if got.status == "skipped":
        return _skipped(got.reason, got.message)
    return _failed(got.reason, got.message)


async def _run(ctx: b.RunContext, params: dict) -> b.Outcome:
    to, text, refused = await _checked(ctx, params)
    if refused is not None:
        return refused
    return _outcome(await auto.send_dm(ctx.db, ctx.tenant, to.account_id, to.person_id, text, to.at,
                                       rule_id=ctx.rule_id, run_id=ctx.run_id))


async def _dry_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    to, _, refused = await _checked(ctx, params)
    if refused is not None:
        return refused
    got = await auto.dm_refusal(ctx.db, ctx.tenant, to.account_id, to.person_id, None, rule_id=ctx.rule_id)
    return b.Outcome("ok") if got is None else _outcome(got)


FUNCTIONS: dict[str, Run] = {"run": _run, "dry_run": _dry_run}
