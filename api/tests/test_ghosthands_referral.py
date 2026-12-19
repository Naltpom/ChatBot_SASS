"""Parrainage de l'app Ghost Hands (src/ghosthands/referral), sur la vraie base jetable."""
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from src.core.time import utcnow
from src.ghosthands.progress import service as progress
from src.ghosthands.progress.models import GhPracticeClock
from src.ghosthands.referral import service
from src.ghosthands.social.models import GhProfile
from src.models.music import MusicAppDevice, MusicProGift
from helpers.ghosthands import APP
from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)


async def _later(db, user_id, seconds):
    """Recule l'horloge de pratique et la connexion de l'appareil du compte, comme si `seconds` s'étaient écoulées."""
    back = timedelta(seconds=seconds)
    await db.execute(update(GhPracticeClock).where(GhPracticeClock.user_id == user_id).values(at=GhPracticeClock.at - back))
    await db.execute(update(MusicAppDevice).where(MusicAppDevice.user_id == user_id)
                     .values(created_at=MusicAppDevice.created_at - back))
    await db.commit()


async def gift_of(db, user_id):
    q = select(MusicProGift).where(MusicProGift.user_id == user_id).execution_options(populate_existing=True)
    return (await db.execute(q)).scalar_one_or_none()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_referral_rewards_both_once_the_invitee_has_practiced(pg_session, ghapp):
    host = await _user(pg_session, "ref-host@t.dev")
    guest = await _user(pg_session, "ref-guest@t.dev")
    old = await _user(pg_session, "ref-old@t.dev", created_at=utcnow() - timedelta(days=90))
    pg_session.add_all([GhProfile(user_id=host.id, handle="refhost"), GhProfile(user_id=guest.id, handle="refguest")])
    pg_session.add(MusicProGift(user_id=host.id, plan="creator", ends_at=utcnow() + timedelta(days=3)))
    await pg_session.commit()
    async with Client(pg_session) as c:
        hh, hg, ho = [_bearer(await _link(c, u)) for u in (host, guest, old)]
        assert (await c.http.get(f"{APP}/referral", headers=hh)).json()["code"] == "refhost"
        assert (await c.http.post(f"{APP}/referral", headers=hg, json={"code": "nobody"})).status_code == 404
        assert (await c.http.post(f"{APP}/referral", headers=hg, json={"code": "@refguest"})).status_code == 400
        assert (await c.http.post(f"{APP}/referral", headers=ho, json={"code": "refhost"})).status_code == 403
        r = await c.http.post(f"{APP}/referral", headers=hg, json={"code": "@RefHost"})
        assert r.status_code == 200 and r.json()["referred_by"] == "refhost" and not r.json()["can_redeem"]
        assert (await c.http.post(f"{APP}/referral", headers=hg, json={"code": "refhost"})).status_code == 409
        assert await gift_of(pg_session, guest.id) is None

        day = progress.server_day().isoformat()
        await c.http.post(f"{APP}/practice", headers=hg, json={"day": day, "seconds": 3600})
        assert await gift_of(pg_session, guest.id) is None, "une heure déclarée juste après la connexion ne compte pas"
        await _later(pg_session, guest.id, 30)
        await c.http.post(f"{APP}/practice", headers=hg, json={"day": day, "seconds": 30})
        assert await gift_of(pg_session, guest.id) is None
        await _later(pg_session, guest.id, 40)
        await c.http.post(f"{APP}/practice", headers=hg, json={"day": day, "seconds": 40})
        gift = await gift_of(pg_session, guest.id)
        assert gift.plan == "player" and gift.ends_at > utcnow() + timedelta(days=29)
        kept = await gift_of(pg_session, host.id)
        assert kept.plan == "creator" and kept.ends_at > utcnow() + timedelta(days=32)
        assert kept.ends_at < utcnow() + timedelta(days=34)
        out = (await c.http.get(f"{APP}/referral", headers=hh)).json()
        assert (out["invited"], out["rewarded"]) == (1, 1)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_gift_month_restarts_an_expired_gift_as_player(pg_session):
    u = await _user(pg_session, "ref-exp@t.dev")
    pg_session.add(MusicProGift(user_id=u.id, plan="creator", ends_at=utcnow() - timedelta(days=1)))
    await pg_session.commit()
    await service.gift_month(pg_session, u.id)
    await pg_session.commit()
    g = await pg_session.get(MusicProGift, u.id)
    assert g.plan == "player" and g.ends_at > utcnow() + timedelta(days=29)
