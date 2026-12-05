"""Chapote CM — réglages de notifications par personne : catalogue des types, règles (défauts par niveau,
exceptions par compte, « Recevoir ici », compte à reconnecter impossible à couper), reprise des anciens réglages
par appareil, compatibilité des anciennes versions de l'app et du site, anti-doublon site / téléphone, e-mails
des alertes importantes. Vraie base jetable (`real_db`) quand des requêtes sont en jeu ; aucun envoi réel."""
import importlib.util
import json
import secrets
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmAsset, CmPost, CmProfile, CmProposal, CmSource, CmTarget
from src.models.cm_mobile import CmMobileDevice
from src.models.cm_notifications import CmNotification, CmWebPushSubscription
from src.services import cm_notif_catalog as catalog
from src.services import cm_notif_email, cm_push
from src.services.cm_notif_prefs import PersonPrefs, PrefsError, account_types, resolve_lang

from test_cm import _ig_routine, cmenv  # noqa: F401  (fixture)
from test_cm_notifications import FCM, _browser_keys, vapid  # noqa: F401  (fixture)
from test_tiktok import Client, _org, _user
from test_tiktok import _account as _tt_account

PHONE = "ExponentPushToken[aaaaaaaaaaaa]"


# --------------------------------------------------------------------------
# Catalogue
# --------------------------------------------------------------------------

def test_catalog_platforms_and_channels():
    assert "tiktok_inbox" in account_types("tiktok")
    assert not {"comments", "messages", "permissions"} & set(account_types("tiktok"))   # pas d'API de commentaires
    assert {"comments", "permissions"} <= set(account_types("youtube")) and "messages" not in account_types("youtube")
    assert {"comments", "messages", "permissions"} <= set(account_types("instagram", "api"))
    assert not {"messages", "permissions"} & set(account_types("instagram", "routine"))
    assert "storage" not in account_types("tiktok") and "new_login" not in account_types("youtube")
    t = catalog.TYPES
    # E-mail : seulement les alertes qui demandent une action, jamais commentaires ni messages.
    assert [k for k in t if catalog.email_offered(t[k], t[k].level)] == ["failed", "reconnect", "permissions", "storage", "invitation",
                                                                          "new_login", "chain"]
    assert catalog.defaults(t["comments"], "critique")["email"] is False
    assert t["reconnect"].always == ("bell", "email") and t["reconnect"].key != t["failed"].key
    assert t["new_login"].always == ("bell", "email")             # alerte de sécurité : jamais coupée
    # Anciennes clés de l'app et du site : « draft » = À terminer dans TikTok ; rien ne mène à « reconnect ».
    assert catalog.LEGACY_KEYS["draft"] == "tiktok_inbox" and "reconnect" not in catalog.LEGACY_KEYS.values()
    out = {e["key"]: e for e in catalog.catalog_out("en", {k: v.level for k, v in t.items()})}
    assert out["tiktok_inbox"]["label"] == "Finish in TikTok" and out["comments"]["platforms"] == ["youtube", "instagram", "threads", "facebook"]
    assert catalog.catalog_out(None, {})[0]["label"] == "Une publication a échoué"


def test_chain_type_for_cm_admins_with_email():
    t = catalog.TYPES["chain"]
    assert t.staff_only and t.category == "admin" and not t.account and t.platforms is None
    assert catalog.email_offered(t, t.level) and catalog.defaults(t, t.level) == {"phone": True, "web": True, "email": True}
    assert catalog.BELL_KINDS["chain"] == "chain" and t.bell_kind == "chain"
    assert "chain" not in account_types("tiktok") and "chain" not in account_types("instagram", "api")
    out = {e["key"]: e for e in catalog.catalog_out("en", {k: v.level for k, v in catalog.TYPES.items()})}
    assert out["chain"]["label"] == "Automations (Chain Maker)" and out["chain"]["email_offered"] is True
    assert cm_notif_email.WINDOW["chain"] > timedelta(0) and cm_notif_email.INTRO["chain"]
    alert = cm_notif_email.Alert(1, "chain", "chain:7", "Automation stopped", "", "/chain/7")
    _, fr = cm_notif_email.build("chain", [alert], "Léa", None)
    _, en = cm_notif_email.build("chain", [alert], "Léa", "en")
    assert cm_notif_email.INTRO["chain"] in fr and "A Chain Maker automation needs your attention." in en
    assert cm_notif_email.INTRO["chain"] not in en
    assert cm_push._email_link("chain", None, None) == "/chain"
    assert cm_push._email_link("chain", None, None, "/chain/7") == "/chain/7"
    assert cm_push._link("chain", {"rule_id": 7, "run_id": 31}) == "/chain/7"
    assert cm_push._link("chain", {"rule_id": "7"}) == "/chain/7"
    for bad in ({}, {"rule_id": 0}, {"rule_id": -3}, {"rule_id": "7/x"}, {"rule_id": True}):
        assert cm_push._link("chain", bad) == "/chain", bad
    assert cm_push._link("chain", {}) == "/chain"


@pytest.mark.asyncio
async def test_admin_levels_extension_point():
    try:
        assert (await catalog.levels(None))["failed"] == "important"

        async def admin(db):
            return {"failed": "info", "published": "important", "inconnu": "critique", "comments": "futile"}
        catalog.set_level_loader(admin)
        lv = await catalog.levels(None)
        assert lv["failed"] == "info" and lv["published"] == "important" and lv["comments"] == "info" and "inconnu" not in lv
        # Niveau « info » : plus d'e-mail proposé pour les échecs ; « L'important seulement » suit le niveau.
        p = PersonPrefs(lv, accounts={"tiktok:1": {"mode": "important"}})
        assert p.channel_on("failed", "email") is False and p.wants("published", "phone", "tiktok", 1)
        assert not p.wants("failed", "phone", "tiktok", 1)

        async def broken(db):
            raise RuntimeError("table absente")
        catalog.set_level_loader(broken)
        assert (await catalog.levels(None))["failed"] == "important"
    finally:
        catalog.set_level_loader(None)


# --------------------------------------------------------------------------
# Règles des réglages
# --------------------------------------------------------------------------

LV = {k: t.level for k, t in catalog.TYPES.items()}


def test_defaults_and_person_prefs():
    p = PersonPrefs(LV)
    assert all(p.wants(k, c) for k in ("published", "failed", "comments") for c in ("phone", "web"))
    assert p.wants("failed", "email") and p.wants("storage", "email") and not p.wants("published", "email")
    assert not p.wants("comments", "email") and not p.wants("messages", "email")
    p.set_channel("published", "phone", False)
    p.set_channel("failed", "email", False)
    assert p.stored() == ({"published": {"phone": False}, "failed": {"email": False}}, None)
    p.set_channel("published", "phone", True)                      # retour au défaut : rien de stocké
    assert p.stored() == ({"failed": {"email": False}}, None)
    assert not p.wants("failed", "email") and p.wants("failed", "phone")
    with pytest.raises(PrefsError):
        p.set_channel("comments", "email", True)
    with pytest.raises(PrefsError):
        p.set_channel("inconnu", "phone", False)
    p.set_channel("comments", "email", False)                      # déjà coupé : sans effet
    # Plateforme : pas de commentaires TikTok, pas de « À terminer dans TikTok » sur YouTube.
    assert not p.wants("comments", "phone", "tiktok", 1) and not p.wants("tiktok_inbox", "phone", "youtube", 2)


def test_reconnect_bell_and_email_always():
    p = PersonPrefs(LV)
    with pytest.raises(PrefsError):
        p.set_channel("reconnect", "email", False)
    p.set_channel("reconnect", "phone", False)
    p.set_channel("failed", "phone", False)
    p.set_account("tiktok:3", "none")
    assert not p.wants("reconnect", "phone", "tiktok", 3) and not p.wants("reconnect", "web", "tiktok", 3)
    assert p.wants("reconnect", "email", "tiktok", 3) and p.wanted("reconnect", "tiktok", 3)    # cloche + e-mail
    assert p.wants("reconnect", "web", "tiktok", 4)                # le web reste réglable à part
    # Couper « Échec » ne coupe plus « compte à reconnecter ».
    assert not p.wants("failed", "phone") and PersonPrefs(LV, {"failed": {"phone": False}}).wants("reconnect", "phone", "tiktok", 1)


def test_account_exceptions():
    p = PersonPrefs(LV)
    p.set_account("instagram:9", "important")
    assert p.wants("failed", "phone", "instagram", 9) and p.wants("permissions", "phone", "instagram", 9)
    assert not p.wants("published", "phone", "instagram", 9) and not p.wants("comments", "web", "instagram", 9)
    assert p.wants("published", "phone", "instagram", 10)          # les autres comptes : réglage général
    p.set_account("instagram:9", "none")
    assert not p.wants("failed", "email", "instagram", 9) and not p.wanted("published", "instagram", 9)
    p.set_account("youtube:2", "custom", ["comments"])
    assert not p.wants("comments", "phone", "youtube", 2) and p.wants("published", "phone", "youtube", 2)
    assert p.wants("storage", "phone")                             # pas lié à un compte
    with pytest.raises(PrefsError):
        p.set_account("tiktok:1", "custom", ["comments"])          # TikTok ne produit pas de commentaires
    with pytest.raises(PrefsError):
        p.set_account("snapchat:1", "none")
    p.set_account("youtube:2", "custom", [])                       # rien de coupé = comme le réglage général
    p.set_account("instagram:9", "default")
    assert p.stored() == (None, None) and not p.mutes_anything()
    # Stocké abîmé ou ancien : ignoré sans erreur.
    q = PersonPrefs(LV, {"failed": {"phone": "non", "sms": False}, "x": {}}, {"bad": {}, "tiktok:1": {"mode": "custom", "off": ["comments"]}})
    assert q.stored() == (None, None)


def test_legacy_device_prefs_translation():
    p = PersonPrefs(LV)
    p.apply_legacy("phone", {"failed": False, "draft": False, "instagram:9:comments": False, "youtube:2:published": False,
                             "x:1:y": False, "messages": "non", "tiktok:1:comments": False})
    assert not p.wants("failed", "phone") and p.wants("failed", "web") and p.wants("reconnect", "phone", "instagram", 9)
    assert not p.wants("tiktok_inbox", "phone", "tiktok", 1)
    assert not p.wants("comments", "phone", "instagram", 9) and not p.wants("comments", "web", "instagram", 9)
    assert not p.wants("published", "phone", "youtube", 2)
    view = p.legacy_view("phone")
    assert view == {"failed": False, "storage": True, "published": True, "draft": False, "comments": True,
                    "messages": True, "instagram:9:comments": False}
    assert p.legacy_view("web")["failed"] is True
    p.apply_legacy("web", {"instagram:9:comments": True})
    assert p.account_mode("instagram", 9)["mode"] == "default"
    # Compte muet puis un type rallumé par une ancienne app : les autres restent coupés.
    p.set_account("instagram:9", "none")
    p.apply_legacy("phone", {"instagram:9:messages": True})
    exc = p.account_mode("instagram", 9)
    assert exc["mode"] == "custom" and "messages" not in exc["off"] and "published" in exc["off"]


def test_language_resolution():
    assert resolve_lang("en", "fr") == "en" and resolve_lang("fr", "en") is None
    assert resolve_lang("system", "en", "fr") == "en" and resolve_lang(None, None, "en") == "en"
    assert resolve_lang("system", None, None) is None


def _migration():
    path = next(Path(__file__).parent.parent.glob("alembic/versions/*_c1a0de5e5502_*.py"))
    spec = importlib.util.spec_from_file_location("m_c1a0de5e5502", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_migration_mapping_union_of_disabled():
    m = _migration()
    assert m.person_prefs([], []) == (None, None)
    prefs, accounts = m.person_prefs(
        [{"published": False, "failed": True}, json.dumps({"failed": False, "draft": False, "youtube:3:comments": False,
                                                           "tiktok:2:comments": False})],
        [{"messages": False, "comments": True, "instagram:9:messages": False, "instagram:9:comments": False}, None])
    assert prefs == {"published": {"phone": False}, "failed": {"phone": False}, "tiktok_inbox": {"phone": False},
                     "messages": {"web": False}}
    assert accounts == {"youtube:3": {"mode": "custom", "off": ["comments"]},
                        "instagram:9": {"mode": "custom", "off": ["comments", "messages"]}}
    # Lu par le moteur tel quel ; « Échec » coupé ne coupe pas « compte à reconnecter ».
    p = PersonPrefs(LV, prefs, accounts)
    assert p.stored() == (prefs, accounts) and p.wants("reconnect", "phone", "youtube", 3)


# --------------------------------------------------------------------------
# Anciennes routes (versions de l'app et du site déjà en circulation)
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_old_app_and_site_routes_write_person_prefs(pg_session, cmenv, vapid):
    db = pg_session
    a = await _user(db, "a@t.dev")
    await db.commit()
    _, keys, _ = _browser_keys()
    async with Client(db) as c:
        h = c.as_(a)
        tok = (await h.post("/api/cm/mobile/devices", json={})).json()["refresh_token"]
        r = await h.put("/api/cm/mobile/push", json={"refresh_token": tok, "push_token": PHONE, "locale": "en-GB",
                                                    "prefs": {"failed": False, "instagram:9:comments": False,
                                                              "inconnu": False, "youtube:abc:comments": False}})
        assert r.status_code == 200 and r.json()["prefs"]["failed"] is False and r.json()["receive"] is True
        r = await h.put("/api/cm/web-push", json={"subscription": {"endpoint": FCM + "w", "keys": keys},
                                                  "prefs": {"published": False}}, headers={"x-chapote-lang": "en"})
        assert r.status_code == 200 and r.json()["prefs"]["published"] is False and r.json()["prefs"]["failed"] is True
        s = (await h.get("/api/cm/notifications/settings")).json()
        types = {t["key"]: t["channels"] for t in s["types"]}
        assert types["failed"]["phone"]["on"] is False and types["failed"]["web"]["on"] is True
        assert types["reconnect"]["phone"]["on"] is True and types["reconnect"]["email"] == {"on": True, "locked": True}
        assert types["published"]["web"]["on"] is False and types["published"]["phone"]["on"] is True
        assert (await h.put("/api/cm/mobile/push", json={"refresh_token": tok, "prefs": {"x": "peut-être"}})).status_code == 422
    dev = (await db.execute(select(CmMobileDevice))).scalar_one()
    sub = (await db.execute(select(CmWebPushSubscription))).scalar_one()
    await db.refresh(dev)
    await db.refresh(sub)
    assert dev.locale == "en" and sub.locale == "en" and dev.push_prefs is None and sub.prefs is None
    prof = await db.get(CmProfile, a.id)
    await db.refresh(prof)
    assert prof.notif_accounts == {"instagram:9": {"mode": "custom", "off": ["comments"]}}


# --------------------------------------------------------------------------
# Page Notifications : lecture et réglages
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_settings_page_filtered_by_accounts(pg_session, cmenv, vapid):
    db = pg_session
    a = await _user(db, "a@t.dev")
    b = await _user(db, "b@t.dev")
    tt = await _tt_account(db, owner=a, open_id="oid-1")
    ig = await _ig_routine(db, owner=a)
    other = await _tt_account(db, owner=b, open_id="oid-2")
    db.add(CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token=PHONE, name="Pixel"))
    bdev = CmMobileDevice(user_id=b.id, token_hash=secrets.token_hex(32))
    db.add(bdev)
    await db.commit()
    _, keys, _ = _browser_keys()
    chrome = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    async with Client(db) as c:
        h = c.as_(a)
        sub = (await h.put("/api/cm/web-push", json={"subscription": {"endpoint": FCM + "me", "keys": keys}},
                           headers={"user-agent": chrome})).json()
        s = (await h.get("/api/cm/notifications/settings", params={"endpoint": FCM + "me"})).json()
        keys_ = [t["key"] for t in s["types"]]
        # TikTok + Instagram (routine) : ni messages ni permissions ; commentaires grâce à Instagram.
        assert keys_ == ["failed", "reconnect", "storage", "published", "tiktok_inbox", "manual_due", "drafts_ready", "comments",
                         "invitation", "new_login"]
        comments = next(t for t in s["types"] if t["key"] == "comments")
        assert set(comments["channels"]) == {"phone", "web"} and comments["category"] == "communaute"
        accs = {x["key"]: x for x in s["accounts"]}
        assert set(accs) == {f"tiktok:{tt.id}", f"instagram:{ig.id}"}
        assert "comments" not in accs[f"tiktok:{tt.id}"]["types"] and accs[f"instagram:{ig.id}"]["mode"] == "default"
        assert s["devices"]["browsers"] == [{"id": sub["id"], "label": "Chrome · Windows", "enabled": True,
                                             "created_at": s["devices"]["browsers"][0]["created_at"],
                                             "last_used_at": s["devices"]["browsers"][0]["last_used_at"], "current": True}]
        assert [p["name"] for p in s["devices"]["phones"]] == ["Pixel"] and s["email"] == "a@t.dev"
        assert s["devices"]["phones"][0]["current"] is False
        # L'app se reconnaît par son `device_id` (jamais par son jeton) ; un autre id ne marque rien.
        me = (await h.get("/api/cm/notifications/settings",
                          headers={"x-chapote-device": str(s["devices"]["phones"][0]["id"])})).json()
        assert me["devices"]["phones"][0]["current"] is True and me["devices"]["browsers"][0]["current"] is False
        bad = (await h.get("/api/cm/notifications/settings", headers={"x-chapote-device": str(bdev.id)})).json()
        assert not any(p["current"] for p in bad["devices"]["phones"])
        assert s["language"] == {"setting": "system", "effective": "fr"} and s["web_push"] is True
        assert [x["key"] for x in s["categories"]] == ["important", "publications", "communaute", "partage", "securite"]
        en = (await h.get("/api/cm/notifications/settings", headers={"x-chapote-lang": "en"})).json()
        assert en["types"][0]["label"] == "A post failed" and en["categories"][2]["label"] == "Community"

        # Réglages : général, exception de compte, « Recevoir ici ».
        phone_id = s["devices"]["phones"][0]["id"]
        r = await h.patch("/api/cm/notifications/settings", json={
            "prefs": {"failed": {"email": False}, "published": {"phone": False, "web": True}},
            "accounts": {f"instagram:{ig.id}": {"mode": "custom", "off": ["comments"]}, f"tiktok:{tt.id}": {"mode": "none"}},
            "devices": [{"kind": "phone", "id": phone_id, "enabled": False}, {"kind": "browser", "id": sub["id"], "enabled": False}]})
        assert r.status_code == 200, r.text
        s = r.json()
        failed = next(t for t in s["types"] if t["key"] == "failed")["channels"]
        assert failed["email"]["on"] is False and failed["phone"]["on"] is True
        accs = {x["key"]: x for x in s["accounts"]}
        assert accs[f"instagram:{ig.id}"]["off"] == ["comments"] and accs[f"tiktok:{tt.id}"]["mode"] == "none"
        assert s["devices"]["phones"][0]["enabled"] is False and s["devices"]["browsers"][0]["enabled"] is False
        # Refusés : compte à reconnecter sans e-mail, e-mail des commentaires, compte d'un autre, appareil d'un autre.
        for bad, code in (({"prefs": {"reconnect": {"email": False}}}, 400), ({"prefs": {"comments": {"email": True}}}, 400),
                          ({"prefs": {"nope": {"phone": False}}}, 400),
                          ({"accounts": {f"tiktok:{other.id}": {"mode": "none"}}}, 404),
                          ({"accounts": {f"tiktok:{tt.id}": {"mode": "custom", "off": ["comments"]}}}, 400),
                          ({"devices": [{"kind": "phone", "id": bdev.id, "enabled": False}]}, 404)):
            assert (await h.patch("/api/cm/notifications/settings", json=bad)).status_code == code, bad
        r = await h.patch("/api/cm/notifications/settings", json={"accounts": {f"tiktok:{tt.id}": None}})
        assert {x["key"]: x for x in r.json()["accounts"]}[f"tiktok:{tt.id}"]["mode"] == "default"
    await db.refresh(bdev)
    assert bdev.enabled is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_chain_settings_only_for_cm_admins(pg_session, cmenv, vapid):
    from app_admins import make_admin
    db = pg_session
    cm_admin = await _user(db, "cm@t.dev")
    chapote_admin = await _user(db, "site@t.dev")
    plain = await _user(db, "plain@t.dev")
    await make_admin(db, cm_admin, ("cm",))
    await make_admin(db, chapote_admin, ("chapote", "music", "emails"))
    await db.commit()
    async with Client(db) as c:
        s = (await c.as_(cm_admin).get("/api/cm/notifications/settings")).json()
        chain = next(t for t in s["types"] if t["key"] == "chain")
        assert chain["category"] == "admin" and set(chain["channels"]) == {"phone", "web", "email"}
        assert all(ch["on"] and not ch["locked"] for ch in chain["channels"].values())
        r = await c.as_(cm_admin).patch("/api/cm/notifications/settings", json={"prefs": {"chain": {"email": False}}})
        assert r.status_code == 200, r.text
        chain = next(t for t in r.json()["types"] if t["key"] == "chain")
        assert chain["channels"]["email"]["on"] is False and chain["channels"]["phone"]["on"] is True
        for who in (chapote_admin, plain):
            s = (await c.as_(who).get("/api/cm/notifications/settings")).json()
            assert "chain" not in [t["key"] for t in s["types"]], who.email


# --------------------------------------------------------------------------
# Envoi : réglages de la personne, appareils, anti-doublon, e-mails
# --------------------------------------------------------------------------

@pytest.fixture
def mails(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(cm_notif_email, "send_account_email",
                        lambda to, subject, text, **kw: sent.append({"to": to, "subject": subject, "text": text, **kw}))
    return sent


async def _post(db, owner, acc, status, title="Clair de lune", **kw):
    post = CmPost(owner_user_id=owner.id, user_id=owner.id, title=title, video_size=1, status="READY")
    db.add(post)
    await db.flush()
    t = CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, scheduled_at=utcnow(), options={},
                 status=status, **kw)
    db.add(t)
    await db.flush()
    return t


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_delivery_follows_person_prefs_devices_and_accounts(pg_session, cmenv, vapid, mails):
    db = pg_session
    a = await _user(db, "a@t.dev")
    loud = await _tt_account(db, owner=a, open_id="oid-1")
    muted = await _tt_account(db, owner=a, open_id="oid-2")
    on = CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token=PHONE)
    off = CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token="ExponentPushToken[bbbbbbbbbbbb]",
                         enabled=False)
    _, keys, _ = _browser_keys()
    db.add_all([on, off, CmWebPushSubscription(user_id=a.id, endpoint=FCM + "w", p256dh=keys["p256dh"], auth=keys["auth"],
                                               created_at=utcnow())])
    db.add(CmProfile(user_id=a.id, notif_prefs={"published": {"web": False}},
                     notif_accounts={f"tiktok:{muted.id}": {"mode": "none"}}))
    await _post(db, a, loud, "PUBLISHED", url="https://www.tiktok.com/@x/video/1")
    await _post(db, a, muted, "PUBLISHED", title="Muet")
    muted.needs_reconnect = True
    await db.commit()

    box = await cm_push.gather(db)
    assert [(m["to"], m["title"]) for m in box.mobile] == [(PHONE, "Vidéo publiée")]    # ni l'appareil coupé, ni le compte muet
    assert box.web == []                                           # navigateur : publiée coupée, compte muet
    rows = (await db.execute(select(CmNotification).where(CmNotification.user_id == a.id)
                             .order_by(CmNotification.id))).scalars().all()
    assert [(r.kind, r.data["pref"]) for r in rows] == [("published", "published"), ("published", "published"),
                                                        ("reconnect", "reconnect")]          # la cloche garde tout
    # Compte muet : à reconnecter quand même par e-mail (impossible à couper), avec le lien vers sa fiche.
    assert len(mails) == 1 and mails[0]["to"] == ["a@t.dev"] and mails[0]["kind"] == "cm_alert"
    assert mails[0]["subject"] == "TikTok à reconnecter" and f"/comptes?compte=tiktok:{muted.id}" in mails[0]["text"]
    assert "ne peut pas être coupé" in mails[0]["text"]
    async with Client(db) as c:
        r = (await c.as_(a).get("/api/cm/notifications")).json()
    # Pastille : la publication du compte muet n'y compte pas ; « à reconnecter » toujours.
    assert r["unread"] == 2 and [x["muted"] for x in r["items"]] == [False, True, False]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_phone_while_on_the_site(pg_session, cmenv, vapid, mails):
    db = pg_session
    a = await _user(db, "a@t.dev")
    acc = await _tt_account(db, owner=a, open_id="oid-1")
    db.add(CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token=PHONE))
    _, keys, _ = _browser_keys()
    db.add(CmWebPushSubscription(user_id=a.id, endpoint=FCM + "w", p256dh=keys["p256dh"], auth=keys["auth"], created_at=utcnow()))
    await db.commit()
    async with Client(db) as c:
        h = c.as_(a)
        await h.get("/api/cm/notifications", headers={"x-chapote-app": "cm-mobile"})      # l'app : pas une visite du site
        prof = await db.get(CmProfile, a.id)
        assert prof is None or prof.web_seen_at is None
        await h.get("/api/cm/notifications", headers={"x-chapote-app": "cm", "x-chapote-lang": "en"})
    prof = await db.get(CmProfile, a.id)
    await db.refresh(prof)
    assert prof.web_seen_at is not None and prof.locale == "en"
    await _post(db, a, acc, "PUBLISHED")
    await db.commit()
    box = await cm_push.gather(db)
    assert box.mobile == [] and [m["payload"]["title"] for m in box.web] == ["Video posted"]   # sur le site : pas de téléphone…
    rows = (await db.execute(select(CmNotification))).scalars().all()
    assert [r.title for r in rows] == ["Video posted"]             # … la cloche l'a, dans la langue du site
    # Parti du site depuis plus de 2 minutes : le téléphone reçoit.
    prof.web_seen_at = utcnow() - timedelta(minutes=3)
    await _post(db, a, acc, "PUBLISHED", title="Deux")
    await db.commit()
    assert [m["title"] for m in await cm_push.collect(db)] == ["Video posted"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_alert_emails_deduplicated_and_localised(pg_session, cmenv, mails):
    db = pg_session
    a = await _user(db, "a@t.dev")
    b = await _user(db, "b@t.dev")
    org = await _org(db, a, (b, "member"))
    one = await _tt_account(db, org=org, by=a, open_id="oid-1")
    two = await _tt_account(db, org=org, by=a, open_id="oid-2")
    db.add(CmProfile(user_id=a.id, language="system", locale="en"))
    db.add(CmProfile(user_id=b.id, notif_prefs={"failed": {"email": False}}))
    for _ in range(2):
        post = CmPost(organization_id=org.id, user_id=a.id, title="Clair de lune", video_size=1, status="READY")
        db.add(post)
        await db.flush()
        db.add(CmTarget(post_id=post.id, platform="tiktok", account_id=one.id, scheduled_at=utcnow(), options={},
                        status="FAILED", error_message="Publication refusée par TikTok."))
    await db.commit()
    await cm_push.collect(db)
    # Deux échecs du même compte au même passage : un seul e-mail (deux lignes) ; b a coupé l'e-mail des échecs.
    assert len(mails) == 1 and mails[0]["to"] == ["a@t.dev"] and mails[0]["lang"] == "en"
    assert mails[0]["subject"] == "Failed on TikTok (+1)" and mails[0]["text"].startswith("Hi a,")
    assert mails[0]["text"].count("• Failed on TikTok — Clair de lune: Post rejected by TikTok.") == 2
    assert "/reglages/notifications" in mails[0]["text"] and f"{settings.CM_URL.rstrip('/')}/planning" in mails[0]["text"]
    # Nouvel échec du même compte dans les 3 heures : pas d'e-mail (cloche seulement) ; autre compte : e-mail.
    for acc in (one, two):
        post = CmPost(organization_id=org.id, user_id=a.id, title="Encore", video_size=1, status="READY")
        db.add(post)
        await db.flush()
        db.add(CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, scheduled_at=utcnow(), options={},
                        status="FAILED", error_message="x"))
    await db.commit()
    await cm_push.collect(db)
    assert len(mails) == 2 and "Encore" in mails[1]["text"]
    assert len((await db.execute(select(CmNotification).where(CmNotification.user_id == a.id))).scalars().all()) == 4


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drafts_ready_for_reviewers_only(pg_session, cmenv):
    db = pg_session
    a = await _user(db, "a@t.dev")
    acc = await _tt_account(db, owner=a, open_id="oid-1")
    db.add(CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token=PHONE))
    src = CmSource(owner_user_id=a.id, folder_id="f", provider="gdrive", name="Drive")
    db.add(src)
    await db.flush()
    for i, origin in enumerate((None, "auto", "assistant")):
        asset = CmAsset(source_id=src.id, file_id=f"f{i}", name=f"v{i}.mp4", size=1)
        db.add(asset)
        await db.flush()
        db.add(CmProposal(owner_user_id=a.id, source_id=src.id, asset_id=asset.id, title=f"Vidéo {i}",
                          accounts=[f"tiktok:{acc.id}"], origin=origin))
    await db.commit()
    msgs = await cm_push.collect(db)
    assert [(m["title"], m["body"], m["data"]) for m in msgs] == [
        ("Nouvelles vidéos à valider", "2 vidéos préparées depuis votre Drive", {"type": "drafts_ready", "count": 2})]
    rows = (await db.execute(select(CmNotification))).scalars().all()
    assert [(r.kind, r.data["link"]) for r in rows] == [("drafts_ready", "/a-valider")]
    assert await cm_push.collect(db) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_notify_person_new_login(pg_session, cmenv, mails):
    """Nouvelle connexion (appelé par le chantier sécurité) : cloche, téléphone même pendant une visite du site
    (ce peut être l'intrus), e-mail ; une seule fois par `ref`."""
    db = pg_session
    a = await _user(db, "a@t.dev")
    db.add(CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token=PHONE))
    db.add(CmProfile(user_id=a.id, web_seen_at=utcnow()))
    await db.commit()
    expo = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        expo.extend(body)
        return httpx.Response(200, json={"data": [{"status": "ok"} for _ in body]})
    cm_push._transport = httpx.MockTransport(handler)
    try:
        for _ in range(2):
            n = await cm_push.notify_person(db, a.id, "new_login", title="Nouvelle connexion",
                                            body="Chrome · Windows, Paris", data={"session": 7}, ref="session-7")
    finally:
        cm_push._transport = None
    assert n == 0 and [m["title"] for m in expo] == ["Nouvelle connexion"] and expo[0]["data"]["type"] == "new_login"
    rows = (await db.execute(select(CmNotification))).scalars().all()
    assert [(r.kind, r.data["link"]) for r in rows] == [("new_login", "/reglages/securite#appareils")]
    assert len(mails) == 1 and "/reglages/securite" in mails[0]["text"] and "Chrome · Windows, Paris" in mails[0]["text"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_notify_person_failure_keeps_caller_changes(pg_session, cmenv, mails, monkeypatch):
    """Une erreur dans notify_person n'annule jamais ce que l'appelant a mis dans la session (connexion…)."""
    db = pg_session
    a = await _user(db, "a@t.dev")
    await db.commit()

    async def boom(*args, **kwargs):
        raise RuntimeError("panne")
    monkeypatch.setattr(cm_push._Fanout, "finish", boom)
    db.add(CmProfile(user_id=a.id, perso_name="Chez moi"))
    assert await cm_push.notify_person(db, a.id, "new_login", title="Nouvelle connexion", body="x", ref="s-1") == 0
    await db.commit()
    db.expunge_all()
    assert (await db.get(CmProfile, a.id)).perso_name == "Chez moi"
    assert (await db.execute(select(CmNotification))).scalars().all() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_storage_emails_almost_full_then_full(pg_session, cmenv, mails):
    from src.models.cm import CmDriveLink
    db = pg_session
    a = await _user(db, "a@t.dev")
    link = CmDriveLink(owner_user_id=a.id, refresh_token_enc="x", storage_alert="almost_full", storage_alert_seq=1,
                       storage_alert_at=utcnow())
    db.add(link)
    await db.commit()
    await cm_push.collect(db)
    link.storage_alert, link.storage_alert_seq, link.storage_alert_at = "full", 2, utcnow()
    await db.commit()
    await cm_push.collect(db)
    # « Plein » part même juste après « presque plein » ; lien vers la rubrique Stockage des Réglages.
    assert [m["subject"] for m in mails] == ["Stockage Drive presque plein", "Stockage Drive plein"]
    assert all("/reglages/stockage" in m["text"] for m in mails)
    rows = (await db.execute(select(CmNotification).order_by(CmNotification.id))).scalars().all()
    assert [r.data["link"] for r in rows] == ["/reglages/stockage", "/reglages/stockage"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_notify_person_chain_email_grouped_by_rule(pg_session, cmenv, mails):
    """Automatisation : un e-mail par règle (`group`) dans la fenêtre, quel que soit l'événement (`ref`) ; la cloche
    reçoit chaque alerte et ouvre le journal de sa règle."""
    db = pg_session
    a = await _user(db, "a@t.dev")
    await db.commit()

    async def alert(rule: int, run: int):
        await cm_push.notify_person(db, a.id, "chain", title="Automatisation en échec", body=f"Exécution {run}",
                                    data={"rule_id": rule, "run_id": run}, ref=f"chain:{rule}:run:{run}",
                                    group=f"chain:{rule}")
    await alert(7, 1)
    await alert(7, 2)
    assert len(mails) == 1 and "Exécution 1" in mails[0]["text"]
    assert f"{settings.CM_URL.rstrip('/')}/chain/7" in mails[0]["text"]
    await alert(8, 3)
    assert len(mails) == 2 and "Exécution 3" in mails[1]["text"] and "/chain/8" in mails[1]["text"]
    rows = (await db.execute(select(CmNotification).order_by(CmNotification.id))).scalars().all()
    assert [(r.kind, r.data["link"], r.data["run_id"]) for r in rows] == [
        ("chain", "/chain/7", 1), ("chain", "/chain/7", 2), ("chain", "/chain/8", 3)]
