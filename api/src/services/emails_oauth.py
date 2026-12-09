"""OAuth 2.1 du serveur MCP d'emails.chapote.fr, sur le socle commun `mcp_oauth` (app `emails`).

Rôles : emails.chapote.fr est à la fois la ressource protégée ({EMAILS_URL}/mcp, RFC 9728)
et le serveur d'autorisation (RFC 8414). Flux suivi par Claude :

1. /mcp sans jeton -> 401 + WWW-Authenticate (resource_metadata).
2. Découverte : /.well-known/oauth-protected-resource puis /.well-known/oauth-authorization-server.
3. Inscription dynamique (RFC 7591) : /oauth/register. redirect_uri limités aux hôtes de
   EMAILS_OAUTH_REDIRECT_HOSTS (Claude par défaut) : un tiers ne peut pas inscrire un
   client qui recevrait un code chez lui. `http://localhost` hors production seulement.
   50 clients actifs au plus.
4. /oauth/authorize : PKCE S256 obligatoire ; session superadmin avec 2FA validée, puis
   écran de consentement (interface) ; code à usage unique, 5 min, haché.
5. /oauth/token : code + code_verifier -> jeton d'accès (1 h) + jeton de rafraîchissement
   (30 j, rotation à chaque usage). Un rafraîchissement rejoué ou un code réutilisé révoque
   toute la famille de jetons.
6. /oauth/revoke (RFC 7009), et révocation depuis l'interface.

Les accès vérifient à chaque appel que l'utilisateur est toujours un superadmin actif (et a
toujours une 2FA si elle est exigée) ; refusé au rafraîchissement, sa famille de jetons est révoquée.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.models.user import User
from src.services.emails_access import access_problem
from src.services.mcp_oauth import AccessInfo, OAuthApp, OAuthError, check_client_secret

__all__ = [
    "APP", "SCOPE", "AccessInfo", "OAuthError", "issuer", "resource_ok", "redirect_uri_ok", "register_client",
    "active_client", "check_client_secret", "client_out", "create_code", "exchange_code", "refresh_tokens",
    "revoke_family", "revoke_token", "revoke_client", "verify_access",
]

SCOPE = "emails"


async def _user_still_allowed(db: AsyncSession, user_id: int) -> bool:
    user = await db.get(User, user_id)
    return await access_problem(db, user, None) is None


APP = OAuthApp(
    app="emails",
    issuer=lambda: settings.EMAILS_URL,
    resource=lambda: settings.emails_resource,
    scopes=(SCOPE,),
    token_prefix="cem",
    redirect_hosts=lambda: settings.EMAILS_OAUTH_REDIRECT_HOSTS,
    user_allowed=_user_still_allowed,
    dev_localhost_redirects=True,
    max_active_clients=50,
)

issuer = APP.issuer
resource_ok = APP.resource_ok
redirect_uri_ok = APP.redirect_uri_ok
register_client = APP.register_client
active_client = APP.active_client
client_out = APP.client_out
create_code = APP.create_code
exchange_code = APP.exchange_code
refresh_tokens = APP.refresh_tokens
revoke_family = APP.revoke_family
revoke_token = APP.revoke_token
revoke_client = APP.revoke_client
verify_access = APP.verify_access
