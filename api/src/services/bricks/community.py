"""Briques de Community tirées du registre des plateformes (voir `_platform_made`) et source de choix
`community.flags`. Les actions sur un commentaire visent le commentaire du déclencheur (`needs`) ; `platforms`
restreint aux plateformes qui offrent l'action (vide : toutes). Les actions sur un commentaire s'exécutent par
`_community_run`, le message privé à la personne du déclencheur par `_community_dm`, le commentaire d'appel sous la
publication du déclencheur par `_community_media`."""
from __future__ import annotations

from typing import Callable, Optional

from src.services import cm_bricks as b
from src.services import cm_flags
from src.services import cm_inbox_actions as actions
from src.services import cm_inbox_auto_messages as auto_messages
from src.services.bricks import _community_dm as dm
from src.services.bricks import _community_media as media
from src.services.bricks import _community_run as run
from src.services.bricks._platform_made import Adapters, producer
from src.services.platforms.base import PlatformAdapter

MARK_STATUSES = {"ignored": ("Lu", "Read"), "contacted": ("Contacté", "Contacted")}
FLAGS = {"type": "array", "items": {"type": "string"}, "x-source": "community.flags",
         "title": "Étiquettes", "title_en": "Labels"}
TEXT = {"type": "string", "maxLength": actions.MAX_TEXT, "title": "Texte", "title_en": "Text"}
DM_TEXT = {**TEXT, "maxLength": auto_messages.MAX_TEXT}
CALL_TEXT = {**TEXT, "maxLength": auto_messages.MAX_COMMENT}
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


def _comment_write(kind: str, params: dict, **fields) -> b.Brick:
    return b.Brick(key=f"community.comment.{kind}", kind="action", version=1, provider="community", params=params,
                   needs=("comment",), outputs=TOUCHED, effect="write", **run.functions(kind), **fields)


def _flags(adapters: Adapters) -> tuple[Optional[b.Brick], ...]:
    if not any(a.has_inbox for a in adapters):
        return None, None, None
    labels = list(MARK_STATUSES.values())
    status = {"type": "string", "enum": list(MARK_STATUSES), "title": "Statut", "title_en": "Status",
              "x-labels": [fr for fr, _ in labels], "x-labels_en": [en for _, en in labels]}
    return (
        _comment_write("flag", {"type": "object", "required": ["flags"], "properties": {
                           "flags": FLAGS,
                           "value": {"type": "string", "maxLength": cm_flags.MAX_VALUE, "title": "Valeur",
                                     "title_en": "Value"}}},
                       feature="flags", label="Étiqueter le commentaire", label_en="Label the comment",
                       summary="étiqueter {flags}", summary_en="label {flags}"),
        _comment_write("unflag", {"type": "object", "required": ["flags"], "properties": {"flags": FLAGS}},
                       feature="flags", label="Retirer l'étiquette", label_en="Remove the label",
                       summary="retirer {flags}", summary_en="remove {flags}"),
        _comment_write("mark", {"type": "object", "required": ["status"], "properties": {"status": status}},
                       label="Changer le statut du commentaire", label_en="Set the comment status",
                       summary="marquer {status}", summary_en="mark as {status}"),
    )


def _dm_send(adapters: Adapters) -> Optional[b.Brick]:
    if not any(a.supports_dm_by_id for a in adapters):
        return None
    return b.Brick(
        key="community.dm.send", kind="action", version=1, provider="community",
        params={"type": "object", "required": ["text"], "properties": {"text": DM_TEXT}},
        label="Envoyer un message privé", label_en="Send a direct message",
        summary="envoyer « {text} » en message privé", summary_en="send “{text}” as a direct message",
        outputs={}, effect="publish", cost=b.Cost({"dm": 1}), **dm.FUNCTIONS,
    )


def _media_comment(adapters: Adapters) -> Optional[b.Brick]:
    if not any(a.supports_media_comment for a in adapters):
        return None
    return b.Brick(
        key="community.media.comment", kind="action", version=1, provider="community",
        params={"type": "object", "required": ["text"], "properties": {
            "text": CALL_TEXT,
            "pin": {"type": "boolean", "default": False, "title": "Épingler", "title_en": "Pin"}}},
        label="Commenter sous la publication", label_en="Comment under the post",
        summary="commenter « {text} » sous la publication", summary_en="comment “{text}” under the post",
        needs=("target",), outputs={"comment.id": "comment", "pinned": "bool"}, effect="publish",
        cost=b.Cost({"reply": 1}), **media.FUNCTIONS,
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
        _media_comment(adapters),
    )


async def _flag_choices(db, tenant) -> list[dict]:
    """Étiquettes système et actives du tiroir, une fois par clé (une vue combinée peut répéter une clé)."""
    seen: dict[str, str] = {}
    for f, _ in await cm_flags.catalog(db, tenant):
        seen.setdefault(f.key, f.label)
    return [{"value": key, "label": label} for key, label in seen.items()]


b.source("community.flags", _flag_choices)
