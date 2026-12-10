"""Connexions IA d'une personne à cm : serveur d'autorisation OAuth du MCP utilisateur (app « cm » du socle
`mcp_oauth`), contrôles de la personne, liste, révocation et journal (docs/CM_MCP_UTILISATEUR.md).

Une connexion est une famille de jetons : son identifiant public est le plus petit id de jeton de la famille, stable
d'un rafraîchissement à l'autre. Scopes : `content:read`, `content:write`, `community:read`, `community:write` ;
le consentement donne la lecture avec l'écriture.

Interrupteur global (`global_enabled`, table `cm_mcp_settings`, sans ligne : éteint), réglé par un admin de cm : relu
en base au plus toutes les `GLOBAL_CACHE_SECONDS` secondes par worker ; `set_global` vide le cache du worker qui écrit.

Contrôles de la personne (`access_problem`), rejoués au consentement, à l'échange du code, au rafraîchissement et à
chaque appel du MCP : interrupteur global, compte actif, âge minimum, accès à cm (liste d'attente, maintenance hors
staff), interrupteur « MCP disponible ». Un refus ne révoque rien : la connexion revient dès que la cause disparaît.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm_admin import CmMcpSettings
from src.models.cm_mobile import CmUserIdentity
from src.models.emails import McpAuditLog, McpOAuthClient, McpOAuthToken
from src.models.user import User
from src.services import cm_features, cm_identity, cm_launch
from src.services.mcp_oauth import OAuthApp

APP_NAME = "cm"
APPS = ("content", "community")
READ, WRITE = "read", "write"
SCOPES = tuple(f"{app}:{level}" for app in APPS for level in (READ, WRITE))
JOURNAL_MAX = 100

GLOBAL_OFF = "mcp_global_off"
INACTIVE, AGE_BLOCKED, WAITLIST, MAINTENANCE, MCP_OFF = "inactive", "age_blocked", "waitlist", "maintenance", "mcp_off"
GLOBAL_OFF_MESSAGE = "Le MCP de Chapote CM est temporairement coupé."
PROBLEM_MESSAGES = {
    GLOBAL_OFF: GLOBAL_OFF_MESSAGE,
    INACTIVE: "Ce compte Chapote CM est désactivé.",
    AGE_BLOCKED: "Chapote CM n'est pas encore ouvert à votre âge.",
    WAITLIST: "Chapote CM est en bêta privée : vous êtes sur la liste d'attente.",
    MAINTENANCE: "Chapote CM est en maintenance. Revenez un peu plus tard.",
    MCP_OFF: "L'accès des assistants IA (MCP) n'est pas ouvert pour votre compte Chapote CM. Votre connexion est "
             "gardée : elle refonctionnera dès qu'il sera rouvert.",
}


GLOBAL_CACHE_SECONDS = 5.0
_clock = time.monotonic
_global_cache: Optional[tuple[float, bool]] = None


class GlobalSwitchError(Exception):
    pass


async def global_enabled(db: AsyncSession) -> bool:
    """Interrupteur global du MCP utilisateur (sans ligne : éteint)."""
    global _global_cache
    now = _clock()
    if _global_cache is not None and now - _global_cache[0] < GLOBAL_CACHE_SECONDS:
        return _global_cache[1]
    value = bool(await db.scalar(select(CmMcpSettings.enabled).where(CmMcpSettings.id == 1)))
    _global_cache = (now, value)
    return value


def clear_global_cache() -> None:
    global _global_cache
    _global_cache = None


def _global_out(row: Optional[CmMcpSettings]) -> dict:
    if row is None:
        return {"enabled": False, "note": None, "set_by_id": None, "updated_at": None}
    return {"enabled": bool(row.enabled), "note": row.note, "set_by_id": row.set_by_id,
            "updated_at": row.updated_at.isoformat() + "Z" if row.updated_at else None}


async def global_settings(db: AsyncSession) -> dict:
    """{enabled, note, set_by_id, updated_at} de l'interrupteur global, lu sans cache."""
    return _global_out(await db.get(CmMcpSettings, 1, populate_existing=True))


async def set_global(db: AsyncSession, enabled: bool, note: Optional[str], by_id: Optional[int]) -> dict:
    """Allume ou coupe le MCP utilisateur pour tout le monde ; jetons et connexions gardés. `note` remplace la note
    précédente (absente : effacée)."""
    if enabled and settings.is_production and not settings.CM_URL.startswith("https://"):
        raise GlobalSwitchError("CM_URL doit être en https:// en production pour allumer le MCP.")
    note = (note or "").strip() or None
    values = {"enabled": enabled, "note": note, "set_by_id": by_id, "updated_at": utcnow()}
    # Upsert : deux premières écritures simultanées inséreraient toutes deux la ligne unique.
    await db.execute(pg_insert(CmMcpSettings).values(id=1, **values)
                     .on_conflict_do_update(index_elements=[CmMcpSettings.id], set_=values))
    await db.commit()
    clear_global_cache()
    return await global_settings(db)


async def access_problem(db: AsyncSession, user: Optional[User]) -> Optional[str]:
    """Raison pour laquelle la personne ne peut pas utiliser le MCP de cm (clé de PROBLEM_MESSAGES), ou None."""
    if not await global_enabled(db):
        return GLOBAL_OFF
    if user is None or not user.is_active:
        return INACTIVE
    if cm_identity.blocked_until(await db.get(CmUserIdentity, user.id)) is not None:
        return AGE_BLOCKED
    access = await cm_launch.access_for(db, user)
    if access == cm_launch.MAINTENANCE:
        return MAINTENANCE
    if access == cm_launch.WAITLIST:
        return WAITLIST
    if not await cm_features.mcp_enabled(db, user):
        return MCP_OFF
    return None


async def _user_allowed(db: AsyncSession, user_id: int) -> bool:
    return await access_problem(db, await db.get(User, user_id)) is None


APP = OAuthApp(
    app=APP_NAME,
    issuer=lambda: settings.CM_URL,
    resource=lambda: settings.cm_user_mcp_resource,
    scopes=SCOPES,
    token_prefix="ccm",
    redirect_hosts=lambda: settings.CM_USER_MCP_REDIRECT_HOSTS,
    redirect_subdomains=False,
    exact_redirects=lambda: settings.CM_USER_MCP_REDIRECT_URIS,
    max_redirect_uris=10,
    user_allowed=_user_allowed,
    loopback_redirects=True,
    max_connections_per_user=20,
    unused_client_ttl=timedelta(hours=24),
    # Contrôles faits par le serveur MCP lui-même, pour répondre par un message clair plutôt que par un 401.
    verify_user=False,
    revoke_when_denied=False,
)


def grants(scope: str) -> dict[str, str]:
    """{app: « read » | « write »} d'après un scope (l'écriture l'emporte)."""
    given = set((scope or "").split())
    out: dict[str, str] = {}
    for app in APPS:
        if f"{app}:{WRITE}" in given:
            out[app] = WRITE
        elif f"{app}:{READ}" in given:
            out[app] = READ
    return out


def redirect_host(uris: Optional[list]) -> Optional[str]:
    """Hôte de retour affiché à la personne (le premier inscrit), port compris pour la boucle locale."""
    if not uris:
        return None
    p = urlparse(uris[0])
    return p.netloc or None


@dataclass(frozen=True)
class Connection:
    id: int
    client_name: Optional[str]
    redirect_host: Optional[str]
    apps: dict[str, str]
    created_at: Optional[str]
    last_used_at: Optional[str]
    expires_at: Optional[str]


def _iso(d) -> Optional[str]:
    return d.isoformat() + "Z" if d is not None else None


def _live(user_id: int, *columns):
    """Jetons courants des connexions vivantes de la personne : non révoqués, rafraîchissement valide, client cm."""
    return (select(*columns).join(McpOAuthClient, McpOAuthClient.id == McpOAuthToken.client_pk)
            .where(McpOAuthToken.user_id == user_id, McpOAuthToken.revoked_at.is_(None),
                   McpOAuthToken.refresh_expires_at > utcnow(), McpOAuthClient.app == APP_NAME,
                   McpOAuthClient.revoked_at.is_(None)))


async def connections(db: AsyncSession, user_id: int) -> list[Connection]:
    """Connexions vivantes de la personne, plus récentes d'abord."""
    live = (await db.execute(_live(user_id, McpOAuthToken, McpOAuthClient))).all()
    if not live:
        return []
    families = [t.family_id for t, _ in live]
    stats = {fam: (first, created, used) for fam, first, created, used in (await db.execute(
        select(McpOAuthToken.family_id, func.min(McpOAuthToken.id), func.min(McpOAuthToken.created_at),
               func.max(McpOAuthToken.last_used_at))
        .where(McpOAuthToken.user_id == user_id, McpOAuthToken.family_id.in_(families))
        .group_by(McpOAuthToken.family_id))).all()}
    out = []
    for t, c in live:
        first, created, used = stats[t.family_id]
        out.append(Connection(id=first, client_name=c.client_name, redirect_host=redirect_host(c.redirect_uris),
                              apps=grants(t.scope), created_at=_iso(created), last_used_at=_iso(used),
                              expires_at=_iso(t.refresh_expires_at)))
    out.sort(key=lambda x: x.id, reverse=True)
    return out


async def _family_of(db: AsyncSession, user_id: int, token_id: int) -> Optional[str]:
    return (await db.execute(
        select(McpOAuthToken.family_id).join(McpOAuthClient, McpOAuthClient.id == McpOAuthToken.client_pk)
        .where(McpOAuthToken.id == token_id, McpOAuthToken.user_id == user_id,
               McpOAuthClient.app == APP_NAME))).scalar_one_or_none()


async def revoke(db: AsyncSession, user_id: int, connection_id: int) -> bool:
    """Révoque la connexion `connection_id` de la personne (jetons d'accès et de rafraîchissement). False : inconnue,
    d'une autre personne ou d'une autre app. Commit fait."""
    family = await _family_of(db, user_id, connection_id)
    if family is None:
        return False
    await APP.revoke_family(db, family)
    db.add(McpAuditLog(app=APP_NAME, user_id=user_id, tool="oauth.revoke_connection", status="ok"))
    await db.commit()
    return True


async def revoke_all(db: AsyncSession, user_id: int) -> int:
    """Révoque toutes les connexions vivantes de la personne ; rend leur nombre. Commit fait."""
    families = set((await db.execute(_live(user_id, McpOAuthToken.family_id))).scalars())
    for family in families:
        await APP.revoke_family(db, family)
    db.add(McpAuditLog(app=APP_NAME, user_id=user_id, tool="oauth.revoke_all", status="ok", items=len(families)))
    await db.commit()
    return len(families)


async def journal(db: AsyncSession, user_id: int, cursor: Optional[int], limit: int) -> tuple[list[dict], Optional[int]]:
    """Entrées du journal de la personne, plus récentes d'abord, sans argument ni texte ; rend (entrées, curseur de la
    page suivante : id à passer en `cursor`, ou None)."""
    limit = max(1, min(limit, JOURNAL_MAX))
    q = (select(McpAuditLog, McpOAuthClient.client_name)
         .outerjoin(McpOAuthClient, McpOAuthClient.id == McpAuditLog.client_pk)
         .where(McpAuditLog.app == APP_NAME, McpAuditLog.user_id == user_id)
         .order_by(McpAuditLog.id.desc()).limit(limit + 1))
    if cursor:
        q = q.where(McpAuditLog.id < cursor)
    rows = (await db.execute(q)).all()
    items = [{"id": a.id, "at": _iso(a.created_at), "client": name, "tool": a.tool, "status": a.status,
              "error_code": a.error_code, "duration_ms": a.duration_ms, "items": a.items, "object": a.object_ref}
             for a, name in rows[:limit]]
    return items, (items[-1]["id"] if len(rows) > limit else None)
