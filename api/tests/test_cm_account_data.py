"""Effacement des données d'un compte (services/cm_account_data.py) : ses événements du bus partent avec lui."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm_events import CmEvent
from src.models.tiktok import TikTokAccount
from src.models.user import User
from src.services import cm_account_data
from src.services import tiktok_service as tt
from src.services.crypto import encrypt_secret


async def _user(db, email) -> User:
    u = User(email=email, name=email.split("@")[0], hashed_password="x", is_active=True, email_verified=True)
    db.add(u)
    await db.flush()
    return u


async def _account(db, owner, open_id, revoked_at=None) -> TikTokAccount:
    now = utcnow()
    acc = TikTokAccount(owner_user_id=owner.id, connected_by_user_id=owner.id, open_id=open_id,
                        display_name="studio.demo", scopes=tt.SCOPES, revoked_at=revoked_at,
                        access_token_enc=encrypt_secret("act.1"), refresh_token_enc=encrypt_secret("rft.1"),
                        access_token_expires_at=now + timedelta(hours=10),
                        refresh_token_expires_at=now + timedelta(days=300))
    db.add(acc)
    await db.flush()
    return acc


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_erase_and_rgpd_erase_delete_the_account_events(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    gone = await _account(db, owner=u, open_id="oid-gone", revoked_at=utcnow())
    rgpd = await _account(db, owner=u, open_id="oid-rgpd")
    kept = await _account(db, owner=u, open_id="oid-kept")
    await db.commit()
    ids = {"gone": gone.id, "rgpd": rgpd.id, "kept": kept.id}

    def ev(name, platform, account_id):
        return CmEvent(key=f"test.event.{name}", occurred_at=utcnow(), owner_user_id=u.id,
                       data={"platform": platform, "account_id": account_id})
    db.add_all([ev("gone", "tiktok", ids["gone"]), ev("rgpd", "tiktok", ids["rgpd"]),
                ev("kept", "tiktok", ids["kept"]), ev("other_platform", "youtube", ids["gone"]),
                CmEvent(key="test.event.no_account", occurred_at=utcnow(), data={})])
    await db.commit()

    await cm_account_data.erase(db, "tiktok", gone, "all", False, keep=False)
    await cm_account_data.rgpd_erase_account(db, "tiktok", rgpd, u.id)
    left = sorted((await db.execute(select(CmEvent.key))).scalars())
    assert left == ["test.event.kept", "test.event.no_account", "test.event.other_platform"]
