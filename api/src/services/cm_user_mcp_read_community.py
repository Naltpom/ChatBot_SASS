"""Outils de lecture Community du MCP utilisateur : comptes de la boîte de réception, commentaires et fils, messages
privés, étiquettes, règles de mots-clés. Chaque outil appelle la route de l'app par le pont et rend ses éléments,
réduits aux champs utiles (contrat : docs/CM_MCP_UTILISATEUR.md, « Outils en lecture »)."""
from __future__ import annotations

from typing import Annotated, Literal, Optional

from pydantic import Field

from src.services.cm_user_mcp import bridge, tool
from src.services.cm_user_mcp_read import (Account, Cursor, GroupId, Order, Search, account_key, drawer_of_account,
                                           first_found, in_all_drawers, params, perimeter, pick)

INBOX_ACCOUNTS = ("GET", "/api/cm/inbox/accounts")
COMMENTS = ("GET", "/api/cm/inbox/comments")
THREAD = ("GET", "/api/cm/inbox/comments/{comment_id}/thread")
CONVERSATIONS = ("GET", "/api/cm/inbox/conversations")
CONVERSATION = ("GET", "/api/cm/inbox/conversations/{conversation_id}")
FLAGS = ("GET", "/api/cm/flags")
KEYWORD_RULES = ("GET", "/api/cm/inbox/keyword-rules")
KEYWORD_TARGETS = ("GET", "/api/cm/inbox/keyword-targets")

COMMENT_FIELDS = ("id", "platform", "account_name", "author", "text", "like_count", "published_at", "status",
                  "reply_text", "replied_at", "private_replied_at", "pending", "error", "agent", "parent_id",
                  "media_id", "video_id", "video_title", "video_url", "flags", "reply_mode", "own", "keyword",
                  "video_refs")
FlagList = Annotated[Optional[str], Field(max_length=500, pattern=r"^[a-z0-9_,]+$",
                                          description="Clés d'étiquettes séparées par des virgules.")]
DmAccount = Annotated[str, Field(pattern=r"^(instagram|facebook):[0-9]{1,12}$",
                                 description="Compte à messages privés, « instagram:id » ou « facebook:id ».")]


def _comment(c: dict) -> dict:
    return {**pick(c, *COMMENT_FIELDS), "account": account_key(c.get("platform"), c.get("account_id"))}


def _dm_params(account: str, org_id: Optional[int]) -> dict:
    platform, _, account_id = account.partition(":")
    return params(platform=platform, account_id=int(account_id), org_id=org_id)


@tool(app="community", level="read", description=(
    "Comptes de la boîte de réception (les miens et ceux partagés avec moi) : commentaires à traiter (`new`) et ce que "
    "Chapote peut y faire (lire, répondre, masquer, réponse privée, messages ; `notice` dit pourquoi pas)."))
async def community_list_accounts(group_id: GroupId = None) -> dict:
    r = await bridge(*INBOX_ACCOUNTS, allow=[INBOX_ACCOUNTS], params=perimeter(None, group_id))
    return {"accounts": [{"account": account_key(a.get("platform"), a.get("id")), **a} for a in r.data or []]}


@tool(app="community", level="read", description=(
    "Commentaires reçus. `status` : todo (à traiter, défaut), new, replied, hidden, ignored (« Lu »), contacted, all. "
    "Filtres : recherche (texte, auteur, titre de la vidéo), compte, groupe, vidéo (`video_id` de "
    "content_list_videos), étiquettes (`flags` : au moins une, `no_flags` : aucune, `unclassified`, `unconfirmed`). "
    "Pages : `next_cursor`."))
async def community_list_comments(
        status: Literal["todo", "new", "replied", "hidden", "ignored", "contacted", "all"] = "todo",
        q: Search = None, sort: Literal["recent", "likes"] = "recent", order: Order = None,
        account: Account = None, group_id: GroupId = None,
        video_id: Annotated[Optional[int], Field(ge=1, description="Commentaires d'une vidéo relevée.")] = None,
        flags: FlagList = None, no_flags: FlagList = None,
        unclassified: Annotated[bool, Field(description="Seulement les commentaires à classer.")] = False,
        unconfirmed: Annotated[bool, Field(description="Seulement ceux à étiquette d'IA à confirmer.")] = False,
        limit: Annotated[int, Field(ge=1, le=100)] = 30, cursor: Cursor = None,
) -> dict:
    r = await bridge(*COMMENTS, allow=[COMMENTS], params={**perimeter(account, group_id), **params(
        status=status, q=q, sort=sort, order=order, videos=video_id, flags=flags, no_flags=no_flags,
        unclassified=unclassified or None, unconfirmed=unconfirmed or None, limit=limit, cursor=cursor)})
    return {"comments": [_comment(c) for c in r.data or []], "next_cursor": r.next_cursor}


@tool(app="community", level="read", description=(
    "Fil d'un commentaire : le commentaire de départ puis toutes ses réponses, dans l'ordre."))
async def community_comment_thread(
        comment_id: Annotated[int, Field(ge=1, description="Commentaire (community_list_comments).")]) -> dict:
    async def fetch(d):
        return (await bridge("GET", f"/api/cm/inbox/comments/{comment_id}/thread", allow=[THREAD],
                             params=params(org_id=d.org_id))).data
    _, rows = await first_found(fetch)
    return {"comments": [_comment(c) for c in rows or []]}


@tool(app="community", level="read", description=(
    "Conversations privées d'un compte Instagram ou Facebook (lues chez la plateforme) : interlocuteur, dernier "
    "message, date."))
async def community_list_conversations(account: DmAccount) -> dict:
    d = await drawer_of_account(account)
    r = await bridge(*CONVERSATIONS, allow=[CONVERSATIONS], params=_dm_params(account, d.org_id))
    return {"conversations": [pick(c, "id", "with", "with_id", "updated_at", "last", "last_from_me")
                              for c in r.data or []]}


@tool(app="community", level="read", description=(
    "Messages d'une conversation privée (lus chez la plateforme) ; `can_write` : la fenêtre de réponse est ouverte."))
async def community_get_conversation(
        account: DmAccount,
        conversation_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:~-]{1,300}$",
                                              description="Conversation (community_list_conversations).")],
) -> dict:
    d = await drawer_of_account(account)
    r = await bridge("GET", f"/api/cm/inbox/conversations/{conversation_id}", allow=[CONVERSATION],
                     params=_dm_params(account, d.org_id))
    data = r.data or {}
    return {"messages": data.get("messages") or [], "can_write": data.get("can_write"), "seen_at": data.get("seen_at")}


@tool(app="community", level="read", description=(
    "Catalogue des étiquettes de commentaires (système et de chaque tiroir) : clé, libellé, nature, mode de réponse "
    "(reply_mode), comptes et groupes visés. `account` : seulement celles qui s'appliquent à ce compte."))
async def community_list_flags(account: Account = None,
                               status: Literal["active", "proposed", "archived", "all"] = "active") -> dict:
    keep = ("id", "key", "label", "color", "kind", "description", "value_label", "reply_mode", "accounts", "groups",
            "status", "system", "can_edit", "owner", "mine")
    if account:
        d = await drawer_of_account(account)
        r = await bridge(*FLAGS, allow=[FLAGS], params=params(org_id=d.org_id, account=account, status=status))
        return {"flags": [pick({**f, **d.tag()}, *keep) for f in r.data or []]}

    async def fetch(d):
        return (await bridge(*FLAGS, allow=[FLAGS], params=params(org_id=d.org_id, status=status))).data or []
    rows = await in_all_drawers(fetch)
    seen, out = set(), []
    for f in rows:
        if f.get("system"):
            # Les étiquettes système reviennent dans chaque tiroir : une seule fois.
            if f.get("key") in seen:
                continue
            seen.add(f.get("key"))
        out.append(pick(f, *keep))
    return {"flags": out}


@tool(app="community", level="read", description=(
    "Règles de mots-clés (réponses automatiques) de chaque tiroir : mots, étiquettes et déclencheurs (`triggers`), "
    "messages privés et réponses publiques, comptes et groupes visés, envoi automatique, envois réussis ou en échec. "
    "`targets` : par tiroir, les comptes (« plateforme:id ») et groupes qu'une règle peut viser, et par plateforme "
    "ses déclencheurs et ses canaux de réponse (`replies` : dm = `messages`, public = `public_replies`)."))
async def community_list_keyword_rules() -> dict:
    async def fetch(d):
        return (await bridge(*KEYWORD_RULES, allow=[KEYWORD_RULES], params=params(org_id=d.org_id))).data or []

    async def fetch_targets(d):
        return [(await bridge(*KEYWORD_TARGETS, allow=[KEYWORD_TARGETS], params=params(org_id=d.org_id))).data or {}]
    return {"rules": await in_all_drawers(fetch), "targets": await in_all_drawers(fetch_targets)}
