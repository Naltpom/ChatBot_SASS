"""Conditions de Community sur le commentaire du déclencheur (`comment.id`), relu dans le tiroir de l'exécution :
un commentaire disparu ou d'un autre tiroir ne remplit aucune condition."""
from __future__ import annotations

from typing import Optional

from src.services import cm_bricks as b
from src.cm.apps.community.flags import service as cm_flags
from src.cm.apps.community.keywords import service as cm_keywords
from src.services.bricks.community import FLAGS
from src.services.bricks.community_triggers import comment_of

MATCH_LABELS = {"word": ("contient l'un des mots", "contains one of the words"),
                "exact": ("n'est que l'un des mots", "is only one of the words")}


def _comment_id(ctx: b.RunContext) -> Optional[int]:
    return (ctx.vars.get("trigger") or {}).get("comment.id")


async def _contains(ctx: b.RunContext, params: dict) -> bool:
    """Mêmes règles qu'une règle de mot-clé : mots nettoyés comme à son enregistrement, puis `matches` (mot entier)
    ou `matches_exact` (tout le commentaire)."""
    c = await comment_of(ctx, _comment_id(ctx))
    words = cm_keywords.clean_words(params.get("words") or [])
    if c is None or not words:
        return False
    if params.get("match") == "exact":
        return cm_keywords.matches_exact(c.text, words)
    return cm_keywords.matches(c.text, words)


async def _has_flag(ctx: b.RunContext, params: dict) -> bool:
    c = await comment_of(ctx, _comment_id(ctx))
    return c is not None and c.id in await cm_flags.flagged_with(ctx.db, [c.id], params.get("flags") or [])


_labels = list(MATCH_LABELS.values())

b.condition(
    "community.comment.contains", version=1, provider="community",
    label="Le commentaire contient", label_en="Comment contains",
    summary="si le commentaire contient {words}", summary_en="if the comment contains {words}",
    params={"type": "object", "required": ["words"], "properties": {
        "words": {"type": "array", "title": "Mots", "title_en": "Words",
                  "items": {"type": "string", "maxLength": 40}},
        "match": {"type": "string", "enum": list(MATCH_LABELS), "default": "word", "title": "Correspondance",
                  "title_en": "Match", "x-labels": [fr for fr, _ in _labels],
                  "x-labels_en": [en for _, en in _labels]}}},
    outputs={}, needs=("comment",), evaluate=_contains,
)

b.condition(
    "community.comment.has_flag", version=1, provider="community", feature="flags",
    label="Le commentaire porte une étiquette", label_en="Comment has a label",
    summary="si le commentaire porte {flags}", summary_en="if the comment has {flags}",
    params={"type": "object", "required": ["flags"], "properties": {"flags": FLAGS}},
    outputs={}, needs=("comment",), evaluate=_has_flag,
)
