"""Serveur MCP utilisateur de cm (« Chapote CM », https://cm.chapote.fr/mcp), SDK officiel `mcp` (FastMCP,
Streamable HTTP, sans état, réponses JSON : n'importe quel worker sert n'importe quelle requête, aucun
Mcp-Session-Id). Contrat : docs/CM_MCP_UTILISATEUR.md.

`endpoint` (monté sur /api/cm/user-mcp, que le nginx de cm sert sous /mcp), à chaque requête :
1. jeton Bearer de l'app cm (`cm_ai_connections.APP.verify_access`) ; sans jeton valide : interrupteur global coupé →
   503 (erreur JSON-RPC au message clair, sans inviter à l'OAuth), sinon 401 + `WWW-Authenticate` (découverte) ;
2. limite d'appels par connexion (Redis, partagée entre workers) ;
3. état de la personne relu : contrôles de `cm_ai_connections.access_problem` (interrupteur global compris), apps
   ouvertes au canal mcp (`app_<id>`), langue ; puis le gestionnaire du SDK.

Déclarer un outil (`tool`) : app (`content`, `community`, ou None pour un outil commun), niveau (`read` ou `write`),
description, annotations. La liste (`tools/list`) ne montre que les outils permis par le consentement (scope
`<app>:<niveau>`) et dont l'app est ouverte au canal mcp. À l'appel, l'outil est refusé avec un message clair si la
personne ne passe plus les contrôles, si le consentement ne le couvre pas ou si son app est fermée ; une route de
l'app s'appelle par `bridge` (pont en mémoire, canal mcp, au nom de la personne) ; `note` donne l'objet écrit pour le
journal. Chaque appel est journalisé dans `mcp_audit_log` (app « cm ») : outil, statut, code d'erreur, durée, nombre,
objet ; jamais d'argument ni de contenu.

Les outils métier vivent dans leurs propres modules, importés à la fin de ce fichier (`TOOL_MODULES`).
"""
from __future__ import annotations

import functools
import importlib
import logging
import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Literal, Mapping, Optional

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.types import Tool as MCPTool
from mcp.types import ToolAnnotations
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request
from starlette.responses import JSONResponse

from src.core.database import AsyncSessionLocal
from src.i18n import tr
from src.models.cm import CmProfile
from src.models.emails import McpAuditLog
from src.models.user import User
from src.services import cm_ai_connections as connections
from src.services import cm_features, cm_user_mcp_bridge
from src.services.mcp_oauth import AccessInfo
from src.services.rate_limit import cm_user_mcp_anon_limiter, cm_user_mcp_limiter
from src.services.user_apps import client_ip

logger = logging.getLogger(__name__)

# Fabrique de sessions DB ; les tests y mettent celle de la base jetable.
SessionFactory: Callable[[], Any] = AsyncSessionLocal

TOOL_MODULES: tuple[str, ...] = (
    "src.services.cm_user_mcp_read_content",
    "src.services.cm_user_mcp_read_community",
    "src.services.cm_user_mcp_content",
    "src.services.cm_user_mcp_media",
    "src.services.cm_user_mcp_community",
)

Level = Literal["read", "write"]
STATE_KEY = "cm_user_mcp"
TOOL_NAME_MAX = 40

INSTRUCTIONS = (
    "Accès à Chapote CM (cm.chapote.fr) au nom de la personne connectée : Content (planning, publications, "
    "bibliothèque, statistiques) et Community (commentaires, messages privés, étiquettes, mots-clés), selon les apps "
    "et le niveau (lecture seule, ou lecture et actions) qu'elle a accordés. Appelez my_access pour savoir ce qui est "
    "permis. Les outils d'écriture agissent comme les boutons de l'app : demandez confirmation avant de publier, "
    "d'annuler ou de supprimer."
)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    app: Optional[str]
    level: Level


@dataclass(frozen=True)
class Person:
    id: int
    name: str


@dataclass(frozen=True)
class CallerState:
    """Ce que le serveur sait de la requête : connexion vérifiée, personne, contrôles, apps ouvertes au canal mcp."""
    info: AccessInfo
    person: Person
    problem: Optional[str]
    apps_open: frozenset[str]
    lang: str
    ip: Optional[str]

    def grants(self) -> dict[str, str]:
        return connections.grants(self.info.scope)


@dataclass
class _Call:
    state: CallerState
    object_ref: Optional[str] = None


TOOLS: dict[str, ToolSpec] = {}
_CALL: ContextVar[Optional[_Call]] = ContextVar("cm_user_mcp_call", default=None)


def _state_of(request: Any) -> Optional[CallerState]:
    st = (getattr(request, "scope", None) or {}).get("state", {}).get(STATE_KEY) if request is not None else None
    return st if isinstance(st, CallerState) else None


def visible(spec: ToolSpec, state: CallerState) -> bool:
    """L'outil figure-t-il dans `tools/list` pour cette requête (consentement, app ouverte au canal mcp) ?"""
    if spec.app is None:
        return True
    return f"{spec.app}:{spec.level}" in state.info.scope.split() and spec.app in state.apps_open


def refusal(spec: ToolSpec, state: CallerState) -> Optional[tuple[str, str]]:
    """(code, message) si l'appel est refusé, sinon None."""
    if state.problem is not None:
        return state.problem, connections.PROBLEM_MESSAGES[state.problem]
    if spec.app is None:
        return None
    if f"{spec.app}:{spec.level}" not in state.info.scope.split():
        if spec.app in state.grants():
            return "scope", "Action non accordée : cette connexion est en lecture seule pour cette app."
        return "scope", "Cette app n'a pas été confiée à cette connexion."
    if spec.app not in state.apps_open:
        return "app_off", "Cette app n'est pas ouverte aux assistants IA pour votre compte."
    return None


class _Server(FastMCP):
    async def list_tools(self) -> list[MCPTool]:
        state = _state_of(getattr(self.get_context().request_context, "request", None))
        tools = await super().list_tools()
        if state is None:
            return []
        return [t for t in tools if t.name in TOOLS and visible(TOOLS[t.name], state)]


mcp = _Server("Chapote CM", instructions=INSTRUCTIONS)


def _count(result: Any) -> Optional[int]:
    if isinstance(result, dict):
        for value in result.values():
            if isinstance(value, list):
                return len(value)
        return 1
    if isinstance(result, list):
        return len(result)
    return None


async def _audit(state: Optional[CallerState], tool_name: str, status: str, code: Optional[str], started: float,
                 items: Optional[int], object_ref: Optional[str]) -> None:
    try:
        async with SessionFactory() as db:
            db.add(McpAuditLog(app=connections.APP_NAME, client_pk=state.info.client_pk if state else None,
                               user_id=state.person.id if state else None, tool=tool_name, status=status,
                               error_code=(code or None) and code[:40],
                               duration_ms=int((time.monotonic() - started) * 1000), items=items,
                               object_ref=(object_ref or None) and object_ref[:60]))
            await db.commit()
    except Exception as e:  # le journal ne doit jamais faire échouer l'appel
        logger.error("cm user mcp : journal indisponible (%s)", type(e).__name__)


def tool(*, app: Optional[str], level: Level, description: str, name: Optional[str] = None,
         destructive: bool = False, idempotent: Optional[bool] = None, open_world: bool = False,
         title: Optional[str] = None) -> Callable[[Callable[..., Awaitable[Any]]], Callable[..., Awaitable[Any]]]:
    """Déclare un outil. `app` : « content », « community », ou None (outil commun, sans consentement d'app) ;
    `level` : « read » (annotation readOnlyHint) ou « write » ; `destructive` : annule, retire ou supprime ;
    `idempotent` : par défaut vrai en lecture, faux en écriture ; `open_world` : l'action sort de cm (publication,
    réponse sur un réseau). Le schéma vient de la signature de la fonction (jamais d'identifiant de personne ni
    d'espace) ; elle rend un dict, et lève `ToolError` pour un refus qu'elle décide elle-même."""
    if app is not None and app not in connections.APPS:
        raise ValueError(f"app {app!r} inconnue")
    if level not in ("read", "write"):
        raise ValueError(f"niveau {level!r} inconnu")

    def deco(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        tool_name = name or fn.__name__
        if len(tool_name) > TOOL_NAME_MAX or tool_name in TOOLS:
            raise ValueError(f"outil {tool_name!r} : nom trop long ou déjà pris")
        spec = ToolSpec(tool_name, app, level)

        @functools.wraps(fn)
        async def run(*args: Any, **kwargs: Any) -> Any:
            started = time.monotonic()
            state = _state_of(getattr(mcp.get_context().request_context, "request", None))
            if state is None:
                raise ToolError("Non authentifié.")
            status, code, items = "ok", None, None
            call = _Call(state)
            token = _CALL.set(call)
            try:
                refused = refusal(spec, state)
                if refused is not None:
                    status, code = "denied", refused[0]
                    raise ToolError(tr(refused[1], state.lang))
                result = await fn(*args, **kwargs)
                items = _count(result)
                return result
            except cm_user_mcp_bridge.BridgeError as e:
                status = "denied" if e.status in (0, 401, 403) else "error"
                code = e.code or f"http_{e.status}"
                raise ToolError(tr(e.message, state.lang))
            except ToolError:
                if status == "ok":
                    status, code = "error", "invalid"
                raise
            except Exception as e:
                status, code = "error", "internal"
                # Type seulement : pas de trace ni de message (qui pourrait citer une donnée).
                logger.error("cm user mcp : erreur inattendue dans %s (%s)", tool_name, type(e).__name__)
                raise ToolError(tr("Erreur interne de Chapote CM. Réessayez plus tard.", state.lang))
            finally:
                _CALL.reset(token)
                await _audit(state, tool_name, status, code, started, items, call.object_ref)

        annotations = ToolAnnotations(
            title=title, readOnlyHint=level == "read", destructiveHint=destructive,
            idempotentHint=(level == "read") if idempotent is None else idempotent, openWorldHint=open_world)
        TOOLS[tool_name] = spec
        mcp.tool(name=tool_name, description=description, annotations=annotations)(run)
        return run
    return deco


def _current() -> _Call:
    call = _CALL.get()
    if call is None:
        raise RuntimeError("hors d'un appel d'outil du MCP utilisateur")
    return call


def caller() -> CallerState:
    """État de la requête de l'outil en cours (personne, consentement, langue)."""
    return _current().state


async def bridge(method: str, path: str, *, allow: cm_user_mcp_bridge.Allow,
                 params: Optional[Mapping[str, Any]] = None, json: Any = None, content: Optional[bytes] = None,
                 content_type: Optional[str] = None,
                 max_bytes: int = cm_user_mcp_bridge.MAX_BYTES) -> cm_user_mcp_bridge.BridgeResponse:
    """Route de l'app appelée au nom de la personne de l'outil en cours (voir cm_user_mcp_bridge.call)."""
    state = _current().state
    return await cm_user_mcp_bridge.call(state.person, method, path, allow=allow, params=params, json=json,
                                         content=content, content_type=content_type, client_ip=state.ip,
                                         lang=state.lang, max_bytes=max_bytes)


def note(object_ref: str) -> None:
    """Objet écrit par l'outil en cours, pour le journal : « <type>:<id> » (« post:123 »), jamais un contenu."""
    _current().object_ref = object_ref


async def closed_features(db: AsyncSession, user: User, apps: list[str]) -> list[dict]:
    """Fonctionnalités des `apps` fermées pour le MCP de la personne : {key, label, closed_in} (« app » : fermée
    dans l'app aussi ; « mcp » : seulement pour les assistants IA)."""
    cache: dict = {}
    out = []
    for f in cm_features.REGISTRY:
        if f.app not in apps or await cm_features.has(db, user, f.key, cache, channel=cm_features.MCP):
            continue
        in_app = await cm_features.has(db, user, f.key, cache, channel=cm_features.APP)
        out.append({"key": f.key, "label": f.label, "closed_in": "mcp" if in_app else "app"})
    return out


@tool(app=None, level="read", description=(
    "Ce que cette connexion permet : personne connectée, apps confiées et niveau (read = lecture seule, write = "
    "lecture et actions), apps ouvertes aux assistants IA, fonctionnalités fermées pour le MCP. À appeler en premier."))
async def my_access() -> dict:
    state = caller()
    grants = state.grants()
    async with SessionFactory() as db:
        user = await db.get(User, state.person.id)
        closed = await closed_features(db, user, list(grants))
    return {"user": {"name": state.person.name}, "apps": grants,
            "apps_open": sorted(a for a in grants if a in state.apps_open), "closed_features": closed}


_manager: Optional[StreamableHTTPSessionManager] = None


@asynccontextmanager
async def running():
    """Démarre le gestionnaire Streamable HTTP (lifespan de l'app, ou tests). Un gestionnaire neuf à chaque
    démarrage : le SDK n'autorise qu'un run() par instance."""
    global _manager
    mgr = StreamableHTTPSessionManager(app=mcp._mcp_server, json_response=True, stateless=True)
    async with mgr.run():
        _manager = mgr
        try:
            yield
        finally:
            _manager = None


def resource_metadata_url() -> str:
    return f"{connections.APP.issuer()}/.well-known/oauth-protected-resource"


def www_authenticate(error: Optional[str] = None, description: Optional[str] = None) -> str:
    value = f'Bearer resource_metadata="{resource_metadata_url()}"'
    if error:
        value += f', error="{error}"'
        if description:
            value += f', error_description="{description}"'
    return value


def _lang(profile: Optional[CmProfile], request: Request) -> str:
    """Langue des messages : celle choisie dans le profil cm, sinon la première de Accept-Language, sinon français."""
    chosen = (profile.language or "").lower() if profile is not None else ""
    if chosen in ("fr", "en"):
        return chosen
    first = (request.headers.get("accept-language") or "").split(",")[0].split(";")[0].strip().lower()
    return "en" if first.startswith("en") else "fr"


async def caller_state(db: AsyncSession, info: AccessInfo, request: Request) -> Optional[CallerState]:
    """État de la personne de la connexion, relu à chaque requête ; None si elle n'existe plus."""
    user = await db.get(User, info.user_id)
    if user is None:
        return None
    problem = await connections.access_problem(db, user)
    cache: dict = {}
    apps_open = frozenset([a for a in connections.APPS
                           if await cm_features.has(db, user, f"app_{a}", cache, channel=cm_features.MCP)])
    return CallerState(info=info, person=Person(id=user.id, name=user.name or ""), problem=problem,
                       apps_open=apps_open, lang=_lang(await db.get(CmProfile, user.id), request),
                       ip=client_ip(request))


async def _reply(scope, receive, send, body: dict, status_code: int, headers: Optional[dict] = None) -> None:
    await JSONResponse(body, status_code=status_code, headers=headers)(scope, receive, send)


class McpEndpoint:
    """Application ASGI de /api/cm/user-mcp : jeton, limite, état de la personne, puis gestionnaire du SDK."""

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            return
        request = Request(scope)
        auth = request.headers.get("authorization") or ""
        token = auth[7:].strip() if auth[:7].lower() == "bearer " else ""
        state = None
        if token:
            async with SessionFactory() as db:
                info = await connections.APP.verify_access(db, token)
                state = None if info is None else await caller_state(db, info, request)
        if state is None:
            if not await cm_user_mcp_anon_limiter.check(client_ip(request) or "?"):
                await _reply(scope, receive, send, {"error": "rate_limited"}, 429, {"Retry-After": "60"})
                return
            async with SessionFactory() as db:
                switched_on = await connections.global_enabled(db)
            if not switched_on:
                # Un 401 lancerait l'OAuth du client, refusé lui aussi : le message dit tout de suite la cause.
                text = tr(connections.GLOBAL_OFF_MESSAGE, _lang(None, request))
                await _reply(scope, receive, send,
                             {"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": text}}, 503,
                             {"Retry-After": "60"})
                return
            if not token:
                await _reply(scope, receive, send,
                             {"error": "invalid_request", "error_description": "Jeton d'accès requis."}, 401,
                             {"WWW-Authenticate": www_authenticate()})
                return
            text = "Jeton invalide, expiré ou révoqué."
            await _reply(scope, receive, send, {"error": "invalid_token", "error_description": text}, 401,
                         {"WWW-Authenticate": www_authenticate("invalid_token", text)})
            return
        if not await cm_user_mcp_limiter.check(state.info.family_id):
            await _reply(scope, receive, send,
                         {"error": "rate_limited", "error_description": "Trop d'appels, patientez une minute."}, 429,
                         {"Retry-After": "60"})
            return
        if _manager is None:
            await _reply(scope, receive, send, {"error": "unavailable"}, 503)
            return
        # L'état vérifié suit la requête jusqu'aux outils (request_context.request).
        scope = {**scope, "state": {**(scope.get("state") or {}), STATE_KEY: state}}
        await _manager.handle_request(scope, receive, send)


endpoint = McpEndpoint()

for _module in TOOL_MODULES:
    importlib.import_module(_module)
