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
