"""Briques de publication et de commentaires tirées du registre des plateformes.

Relues à chaque `catalog()` : une plateforme ajoutée ou retirée de `platforms.ALL` (tests : `platforms.registered`)
change aussitôt les énumérations. Pour un même registre, ce sont les mêmes objets (le contrôle des clés en double
compare les briques par identité). Une brique qu'aucune plateforme n'offre n'est pas produite. Elles sont déclarées
sans `run` et indisponibles tant que leur service n'est pas branché.
"""
from __future__ import annotations

import functools
from typing import Callable, Optional

from src.services import cm_bricks as b
from src.services import platforms
from src.services.platforms.base import KNOWN_KINDS, PlatformAdapter

Adapters = tuple[PlatformAdapter, ...]


def _unavailable() -> bool:
    return False


def _platform_param(adapters: Adapters) -> dict:
    return {"type": "string", "enum": [a.name for a in adapters]}


def _publish(adapters: Adapters) -> Optional[b.Brick]:
    if not adapters:
        return None
    kinds = [k for k in KNOWN_KINDS if any(k in a.kinds for a in adapters)]
    return b.Brick(
        key="content.post.publish", kind="action", version=1, provider="content",
        label="Publier", label_en="Publish",
        summary="publier sur {platform}", summary_en="publish on {platform}",
        params={"type": "object", "required": ["platform", "kind"], "properties": {
            "platform": {**_platform_param(adapters), "x-kinds": {a.name: list(a.kinds) for a in adapters}},
            "kind": {"type": "string", "enum": kinds}}},
        outputs={"post.id": "post", "target.id": "target", "target.platform": "platform"},
        effect="publish", available=_unavailable,
    )


def _community(adapters: Adapters, offers: Callable[[PlatformAdapter], bool], key: str, text: bool,
               **fields) -> Optional[b.Brick]:
    adapters = tuple(a for a in adapters if offers(a))
    if not adapters:
        return None
    props: dict = {"platform": _platform_param(adapters)}
    if text:
        props["text"] = {"type": "string"}
    return b.Brick(
        key=key, kind="action", version=1, provider="community",
        params={"type": "object", "required": ["text"] if text else [], "properties": props},
        needs=("comment",) if key.startswith("community.comment.") else (), available=_unavailable, **fields,
    )


def _inbox(a: PlatformAdapter) -> bool:
    return a.has_inbox


def _private_reply(a: PlatformAdapter) -> bool:
    return a.supports_private_reply


def _dm(a: PlatformAdapter) -> bool:
    return a.supports_dm


@functools.lru_cache(maxsize=8)
def _made(adapters: Adapters) -> tuple[b.Brick, ...]:
    made = (
        _publish(adapters),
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
    return tuple(brick for brick in made if brick is not None)


@b.producer
def _bricks() -> tuple[b.Brick, ...]:
    return _made(platforms.ALL)
