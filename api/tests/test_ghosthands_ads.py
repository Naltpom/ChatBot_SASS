"""Pubs récompensées de l'app Ghost Hands (src/ghosthands/ads) : rappels signés de Google, quota du jour, morceau
entier 24 h et partie d'un mode abonné, sur la vraie base jetable."""
import base64
from urllib.parse import urlencode

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from src.core.config import settings
from src.ghosthands.ads import service, ssv
from src.ghosthands.catalog import today
from src.models.music import MusicProGift
from src.services import music_service as ms

from helpers.ghosthands import APP
from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

KEY = ec.generate_private_key(ec.SECP256R1())
OTHER = ec.generate_private_key(ec.SECP256R1())


def _callback(custom: str, user_id: str, txid: str, key=KEY, unit: str = "4543756256") -> str:
    query = urlencode({"ad_network": "5450213213286189855", "ad_unit": unit, "custom_data": custom,
                       "reward_amount": "1", "reward_item": "reward", "timestamp": "1766354400000",
                       "transaction_id": txid, "user_id": user_id})
    sig = base64.urlsafe_b64encode(key.sign(query.encode(), ec.ECDSA(hashes.SHA256()))).decode().rstrip("=")
    return f"{APP}/ads/ssv?{query}&signature={sig}&key_id=42"


@pytest.fixture
def google_key(monkeypatch):
    async def key(key_id):
        return KEY.public_key() if key_id == 42 else None
    monkeypatch.setattr(ssv, "_key", key)
    monkeypatch.setattr(today, "free_sheet_id", lambda db, now=None: _none())


async def _none():
    return None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_signed_callbacks_unlock_a_song_and_runs_three_a_day(pg_session, ghapp, google_key):
    me = await _user(pg_session, "ads-me@t.dev")
    s = await _sheet(pg_session, "ads-1", instrument="batterie")
    s.public_domain = False
    s.has_notes = ms.save_notes(s.id, {"instrument": "batterie", "bpm": 120, "mesure": "4/4", "duree": 60.0, "notes": [
        {"t": float(i), "d": 0.1, "p": 38, "v": 90, "main": "G", "element": "caisse_claire", "membre": "G"}
        for i in range(60)]})
    await pg_session.commit()
    sid, uid = s.id, str(me.id)
    async with Client(pg_session) as c:
        h = _bearer(await _link(c, me))
        assert (await c.http.get(_callback(f"song:{sid}", uid, "t1", OTHER))).status_code == 403
        assert (await c.http.get(_callback("song:1", "", "check"))).status_code == 200
        assert (await c.http.get(f"{APP}/sheets/{sid}/notes", headers=h)).json()["full"] is False
        assert (await c.http.post(f"{APP}/sheets/{sid}/game/runs", headers=h, json={"level": "deathmatch"})).status_code == 403

        assert (await c.http.get(_callback(f"song:{sid}", uid, "t1"))).status_code == 200
        assert (await c.http.get(_callback(f"song:{sid}", uid, "t1"))).status_code == 200
        notes = (await c.http.get(f"{APP}/sheets/{sid}/notes", headers=h)).json()
        assert notes["full"] is True and notes["ad_until"]
        assert (await c.http.get(f"{APP}/sheets/{sid}/notes")).json()["full"] is False
        run = {"level": "deathmatch", "ad": True}
        assert (await c.http.post(f"{APP}/sheets/{sid}/game/runs", headers=h, json=run)).json()["detail"] == "no_ad_run"

        assert (await c.http.get(_callback("run", uid, "t2"))).status_code == 200
        assert (await c.http.get(f"{APP}/ads", headers=h)).json() == {"left": 1, "daily": service.DAILY, "runs": 1, "test": True}
        assert (await c.http.post(f"{APP}/sheets/{sid}/game/runs", headers=h, json=run)).status_code == 201
        assert (await c.http.post(f"{APP}/sheets/{sid}/game/runs", headers=h, json=run)).status_code == 403

        await c.http.get(_callback("run", uid, "t3"))
        await c.http.get(_callback("run", uid, "t4"))
        assert (await c.http.get(f"{APP}/ads", headers=h)).json() == {"left": 0, "daily": service.DAILY, "runs": 1, "test": True}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_beta_test_ads_are_credited_from_the_phone_until_ads_go_live(pg_session, ghapp, monkeypatch):
    me = await _user(pg_session, "ads-beta@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _bearer(await _link(c, me))
        assert (await c.http.post(f"{APP}/ads/test-reward", headers=h, json={"custom_data": "run"})).status_code == 204
        assert (await c.http.get(f"{APP}/ads", headers=h)).json()["runs"] == 1
        monkeypatch.setattr(settings, "GHOSTHANDS_ADS_LIVE", True)
        assert (await c.http.post(f"{APP}/ads/test-reward", headers=h, json={"custom_data": "run"})).status_code == 404
        assert (await c.http.get(f"{APP}/ads", headers=h)).json()["test"] is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_feed_places_native_ads_for_visitors_and_free_accounts_only(pg_session, ghapp):
    me = await _user(pg_session, "ads-feed@t.dev")
    pg_session.add(MusicProGift(user_id=me.id, plan="player"))
    await pg_session.commit()
    async with Client(pg_session) as c:
        plan = (await c.http.get(f"{APP}/feed?tab=top")).json()["ads"]
        assert plan == {"first": 3, "every": 8, "test": True, "android": settings.GHOSTHANDS_FEED_AD_UNIT_ANDROID,
                        "ios": settings.GHOSTHANDS_FEED_AD_UNIT_IOS}
        h = _bearer(await _link(c, me))
        assert (await c.http.get(f"{APP}/feed?tab=top", headers=h)).json()["ads"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_only_signed_parameters_of_our_ad_units_give_a_reward(pg_session, ghapp, google_key):
    me = await _user(pg_session, "ads-forge@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _bearer(await _link(c, me))
        added = f"&user_id={me.id}&custom_data=run&transaction_id=forged"
        assert (await c.http.get(_callback("run", "999999", "f1") + added)).status_code == 200
        assert (await c.http.get(_callback("run", str(me.id), "f2", unit="1234"))).status_code == 200
        assert (await c.http.get(f"{APP}/ads", headers=h)).json()["left"] == service.DAILY
