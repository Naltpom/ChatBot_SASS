from helpers.auth_sessions import (  # noqa: F401  (fixtures)
    _browser, _claims, _login, _login_2fa, _request_with, _totp_user, db_app, mails,
)
from helpers.twofa import _twofa_local_limits  # noqa: F401  (fixture)


async def _trusted_only(client, email: str, secret: str) -> None:
    """Connexion avec le second facteur et « C'est mon appareil », déconnexion, puis mot de passe seul."""
    await _login_2fa(client, email, secret, remember=True)
    await client.post("/api/auth/logout")
    await _login(client, email)
    assert _claims(client).get("trusted") is True and not _claims(client).get("mfa")
