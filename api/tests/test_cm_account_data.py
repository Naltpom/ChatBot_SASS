"""Effacement des données d'un compte (services/cm_account_data.py) : ses événements du bus partent avec lui."""
import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm_events import CmEvent
from src.services import cm_account_data

from test_cm import cmenv  # noqa: F401  (fixture)
from test_tiktok import _account, _user


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_erase_and_rgpd_erase_delete_the_account_events(pg_session, cmenv):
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
