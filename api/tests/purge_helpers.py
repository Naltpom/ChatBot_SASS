"""Tests de la purge des comptes fermés (services/account_purge.py) : comptes, révocations simulées chez Apple,
TikTok, YouTube et Google Drive, e-mails à l'adresse RGPD capturés, dossiers de fichiers, partagés par les fichiers
test_account_purge*.py."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text, update

from src.core.config import settings
from src.core.security import hash_password
from src.core.time import utcnow
from src.models.tiktok import TikTokAccount
from src.models.user import User
from src.services import account_deletion, account_purge
from src.cm.apps.content.archive import service as cm_archive
from src.services import tiktok_service as tt
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret

BUNDLE = "fr.chapote.cm"
PASSWORD = "motdepasse-solide-1"


@pytest.fixture(autouse=True)
def fresh_pass(monkeypatch):
    monkeypatch.setattr(account_purge, "_resume_after", 0)


@pytest.fixture
def sent(monkeypatch):
    """E-mails à l'adresse RGPD capturés (jamais envoyés)."""
    mails: list[dict] = []

    async def send(to, subject, body, **kw):
        mails.append({"to": to, "subject": subject, "body": body})
        return True

    monkeypatch.setattr(account_purge, "send_email", send)
    return mails


@pytest.fixture
def remote(monkeypatch):
    """Révocations simulées chez Apple, TikTok, YouTube et Google Drive : chaque appel noté."""
    class Calls:
        apple_ok = True
        log: list[tuple[str, str]] = []

    async def apple(token, client_id):
        Calls.log.append(("apple", f"{token}|{client_id}"))
        return Calls.apple_ok

    async def tiktok(token, sandbox=False):
        Calls.log.append(("tiktok", f"{token}|{sandbox}"))

    async def tiktok_refresh(refresh_token, sandbox=False):
        Calls.log.append(("tiktok-refresh", f"{refresh_token}|{sandbox}"))
        return {"access_token": f"neuf-{refresh_token}"}

    async def youtube(token):
        Calls.log.append(("youtube", token))

    async def drive(link):
        Calls.log.append(("drive", link.email))

    Calls.log = []
    monkeypatch.setattr(account_deletion.apple_oauth, "revoke_refresh_token", apple)
    monkeypatch.setattr(tt, "is_enabled", lambda: True)
    monkeypatch.setattr(tt, "sandbox_enabled", lambda: True)
    monkeypatch.setattr(tt, "revoke", tiktok)
    monkeypatch.setattr(tt, "refresh_tokens", tiktok_refresh)
    monkeypatch.setattr(yt, "is_enabled", lambda: True)
    monkeypatch.setattr(yt, "revoke", youtube)
    monkeypatch.setattr(cm_archive, "revoke", drive)
    return Calls


@pytest.fixture
def files(monkeypatch, tmp_path):
    uploads, media = tmp_path / "uploads", tmp_path / "media"
    uploads.mkdir()
    media.mkdir()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(uploads))
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(media))
    return uploads, media


async def make_user(db, email: str, **kw) -> User:
    u = User(email=email, name=email.split("@")[0], hashed_password=hash_password(PASSWORD), is_active=True,
             email_verified=True, **kw)
    db.add(u)
    await db.flush()
    return u


async def close_user(db, user: User, days_ago: float = 0) -> None:
    await account_deletion.close_account(db, user)
    await db.commit()
    await db.execute(update(User).where(User.id == user.id)
                     .values(deletion_requested_at=utcnow() - timedelta(days=days_ago)))
    await db.commit()


async def exists(db, user_id: int) -> bool:
    return (await db.execute(select(func.count()).select_from(User).where(User.id == user_id))).scalar_one() == 1


async def foreign_keys(db, table: str, actions: tuple[str, ...]) -> list[tuple[str, str]]:
    rows = await db.execute(text(
        "SELECT c.conrelid::regclass::text, a.attname FROM pg_constraint c "
        "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey) "
        "WHERE c.contype = 'f' AND c.confrelid = CAST(:t AS regclass) AND c.confdeltype::text = ANY(:actions)"),
        {"t": table, "actions": list(actions)})
    return [(r[0], r[1]) for r in rows]


async def rows_citing(db, user_id: int) -> dict[str, int]:
    out = {}
    for table, col in await foreign_keys(db, "users", ("a", "r", "c", "n", "d")):
        n = (await db.execute(text(f'SELECT count(*) FROM "{table}" WHERE "{col}" = :id'), {"id": user_id})).scalar()
        if n:
            out[f"{table}.{col}"] = n
    return out


def tiktok_account(owner_id: int, open_id: str, access: str, refresh: str, access_in: timedelta, sandbox=False):
    now = utcnow()
    return TikTokAccount(owner_user_id=owner_id, connected_by_user_id=owner_id, open_id=open_id, display_name=open_id,
                         scopes=tt.SCOPES, access_token_enc=encrypt_secret(access),
                         refresh_token_enc=encrypt_secret(refresh), access_token_expires_at=now + access_in,
                         refresh_token_expires_at=now + timedelta(days=300), sandbox=sandbox)
