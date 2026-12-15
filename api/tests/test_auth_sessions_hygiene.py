"""Sessions : période d'apprentissage de l'alerte « Nouvelle connexion » pour les comptes antérieurs aux sessions,
abonnements web push supprimés avec la session du navigateur, réservation de l'alerte par l'id de la session (pas
de collision de CRC), purge des sessions, appareils de confiance et réservations terminés, ancienne app qui
réactive ses notifications. DB réelle."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.auth_session import TrustedDevice, UserSession
from src.models.cm_mobile import CmPushEvent
from src.models.cm_notifications import CmNotification, CmWebPushSubscription
from src.services import auth_sessions
from src.cm.core import push as cm_push

from helpers.auth_sessions import (  # noqa: F401  (fixtures)
    CHROME_WIN, EDGE_WIN, FIREFOX_MAC, SAFARI_IPHONE, _browser, _login, db_app, mails,
)
from helpers.cm_notifications import FCM, _browser_keys, vapid  # noqa: F401  (fixture)
from helpers.twofa import _PW, _seed_user, _twofa_local_limits  # noqa: F401  (fixture)


def _old_session(user_id: int, days: int, ua: str = SAFARI_IPHONE, **kw) -> UserSession:
    now = utcnow()
    return UserSession(user_id=user_id, sid=f"old-{days}-{ua[:5]}-{kw.get('method', 'password')}",
                       created_at=now - timedelta(days=days), last_seen_at=now - timedelta(days=min(days, 3)),
                       expires_at=now + timedelta(days=10), user_agent=ua, app="cm",
                       method=kw.pop("method", "password"), **kw)


# ------------------------------------------------------------ apprentissage ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_false_alerts_right_after_deploy_for_existing_accounts(db_app, mails):
    db = db_app
    await _seed_user(db, email="old@test.dev")          # compte antérieur : aucune ligne « signup »
    for ua, ip in ((CHROME_WIN, "10.1.0.1"), (SAFARI_IPHONE, "10.1.0.2"), (FIREFOX_MAC, "10.1.0.3")):
        async with _browser(ua, ip) as b:
            await _login(b, "old@test.dev")
    assert mails == [] and (await db.execute(select(func.count(CmNotification.id)))).scalar() == 0
    # Première session enregistrée il y a 15 jours : fin de l'apprentissage, un nouvel appareil alerte.
    for row in (await db.execute(select(UserSession))).scalars():
        row.created_at = row.created_at - timedelta(days=15)
    await db.commit()
    async with _browser(EDGE_WIN, "10.1.0.4") as b:
        await _login(b, "old@test.dev")
    assert len(mails) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_accounts_get_alerts_without_learning_period(db_app, mails, monkeypatch):
    from src.routers import auth as auth_router
    monkeypatch.setattr(auth_router, "send_account_email", lambda *a, **k: None)
    async with _browser(CHROME_WIN, "10.2.0.1") as a:
        r = await a.post("/api/auth/register", json={"name": "Neo", "email": "neo@test.dev", "password": _PW,
                                                      "account_type": "perso", "invites": [],
                                                      "website": "", "elapsed_ms": 5000})
        assert r.status_code == 200
    async with _browser(SAFARI_IPHONE, "10.2.0.2") as b:
        await _login(b, "neo@test.dev")                  # première connexion après l'inscription : rien
    async with _browser(FIREFOX_MAC, "10.2.0.3") as c:
        await _login(c, "neo@test.dev")
    assert len(mails) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unknown_device_rules(db_app):
    db = db_app
    user = await _seed_user(db, email="rules@test.dev")
    iph = auth_sessions.ip_hash("10.3.0.1")
    db.add(_old_session(user.id, 30, CHROME_WIN, ip_hash=iph, device_hash="d" * 64))
    db.add(_old_session(user.id, 40, FIREFOX_MAC, ip_hash=iph))               # ligne antérieure au cookie
    db.add(_old_session(user.id, 41, "curl/8", ip_hash=iph))                   # « Appareil inconnu »
    await db.commit()
    now = utcnow()
    unknown = auth_sessions._unknown_device
    label = auth_sessions.device_label
    assert await unknown(db, user.id, label(CHROME_WIN), "x" * 64, auth_sessions.ip_hash("9.9.9.9"), now)
    assert not await unknown(db, user.id, label(CHROME_WIN), "d" * 64, auth_sessions.ip_hash("9.9.9.9"), now)
    assert not await unknown(db, user.id, label(FIREFOX_MAC), None, iph, now)
    assert await unknown(db, user.id, label("wget/1"), "y" * 64, auth_sessions.ip_hash("8.8.8.8"), now)


# ------------------------------------------------------------------ web push ---

async def _subscribe(client, name: str) -> int:
    _, keys, _ = _browser_keys()
    r = await client.put("/api/cm/web-push", json={"subscription": {"endpoint": FCM + name, "keys": keys}})
    assert r.status_code == 200, r.text
    return r.json()["id"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_revoking_a_browser_session_removes_its_web_push(db_app, mails, vapid):
    db = db_app
    user = await _seed_user(db, email="wp@test.dev")
    uid = user.id
    a, b = _browser(CHROME_WIN, "10.4.0.1"), _browser(FIREFOX_MAC, "10.4.0.2")
    await _login(a, "wp@test.dev")
    await _login(b, "wp@test.dev")
    sub_a, sub_b = await _subscribe(a, "a"), await _subscribe(b, "b")
    sess_b = (await db.execute(select(UserSession).where(UserSession.user_id == uid, UserSession.ip_hash ==
                                                         auth_sessions.ip_hash("10.4.0.2")))).scalar_one()
    assert (await db.get(CmWebPushSubscription, sub_b)).session_id == sess_b.id
    # Sécurité > Déconnecter ce navigateur, depuis A.
    assert (await a.delete(f"/api/auth/sessions/web/{sess_b.id}")).status_code == 200
    db.expire_all()
    assert await db.get(CmWebPushSubscription, sub_b) is None
    assert await db.get(CmWebPushSubscription, sub_a) is not None
    fan = await cm_push._Fanout.load(db, user_ids=[uid])
    assert [s.id for s in fan.subs_by_user.get(uid, [])] == [sub_a]
    # « Déconnecter tous les autres » : un ancien abonnement sans session part aussi ; celui de A reste.
    legacy = CmWebPushSubscription(user_id=uid, endpoint=FCM + "legacy", p256dh="p", auth="a", enabled=True,
                                   created_at=utcnow())
    db.add(legacy)
    await db.commit()
    legacy_id = legacy.id
    assert (await a.post("/api/auth/sessions/revoke-others")).status_code == 200
    db.expire_all()
    assert await db.get(CmWebPushSubscription, legacy_id) is None
    assert await db.get(CmWebPushSubscription, sub_a) is not None
    await a.aclose()
    await b.aclose()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_web_push_of_a_closed_session_is_skipped_at_send(db_app, vapid):
    db = db_app
    user = await _seed_user(db, email="wp2@test.dev")
    gone = _old_session(user.id, 5, revoked_at=utcnow())
    db.add(gone)
    await db.flush()
    db.add(CmWebPushSubscription(user_id=user.id, endpoint=FCM + "gone", p256dh="p", auth="a", enabled=True,
                                 created_at=utcnow(), session_id=gone.id))
    db.add(CmWebPushSubscription(user_id=user.id, endpoint=FCM + "old", p256dh="p", auth="a", enabled=True,
                                 created_at=utcnow()))
    await db.commit()
    fan = await cm_push._Fanout.load(db, user_ids=[user.id])
    assert [s.endpoint for s in fan.subs_by_user.get(user.id, [])] == [FCM + "old"]


# ------------------------------------------------------- réservation et purge ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_login_reservation_uses_session_id_and_is_purged(db_app):
    db = db_app
    u1 = await _seed_user(db, email="r1@test.dev")
    u2 = await _seed_user(db, email="r2@test.dev")
    # Même CRC forcé pour deux personnes : avec ref_id, chacune a sa cloche.
    for u, sid in ((u1, 101), (u2, 102)):
        await cm_push.notify_person(db, u.id, "new_login", title="t", body="b", ref="same", ref_id=sid, email=False)
    rows = (await db.execute(select(CmNotification.user_id))).scalars().all()
    assert sorted(rows) == sorted([u1.id, u2.id])
    events = (await db.execute(select(CmPushEvent).where(CmPushEvent.kind == "n_new_login"))).scalars().all()
    assert sorted(e.ref_id for e in events) == [101, 102]
    for e in events:
        e.created_at = utcnow() - timedelta(days=31)
    db.add(CmPushEvent(kind="e_comments", ref_id=1, created_at=utcnow() - timedelta(days=3)))
    db.add(CmPushEvent(kind="idle", ref_id=7, created_at=utcnow() - timedelta(days=60)))
    await db.commit()
    await cm_push.purge(db)
    kinds = (await db.execute(select(CmPushEvent.kind))).scalars().all()
    assert "n_new_login" not in kinds and "e_comments" not in kinds and "idle" in kinds


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_purge_expired_sessions_and_trusted_devices(db_app):
    db = db_app
    user = await _seed_user(db, email="purge@test.dev")
    now = utcnow()
    recent = _old_session(user.id, 2)
    old_revoked = _old_session(user.id, 95, revoked_at=now - timedelta(days=91))
    db.add_all([recent, old_revoked,
                TrustedDevice(user_id=user.id, token_hash="t" * 64, created_at=now - timedelta(days=60),
                              expires_at=now - timedelta(days=46)),
                TrustedDevice(user_id=user.id, token_hash="u" * 64, created_at=now - timedelta(days=2),
                              expires_at=now + timedelta(days=12))])
    await db.commit()
    await auth_sessions.purge_expired(db)
    assert [r.sid for r in (await db.execute(select(UserSession))).scalars()] == [recent.sid]
    assert [d.token_hash for d in (await db.execute(select(TrustedDevice))).scalars()] == ["u" * 64]
