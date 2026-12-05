"""Briques de Content tirées du registre des plateformes (voir `_platform_made`)."""
from __future__ import annotations

from typing import Optional

from src.services import cm_bricks as b
from src.services.bricks._platform_made import Adapters, platform_param, producer, unavailable
from src.services.platforms.base import KNOWN_KINDS


def _publish(adapters: Adapters) -> Optional[b.Brick]:
    if not adapters:
        return None
    kinds = [k for k in KNOWN_KINDS if any(k in a.kinds for a in adapters)]
    return b.Brick(
        key="content.post.publish", kind="action", version=1, provider="content",
        label="Publier", label_en="Publish",
        summary="publier sur {platform}", summary_en="publish on {platform}",
        params={"type": "object", "required": ["platform", "kind"], "properties": {
            "platform": {**platform_param(adapters), "x-kinds": {a.name: list(a.kinds) for a in adapters}},
            "kind": {"type": "string", "enum": kinds}}},
        outputs={"post.id": "post", "target.id": "target", "target.platform": "platform"},
        effect="publish", available=unavailable,
    )


@producer
def _made(adapters: Adapters) -> tuple[Optional[b.Brick], ...]:
    return (_publish(adapters),)
