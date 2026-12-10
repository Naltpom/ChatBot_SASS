"""Outils d'écriture Content du MCP utilisateur : créer une publication (texte, ou vidéo de la bibliothèque), modifier,
publier maintenant, annuler, relancer, mettre en brouillon, programmer, ajouter un réseau, retirer du planning,
supprimer ; brouillons proposés de la bibliothèque ; titre et légende d'une vidéo de la bibliothèque. Chaque outil
appelle la route du bouton de l'app par le pont, qui garde ses contrôles et ses messages (contrat :
docs/CM_MCP_UTILISATEUR.md, « Outils Content »).

Le tiroir n'est jamais donné par l'assistant : celui des comptes visés (`GET /accounts`), de la publication ou de la
cible (déduit par la route), du brouillon proposé (`GET /proposals/{id}`) ou de la vidéo (premier tiroir qui l'a)."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, Optional

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

from src.i18n import tr
from src.services.cm_user_mcp import bridge, caller, note, tool
from src.services.cm_user_mcp_read import Cursor, account_key, across_drawers, clip, first_found, params, pick
from src.services.cm_user_mcp_read_content import _asset, _post, _target

ACCOUNTS = ("GET", "/api/cm/accounts")
CREATE = ("POST", "/api/cm/posts")
UPDATE_POST = ("PATCH", "/api/cm/posts/{post_id}")
DELETE_POST = ("DELETE", "/api/cm/posts/{post_id}")
HOLD = ("POST", "/api/cm/posts/{post_id}/hold")
SCHEDULE = ("POST", "/api/cm/posts/{post_id}/schedule")
ADD_TARGETS = ("POST", "/api/cm/posts/{post_id}/targets")
UPDATE_TARGET = ("PATCH", "/api/cm/targets/{target_id}")
PUBLISH_NOW = ("POST", "/api/cm/targets/{target_id}/publish-now")
CANCEL = ("POST", "/api/cm/targets/{target_id}/cancel")
RETRY = ("POST", "/api/cm/targets/{target_id}/retry")
REMOVE_PUBLISHED = ("DELETE", "/api/cm/targets/{target_id}/published")
PROPOSALS = ("GET", "/api/cm/proposals")
PROPOSAL = ("GET", "/api/cm/proposals/{proposal_id}")
DISMISS = ("POST", "/api/cm/proposals/{proposal_id}/dismiss")
ASSET = ("GET", "/api/cm/assets/{asset_id}")
UPDATE_ASSET = ("PATCH", "/api/cm/assets/{asset_id}")

MAX_TARGETS = 20
# Texte modifiable d'une cible déjà planifiée, par réseau : la même clé que le site (`editKey` du registre commun).
EDIT_KEY = {"tiktok": "title", "youtube": "title", "instagram": "caption", "threads": "text",
            "facebook": "description", "podcast": "title", "linkedin": "text"}

SPREAD = "Une publication ne vise que des comptes d'un même propriétaire : faites une publication par propriétaire."
VIDEO_NEEDS_ASSET = ("Une vidéo se programme ici depuis la bibliothèque (`asset_id`, content_list_assets) ; un fichier de "
                     "l'assistant ou d'une adresse : content_create_media_post.")
NOT_OPEN = "Ce brouillon a déjà été programmé ou écarté."
NO_TARGET = "Ce brouillon ne vise aucun compte : ouvrez-le pour choisir."

AccountKey = Annotated[str, Field(pattern=r"^[a-z_]{2,20}:[0-9]{1,12}$",
                                  description="Compte « plateforme:id » (content_list_accounts).")]
When = Annotated[Optional[datetime], Field(
    description="Heure de publication (ISO 8601 avec fuseau). Absente : tout de suite.")]
Options = Annotated[Optional[dict[str, Any]], Field(
    description="Réglages propres au réseau, comme dans l'app (ex. TikTok : mode, privacy_level, allow_comment ; "
                "YouTube : title, privacy_status ; Instagram : caption). Absent : texte commun de la publication.")]
NewTime = Annotated[Optional[datetime], Field(
    description="Nouvelle heure (ISO 8601 avec fuseau) ; absente : inchangée.")]
PostId = Annotated[int, Field(ge=1, description="Publication (content_list_posts).")]
TargetId = Annotated[int, Field(ge=1, description=(
    "Cible : la publication sur un compte (`targets` d'une publication)."))]
ProposalId = Annotated[int, Field(ge=1, description="Brouillon proposé (content_list_proposals).")]
OnlyTargets = Annotated[Optional[list[Annotated[int, Field(ge=1)]]], Field(
    max_length=MAX_TARGETS, description="Seulement ces cibles ; absent : toutes celles que je peux modifier.")]
Rights = Optional[Literal["public_domain", "protected", "unknown"]]
RightsNote = Annotated[Optional[str], Field(max_length=300, description="Note sur les droits (ex. « reprise »).")]
References = Annotated[Optional[dict[str, Optional[str]]], Field(
    max_length=30, description="Références {clé: valeur} du propriétaire (null efface une clé).")]


class TargetSpec(BaseModel):
    account: AccountKey
    scheduled_at: When = None
    options: Options = None


def _iso(when: Optional[datetime]) -> Optional[str]:
    return when.isoformat() if when is not None else None


def _refuse(text: str) -> ToolError:
    return ToolError(tr(text, caller().lang))


def _targets_body(targets: list[TargetSpec], kind_options: dict) -> list[dict]:
    out = []
    for t in targets:
        platform, _, account_id = t.account.partition(":")
        options = dict(t.options or {})
        if platform == "threads":
            options.update(kind_options)
        out.append({"platform": platform, "account_id": int(account_id), "scheduled_at": _iso(t.scheduled_at),
                    "options": options})
    return out


async def _drawer_of_accounts(accounts: list[str]) -> Optional[int]:
    """Tiroir commun des comptes visés, tel que la route l'attend (null = le mien, -N = celui de la personne N). Un
    compte que je ne vois pas n'en décide pas : la route le refusera avec son message."""
    r = await bridge(*ACCOUNTS, allow=[ACCOUNTS], params={"scope": "all"})
    known = {account_key(a.get("platform"), a.get("id")): a.get("org_id") for a in r.data or []}
    drawers = {known[a] for a in accounts if a in known}
    if len(drawers) > 1:
        raise _refuse(SPREAD)
    return next(iter(drawers), None)


def _ready(data: Any) -> dict:
    data = data or {}
    post = data.get("post")
    return {"post_id": data.get("post_id"), **({"post": _post(post, full=True)} if post else {})}


async def _target_action(method: str, route: tuple[str, str], target_id: int, json: Any = None) -> dict:
    r = await bridge(method, route[1].replace("{target_id}", str(target_id)), allow=[route], json=json)
    note(f"target:{target_id}")
    return r.data or {}


@tool(app="content", level="write", open_world=True, description=(
    "Crée une publication et la programme sur un ou plusieurs comptes (même propriétaire), comme « Nouvelle "
    "publication » de l'app : texte (Threads, Facebook ; sondage, texte long et fil sur Threads), ou vidéo de la "
    "bibliothèque (`asset_id`) ; un fichier de l'assistant ou d'une adresse : content_create_media_post. Sans heure, "
    "elle part tout de suite : confirmez avec la personne. `draft` : brouillon, rien ne part. Natures et réseaux "
    "permis : content_post_kinds."))
async def content_create_post(
        title: Annotated[str, Field(min_length=1, max_length=200, description="Titre (repère dans le planning).")],
        targets: Annotated[list[TargetSpec], Field(min_length=1, max_length=MAX_TARGETS,
                                                   description="Comptes visés, chacun avec son heure.")],
        caption: Annotated[str, Field(max_length=5000, description="Texte commun.")] = "",
        asset_id: Annotated[Optional[int], Field(ge=1, description="Vidéo de la bibliothèque.")] = None,
        kind: Annotated[Optional[Literal["video", "text", "poll", "long_text", "thread"]], Field(
            description="Nature ; absente : vidéo avec `asset_id`, sinon texte.")] = None,
        poll_choices: Annotated[Optional[list[Annotated[str, Field(max_length=100)]]], Field(
            max_length=10, description="Sondage (Threads) : les choix.")] = None,
        long_text: Annotated[Optional[str], Field(max_length=20000, description="Texte long (Threads).")] = None,
        thread: Annotated[Optional[list[Annotated[str, Field(max_length=1000)]]], Field(
            max_length=30, description="Fil (Threads) : les suites, dans l'ordre.")] = None,
        draft: Annotated[bool, Field(description="Brouillon : rien ne part avant content_schedule_post.")] = False,
        rights: Rights = None, rights_note: RightsNote = None, references: References = None,
) -> dict:
    kind = kind or ("video" if asset_id is not None else "text")
    if kind == "video" and asset_id is None:
        raise _refuse(VIDEO_NEEDS_ASSET)
    kind_options = {"poll": {"poll_choices": [c.strip() for c in poll_choices or []]},
                    "long_text": {"long_text": (long_text or "").strip()},
                    "thread": {"thread": [s.strip() for s in thread or []]}}.get(kind, {})
    org_id = await _drawer_of_accounts([t.account for t in targets])
    body: dict[str, Any] = {"org_id": org_id, "title": title, "caption": caption, "kind": kind, "draft": draft,
                            "targets": _targets_body(targets, kind_options)}
    if asset_id is not None:
        body["asset_id"] = asset_id
    body.update({k: v for k, v in (("rights", rights), ("rights_note", rights_note), ("references", references))
                 if v is not None})
    r = await bridge(*CREATE, allow=[CREATE], json=body)
    out = _ready(r.data)
    note(f"post:{out['post_id']}")
    return out


@tool(app="content", level="write", idempotent=True, description=(
    "Modifie une cible pas encore partie (brouillon, programmée, en pause) : son heure, son texte (légende "
    "Instagram, texte Threads, description Facebook, titre TikTok, YouTube et podcast) ou ses réglages."))
async def content_update_target(
        target_id: TargetId, scheduled_at: NewTime = None,
        text: Annotated[Optional[str], Field(max_length=5000, description="Nouveau texte de cette cible.")] = None,
        options: Options = None,
) -> dict:
    merged = dict(options or {})
    if text is not None:
        # Aucune route ne lit une cible seule : un PATCH vide (sans effet, mêmes contrôles) donne son réseau.
        current = await _target_action("PATCH", UPDATE_TARGET, target_id, json={})
        merged[EDIT_KEY.get(current.get("platform"), "caption")] = text
    body: dict[str, Any] = {}
    if scheduled_at is not None:
        body["scheduled_at"] = _iso(scheduled_at)
    if merged:
        body["options"] = merged
    return _target(await _target_action("PATCH", UPDATE_TARGET, target_id, json=body))


@tool(app="content", level="write", open_world=True, description=(
    "Publie tout de suite une cible programmée (« Publier maintenant »). Confirmez avec la personne avant."))
async def content_publish_now(target_id: TargetId) -> dict:
    return _target(await _target_action("POST", PUBLISH_NOW, target_id))


@tool(app="content", level="write", destructive=True, idempotent=True, description=(
    "Annule une cible pas encore partie, ou retire du planning une cible en échec ou un brouillon TikTok. Définitif "
    "pour les routines : elles ne la recréent pas. Confirmez avec la personne avant."))
async def content_cancel_target(target_id: TargetId) -> dict:
    return _target(await _target_action("POST", CANCEL, target_id))


@tool(app="content", level="write", open_world=True, description=(
    "Relance une cible en échec, tout de suite ou à l'heure donnée."))
async def content_retry_target(target_id: TargetId, scheduled_at: When = None) -> dict:
    return _target(await _target_action("POST", RETRY, target_id, json={"scheduled_at": _iso(scheduled_at)}))


@tool(app="content", level="write", destructive=True, idempotent=True, description=(
    "Retire du planning une publication déjà en ligne (« Supprimer » d'une cible publiée). Elle reste en ligne sur "
    "le réseau : rien n'y est supprimé. Définitif. Confirmez avec la personne avant."))
async def content_remove_published(target_id: TargetId) -> dict:
    return await _target_action("DELETE", REMOVE_PUBLISHED, target_id)


def _only(only_targets: Optional[list[int]]) -> dict:
    return {} if only_targets is None else {"only_targets": ",".join(str(i) for i in only_targets)}


async def _post_action(method: str, route: tuple[str, str], post_id: int, *, json: Any = None,
                       query: Optional[dict] = None) -> Any:
    r = await bridge(method, route[1].replace("{post_id}", str(post_id)), allow=[route], json=json, params=query)
    note(f"post:{post_id}")
    return r.data


@tool(app="content", level="write", idempotent=True, description=(
    "Met une publication programmée en brouillon (« Mettre en brouillon ») : ses cibles programmées attendent, rien "
    "ne part avant content_schedule_post."))
async def content_hold_post(post_id: PostId, only_targets: OnlyTargets = None) -> dict:
    return _post(await _post_action("POST", HOLD, post_id, query=_only(only_targets)) or {}, full=True)


@tool(app="content", level="write", open_world=True, description=(
    "Programme un brouillon : à `scheduled_at`, tout de suite (`now`), ou sinon chaque cible à son heure si elle est "
    "encore à venir."))
async def content_schedule_post(
        post_id: PostId,
        scheduled_at: Annotated[Optional[datetime], Field(description="Heure commune (ISO 8601 avec fuseau).")] = None,
        now: Annotated[bool, Field(description="Tout de suite. Confirmez avec la personne avant.")] = False,
) -> dict:
    data = await _post_action("POST", SCHEDULE, post_id, json={"scheduled_at": _iso(scheduled_at), "now": now})
    return _post(data or {}, full=True)


@tool(app="content", level="write", open_world=True, description=(
    "Ajoute des comptes à une publication existante (ex. TikTok ou YouTube à côté d'un Reel), mêmes règles qu'à la "
    "création ; un réseau déjà visé est ignoré et listé dans `skipped`."))
async def content_add_targets(
        post_id: PostId,
        targets: Annotated[list[TargetSpec], Field(min_length=1, max_length=MAX_TARGETS)],
) -> dict:
    data = await _post_action("POST", ADD_TARGETS, post_id, json={"targets": _targets_body(targets, {})}) or {}
    return {"added": [_target(t) for t in data.get("added") or []], "skipped": data.get("skipped") or [],
            "post": _post(data.get("post") or {}, full=True)}


@tool(app="content", level="write", idempotent=True, description=(
    "Modifie les droits d'auteur ou les références d'une publication, à tout statut."))
async def content_update_post(post_id: PostId, rights: Rights = None, rights_note: RightsNote = None,
                              references: References = None) -> dict:
    body = {k: v for k, v in (("rights", rights), ("rights_note", rights_note), ("references", references))
            if v is not None}
    return _post(await _post_action("PATCH", UPDATE_POST, post_id, json=body) or {}, full=True)


@tool(app="content", level="write", destructive=True, idempotent=True, description=(
    "Supprime une publication (« Supprimer » du planning) : ses cibles pas encore parties sont annulées, "
    "définitivement ; le fichier est effacé quand plus rien n'est à venir (`deleted`). Confirmez avec la personne "
    "avant."))
async def content_delete_post(post_id: PostId, only_targets: OnlyTargets = None) -> dict:
    return await _post_action("DELETE", DELETE_POST, post_id, query=_only(only_targets)) or {}


def _proposal(p: dict) -> dict:
    asset = p.get("asset") or {}
    return {**pick(p, "id", "status", "title", "scheduled_at", "when_from", "origin", "created_at", "options"),
            "caption": clip(p.get("caption")), "accounts": [a.get("key") for a in p.get("accounts") or []],
            "asset": pick(asset, "id", "name", "title", "duration_sec") if asset else None,
            **pick(p, "owner", "mine")}


@tool(app="content", level="read", description=(
    "Brouillons proposés par la bibliothèque (vidéos d'un dossier relié, à valider), de tous mes tiroirs, heure "
    "proposée d'abord. Pages : `next_cursor`."))
async def content_list_proposals(limit: Annotated[int, Field(ge=1, le=100)] = 30, cursor: Cursor = None) -> dict:
    async def fetch(d, inner, n):
        r = await bridge(*PROPOSALS, allow=[PROPOSALS], params=params(org_id=d.org_id, limit=n, cursor=inner))
        return r.data or [], r.next_cursor
    items, nxt = await across_drawers(fetch, cursor, limit)
    return {"proposals": [_proposal(p) for p in items], "next_cursor": nxt}


async def _open_proposal(proposal_id: int) -> dict:
    p = (await bridge("GET", f"/api/cm/proposals/{proposal_id}", allow=[PROPOSAL])).data or {}
    if p.get("status") != "open":
        raise _refuse(NOT_OPEN)
    return p


@tool(app="content", level="write", open_world=True, description=(
    "Programme un brouillon proposé, comme « Valider » dans l'app : vidéo, texte, comptes et heure du brouillon, "
    "réglages par compte complétés par `options` (ex. TikTok : qui peut voir la vidéo). Le brouillon passe « utilisé » "
    "au prochain passage de la bibliothèque."))
async def content_launch_proposal(
        proposal_id: ProposalId,
        scheduled_at: Annotated[Optional[datetime], Field(
            description="Autre heure (ISO 8601 avec fuseau) ; absente : celle du brouillon.")] = None,
        options: Annotated[Optional[dict[str, dict[str, Any]]], Field(
            max_length=MAX_TARGETS, description="Réglages ajoutés par compte {« plateforme:id »: {…}}.")] = None,
) -> dict:
    p = await _open_proposal(proposal_id)
    accounts = [a.get("key") for a in p.get("accounts") or [] if a.get("key")]
    if not accounts:
        raise _refuse(NO_TARGET)
    asset = p.get("asset") or {}
    saved, extra = p.get("options") or {}, options or {}
    when = scheduled_at.isoformat() if scheduled_at is not None else p.get("scheduled_at")
    targets = [{"platform": k.split(":")[0], "account_id": int(k.split(":")[1]), "scheduled_at": when,
                "options": {**(saved.get(k) or {}), **(extra.get(k) or {})}} for k in accounts]
    body = {"org_id": p.get("org_id"), "title": (p.get("title") or asset.get("title") or "Vidéo")[:200],
            "caption": p.get("caption") or "", "asset_id": asset.get("id"), "targets": targets}
    r = await bridge(*CREATE, allow=[CREATE], json=body)
    out = _ready(r.data)
    note(f"post:{out['post_id']}")
    return out


@tool(app="content", level="write", destructive=True, idempotent=True, description=(
    "Écarte un brouillon proposé : la vidéo reste dans la bibliothèque et ne sera plus proposée."))
async def content_dismiss_proposal(proposal_id: ProposalId) -> dict:
    p = await _open_proposal(proposal_id)
    r = await bridge("POST", f"/api/cm/proposals/{proposal_id}/dismiss", allow=[DISMISS],
                     params=params(org_id=p.get("org_id")))
    note(f"proposal:{proposal_id}")
    return r.data or {}


@tool(app="content", level="write", idempotent=True, description=(
    "Modifie le titre ou la légende d'une vidéo de la bibliothèque (la légende saisie n'est plus remplacée par celle "
    "du dossier Drive)."))
async def content_update_asset(
        asset_id: Annotated[int, Field(ge=1, description="Vidéo (content_list_assets).")],
        title: Annotated[Optional[str], Field(max_length=200)] = None,
        caption: Annotated[Optional[str], Field(max_length=5000)] = None,
) -> dict:
    async def fetch(d):
        await bridge("GET", f"/api/cm/assets/{asset_id}", allow=[ASSET], params=params(org_id=d.org_id))
    d, _ = await first_found(fetch)
    body = {k: v for k, v in (("title", title), ("caption", caption)) if v is not None}
    r = await bridge("PATCH", f"/api/cm/assets/{asset_id}", allow=[UPDATE_ASSET], params=params(org_id=d.org_id),
                     json=body)
    note(f"asset:{asset_id}")
    return _asset({**(r.data or {}), **d.tag()}, full=True)
