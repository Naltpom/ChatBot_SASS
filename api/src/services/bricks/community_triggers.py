"""Déclencheurs de Community lus dans `cm_events` (`Outbox`) : commentaire reçu, étiquette posée, réponse d'une règle
de mot-clé envoyée, message privé reçu ; scruté (`Poll`) : commentaire sans réponse depuis X h. Ils sont tirés du
registre des plateformes (`_platform_made.producer`) : le filtre `platforms` n'offre que les plateformes qui ont une
boîte de réception (commentaires) ou qui envoient un message privé par id de la personne (message reçu). Source de
choix `community.keyword_rules`.

Les variables du commentaire sont relues sur le commentaire au moment de l'exécution, pas copiées dans l'événement :
l'événement ne porte ni le texte ni l'auteur (données des personnes qui commentent). Celui d'un message privé porte
l'expéditeur et l'heure, jamais le texte."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select

from src.models.cm import CmComment, CmKeywordRule
from src.models.cm_events import CmEvent
from src.services import cm_bricks as b
from src.services import cm_flags, platforms
from src.services import cm_inbox_waiting as waiting
from src.services import cm_service as cm
from src.services.bricks._platform_made import Adapters, producer
from src.services.bricks.community import FLAGS
from src.services.bricks.content_sources import FILTERS, account_value, matches

COMMENT_OUTPUTS = {
    "comment.id": "comment", "comment.text": "text", "comment.author": "text", "comment.author_id": "text",
    "comment.platform": "platform", "comment.account": "account", "comment.published_at": "datetime",
    "comment.is_reply": "bool", "video.title": "text", "video.url": "url",
}
DM_OUTPUTS = {"dm.platform": "platform", "dm.account": "account", "dm.sender_id": "text",
              "dm.received_at": "datetime"}
SOURCE_LABELS = {"human": ("une personne", "a person"), "ai": ("l'IA", "AI"),
                 "rule": ("une automatisation", "an automation")}
# Libellé d'une règle de mot-clé : ses premiers mots (une règle multilingue peut en avoir des dizaines).
RULE_LABEL_WORDS = 5


def filters(adapters: Adapters) -> dict:
    """Filtres communs des déclencheurs de Community : plateformes `adapters`, comptes (`x-filter` sur `platforms`),
    groupes."""
    labels = [a.label for a in adapters]
    return {
        "platforms": {"type": "array", "title": "Plateformes", "title_en": "Platforms",
                      "items": {"type": "string", "enum": [a.name for a in adapters], "x-labels": labels,
                                "x-labels_en": labels}},
        "accounts": {"type": "array", "title": "Comptes", "title_en": "Accounts",
                     "items": {"type": "string", "x-source": "accounts", "x-filter": "platforms"}},
        "groups": FILTERS["groups"],
    }


def _has_inbox(platform: object) -> bool:
    adapter = platforms.find(str(platform or ""))
    return adapter is not None and adapter.has_inbox


async def comment_matches(ctx: b.RunContext, params: dict, event: b.Emitted) -> bool:
    """Événement d'un commentaire du tiroir, sur une plateforme à boîte et un compte visible, retenu par `filters`."""
    return _has_inbox(event.data.get("platform")) and await matches(ctx, params, event)


async def comment_of(ctx: b.RunContext, comment_id: Optional[int]) -> Optional[CmComment]:
    """Commentaire du tiroir de l'exécution, None s'il n'existe plus ou n'est pas du tiroir."""
    if comment_id is None:
        return None
    return (await ctx.db.execute(select(CmComment).where(CmComment.id == comment_id, ctx.tenant.where(CmComment)))
            ).scalar_one_or_none()


async def comment_vars(ctx: b.RunContext, comment_id: Optional[int], event: b.Emitted) -> dict:
    """Variables `COMMENT_OUTPUTS` relues sur le commentaire ; commentaire disparu : plateforme et compte de
    l'événement, le reste vide."""
    c = await comment_of(ctx, comment_id)
    platform = c.platform if c else event.data.get("platform")
    account_id = c.account_id if c else event.data.get("account_id")
    return {
        "comment.id": comment_id, "comment.text": c.text if c else None, "comment.author": c.author if c else None,
        "comment.author_id": c.author_id if c else None, "comment.platform": platform,
        "comment.account": account_value(platform, account_id) if platform and account_id is not None else None,
        "comment.published_at": cm.iso(c.published_at) if c else None,
        "comment.is_reply": bool(c.parent_external_id) if c else None,
        "video.title": c.video_title if c else None, "video.url": c.video_url if c else None,
    }


def _subject_id(event: b.Emitted) -> Optional[int]:
    return event.subject[1] if event.subject and event.subject[0] == "comment" else None


async def _received_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    return await comment_vars(ctx, _subject_id(event), event)


def _posted(params: dict, event: b.Emitted) -> list[str]:
    posted = [str(k) for k in event.data.get("flags") or []]
    return [k for k in posted if k in params["flags"]] if params.get("flags") else posted


async def _flagged_matches(ctx: b.RunContext, params: dict, event: b.Emitted) -> bool:
    if params.get("sources") and event.data.get("source") not in params["sources"]:
        return False
    return bool(_posted(params, event)) and await comment_matches(ctx, params, event)


async def _flagged_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    return {**await comment_vars(ctx, _subject_id(event), event), "flags": _posted(params, event),
            "flag.source": event.data.get("source")}


async def _keyword_matches(ctx: b.RunContext, params: dict, event: b.Emitted) -> bool:
    if params.get("keyword_rule") is not None and event.data.get("rule_id") != params["keyword_rule"]:
        return False
    return await comment_matches(ctx, params, event)


async def _keyword_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    return {**await comment_vars(ctx, _subject_id(event), event), "keyword.rule_id": event.data.get("rule_id")}


async def _unanswered_matches(ctx: b.RunContext, params: dict, event: b.Emitted) -> bool:
    return event.data.get("hours") == params["hours"] and await comment_matches(ctx, params, event)


async def _unanswered_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    return {**await comment_vars(ctx, _subject_id(event), event), "comment.waiting_hours": event.data.get("hours")}


def _hours_param() -> dict:
    labels = [f"{h} h" for h in waiting.UNANSWERED_HOURS]
    return {"type": "integer", "enum": list(waiting.UNANSWERED_HOURS), "title": "Sans réponse depuis",
            "title_en": "Unanswered for", "x-labels": labels, "x-labels_en": labels}


def _sources_param() -> dict:
    return {"type": "array", "title": "Posée par", "title_en": "Set by",
            "items": {"type": "string", "enum": list(cm_flags.SOURCES),
                      "x-labels": [SOURCE_LABELS[s][0] for s in cm_flags.SOURCES],
                      "x-labels_en": [SOURCE_LABELS[s][1] for s in cm_flags.SOURCES]}}


def _sends_dm(platform: object) -> bool:
    adapter = platforms.find(str(platform or ""))
    return adapter is not None and adapter.supports_dm_by_id


async def _dm_matches(ctx: b.RunContext, params: dict, event: b.Emitted) -> bool:
    return _sends_dm(event.data.get("platform")) and await matches(ctx, params, event)


def _utc_naive(value: object) -> Optional[datetime]:
    try:
        at = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return at.astimezone(timezone.utc).replace(tzinfo=None) if at.tzinfo else at


async def _received_at(ctx: b.RunContext, event: b.Emitted) -> Optional[datetime]:
    """`data.at` ; absent ou illisible : heure d'écriture de la ligne de l'événement, retrouvée par sa clé dedup."""
    at = _utc_naive(event.data["at"]) if event.data.get("at") else None
    if at is None and event.dedup:
        at = (await ctx.db.execute(select(CmEvent.occurred_at).where(
            CmEvent.dedup == event.dedup, ctx.tenant.where(CmEvent)))).scalar_one_or_none()
    return at


async def _dm_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    platform, account_id = event.data.get("platform"), event.data.get("account_id")
    return {"dm.platform": platform,
            "dm.account": account_value(platform, account_id) if platform and account_id is not None else None,
            "dm.sender_id": event.data.get("sender_id"), "dm.received_at": cm.iso(await _received_at(ctx, event))}


def _trigger(key: str, source: Optional[b.Source] = None, needs: tuple[str, ...] = ("comment",),
             **fields) -> b.Brick:
    return b.Brick(key=key, kind="trigger", version=1, provider="community", needs=needs,
                   source=source or b.Outbox(), **fields)


def _dm_received(adapters: Adapters) -> Optional[b.Brick]:
    if not adapters:
        return None
    return _trigger("community.dm.received", needs=(),
                    label="Nouveau message privé", label_en="New direct message",
                    summary="quand un message privé arrive", summary_en="when a direct message arrives",
                    params={"type": "object", "properties": filters(adapters)}, outputs=dict(DM_OUTPUTS),
                    evaluate=_dm_matches, run=_dm_vars)


@producer
def _made(adapters: Adapters) -> tuple[Optional[b.Brick], ...]:
    return (*_comment_triggers(tuple(a for a in adapters if a.has_inbox)),
            _dm_received(tuple(a for a in adapters if a.supports_dm_by_id)))


def _comment_triggers(adapters: Adapters) -> tuple[b.Brick, ...]:
    if not adapters:
        return ()
    common = filters(adapters)
    return (
        _trigger("community.comment.received",
                 label="Nouveau commentaire", label_en="New comment",
                 summary="quand un commentaire arrive", summary_en="when a comment arrives",
                 params={"type": "object", "properties": common}, outputs=dict(COMMENT_OUTPUTS),
                 evaluate=comment_matches, run=_received_vars),
        _trigger("community.comment.flagged", feature="flags",
                 label="Commentaire étiqueté", label_en="Comment labelled",
                 summary="quand un commentaire est étiqueté", summary_en="when a comment is labelled",
                 params={"type": "object", "properties": {
                     "flags": FLAGS, "sources": _sources_param(), **common}},
                 outputs={**COMMENT_OUTPUTS, "flags": "json", "flag.source": "text"},
                 evaluate=_flagged_matches, run=_flagged_vars),
        _trigger("community.keyword.sent",
                 label="Réponse de mot-clé envoyée", label_en="Keyword reply sent",
                 summary="quand une règle de mot-clé répond", summary_en="when a keyword rule replies",
                 params={"type": "object", "properties": {
                     "keyword_rule": {"type": "integer", "x-source": "community.keyword_rules",
                                      "title": "Règle de mot-clé", "title_en": "Keyword rule"},
                     **common}},
                 outputs={**COMMENT_OUTPUTS, "keyword.rule_id": "integer"},
                 evaluate=_keyword_matches, run=_keyword_vars),
        _trigger(waiting.KEY, source=b.Poll(every=timedelta(minutes=5), fn=waiting.unanswered_events),
                 label="Commentaire sans réponse", label_en="Unanswered comment",
                 summary="quand un commentaire attend une réponse depuis {hours} h",
                 summary_en="when a comment has been waiting {hours} h for a reply",
                 params={"type": "object", "required": ["hours"], "properties": {"hours": _hours_param(), **common}},
                 outputs={**COMMENT_OUTPUTS, "comment.waiting_hours": "number"},
                 evaluate=_unanswered_matches, run=_unanswered_vars, history=waiting.unanswered_events),
    )


def _rule_label(r: CmKeywordRule) -> str:
    words = [str(w) for w in r.words or []]
    more = "…" if len(words) > RULE_LABEL_WORDS else ""
    return ", ".join(words[:RULE_LABEL_WORDS]) + more or f"#{r.id}"


async def _keyword_rules(db, tenant) -> list[dict]:
    rows = (await db.execute(select(CmKeywordRule).where(tenant.where(CmKeywordRule)).order_by(CmKeywordRule.id))
            ).scalars()
    return [{"value": r.id, "label": _rule_label(r)} for r in rows]


b.source("community.keyword_rules", _keyword_rules)
