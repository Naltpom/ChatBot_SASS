"""Outils d'écriture Community du MCP utilisateur : actions sur un commentaire, « Lu » en lot, étiquettes, règles de
mots-clés, messages privés, commentaire d'appel, relecture. Chaque outil appelle la route de l'app par le pont, au nom
de la personne et comme sa session (contrat : docs/CM_MCP_UTILISATEUR.md, « Outils Community »).

L'appel ponté ne porte ni cookie ni jeton de service : les routes le traitent comme une personne (poses d'étiquettes
« humaines »). Répondre, répondre en privé et masquer suivent en plus, au canal mcp, les gardes des automatisations
(services/cm_inbox_actions.perform) : refus 409 `own_comment`, `already_replied`, `already_present`,
`reply_blocked_by_flag` (étiquette « never »), `keyword_rule`, `send_uncertain`, sans paramètre pour passer outre. La
porte des étiquettes du tiroir reste celle de son propriétaire au canal app (cm_flags.user_open) ; les outils
d'étiquettes exigent en plus `flags` ouverte au canal mcp pour la personne qui appelle.
"""
from __future__ import annotations

from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field

from src.models.user import User
from src.services import cm_features, cm_user_mcp
from src.services import cm_inbox_actions as actions
from src.services import cm_keywords as kw
from src.services.cm_user_mcp import bridge, caller, note, tool
from src.services.cm_user_mcp_bridge import BridgeError
from src.services.cm_user_mcp_read import Account, Drawer, drawer_of_account, drawers, first_found, params, perimeter
from src.services.cm_user_mcp_read_community import DmAccount, _comment

COMMENT_ACTION = ("POST", "/api/cm/comments/{comment_id}/{action}")
READ = ("POST", "/api/cm/inbox/comments/read")
SYNC = ("POST", "/api/cm/inbox/sync")
SET_FLAGS = ("POST", "/api/cm/inbox/comments/{comment_id}/flags")
REMOVE_FLAG = ("DELETE", "/api/cm/inbox/comments/{comment_id}/flags/{key}")
CONFIRM_FLAG = ("POST", "/api/cm/inbox/comments/{comment_id}/flags/{key}/confirm")
FLAGS_BATCH = ("POST", "/api/cm/inbox/comments/flags/batch")
RULES = ("POST", "/api/cm/inbox/keyword-rules")
RULE_PATCH = ("PATCH", "/api/cm/inbox/keyword-rules/{rule_id}")
RULE_DELETE = ("DELETE", "/api/cm/inbox/keyword-rules/{rule_id}")
GROUPS = ("GET", "/api/cm/groups")
CONVERSATION_SEND = ("POST", "/api/cm/inbox/conversations/{conversation_id}/send")
DM_SEND = ("POST", "/api/cm/inbox/dm/send")
MEDIA_COMMENT = ("POST", "/api/cm/inbox/media/comment")
SEEN = ("POST", "/api/cm/inbox/messages/seen")

FLAGS_OFF_MCP = "Les étiquettes ne sont pas ouvertes aux assistants IA pour votre compte."
DM_MAX = 1000

CommentId = Annotated[int, Field(ge=1, description="Commentaire (community_list_comments).")]
FlagKey = Annotated[str, Field(pattern=r"^[a-z0-9_]{1,40}$", description="Clé d'étiquette (community_list_flags).")]
ReplyText = Annotated[str, Field(min_length=1, max_length=actions.MAX_TEXT, description="Texte de la réponse.")]
DmText = Annotated[str, Field(min_length=1, max_length=DM_MAX, description="Texte du message privé.")]
InstagramAccount = Annotated[str, Field(pattern=r"^instagram:[0-9]{1,12}$",
                                        description="Compte Instagram, « instagram:id » (content_list_accounts).")]
RuleId = Annotated[int, Field(ge=1, description="Règle de mots-clés (community_list_keyword_rules).")]
RecipientId = Annotated[str, Field(pattern=r"^[0-9]{1,30}$",
                                   description="Id de la personne chez la plateforme (`author_id` d'un commentaire, "
                                               "`with_id` d'une conversation).")]
RuleAccounts = Annotated[list[Annotated[str, Field(pattern=r"^[a-z_]{2,20}:[0-9]{1,12}$")]], Field(
    max_length=200, description="Comptes visés, « plateforme:id » parmi `targets[].accounts` de "
                                "community_list_keyword_rules.")]
RuleGroups = Annotated[list[Annotated[int, Field(ge=1)]], Field(max_length=100,
                                                                 description="Groupes de comptes visés.")]
Words = Annotated[list[Annotated[str, Field(min_length=1, max_length=100)]], Field(
    max_length=kw.MAX_WORDS, description="Mots déclencheurs (2 lettres ou plus).")]
Variants = Annotated[list[Annotated[str, Field(min_length=1, max_length=1000)]], Field(
    max_length=kw.MAX_VARIANTS,
    description="Variantes, une tirée au hasard ; {pseudo} et les références ({url_music}…) sont remplacés.")]
Triggers = Annotated[list[Literal[kw.TRIGGERS]], Field(
    min_length=1, max_length=len(kw.TRIGGERS),
    description="Ce qui déclenche la règle : comment (commentaires), dm (messages privés reçus, pour une règle "
                "`auto` seulement) ; chaque déclencheur doit être permis par un compte visé (`targets[].platforms`).")]
TriggerFlags = Annotated[list[FlagKey], Field(max_length=20, description="Étiquettes qui déclenchent aussi la règle.")]


class FlagPose(BaseModel):
    key: FlagKey
    value: Optional[str] = Field(None, max_length=200, description="Valeur, pour une étiquette qui en demande une.")


class BatchEntry(BaseModel):
    comment_id: CommentId
    flags: list[FlagPose] = Field(default_factory=list, max_length=30)
    none: bool = Field(False, description="« Rien à signaler » : classé sans étiquette.")


async def _flags_open_for_caller() -> None:
    """Réglages mcp de `flags` de la personne qui appelle, sans son état app : la porte app est celle du propriétaire
    du tiroir, vérifiée par la route."""
    async with cm_user_mcp.SessionFactory() as db:
        user = await db.get(User, caller().person.id)
        open_ = user is not None and await cm_features.mcp_setting_allows(db, user, "flags")
    if not open_:
        raise BridgeError(403, FLAGS_OFF_MCP, code="feature_off")


async def _act(comment_id: int, action: str, text: Optional[str] = None) -> dict:
    """POST /comments/{id}/{action} dans le tiroir du commentaire (premier tiroir qui le trouve : un 404 précède toute
    écriture)."""
    async def run(d: Drawer):
        return (await bridge("POST", f"/api/cm/comments/{comment_id}/{action}", allow=[COMMENT_ACTION],
                             params=params(org_id=d.org_id), json={"text": text} if text is not None else None)).data
    _, data = await first_found(run)
    note(f"comment:{comment_id}")
    return _comment(data or {})


@tool(app="community", level="write", open_world=True, description=(
    "Répond publiquement à un commentaire, sur la plateforme, au nom du compte (comme « Répondre » de l'app). Le "
    "commentaire passe en « replied ». Une seule tentative. Refusé (rien n'est envoyé) : already_replied (déjà une "
    "réponse, en file ou de l'un de vos comptes dans le fil), keyword_rule (une règle de mot-clé y répond), "
    "reply_blocked_by_flag (étiquette « jamais »), own_comment, send_uncertain (envoi précédent non confirmé, jamais "
    "refait) ; pour répondre quand même, la personne passe par l'app."))
async def community_reply(comment_id: CommentId, text: ReplyText) -> dict:
    return await _act(comment_id, "reply", text)


@tool(app="community", level="write", open_world=True, description=(
    "Réponse privée à l'auteur d'un commentaire (message privé lié au commentaire, une seule fois par commentaire), "
    "comme « Réponse privée » de l'app. Une seule tentative. Refusée (rien n'est envoyé) : already_replied (réponse "
    "privée déjà envoyée ou en file), keyword_rule, reply_blocked_by_flag (étiquette « jamais »), own_comment, "
    "send_uncertain (envoi précédent non confirmé, jamais refait)."))
async def community_private_reply(comment_id: CommentId, text: ReplyText) -> dict:
    return await _act(comment_id, "private-reply", text)


@tool(app="community", level="write", destructive=True, open_world=True, description=(
    "Masque un commentaire pour tout le monde sur la plateforme (« Masquer le commentaire »). Pour le démasquer : "
    "community_reopen. Refusé : already_present (déjà masqué, en cours de masquage, ou réaffiché par une personne), "
    "own_comment, send_uncertain (masquage précédent non confirmé, jamais refait)."))
async def community_hide(comment_id: CommentId) -> dict:
    return await _act(comment_id, "hide")


@tool(app="community", level="write", open_world=True, description=(
    "« Remettre à traiter » : le commentaire repasse à traiter ; masqué, il est démasqué (de nouveau visible sur la "
    "plateforme), comme dans l'app."))
async def community_reopen(comment_id: CommentId) -> dict:
    return await _act(comment_id, "reopen")


@tool(app="community", level="write", idempotent=True, description=(
    "« Lu » : traité sans réponse (statut « ignored »), rien n'est envoyé."))
async def community_ignore(comment_id: CommentId) -> dict:
    return await _act(comment_id, "ignore")


@tool(app="community", level="write", idempotent=True, description=(
    "« Marquer comme contacté » : l'auteur a été contacté à la main ; ses autres commentaires à traiter sur ce compte "
    "aussi."))
async def community_mark_contacted(comment_id: CommentId) -> dict:
    return await _act(comment_id, "contacted")


@tool(app="community", level="write", idempotent=True, description=(
    "« Lu » en lot : ces commentaires à traiter passent en « ignored », sur les comptes où je peux agir (une réponse "
    "en file pour la routine n'est pas touchée). Rend le nombre de commentaires changés."))
async def community_mark_read(
        comment_ids: Annotated[list[Annotated[int, Field(ge=1)]], Field(min_length=1, max_length=500,
                                                                       description="Commentaires à marquer.")],
) -> dict:
    r = await bridge(*READ, allow=[READ], params=perimeter(None, None), json={"ids": comment_ids})
    return {"count": (r.data or {}).get("count", 0)}


@tool(app="community", level="write", open_world=True, description=(
    "Relit tout de suite les commentaires chez les plateformes (bouton « Relire »), pour un compte ou pour tous mes "
    "tiroirs. Limité à quelques relectures par heure."))
async def community_sync(account: Account = None) -> dict:
    targets = [await drawer_of_account(account)] if account else await drawers()
    total, notices, errors = 0, set(), []
    for d in targets:
        data = (await bridge(*SYNC, allow=[SYNC], params=params(org_id=d.org_id))).data or {}
        total += data.get("comments") or 0
        notices |= set(data.get("notices") or [])
        errors += data.get("errors") or []
    return {"comments": total, "notices": sorted(notices), "errors": errors}



@tool(app="community", level="write", idempotent=True, description=(
    "Pose des étiquettes sur un commentaire, comme une personne dans l'app (pose confirmée). `none` : « rien à "
    "signaler » ; `replace` : retire aussi les étiquettes absentes de la liste. Rend le commentaire."))
async def community_set_flags(comment_id: CommentId,
                              flags: Optional[Annotated[list[FlagPose], Field(max_length=30)]] = None,
                              none: bool = False, replace: bool = False) -> dict:
    await _flags_open_for_caller()
    poses = [f.model_dump(exclude_none=True) for f in flags or []]
    r = await bridge("POST", f"/api/cm/inbox/comments/{comment_id}/flags", allow=[SET_FLAGS],
                     json={"flags": poses, "none": none, "replace": replace})
    note(f"comment:{comment_id}")
    return _comment(r.data or {})


@tool(app="community", level="write", idempotent=True, description=(
    "Retire une étiquette d'un commentaire ; une routine ne la reposera pas. Rend le commentaire."))
async def community_remove_flag(comment_id: CommentId, key: FlagKey) -> dict:
    await _flags_open_for_caller()
    r = await bridge("DELETE", f"/api/cm/inbox/comments/{comment_id}/flags/{key}", allow=[REMOVE_FLAG])
    note(f"comment:{comment_id}")
    return _comment(r.data or {})


@tool(app="community", level="write", idempotent=True, description=(
    "Confirme une étiquette posée par une IA sur un commentaire. Rend le commentaire."))
async def community_confirm_flag(comment_id: CommentId, key: FlagKey) -> dict:
    await _flags_open_for_caller()
    r = await bridge("POST", f"/api/cm/inbox/comments/{comment_id}/flags/{key}/confirm", allow=[CONFIRM_FLAG])
    note(f"comment:{comment_id}")
    return _comment(r.data or {})


@tool(app="community", level="write", idempotent=True, description=(
    "Étiquettes de plusieurs commentaires (200 au plus), chacun jugé à part : `ok`, ou `error` (not_found, "
    "feature_off, forbidden, own_comment, unknown_flag:<clé>, rate_limited)."))
async def community_flags_batch(items: Annotated[list[BatchEntry], Field(min_length=1, max_length=200)]) -> dict:
    await _flags_open_for_caller()
    body = {"items": [{"id": it.comment_id, "flags": [f.model_dump(exclude_none=True) for f in it.flags],
                       "none": it.none} for it in items]}
    r = await bridge(*FLAGS_BATCH, allow=[FLAGS_BATCH], json=body)
    return {"results": [{"comment_id": x.get("id"), "ok": x.get("ok"), "error": x.get("error"),
                         "flags": x.get("flags")} for x in r.data or []]}



async def _drawer_of_group(group_id: int) -> Drawer:
    """Tiroir où la personne voit ce groupe ; introuvable : le sien (la route refuse alors le groupe)."""
    found = await drawers()
    for d in found:
        rows = (await bridge(*GROUPS, allow=[GROUPS], params=params(org_id=d.org_id))).data or []
        if any(g.get("id") == group_id for g in rows):
            return d
    return found[0]


async def _rule_drawer(accounts: list[str], groups: list[int]) -> Drawer:
    """Tiroir d'une nouvelle règle : celui de son premier compte, sinon de son premier groupe. Comptes ou groupes d'un
    autre tiroir : la route les refuse, comme l'app qui ne propose que ceux du tiroir affiché."""
    if accounts:
        return await drawer_of_account(accounts[0])
    if groups:
        return await _drawer_of_group(groups[0])
    return (await drawers())[0]


@tool(app="community", level="write", description=(
    "Crée une règle de mots-clés (réponse automatique) : mots et/ou étiquettes déclencheurs, déclencheurs "
    "(`triggers`), messages privés et/ou réponses publiques selon les canaux des comptes visés "
    "(`targets[].platforms` de community_list_keyword_rules), comptes ou groupes visés (tous du même tiroir). "
    "Refus : unknown_trigger, unsupported_trigger (aucun compte visé ne permet ce déclencheur), public_missing, "
    "dm_missing (texte requis par les comptes visés). `auto` : envoi automatique, sinon les personnes sont listées "
    "à contacter à la main."))
async def community_create_keyword_rule(
        words: Optional[Words] = None, flags: Optional[TriggerFlags] = None,
        match: Literal["word", "exact"] = "word",
        per_post: Annotated[bool, Field(description="Une fois par personne ET par publication.")] = False,
        triggers: Optional[Triggers] = None, messages: Optional[Variants] = None,
        public_replies: Optional[Variants] = None, public_replies_new: Optional[Variants] = None,
        accounts: Optional[RuleAccounts] = None, groups: Optional[RuleGroups] = None, auto: bool = False,
) -> dict:
    d = await _rule_drawer(accounts or [], groups or [])
    body = {"words": words or [], "match": match, "flags": flags or [], "per_post": per_post,
            "messages": messages or [], "public_replies": public_replies or [],
            "public_replies_new": public_replies_new or [], "accounts": accounts or [], "groups": groups or [],
            "auto": auto}
    if triggers is not None:
        body["triggers"] = triggers
    r = await bridge(*RULES, allow=[RULES], params=params(org_id=d.org_id), json=body)
    data = r.data or {}
    note(f"keyword_rule:{data.get('id')}")
    return {**data, **d.tag()}


@tool(app="community", level="write", idempotent=True, description=(
    "Modifie une règle de mots-clés : seuls les champs donnés changent (`auto` : allumer ou couper l'envoi "
    "automatique ; liste vide : vide ce champ). Mêmes refus que community_create_keyword_rule."))
async def community_update_keyword_rule(
        rule_id: RuleId, words: Optional[Words] = None, flags: Optional[TriggerFlags] = None,
        match: Optional[Literal["word", "exact"]] = None, per_post: Optional[bool] = None,
        triggers: Optional[Triggers] = None, messages: Optional[Variants] = None,
        public_replies: Optional[Variants] = None, public_replies_new: Optional[Variants] = None,
        accounts: Optional[RuleAccounts] = None, groups: Optional[RuleGroups] = None, auto: Optional[bool] = None,
) -> dict:
    body = {k: v for k, v in {"words": words, "flags": flags, "match": match, "per_post": per_post,
                              "triggers": triggers, "messages": messages, "public_replies": public_replies,
                              "public_replies_new": public_replies_new, "accounts": accounts, "groups": groups,
                              "auto": auto}.items() if v is not None}

    async def run(d: Drawer):
        return (await bridge("PATCH", f"/api/cm/inbox/keyword-rules/{rule_id}", allow=[RULE_PATCH],
                             params=params(org_id=d.org_id), json=body)).data
    d, data = await first_found(run)
    note(f"keyword_rule:{rule_id}")
    return {**(data or {}), **d.tag()}


@tool(app="community", level="write", destructive=True, idempotent=True, description=(
    "Supprime une règle de mots-clés (ses envois passés restent faits)."))
async def community_delete_keyword_rule(rule_id: RuleId) -> dict:
    async def run(d: Drawer):
        return (await bridge("DELETE", f"/api/cm/inbox/keyword-rules/{rule_id}", allow=[RULE_DELETE],
                             params=params(org_id=d.org_id))).data
    _, data = await first_found(run)
    note(f"keyword_rule:{rule_id}")
    return data or {"ok": True}



def _account_params(account: str, d: Drawer) -> dict:
    platform, _, account_id = account.partition(":")
    return params(platform=platform, account_id=int(account_id), org_id=d.org_id)


@tool(app="community", level="write", open_world=True, description=(
    "Envoie un message privé dans une conversation Instagram ou Facebook (fenêtre de réponse ouverte : "
    "`can_write` de community_get_conversation)."))
async def community_send_message(
        account: DmAccount,
        conversation_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:~-]{1,300}$",
                                              description="Conversation (community_list_conversations).")],
        recipient_id: RecipientId, text: DmText,
) -> dict:
    d = await drawer_of_account(account)
    r = await bridge("POST", f"/api/cm/inbox/conversations/{conversation_id}/send", allow=[CONVERSATION_SEND],
                     params=_account_params(account, d), json={"recipient_id": recipient_id, "text": text})
    note(f"account:{account}")
    return r.data or {}


@tool(app="community", level="write", open_world=True, description=(
    "Message privé Instagram à une personne par son id (sans conversation connue), si elle a écrit au compte dans "
    "les dernières 24 h."))
async def community_send_dm(account: InstagramAccount, recipient_id: RecipientId, text: DmText) -> dict:
    d = await drawer_of_account(account)
    r = await bridge(*DM_SEND, allow=[DM_SEND], params=_account_params(account, d),
                     json={"recipient_id": recipient_id, "text": text})
    note(f"account:{account}")
    return r.data or {}


@tool(app="community", level="write", open_world=True, description=(
    "Commentaire d'appel du compte Instagram sous sa propre publication, épinglé si `pin` et si Instagram l'accepte."))
async def community_comment_media(
        account: InstagramAccount,
        media_id: Annotated[str, Field(pattern=r"^[0-9A-Za-z_]{1,100}$",
                                       description="Publication Instagram (`media_id` d'un commentaire).")],
        text: ReplyText, pin: bool = False,
) -> dict:
    d = await drawer_of_account(account)
    r = await bridge(*MEDIA_COMMENT, allow=[MEDIA_COMMENT], params=_account_params(account, d),
                     json={"media_id": media_id, "text": text, "pin": pin})
    note(f"account:{account}")
    return r.data or {}


@tool(app="community", level="write", idempotent=True, description=(
    "Marque comme lues mes notifications de messages privés (d'un compte, ou de tous)."))
async def community_messages_seen(account: Annotated[Optional[str], Field(
        pattern=r"^(instagram|facebook):[0-9]{1,12}$", description="Seulement ce compte (« instagram:id »).")] = None,
) -> dict:
    query = params(account_id=int(account.partition(":")[2])) if account else None
    r = await bridge(*SEEN, allow=[SEEN], params=query)
    return r.data or {"ok": True}
