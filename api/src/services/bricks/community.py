"""Briques de Community tirées du registre des plateformes (voir `_platform_made`)."""
from __future__ import annotations

from typing import Callable, Optional

from src.services import cm_bricks as b
from src.services.bricks._platform_made import Adapters, platform_param, producer, unavailable
from src.services.platforms.base import PlatformAdapter


def _community(adapters: Adapters, offers: Callable[[PlatformAdapter], bool], key: str, text: bool,
               **fields) -> Optional[b.Brick]:
    adapters = tuple(a for a in adapters if offers(a))
    if not adapters:
        return None
    props: dict = {"platform": platform_param(adapters)}
    if text:
        props["text"] = {"type": "string", "title": "Texte", "title_en": "Text"}
    return b.Brick(
        key=key, kind="action", version=1, provider="community",
        params={"type": "object", "required": ["text"] if text else [], "properties": props},
        needs=("comment",) if key.startswith("community.comment.") else (), available=unavailable, **fields,
    )


def _inbox(a: PlatformAdapter) -> bool:
    return a.has_inbox


def _private_reply(a: PlatformAdapter) -> bool:
    return a.supports_private_reply


def _dm(a: PlatformAdapter) -> bool:
    return a.supports_dm


@producer
def _made(adapters: Adapters) -> tuple[Optional[b.Brick], ...]:
    return (
        _community(adapters, _inbox, "community.comment.reply", True,
                   label="Répondre au commentaire", label_en="Reply to the comment",
                   summary="répondre « {text} »", summary_en="reply “{text}”",
                   outputs={"comment.id": "comment"}, effect="publish", cost=b.Cost({"reply": 1})),
        _community(adapters, _inbox, "community.comment.hide", False,
                   label="Masquer le commentaire", label_en="Hide the comment",
                   summary="masquer le commentaire", summary_en="hide the comment",
                   outputs={}, effect="external"),
        _community(adapters, _inbox, "community.comment.unhide", False,
                   label="Réafficher le commentaire", label_en="Unhide the comment",
                   summary="réafficher le commentaire", summary_en="unhide the comment",
                   outputs={}, effect="external"),
        _community(adapters, _private_reply, "community.comment.private_reply", True,
                   label="Répondre en privé", label_en="Reply privately",
                   summary="répondre en privé « {text} »", summary_en="reply privately “{text}”",
                   outputs={}, effect="publish", cost=b.Cost({"dm": 1})),
        _community(adapters, _dm, "community.dm.send", True,
                   label="Envoyer un message privé", label_en="Send a direct message",
                   summary="envoyer « {text} » en message privé", summary_en="send “{text}” as a direct message",
                   outputs={}, effect="publish", cost=b.Cost({"dm": 1})),
    )
