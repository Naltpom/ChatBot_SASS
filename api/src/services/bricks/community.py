"""Briques de Community tirées du registre des plateformes (voir `_platform_made`) et source de choix
`community.flags`. Les actions sur un commentaire visent le commentaire du déclencheur (`needs`) ; `platforms`
restreint aux plateformes qui offrent l'action (vide : toutes). Répondre, répondre en privé, masquer et réafficher
s'exécutent par `_community_run`."""
from __future__ import annotations

from typing import Callable, Optional

from src.services import cm_bricks as b
from src.services import cm_flags
from src.services import cm_inbox_actions as actions
from src.services.bricks import _community_run as run
from src.services.bricks._platform_made import Adapters, platform_param, producer, unavailable
from src.services.platforms.base import PlatformAdapter

MARK_STATUSES = {"ignored": ("Lu", "Read"), "contacted": ("Contacté", "Contacted")}
FLAGS = {"type": "array", "items": {"type": "string"}, "x-source": "community.flags",
         "title": "Étiquettes", "title_en": "Labels"}
TEXT = {"type": "string", "maxLength": actions.MAX_TEXT, "title": "Texte", "title_en": "Text"}
SENT = {"comment.id": "comment", "queued": "bool"}
TOUCHED = {"comment.id": "comment"}


def _only_on(adapters: Adapters) -> dict:
    labels = [a.label for a in adapters]
    return {"type": "array", "title": "Seulement sur", "title_en": "Only on",
            "items": {"type": "string", "enum": [a.name for a in adapters], "x-labels": labels,
                      "x-labels_en": labels}}


def _on_comment(adapters: Adapters, offers: Callable[[PlatformAdapter], bool], kind: str, text: bool,
                **fields) -> Optional[b.Brick]:
    adapters = tuple(a for a in adapters if offers(a))
    if not adapters:
        return None
    props: dict = {"text": TEXT} if text else {}
    props["platforms"] = _only_on(adapters)
    return b.Brick(
        key=run.KEYS[kind], kind="action", version=1, provider="community",
        params={"type": "object", "required": ["text"] if text else [], "properties": props},
        needs=("comment",), outputs=SENT, **run.functions(kind), **fields,
    )


def _comment_write(key: str, params: dict, **fields) -> b.Brick:
    return b.Brick(key=key, kind="action", version=1, provider="community", params=params, needs=("comment",),
                   outputs=TOUCHED, effect="write", available=unavailable, **fields)


def _flags(adapters: Adapters) -> tuple[Optional[b.Brick], ...]:
    if not any(a.has_inbox for a in adapters):
        return None, None, None
    labels = list(MARK_STATUSES.values())
    status = {"type": "string", "enum": list(MARK_STATUSES), "title": "Statut", "title_en": "Status",
              "x-labels": [fr for fr, _ in labels], "x-labels_en": [en for _, en in labels]}
    return (
        _comment_write("community.comment.flag", {"type": "object", "required": ["flags"], "properties": {
                           "flags": FLAGS,
                           "value": {"type": "string", "maxLength": cm_flags.MAX_VALUE, "title": "Valeur",
                                     "title_en": "Value"}}},
                       feature="flags", label="Étiqueter le commentaire", label_en="Label the comment",
                       summary="étiqueter {flags}", summary_en="label {flags}"),
        _comment_write("community.comment.unflag", {"type": "object", "required": ["flags"],
                                                    "properties": {"flags": FLAGS}},
                       feature="flags", label="Retirer l'étiquette", label_en="Remove the label",
                       summary="retirer {flags}", summary_en="remove {flags}"),
        _comment_write("community.comment.mark", {"type": "object", "required": ["status"],
                                                  "properties": {"status": status}},
                       label="Changer le statut du commentaire", label_en="Set the comment status",
                       summary="marquer {status}", summary_en="mark as {status}"),
    )


def _dm_send(adapters: Adapters) -> Optional[b.Brick]:
    adapters = tuple(a for a in adapters if a.supports_dm)
    if not adapters:
        return None
    return b.Brick(
        key="community.dm.send", kind="action", version=1, provider="community",
        params={"type": "object", "required": ["text"], "properties": {
            "platform": platform_param(adapters), "text": {"type": "string", "title": "Texte", "title_en": "Text"}}},
        available=unavailable, label="Envoyer un message privé", label_en="Send a direct message",
        summary="envoyer « {text} » en message privé", summary_en="send “{text}” as a direct message",
        outputs={}, effect="publish", cost=b.Cost({"dm": 1}),
    )


def _inbox(a: PlatformAdapter) -> bool:
    return a.has_inbox


def _private_reply(a: PlatformAdapter) -> bool:
    return a.supports_private_reply


@producer
def _made(adapters: Adapters) -> tuple[Optional[b.Brick], ...]:
    return (
        _on_comment(adapters, _inbox, "reply", True,
                    label="Répondre au commentaire", label_en="Reply to the comment",
                    summary="répondre « {text} »", summary_en="reply “{text}”",
                    effect="publish", cost=b.Cost({"reply": 1})),
        _on_comment(adapters, _inbox, "hide", False,
                    label="Masquer le commentaire", label_en="Hide the comment",
                    summary="masquer le commentaire", summary_en="hide the comment", effect="external"),
        _on_comment(adapters, _inbox, "unhide", False,
                    label="Réafficher le commentaire", label_en="Unhide the comment",
                    summary="réafficher le commentaire", summary_en="unhide the comment", effect="external"),
        _on_comment(adapters, _private_reply, "private_reply", True,
                    label="Répondre en privé", label_en="Reply privately",
                    summary="répondre en privé « {text} »", summary_en="reply privately “{text}”",
                    effect="publish", cost=b.Cost({"dm": 1})),
        *_flags(adapters),
        _dm_send(adapters),
    )


async def _flag_choices(db, tenant) -> list[dict]:
    """Étiquettes système et actives du tiroir, une fois par clé (une vue combinée peut répéter une clé)."""
    seen: dict[str, str] = {}
    for f, _ in await cm_flags.catalog(db, tenant):
        seen.setdefault(f.key, f.label)
    return [{"value": key, "label": label} for key, label in seen.items()]


b.source("community.flags", _flag_choices)
