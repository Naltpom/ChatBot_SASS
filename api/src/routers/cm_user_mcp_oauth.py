"""OAuth 2.1 du MCP utilisateur de cm (docs/CM_MCP_UTILISATEUR.md) : découverte (RFC 9728, RFC 8414),
inscription dynamique (RFC 7591), autorisation avec écran de consentement, jetons, révocation (RFC 7009).

Chemins publics sur cm.chapote.fr, relayés par le nginx de cm vers /api/cm/user-mcp/… : /.well-known/oauth-*,
/oauth/register, /oauth/authorize, /oauth/consent, /oauth/token, /oauth/revoke.
Interrupteur global coupé (`cm_ai_connections.global_enabled`) : inscription et jetons → 503
`temporarily_unavailable` (rien n'est révoqué), autorisation et consentement → page de refus 503 sans code ;
découverte et révocation toujours servies.
Logique : services/cm_ai_connections (serveur d'autorisation de l'app « cm », contrôles de la personne) et
services/cm_user_mcp_consent (pages, demande signée).
"""
import base64
import binascii
from typing import Optional
from urllib.parse import quote, unquote, urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import get_optional_user
from src.i18n import browser_lang, tr
from src.models.emails import McpAuditLog
from src.services import cm_features
from src.services import cm_ai_connections as connections
from src.services import cm_user_mcp_consent as consent_pages
from src.services.mcp_oauth import OAuthError
from src.services.rate_limit import (cm_user_mcp_authorize_limiter, cm_user_mcp_register_limiter,
                                     cm_user_mcp_token_limiter)
from src.services.user_apps import client_ip


router = APIRouter(prefix="/api/cm/user-mcp", tags=["cm-user-mcp-oauth"])

APP = connections.APP
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}
# « same-origin » : le formulaire garde son Origin (no-referrer l'enverrait à « null », refusé par origin_ok).
PAGE_HEADERS = {**NO_STORE, "Content-Security-Policy": consent_pages.CSP, "Referrer-Policy": "same-origin"}


def _error(e: OAuthError) -> JSONResponse:
    body = {"error": e.error}
    if e.description:
        body["error_description"] = e.description
    headers = dict(NO_STORE)
    if e.status_code == 401:
        headers["WWW-Authenticate"] = 'Basic realm="cm.chapote.fr"'
    return JSONResponse(body, status_code=e.status_code, headers=headers)


def _too_many() -> JSONResponse:
    return JSONResponse({"error": "slow_down", "error_description": "Trop de requêtes, patientez."},
                        status_code=429, headers={"Retry-After": "60", **NO_STORE})


def _page(html: str, status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(html, status_code=status_code, headers=PAGE_HEADERS)


def _switched_off(request: Request) -> JSONResponse:
    # « temporarily_unavailable » plutôt qu'« invalid_grant » : le client garde ses jetons et réessaie plus tard.
    text = tr(connections.GLOBAL_OFF_MESSAGE, browser_lang(request))
    return JSONResponse({"error": "temporarily_unavailable", "error_description": text}, status_code=503,
                        headers={"Retry-After": "60", **NO_STORE})


def _switched_off_page(lang: str) -> HTMLResponse:
    return _page(consent_pages.message_html(lang, connections.GLOBAL_OFF_MESSAGE), 503)


def _with(uri: str, params: dict) -> str:
    sep = "&" if "?" in uri else "?"
    return uri + sep + urlencode({k: v for k, v in params.items() if v is not None})


@router.get("/.well-known/oauth-protected-resource", include_in_schema=False)
@router.get("/.well-known/oauth-protected-resource/mcp", include_in_schema=False)
async def protected_resource():
    return JSONResponse({
        "resource": APP.resource(),
        "authorization_servers": [APP.issuer()],
        "scopes_supported": list(APP.scopes),
        "bearer_methods_supported": ["header"],
        "resource_name": "Chapote CM",
        "resource_documentation": f"{APP.issuer()}/",
    }, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/.well-known/oauth-authorization-server", include_in_schema=False)
@router.get("/.well-known/oauth-authorization-server/mcp", include_in_schema=False)
async def authorization_server():
    base = APP.issuer()
    return JSONResponse({
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register",
        "revocation_endpoint": f"{base}/oauth/revoke",
        "scopes_supported": list(APP.scopes),
        "response_types_supported": ["code"],
        "response_modes_supported": ["query"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic"],
        "revocation_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic"],
        "code_challenge_methods_supported": ["S256"],
        "service_documentation": f"{base}/",
    }, headers={"Cache-Control": "public, max-age=3600"})


@router.post("/oauth/register", include_in_schema=False)
async def register(request: Request, db: AsyncSession = Depends(get_db)):
    ip = client_ip(request)
    if not await cm_user_mcp_register_limiter.check(ip or "?"):
        return _too_many()
    if not await connections.global_enabled(db):
        return _switched_off(request)
    try:
        data = await request.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return _error(OAuthError("invalid_client_metadata", "Corps JSON attendu."))
    # Inscription ouverte à tous : les clients jamais utilisés partent ici et au ménage horaire (cm_jobs.housekeeping).
    await APP.purge_unused_clients(db)
    try:
        client, secret = await APP.register_client(db, data, ip)
    except OAuthError as e:
        await db.commit()
        return _error(e)
    await db.commit()
    return JSONResponse(APP.client_out(client, secret), status_code=201, headers=NO_STORE)


async def _apps_open(db: AsyncSession, user) -> list[str]:
    cache: dict = {}
    return [a for a in connections.APPS
            if await cm_features.has(db, user, f"app_{a}", cache, channel=cm_features.MCP)]


def _user_label(user) -> str:
    return f"{user.name} ({user.email})" if user.name else user.email


@router.get("/oauth/authorize", include_in_schema=False)
async def authorize(request: Request, db: AsyncSession = Depends(get_db), user=Depends(get_optional_user)):
    lang = browser_lang(request)
    if not await cm_user_mcp_authorize_limiter.check(client_ip(request) or "?"):
        return _page(consent_pages.message_html(lang, "Trop de requêtes, patientez une minute."), 429)
    if not await connections.global_enabled(db):
        return _switched_off_page(lang)
    q = request.query_params
    client = await APP.active_client(db, q.get("client_id"))
    # Tant que le client et son adresse de retour ne sont pas validés, aucune redirection vers le client.
    if client is None:
        return _page(consent_pages.message_html(
            lang, "Application inconnue ou révoquée : relancez la connexion depuis votre assistant IA."), 400)
    redirect_uri = q.get("redirect_uri") or ""
    if not redirect_uri and len(client.redirect_uris or []) == 1:
        redirect_uri = client.redirect_uris[0]
    if not APP.client_redirect_ok(client, redirect_uri):
        return _page(consent_pages.message_html(lang, "Adresse de retour non inscrite par cette application."), 400)
    state = q.get("state")
    if q.get("response_type") != "code":
        return RedirectResponse(_with(redirect_uri, {"error": "unsupported_response_type", "state": state}), 302)
    challenge = q.get("code_challenge") or ""
    if q.get("code_challenge_method") != "S256" or not (43 <= len(challenge) <= 128):
        return RedirectResponse(_with(redirect_uri, {"error": "invalid_request",
                                                     "error_description": "PKCE S256 obligatoire", "state": state}), 302)
    try:
        scope = APP.parse_scope(q.get("scope"))
    except OAuthError:
        return RedirectResponse(_with(redirect_uri, {"error": "invalid_scope", "state": state}), 302)
    resource = q.get("resource")
    if not APP.resource_ok(resource):
        return RedirectResponse(_with(redirect_uri, {"error": "invalid_target", "state": state}), 302)
    if user is None:
        suite = f"{consent_pages.AUTHORIZE_PATH}?{request.url.query}"
        return _page(consent_pages.login_html(lang, f"{consent_pages.LOGIN_PATH}?suite={quote(suite, safe='')}", suite))
    problem = await connections.access_problem(db, user)
    if problem is not None:
        return _page(consent_pages.message_html(lang, connections.PROBLEM_MESSAGES[problem]), 403)
    apps, allow_write = consent_pages.offered(scope, await _apps_open(db, user))
    if not apps:
        return _page(consent_pages.message_html(
            lang, "Aucune des apps demandées n'est ouverte aux assistants IA pour votre compte."), 403)
    req = consent_pages.sign_request(user.id, client.client_id, redirect_uri, challenge, state, scope, resource)
    return _page(consent_pages.consent_html(lang, client_name=client.client_name, redirect_uri=redirect_uri,
                                            user_label=_user_label(user), apps=apps, allow_write=allow_write, req=req))


@router.post("/oauth/consent", include_in_schema=False)
async def consent(request: Request, db: AsyncSession = Depends(get_db), user=Depends(get_optional_user)):
    lang = browser_lang(request)
    if not await cm_user_mcp_authorize_limiter.check(client_ip(request) or "?"):
        return _page(consent_pages.message_html(lang, "Trop de requêtes, patientez une minute."), 429)
    # Défense CSRF en plus du cookie SameSite=Lax et de la demande signée liée à la personne.
    if not consent_pages.origin_ok(request.headers.get("origin")):
        return _page(consent_pages.message_html(lang, "Requête refusée."), 403)
    if not await connections.global_enabled(db):
        return _switched_off_page(lang)
    if user is None:
        return _page(consent_pages.message_html(
            lang, "Session expirée : relancez la connexion depuis votre assistant IA."), 401)
    form = await request.form()
    try:
        claims = consent_pages.read_request(str(form.get("req") or ""), user.id)
    except consent_pages.ConsentError as e:
        return _page(consent_pages.message_html(lang, e.message), e.status_code)
    client = await APP.active_client(db, claims.get("cid"))
    redirect_uri = claims.get("ru") or ""
    if client is None or not APP.client_redirect_ok(client, redirect_uri):
        return _page(consent_pages.message_html(lang, "Application inconnue ou révoquée."), 400)
    state = claims.get("st")
    if form.get("decision") != "allow":
        db.add(McpAuditLog(app=connections.APP_NAME, client_pk=client.id, user_id=user.id, tool="oauth.consent",
                           status="denied"))
        await db.commit()
        return _page(consent_pages.return_html(lang, _with(redirect_uri, {"error": "access_denied", "state": state})))
    problem = await connections.access_problem(db, user)
    if problem is not None:
        return _page(consent_pages.message_html(lang, connections.PROBLEM_MESSAGES[problem]), 403)
    scope = consent_pages.chosen_scope(claims.get("sc") or "", await _apps_open(db, user),
                                       [str(a) for a in form.getlist("apps")], form.get("level") == "write")
    if not scope:
        return _page(consent_pages.message_html(lang, "Choisissez au moins une app à confier."), 400)
    try:
        code = await APP.create_code(db, client, user.id, redirect_uri, claims.get("cc") or "", scope, claims.get("rs"))
    except OAuthError as e:
        return _page(consent_pages.message_html(lang, e.description), e.status_code)
    db.add(McpAuditLog(app=connections.APP_NAME, client_pk=client.id, user_id=user.id, tool="oauth.consent",
                       status="ok"))
    await db.commit()
    return _page(consent_pages.return_html(lang, _with(redirect_uri, {"code": code, "state": state})))


def _client_credentials(request: Request, form) -> tuple[Optional[str], Optional[str]]:
    """client_id / client_secret : en-tête Basic (client_secret_basic) ou formulaire."""
    auth = request.headers.get("authorization") or ""
    if auth[:6].lower() == "basic ":
        try:
            cid, _, secret = base64.b64decode(auth[6:].strip()).decode().partition(":")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            return None, None
        return unquote(cid), unquote(secret)
    return form.get("client_id"), form.get("client_secret")


@router.post("/oauth/token", include_in_schema=False)
async def token(request: Request, db: AsyncSession = Depends(get_db)):
    if not await cm_user_mcp_token_limiter.check(client_ip(request) or "?"):
        return _too_many()
    if not await connections.global_enabled(db):
        return _switched_off(request)
    form = await request.form()
    cid, secret = _client_credentials(request, form)
    client = await APP.active_client(db, cid)
    try:
        if client is None:
            raise OAuthError("invalid_client", "Client inconnu ou révoqué.", 401)
        APP.check_client_secret(client, secret)
        grant = form.get("grant_type")
        if grant == "authorization_code":
            tokens = await APP.exchange_code(db, client, form.get("code"), form.get("redirect_uri"),
                                             form.get("code_verifier"), form.get("resource"))
        elif grant == "refresh_token":
            tokens = await APP.refresh_tokens(db, client, form.get("refresh_token"))
        else:
            raise OAuthError("unsupported_grant_type", "authorization_code ou refresh_token.")
    except OAuthError as e:
        return _error(e)
    return JSONResponse(tokens, headers=NO_STORE)


@router.post("/oauth/revoke", include_in_schema=False)
async def revoke(request: Request, db: AsyncSession = Depends(get_db)):
    if not await cm_user_mcp_token_limiter.check(client_ip(request) or "?"):
        return _too_many()
    form = await request.form()
    cid, secret = _client_credentials(request, form)
    client = await APP.active_client(db, cid)
    if client is not None:
        try:
            APP.check_client_secret(client, secret)
        except OAuthError as e:
            return _error(e)
    await APP.revoke_token(db, client, form.get("token") or "")
    return JSONResponse({}, headers=NO_STORE)
