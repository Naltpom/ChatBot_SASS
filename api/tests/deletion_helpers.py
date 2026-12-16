"""Aides des tests de « Supprimer mon compte » (DELETE /api/auth/me), partagées par les fichiers
test_account_deletion*.py : révocation Apple et connexion Google simulées, appel de la route, relecture en base."""
import pytest
from sqlalchemy import select, text

from src.core.security import AUTH_COOKIE_NAME
from src.models.user import User
from src.services import google_accounts
from src.services import account_deletion

from helpers.auth_sessions import _browser

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36"


@pytest.fixture
def apple_revoke(monkeypatch, pg_engine):
    """Révocation chez Apple simulée : note chaque appel et l'état du compte en base vu d'une autre connexion."""
    class Fake:
        accept = True
        calls: list[tuple[str, str]] = []
        seen_closed: list[bool] = []

    async def revoke(tok: str, client_id: str) -> bool:
        Fake.calls.append((tok, client_id))
        async with pg_engine.connect() as conn:
            row = (await conn.execute(text("SELECT is_active, deletion_requested_at FROM users WHERE id = "
                                           "(SELECT user_id FROM apple_identities WHERE client_id = :c LIMIT 1)"),
                                      {"c": client_id})).first()
        Fake.seen_closed.append(row is not None and row[0] is False and row[1] is not None)
        return Fake.accept

    Fake.calls, Fake.seen_closed = [], []
    monkeypatch.setattr(account_deletion.apple_oauth, "revoke_refresh_token", revoke)
    return Fake


@pytest.fixture
def google(monkeypatch):
    """Connexion Google simulée : le jeton est l'adresse."""
    async def claims(credential: str) -> dict:
        return {"email": credential, "name": "Test"}

    async def no_avatar(_url):
        return None

    monkeypatch.setattr(google_accounts, "verify_google_id_token", claims)
    monkeypatch.setattr(google_accounts, "fetch_and_store_avatar", no_avatar)


async def _delete(client, password=None, **headers):
    body = {"password": password} if password is not None else None
    return await client.request("DELETE", "/api/auth/me", json=body, headers=headers)


async def _fresh(db, model, pk):
    return (await db.execute(select(model).where(model.id == pk).execution_options(populate_existing=True))).scalar_one()


async def _assert_open(db, user_id: int) -> None:
    user = await _fresh(db, User, user_id)
    assert user.is_active is True and user.deletion_requested_at is None


def _code(r) -> str:
    return r.json()["detail"]["code"]


async def _phone(browser, db) -> tuple[dict, object]:
    dev = (await browser.post("/api/cm/mobile/devices", json={"name": "Pixel", "platform": "android"})).json()
    phone = _browser("okhttp/4.12.0", "10.0.0.4", "cm-mobile")
    phone.cookies.set(AUTH_COOKIE_NAME, dev["session"])
    return dev, phone

