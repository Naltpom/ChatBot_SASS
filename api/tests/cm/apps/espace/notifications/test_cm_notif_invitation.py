"""Chapote CM — invitation à un groupe (type « invitation » du catalogue) : cloche, téléphone et navigateur passent par
le moteur commun et suivent les réglages de la personne invitée, l'e-mail d'invitation aussi (quand elle a un
compte) ; « Recevoir ici » envoyé par l'app (PUT /api/cm/mobile/push `receive`), anciennes versions inchangées.
Vraie base jetable ; aucun envoi réel (Expo simulé, e-mails capturés)."""
import json
import secrets

import httpx
import pytest
from sqlalchemy import select

from src.models.cm_mobile import CmMobileDevice
from src.models.cm_notifications import CmNotification
from src.cm.core import push as cm_push

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.cm_notifications import vapid  # noqa: F401  (fixture)
from helpers.cm_sharing import _group, _named, mails  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)

PHONE = "ExponentPushToken[bbbbbbbbbbbb]"


@pytest.fixture
def expo():
    sent: list[dict] = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        sent.extend(body)
        return httpx.Response(200, json={"data": [{"status": "ok"} for _ in body]})
    cm_push._transport = httpx.MockTransport(handler)
    yield sent
    cm_push._transport = None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_invitation_follows_person_prefs(pg_session, cmenv, tiktok, mails, expo, vapid):
    db = pg_session
    a = await _named(db, "a@t.dev", "Sophie")
    b = await _user(db, "b@t.dev")
    c_ = await _user(db, "c@t.dev")
    acc = await _account(db, owner=a, open_id="inv-1")
    db.add(CmMobileDevice(user_id=b.id, token_hash=secrets.token_hex(32), push_token=PHONE))
    db.add(CmMobileDevice(user_id=c_.id, token_hash=secrets.token_hex(32),
                          push_token="ExponentPushToken[cccccccccccc]"))
    await db.commit()
    async with Client(db) as c:
        # Le type est proposé à tout le monde, avec l'e-mail (niveau important), même sans compte connecté.
        s = (await c.as_(b).get("/api/cm/notifications/settings")).json()
        inv = next(t for t in s["types"] if t["key"] == "invitation")
        assert inv["category"] == "partage" and inv["channels"]["email"] == {"on": True, "locked": False}
        # b coupe le téléphone et l'e-mail des invitations.
        r = await c.as_(b).patch("/api/cm/notifications/settings",
                                 json={"prefs": {"invitation": {"phone": False, "email": False}}})
        assert r.status_code == 200, r.text
        g = await _group(c, a, None, "Musique", acc)
        for who in ("b@t.dev", "c@t.dev"):
            assert (await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares",
                                        json={"email": who, "role": "editor"})).status_code == 200
        # b : ni e-mail ni téléphone, mais la cloche (lien vers Partage, type dans data.pref).
        assert [m["to"] for m in mails] == [["c@t.dev"]]
        assert [m["data"]["type"] for m in expo] == ["invitation"] and expo[0]["to"].endswith("[cccccccccccc]")
        assert expo[0]["title"] == "Sophie vous invite sur « Musique »"
        rows = {n.user_id: n for n in (await db.execute(select(CmNotification))).scalars()}
        assert set(rows) == {b.id, c_.id}
        assert rows[b.id].kind == "invitation" and rows[b.id].data["pref"] == "invitation"
        assert rows[b.id].data["link"].startswith("/partage?invitation=")
        assert "Peut publier" in rows[b.id].body
        # Navigateur encore actif : la notification compte dans la pastille ; tout coupé : elle reste, sans compter.
        bell = (await c.as_(b).get("/api/cm/notifications")).json()
        assert bell["unread"] == 1 and bell["items"][0]["muted"] is False
        await c.as_(b).patch("/api/cm/notifications/settings", json={"prefs": {"invitation": {"web": False}}})
        bell = (await c.as_(b).get("/api/cm/notifications")).json()
        assert bell["unread"] == 0 and bell["items"][0]["muted"] is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_app_sends_receive_here_and_locale(pg_session, cmenv):
    db = pg_session
    a = await _user(db, "a@t.dev")
    await db.commit()
    async with Client(db) as c:
        h = c.as_(a)
        tok = (await h.post("/api/cm/mobile/devices", json={})).json()["refresh_token"]
        r = await h.put("/api/cm/mobile/push", json={"refresh_token": tok, "push_token": PHONE, "receive": True,
                                                    "locale": "en-US"})
        assert r.status_code == 200 and r.json()["enabled"] is True and r.json()["receive"] is True
        # « Recevoir ici » coupé : le jeton reste (réactivable depuis le site), le téléphone ne reçoit plus rien.
        r = (await h.put("/api/cm/mobile/push", json={"refresh_token": tok, "receive": False})).json()
        assert r["enabled"] is True and r["receive"] is False
        # Ancienne version : pas de `receive`, rien ne change ; « désactiver » retire le jeton comme avant.
        r = (await h.put("/api/cm/mobile/push", json={"refresh_token": tok, "prefs": {"published": False}})).json()
        assert r["receive"] is False and r["prefs"]["published"] is False
        r = (await h.put("/api/cm/mobile/push", json={"refresh_token": tok, "push_token": ""})).json()
        assert r["enabled"] is False
    dev = (await db.execute(select(CmMobileDevice))).scalar_one()
    await db.refresh(dev)
    assert dev.enabled is False and dev.locale == "en" and dev.push_token is None
