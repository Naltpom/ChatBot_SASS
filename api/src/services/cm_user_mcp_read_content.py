"""Outils de lecture Content du MCP utilisateur : comptes, groupes, planning, publications, brouillons, bibliothèque,
statistiques, vidéos, natures permises. Chaque outil appelle la route de l'app par le pont et rend ses éléments,
réduits aux champs utiles (contrat : docs/CM_MCP_UTILISATEUR.md, « Outils en lecture »)."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Optional

from pydantic import Field

from src.models.user import User
from src.services import cm_user_mcp
from src.cm.core import features as cm_features
from src.services.cm_user_mcp import bridge, caller, tool
from src.services.cm_user_mcp_read import (Account, Cursor, GroupId, Order, Search, account_key, across_drawers,
                                           clip, first_found, params, perimeter, pick)

ACCOUNTS = ("GET", "/api/cm/accounts")
GROUPS = ("GET", "/api/cm/groups")
CALENDAR = ("GET", "/api/cm/calendar")
POSTS = ("GET", "/api/cm/posts")
POST = ("GET", "/api/cm/posts/{post_id}")
DRAFTS = ("GET", "/api/cm/drafts")
ASSETS = ("GET", "/api/cm/assets")
ASSET = ("GET", "/api/cm/assets/{asset_id}")
STATS = ("GET", "/api/cm/stats")
OVERVIEW = ("GET", "/api/cm/overview")
VIDEOS = ("GET", "/api/cm/videos")
SHEET = ("GET", "/api/cm/videos/{video_id}/sheet")
CONFIG = ("GET", "/api/cm/config")

CALENDAR_ITEMS_MAX = 500
VIDEO_FIELDS = ("id", "platform", "account_name", "url", "published_at", "duration_sec", "views", "likes", "comments",
                "shares", "saves", "reach", "avg_watch_ms", "interactions", "via_chapote", "stats_updated_at")
COUNT_FIELDS = ("posts", "views", "likes", "comments", "shares", "saves", "interactions", "engagement_rate",
                "avg_views", "followers", "followers_delta")
TARGET_FIELDS = ("id", "platform", "account_name", "status", "scheduled_at", "published_at", "url", "fail_reason",
                 "error_message", "notice", "can_edit", "can_retry", "can_cancel", "is_draft", "is_manual")


def _account(a: dict) -> dict:
    stats = a.get("stats")
    return {"account": account_key(a.get("platform"), a.get("id")),
            **pick(a, "platform", "id", "name", "slug", "status", "role", "owner", "mine", "can_publish", "can_post",
                   "blocked_reason", "groups"),
            "stats": pick(stats, "followers", "views", "likes", "videos", "updated_at") if stats else None}


def _video(v: dict, title_max: int = 300) -> dict:
    return {**pick(v, *VIDEO_FIELDS), "account": account_key(v.get("platform"), v.get("account_id")),
            "title": clip(v.get("title"), title_max), **({"ref": v["ref"]} if v.get("ref") else {})}


def _target(t: dict, options: bool = False) -> dict:
    return {**pick(t, *TARGET_FIELDS), "account": account_key(t.get("platform"), t.get("account_id")),
            **({"options": t.get("options")} if options else {})}


def _post(p: dict, full: bool = False) -> dict:
    out = {**pick(p, "id", "ref", "title", "kind", "status", "item_count", "duration_sec", "asset_id", "variant_of",
                  "created_at", "draft_at", "media_removed", "rights", "references"),
           "caption": p.get("caption") if full else clip(p.get("caption")),
           "targets": [_target(t, options=full) for t in p.get("targets") or []]}
    if full:
        out.update(pick(p, "rights_note", "rights_warning", "has_media", "has_cover", "hidden_targets"))
    return out


def _asset(a: dict, full: bool = False) -> dict:
    return {**pick(a, "id", "source_id", "source_name", "name", "title", "folder", "mime_type", "size", "duration_sec",
                   "width", "height", "drive_created_at", "kind", "ref", "drive_url", "scheduled", "published",
                   "last_published_at", "owner", "mine"),
            "caption": a.get("caption") if full else clip(a.get("caption"))}


def _counts(row: dict, *extra: str) -> dict:
    return pick(row, *extra, *COUNT_FIELDS)


@tool(app="content", level="read", description=(
    "Comptes de réseaux sociaux visibles : les miens et ceux qu'on m'a partagés. Rend leur nom, plateforme, état "
    "(connected, expired, update_permissions, disconnected), mon rôle (viewer = lecture seule, editor = peut publier, "
    "admin), leur propriétaire, s'il est possible d'y publier (can_post, blocked_reason) et leurs derniers chiffres. "
    "`account` (« plateforme:id ») sert de filtre aux autres outils."))
async def content_list_accounts(
        q: Search = None, account: Account = None, group_id: GroupId = None,
        days: Annotated[int, Field(ge=1, le=90, description="Période de l'évolution des chiffres, en jours.")] = 7,
        include_disconnected: Annotated[bool, Field(description="Ajouter les comptes déconnectés gardés.")] = False,
) -> dict:
    r = await bridge(*ACCOUNTS, allow=[ACCOUNTS], params={**perimeter(account, group_id), **params(
        q=q, days=days, disconnected=include_disconnected or None)})
    return {"accounts": [_account(a) for a in r.data or []]}


@tool(app="content", level="read", description=(
    "Groupes de comptes visibles (les miens et ceux partagés avec moi) : nom, description, propriétaire, mon rôle sur "
    "le groupe et ses comptes (« plateforme:id »)."))
async def content_list_groups() -> dict:
    r = await bridge(*GROUPS, allow=[GROUPS], params=perimeter(None, None))
    return {"groups": [{**pick(g, "id", "name", "description", "mine", "my_role"), "owner": g.get("owner_name"),
                        "accounts": [account_key(a.get("platform"), a.get("id")) for a in g.get("accounts") or []],
                        "disconnected_accounts": len(g.get("disconnected_accounts") or [])}
                       for g in r.data or []]}


@tool(app="content", level="read", description=(
    "Planning sur une période (120 jours au plus, 550 avec une recherche ; par défaut -30 j / +30 j) : vidéos "
    "réellement publiées sur les comptes avec leurs chiffres (kind=video) et publications programmées par Chapote "
    "(kind=target), triées par date ; plus l'évolution quotidienne des abonnés et des vues (sans recherche)."))
async def content_calendar(
        start: Annotated[Optional[datetime], Field(description="Début (ISO 8601).")] = None,
        end: Annotated[Optional[datetime], Field(description="Fin (ISO 8601).")] = None,
        q: Search = None, account: Account = None, group_id: GroupId = None,
        limit: Annotated[int, Field(ge=1, le=CALENDAR_ITEMS_MAX, description="Éléments au plus.")] = 200,
) -> dict:
    r = await bridge(*CALENDAR, allow=[CALENDAR], params={**perimeter(account, group_id),
                                                          **params(start=start, end=end, q=q)})
    data = r.data or {}
    items = []
    for it in (data.get("items") or [])[:limit]:
        base = {"kind": it.get("kind"), "at": it.get("at"), "post_kind": it.get("post_kind")}
        if it.get("kind") == "target":
            items.append({**base, **_target(it), "post_id": it.get("post_id"), "title": clip(it.get("title"), 300)})
        else:
            items.append({**base, **_video(it)})
    return {"start": data.get("start"), "end": data.get("end"), "items": items,
            "truncated": max(0, len(data.get("items") or []) - limit), "days": data.get("days") or []}


@tool(app="content", level="read", description=(
    "Publications du planning dont une cible tombe dans la période (par défaut -30 j / +90 j), avec leurs cibles "
    "(réseau, compte, état, heure). `status` : upcoming, published, failed, inbox (brouillon TikTok à finir dans "
    "l'app), action (ce qui attend une action). Pages : `next_cursor`."))
async def content_list_posts(
        start: Annotated[Optional[datetime], Field(description="Début (ISO 8601).")] = None,
        end: Annotated[Optional[datetime], Field(description="Fin (ISO 8601).")] = None,
        q: Search = None,
        status: Optional[Literal["upcoming", "published", "failed", "inbox", "action"]] = None,
        ref: Annotated[Optional[str], Field(max_length=200, description="Référence exacte de la publication.")] = None,
        order: Order = None, account: Account = None, group_id: GroupId = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 50, cursor: Cursor = None,
) -> dict:
    r = await bridge(*POSTS, allow=[POSTS], params={**perimeter(account, group_id), **params(
        start=start, end=end, q=q, status=status, ref=ref, order=order, limit=limit, cursor=cursor)})
    return {"posts": [_post(p) for p in r.data or []], "next_cursor": r.next_cursor}


@tool(app="content", level="read", description=(
    "Une publication en entier : titre, légende, nature, références et chaque cible avec ses options par réseau. "
    "`hidden_targets` : cibles sur des comptes que je ne vois pas. Fichier en cours d'envoi (status RECEIVING) : "
    "`received_bytes` (octets reçus, `video_size` attendus) ; fichier que cm télécharge depuis une adresse : "
    "`download` {state : running, done ou failed ; reason_code de l'échec}, puis les cibles programmées, ou en "
    "échec avec la raison si le fichier est refusé."))
async def content_get_post(
        post_id: Annotated[int, Field(ge=1, description="Publication (content_list_posts).")]) -> dict:
    r = await bridge("GET", f"/api/cm/posts/{post_id}", allow=[POST])
    data = r.data or {}
    return {**_post(data, full=True), **pick(data, "video_size", "received_bytes", "download")}


@tool(app="content", level="read", description=(
    "Brouillons (publications mises de côté, rien ne part), le plus récent d'abord, avec leurs cibles."))
async def content_list_drafts(account: Account = None, group_id: GroupId = None,
                              limit: Annotated[int, Field(ge=1, le=100)] = 50) -> dict:
    r = await bridge(*DRAFTS, allow=[DRAFTS], params={**perimeter(account, group_id), "limit": limit})
    return {"drafts": [_post(p) for p in (r.data or {}).get("items") or []]}


@tool(app="content", level="read", description=(
    "Vidéos de la bibliothèque (dossiers Google Drive reliés), de tous mes tiroirs : nom, titre, légende, durée, "
    "dossier, utilisation (programmées, publiées). `state` : new (jamais utilisée), used. Pages : `next_cursor`."))
async def content_list_assets(
        q: Search = None, state: Literal["all", "new", "used"] = "all",
        sort: Literal["recent", "name", "duration", "size"] = "recent", order: Order = None,
        source_id: Annotated[Optional[int], Field(ge=1, description="Un seul dossier relié (source_id).")] = None,
        folder: Annotated[Optional[str], Field(max_length=500, description="Sous-dossier (« » : racine).")] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 40, cursor: Cursor = None,
) -> dict:
    async def fetch(d, inner, n):
        r = await bridge(*ASSETS, allow=[ASSETS], params=params(
            org_id=d.org_id, q=q, state=state, sort=sort, order=order, source_id=source_id, folder=folder, limit=n,
            cursor=inner))
        return r.data or [], r.next_cursor
    items, nxt = await across_drawers(fetch, cursor, limit)
    return {"assets": [_asset(a) for a in items], "next_cursor": nxt}


@tool(app="content", level="read", description="Une vidéo de la bibliothèque en entier (légende complète, liens).")
async def content_get_asset(asset_id: Annotated[int, Field(ge=1, description="Vidéo (content_list_assets).")]) -> dict:
    async def fetch(d):
        return (await bridge("GET", f"/api/cm/assets/{asset_id}", allow=[ASSET], params=params(org_id=d.org_id))).data
    d, data = await first_found(fetch)
    return _asset({**(data or {}), **d.tag()}, full=True)


@tool(app="content", level="read", description=(
    "Statistiques sur la période : totaux, par plateforme, par compte et par groupe (vues, interactions et taux "
    "d'engagement des vidéos publiées dans la période ; abonnés et leur évolution)."))
async def content_stats(
        days: Annotated[int, Field(ge=7, le=365)] = 30, q: Search = None,
        sort: Literal["views", "posts", "engagement_rate", "followers", "followers_delta", "likes", "name"] = "views",
        order: Order = None, account: Account = None, group_id: GroupId = None,
) -> dict:
    r = await bridge(*STATS, allow=[STATS], params={**perimeter(account, group_id), **params(
        days=days, q=q, sort=sort, order=order)})
    data = r.data or {}
    return {"days": data.get("days"), "totals": _counts(data.get("totals") or {}, "accounts"),
            "platforms": [_counts(p, "platform", "accounts") for p in data.get("platforms") or []],
            "accounts": [{**_counts(a, "platform", "name", "stats_available"),
                          "account": account_key(a.get("platform"), a.get("id"))} for a in data.get("accounts") or []],
            "groups": [_counts(g, "id", "name", "accounts", "platforms") for g in data.get("groups") or []]}


@tool(app="content", level="read", description=(
    "Tableau de bord : totaux (vues, abonnés, gains sur la période, publications à venir, publiées, échecs récents), "
    "évolution jour par jour, comptes et vidéos phares."))
async def content_overview(days: Annotated[int, Field(ge=7, le=365)] = 30, account: Account = None,
                           group_id: GroupId = None) -> dict:
    r = await bridge(*OVERVIEW, allow=[OVERVIEW], params={**perimeter(account, group_id), "days": days})
    data = r.data or {}
    return {"days": data.get("days"), "totals": data.get("totals"), "series": data.get("series") or [],
            "accounts": [_account(a) for a in data.get("accounts") or []],
            "top_videos": [_video(v) for v in data.get("top_videos") or []]}


@tool(app="content", level="read", description=(
    "Vidéos relevées sur les comptes (publiées depuis Chapote ou non), avec leurs chiffres. Tri et recherche dans le "
    "titre ; `days` : publiées depuis N jours. Pages : `next_cursor`."))
async def content_list_videos(
        platform: Annotated[Optional[str], Field(pattern=r"^[a-z_]{2,20}$", description="Une plateforme.")] = None,
        sort: Literal["recent", "views", "likes", "comments", "shares", "engagement", "title"] = "recent",
        order: Order = None, q: Search = None,
        days: Annotated[Optional[int], Field(ge=1, le=365)] = None, account: Account = None, group_id: GroupId = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 50, cursor: Cursor = None,
) -> dict:
    r = await bridge(*VIDEOS, allow=[VIDEOS], params={**perimeter(account, group_id), **params(
        platform=platform, sort=sort, order=order, q=q, days=days, limit=limit, cursor=cursor)})
    return {"videos": [_video(v) for v in r.data or []], "next_cursor": r.next_cursor}


@tool(app="content", level="read", description=(
    "Fiche d'une vidéo : la même vidéo sur chaque plateforme (publiée ensemble depuis Chapote), chiffres par "
    "plateforme et au total, légende de la publication et vidéo source de la bibliothèque."))
async def content_video_sheet(
        video_id: Annotated[int, Field(ge=1, description="Vidéo (content_list_videos).")]) -> dict:
    r = await bridge("GET", f"/api/cm/videos/{video_id}/sheet", allow=[SHEET], params=perimeter(None, None))
    data = r.data or {}
    asset = data.get("asset")
    return {**pick(data, "id", "title", "caption", "post_id", "totals"),
            "videos": [{**_video(v, 1000), "comments_stored": v.get("comments_stored")}
                       for v in data.get("videos") or []],
            "asset": _asset(asset, full=True) if asset else None}


@tool(app="content", level="read", description=(
    "Natures de publication que je peux créer par cet assistant et réseaux qui les acceptent (`kinds`), réseaux "
    "ouverts (`platforms`), réseaux publiés à la main (`manual_platforms`) et limites (longueurs, durées, tailles)."))
async def content_post_kinds() -> dict:
    r = await bridge(*CONFIG, allow=[CONFIG])
    cfg = r.data or {}
    cache: dict = {}
    async with cm_user_mcp.SessionFactory() as db:
        user = await db.get(User, caller().person.id)
        networks = {p: bool(on) and await cm_features.has(db, user, cm_features.PLATFORM_FEATURES[p], cache,
                                                           channel=cm_features.MCP)
                    for p, on in (cfg.get("platform_access") or {}).items() if p in cm_features.PLATFORM_FEATURES}
        kinds = {}
        for kind, nets in (cfg.get("post_kinds") or {}).items():
            key = cm_features.POST_KIND_FEATURES.get(kind)
            if key is not None and not await cm_features.has(db, user, key, cache, channel=cm_features.MCP):
                continue
            kept = [p for p in nets if networks.get(p, False)]
            if kept:
                kinds[kind] = kept
    limits = {k: v for k, v in cfg.items()
              if isinstance(v, int) and not isinstance(v, bool) and ("max" in k or k == "youtube_daily_posts")}
    return {"kinds": kinds, "platforms": networks, "manual_platforms": cfg.get("manual_platforms") or [],
            "limits": limits}
