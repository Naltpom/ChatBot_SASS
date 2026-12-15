"""cm.chapote.fr : déconnecter garde le compte, « Supprimer les données » l'efface (cm/core/account_data.py).

- Déconnecter : jetons supprimés, le compte reste (statut « disconnected », dans ses groupes), son planning à venir
  passe en attente et reprend à la reconnexion dans le même tiroir.
- Reconnexion par une personne qui voit le compte gardé déconnecté dans le tiroir d'une autre (groupe partagé) sans
  en être propriétaire : refus 409 `account_disconnected_elsewhere` (plus de deuxième ligne, plus de groupe « fantôme »).
- Supprimer les données : publications à venir ou toutes, groupe vidé supprimé, Drive seulement sur case cochée
  avec un code reçu par e-mail.
"""
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
import jwt
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import T_CANCELLED, T_DRAFT, T_PUBLISHED, T_SCHEDULED, CmGroup, CmGroupAccount, CmPost, CmTarget
from src.models.tiktok import TikTokAccount
from src.cm.core import account_data as cm_account_data
from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _shared_group, _state, _user, tiktok  # noqa: F401  (fixture)


async def _post(db, owner, acc, *, when, status=T_SCHEDULED, other=None, archive=None):
    post = CmPost(owner_user_id=owner.id, title=f"Vidéo {when.isoformat()}", caption="Légende", video_size=10,
                  status="READY", archive=archive, archive_state="ok" if archive else None)
    db.add(post)
    await db.flush()
    db.add(CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, scheduled_at=when, status=status, options={}))
    if other is not None:
        db.add(CmTarget(post_id=post.id, platform="tiktok", account_id=other.id, scheduled_at=when,
                        status=T_SCHEDULED, options={}))
    await db.flush()
    return post


async def _status(c, user, acc_id, org_id=None):
    q = f"org_id={org_id}&" if org_id is not None else ""
    rows = (await c.as_(user).get(f"/api/cm/accounts?{q}disconnected=1")).json()
    return next((a["status"] for a in rows if a["id"] == acc_id), None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_disconnect_keeps_account_groups_and_planning(pg_session, cmenv, tiktok):
    boss = await _user(pg_session, "boss@t.dev")
    acc = await _account(pg_session, owner=boss)
    group = await _shared_group(pg_session, boss, None, acc, name="Musique")
    post = await _post(pg_session, boss, acc, when=utcnow() + timedelta(days=1))
    draft = await _post(pg_session, boss, acc, when=utcnow() + timedelta(days=2), status=T_DRAFT)
    late_draft = await _post(pg_session, boss, acc, when=utcnow() + timedelta(seconds=2), status=T_DRAFT)
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert await _status(c, boss, acc.id) == "connected"
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{acc.id}")).status_code == 200
        # Anciens clients (sans disconnected=1) : le compte n'apparaît plus, comme avant.
        old = (await c.as_(boss).get("/api/cm/accounts")).json()
        assert all(a["id"] != acc.id for a in old)
        assert await _status(c, boss, acc.id) == "disconnected"
        groups = (await c.as_(boss).get("/api/cm/groups")).json()
        assert groups[0]["accounts"] == []          # rien ne publie dessus
        assert groups[0]["disconnected_accounts"] == [{"platform": "tiktok", "id": acc.id}]
        # Modifier le groupe sans lui (il n'est pas proposé) ne l'en retire pas.
        r = await c.as_(boss).patch(f"/api/cm/groups/{group.id}", json={"accounts": []})
        assert r.status_code == 200, r.text
        assert (await pg_session.execute(select(CmGroupAccount).where(CmGroupAccount.group_id == group.id))).scalar_one()
        target = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalar_one()
        await pg_session.refresh(target)
        assert target.status == T_CANCELLED and target.fail_reason == cm_account_data.DISCONNECTED
        drafts = [(await pg_session.execute(select(CmTarget).where(CmTarget.post_id == p.id))).scalar_one()
                  for p in (draft, late_draft)]
        for t in drafts:
            await pg_session.refresh(t)
            assert (t.status, t.fail_reason) == (T_CANCELLED, cm_account_data.DISCONNECTED)
        drafts[1].scheduled_at = utcnow() - timedelta(minutes=1)
        await pg_session.commit()
        # Reconnexion dans le même tiroir : même ligne, planning repris, brouillons rendus brouillons (à l'heure passée :
        # restent en attente).
        r = await c.as_(boss).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(boss.id, app="cm")})
        assert r.status_code == 200, r.text
        assert r.json()["account"]["id"] == acc.id
        await pg_session.refresh(target)
        assert target.status == T_SCHEDULED and target.fail_reason is None
        for t in drafts:
            await pg_session.refresh(t)
        assert (drafts[0].status, drafts[0].fail_reason, drafts[0].options) == (T_DRAFT, None, {})
        assert (drafts[1].status, drafts[1].fail_reason) == (T_CANCELLED, cm_account_data.DISCONNECTED)
        assert await _status(c, boss, acc.id) == "connected"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_status_expired_and_reconnect_elsewhere_goes_home(pg_session, cmenv, tiktok):
    boss = await _user(pg_session, "boss@t.dev")
    guest = await _user(pg_session, "guest@t.dev")
    acc = await _account(pg_session, owner=boss, needs_reconnect=True)
    await _shared_group(pg_session, boss, guest, acc, name="Musique", role="admin")
    post = await _post(pg_session, boss, acc, when=utcnow() + timedelta(days=1))
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert await _status(c, boss, acc.id) == "expired"
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{acc.id}")).status_code == 200
        # L'admin du groupe le voit déconnecté chez son propriétaire : il ne le reprend pas en le reconnectant chez lui
        # (409, pas de deuxième ligne).
        r = await c.as_(guest).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(guest.id, app="cm")})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "account_disconnected_elsewhere", r.text
        assert r.json()["detail"]["org_id"] == -boss.id
        # Le propriétaire le reconnecte, même depuis un ancien lien d'équipe : même ligne, mêmes groupes, planning repris.
        r = await c.as_(boss).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(boss.id, app="cm")})
        assert r.status_code == 200, r.text
        assert r.json()["account"]["id"] == acc.id and r.json()["org_id"] is None
        assert await _status(c, boss, acc.id) == "connected"
        groups = (await c.as_(boss).get("/api/cm/groups")).json()
        assert groups[0]["accounts"] == [{"platform": "tiktok", "id": acc.id}]
    rows = (await pg_session.execute(select(TikTokAccount))).scalars().all()
    assert [r.id for r in rows] == [acc.id]
    target = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalar_one()
    await pg_session.refresh(target)
    assert target.status == T_SCHEDULED


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_erase_future_only_keeps_history_and_drops_empty_group(pg_session, cmenv, tiktok, monkeypatch):
    sent = []
    monkeypatch.setattr("src.services.email_service.send_account_email", lambda to, subject, text, **kw: sent.append(subject))
    boss = await _user(pg_session, "boss@t.dev")
    acc = await _account(pg_session, owner=boss)
    other = await _account(pg_session, owner=boss, open_id="oid-other")
    solo, shared = CmGroup(owner_user_id=boss.id, name="Solo"), CmGroup(owner_user_id=boss.id, name="Deux")
    pg_session.add_all([solo, shared])
    await pg_session.flush()
    pg_session.add_all([CmGroupAccount(group_id=solo.id, platform="tiktok", account_id=acc.id),
                        CmGroupAccount(group_id=shared.id, platform="tiktok", account_id=acc.id),
                        CmGroupAccount(group_id=shared.id, platform="tiktok", account_id=other.id)])
    future = await _post(pg_session, boss, acc, when=utcnow() + timedelta(days=2))
    common = await _post(pg_session, boss, acc, when=utcnow() + timedelta(days=3), other=other)
    past = await _post(pg_session, boss, acc, when=utcnow() - timedelta(days=3), status=T_PUBLISHED)
    await pg_session.commit()
    ids = (acc.id, future.id, common.id, past.id, solo.id, shared.id)
    other_id = other.id
    async with Client(pg_session) as c:
        # Compte encore connecté : refusé.
        r = await c.as_(boss).post(f"/api/cm/accounts/tiktok/{ids[0]}/erase", json={"posts": "future"})
        assert r.status_code == 409
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{ids[0]}")).status_code == 200
        r = await c.as_(boss).get(f"/api/cm/accounts/tiktok/{ids[0]}/erase?posts=future")
        assert r.status_code == 200, r.text
        p = r.json()
        assert p["counts"]["future"] == 2 and p["counts"]["all"] == 3
        assert p["counts"]["posts_deleted"] == 1 and p["counts"]["posts_kept_for_others"] == 1
        assert {g["name"]: g["deleted"] for g in p["groups"]} == {"Solo": True, "Deux": False}
        url = f"/api/cm/accounts/tiktok/{ids[0]}/erase?"
        # Irréversible : jamais sans le code reçu par e-mail.
        r = await c.as_(boss).post(url, json={"posts": "future"})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "verification_required"
        ticket = (await c.as_(boss).post(url.replace("/erase?", "/erase/code?"))).json()["ticket"]
        r = await c.as_(boss).post(url, json={"posts": "future", "ticket": ticket, "code": sent[-1].rsplit(" ", 1)[-1]})
        assert r.status_code == 200, r.text
        assert r.json()["groups_deleted"] == ["Solo"]
    pg_session.expire_all()
    assert await pg_session.get(TikTokAccount, ids[0]) is None
    assert await pg_session.get(CmPost, ids[1]) is None                 # à venir, seul compte : supprimée
    kept = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == ids[2]))).scalars().all()
    assert [t.account_id for t in kept] == [other_id]                    # commune : l'autre compte la garde
    assert await pg_session.get(CmPost, ids[3]) is not None              # historique gardé
    assert await pg_session.get(CmGroup, ids[4]) is None                 # groupe vidé : supprimé
    assert await pg_session.get(CmGroup, ids[5]) is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_erase_drive_needs_email_code(pg_session, cmenv, tiktok, monkeypatch):
    sent, trashed = [], []
    monkeypatch.setattr("src.services.email_service.send_account_email", lambda to, subject, text, **kw: sent.append(subject))

    async def fake_token():
        return "robot-token"

    async def fake_trash(token, fid):
        trashed.append(fid)
    monkeypatch.setattr("src.services.gdrive_service.access_token", fake_token)
    monkeypatch.setattr("src.services.gdrive_service.trash", fake_trash)
    boss = await _user(pg_session, "boss@t.dev")
    intruder = await _user(pg_session, "intruder@t.dev")
    acc = await _account(pg_session, owner=boss)
    archive = {"via": "robot", "folder_id": "F", "video_id": "V", "video_ours": True, "cover_id": "C",
               "cover_ours": True, "caption_id": "T", "caption_ours": False}
    await _post(pg_session, boss, acc, when=utcnow() - timedelta(days=1), status=T_PUBLISHED, archive=archive)
    await pg_session.commit()
    acc_id = acc.id
    async with Client(pg_session) as c:
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{acc_id}")).status_code == 200
        base = f"/api/cm/accounts/tiktok/{acc_id}/erase?org_id={-boss.id}"
        p = (await c.as_(boss).get(base.replace("?", "?posts=all&"))).json()
        # Seuls les fichiers rangés par Chapote (la légende ne l'est pas ici).
        assert p["drive"][0]["files"] == [{"kind": "video", "label": "Vidéo"}, {"kind": "cover", "label": "Couverture"}]
        assert (await c.as_(intruder).get(base)).status_code in (403, 404)
        r = await c.as_(boss).post(base, json={"posts": "all", "drive": True})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "verification_required"
        r = await c.as_(boss).post(base.replace("/erase?", "/erase/code?"))
        assert r.status_code == 200, r.text
        ticket = r.json()["ticket"]
        code = sent[-1].rsplit(" ", 1)[-1]
        r = await c.as_(boss).post(base, json={"posts": "all", "drive": True, "ticket": ticket, "code": "000000" if code != "000000" else "111111"})
        assert r.status_code == 400
        assert trashed == []
        r = await c.as_(boss).post(base, json={"posts": "all", "drive": True, "ticket": ticket, "code": code})
        assert r.status_code == 200, r.text
        assert r.json()["drive_files_trashed"] == 2 and sorted(trashed) == ["C", "V"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_erased_data_kept_masked_then_rgpd_erases_everything(pg_session, cmenv, tiktok, monkeypatch):
    """« Supprimer les données » : copie masquée gardée la durée légale (cm_erased_data), effacée au bout du délai ;
    sur demande RGPD, l'administration efface tout ce que Chapote garde (copies et historique laissé)."""
    from src.models.cm import CmErasedData
    sent = []
    monkeypatch.setattr("src.services.email_service.send_account_email", lambda to, subject, text, **kw: sent.append(subject))
    boss = await _user(pg_session, "boss@t.dev")
    staff = await _user(pg_session, "staff@t.dev", is_superadmin=True)
    acc = await _account(pg_session, owner=boss)
    gone_post = await _post(pg_session, boss, acc, when=utcnow() + timedelta(days=1))
    past = await _post(pg_session, boss, acc, when=utcnow() - timedelta(days=5), status=T_PUBLISHED)
    other = await _account(pg_session, owner=boss, open_id="oid-other")
    await pg_session.commit()
    acc_id, past_id, gone_id, other_id = acc.id, past.id, gone_post.id, other.id
    async with Client(pg_session) as c:
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{acc_id}")).status_code == 200
        url = f"/api/cm/accounts/tiktok/{acc_id}/erase?"
        ticket = (await c.as_(boss).post(url.replace("/erase?", "/erase/code?"))).json()["ticket"]
        r = await c.as_(boss).post(url, json={"posts": "future", "ticket": ticket, "code": sent[-1].rsplit(" ", 1)[-1]})
        assert r.status_code == 200 and r.json()["kept_days"] == 365, r.text
        row = (await pg_session.execute(select(CmErasedData))).scalar_one()
        assert row.account_id == acc_id and row.erased_by_user_id == boss.id
        assert [p["id"] for p in row.payload["posts"]] == [gone_id]
        assert "stats" not in row.payload and "comments" not in row.payload     # données des plateformes : jamais
        assert (row.purge_after - utcnow()).days >= 364
        # Administration (superadmin seulement) : recherche, puis effacement RGPD de la copie et de l'historique.
        assert (await c.as_(boss).get("/api/cm/admin/rgpd?q=studio")).status_code == 403
        found = (await c.as_(staff).get("/api/cm/admin/rgpd?q=studio")).json()
        assert [a["id"] for a in found["archives"]] == [row.id]
        assert {a["id"] for a in found["accounts"]} == {other_id}
        r = await c.as_(staff).post(f"/api/cm/admin/rgpd/archives/{row.id}/erase", json={"confirm": "non"})
        assert r.status_code == 400
        r = await c.as_(staff).post(f"/api/cm/admin/rgpd/archives/{row.id}/erase", json={"confirm": "EFFACER"})
        assert r.status_code == 200 and r.json()["posts_deleted"] == 1, r.text
        # Compte encore là (connecté) : effacé tout de suite, rien gardé.
        r = await c.as_(staff).post(f"/api/cm/admin/rgpd/accounts/tiktok/{other_id}/erase", json={"confirm": "effacer"})
        assert r.status_code == 200 and r.json()["kept_days"] == 0, r.text
    pg_session.expire_all()
    assert await pg_session.get(CmPost, past_id) is None
    assert await pg_session.get(TikTokAccount, other_id) is None
    assert (await pg_session.execute(select(CmErasedData))).scalars().all() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_masked_copies_purged_after_legal_delay(pg_session):
    from src.models.cm import CmErasedData
    old = CmErasedData(platform="tiktok", account_id=1, payload={}, purge_after=utcnow() - timedelta(minutes=1))
    fresh = CmErasedData(platform="tiktok", account_id=2, payload={}, purge_after=utcnow() + timedelta(days=10))
    pg_session.add_all([old, fresh])
    await pg_session.commit()
    assert await cm_account_data.purge_expired(pg_session) == 1
    rows = (await pg_session.execute(select(CmErasedData))).scalars().all()
    assert [r.account_id for r in rows] == [2]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_shared_drawer_does_not_ask_for_a_drive(pg_session, cmenv, tiktok):
    """Aucun tiroir ne réclame de Drive : le mien et le mien vide sont sur le stockage Chapote ; celui d'une autre
    personne partagé avec moi n'est pas mon affaire (`not_needed`)."""
    boss = await _user(pg_session, "boss@t.dev")
    guest = await _user(pg_session, "guest@t.dev")
    acc = await _account(pg_session, owner=boss)
    await _shared_group(pg_session, boss, guest, acc)
    await pg_session.commit()
    async with Client(pg_session) as c:
        mine = {s["org_id"]: s["storage"] for s in (await c.as_(boss).get("/api/cm/spaces")).json()}
        theirs = {s["org_id"]: s["storage"] for s in (await c.as_(guest).get("/api/cm/spaces")).json()}
    assert (mine[None]["state"], mine[None]["provider"], mine[None]["drive_available"]) == ("ok", "chapote", False)
    assert theirs[-boss.id]["state"] == "ok" and theirs[-boss.id]["not_needed"] is True
    assert theirs[None]["state"] == "ok" and not theirs[None].get("not_needed")
    fresh = await _user(pg_session, "fresh@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        spaces = {s["org_id"]: s["storage"] for s in (await c.as_(fresh).get("/api/cm/spaces")).json()}
    assert spaces[None]["state"] == "ok"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_storage_folder_not_removable(pg_session, cmenv, tiktok):
    """Le dossier d'archives du stockage ne se retire plus de la bibliothèque (le retirer annulait les publications
    dont la vidéo n'est plus que là) ; un dossier ordinaire se retire toujours."""
    from src.models.cm import CmAsset, CmDriveLink, CmSource
    from src.services.crypto import encrypt_secret
    boss = await _user(pg_session, "a@t.dev")
    acc = await _account(pg_session, owner=boss)
    src = CmSource(owner_user_id=boss.id, folder_id="ARCH", name="cm.chapote.fr", role="reader", verified=True)
    other = CmSource(owner_user_id=boss.id, folder_id="LIB", name="kiwi", role="reader", verified=True)
    pg_session.add_all([src, other])
    await pg_session.flush()
    pg_session.add(CmDriveLink(owner_user_id=boss.id, refresh_token_enc=encrypt_secret("r"), root_folder_id="ARCH",
                               name="Drive", source_id=src.id))
    asset = CmAsset(source_id=other.id, file_id="F1", name="v.mp4")
    pg_session.add(asset)
    await pg_session.flush()
    post = await _post(pg_session, boss, acc, when=utcnow() + timedelta(days=1))
    post.asset_id = asset.id
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(boss).delete(f"/api/cm/sources/{src.id}")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "storage_folder", r.text
        # Un dossier ordinaire se retire toujours (et annule ses publications pas encore parties sans vidéo).
        assert (await c.as_(boss).delete(f"/api/cm/sources/{other.id}")).status_code == 200
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalar_one()
        await pg_session.refresh(t)
        assert t.status == T_CANCELLED


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_account_joins_the_other_accounts(pg_session, cmenv, tiktok):
    """Un nouveau compte va toujours dans le tiroir de la personne, même par un ancien lien de connexion émis pour son
    équipe (`org_id` > 0 traduit en son tiroir) ; dans le groupe d'une autre personne : chez elle."""
    from helpers.tiktok import _org
    from src.cm.core import access as cm_access
    boss = await _user(pg_session, "a@t.dev")
    other = await _user(pg_session, "b@t.dev")
    org = await _org(pg_session, boss)
    await _account(pg_session, owner=boss, open_id="oid-mine")
    theirs = await _shared_group(pg_session, other, boss, role="admin")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(boss).post("/api/tiktok/oauth/start", json={"app": "cm", "org_id": org.id})
        assert r.status_code == 200, r.text
        claims = jwt.decode(parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0], options={"verify_signature": False})
        assert claims["org"] is None                                                  # mon tiroir
        tiktok.open_id = "oid-new"
        r = await c.as_(boss).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(boss.id, None, app="cm")})
        assert r.status_code == 200 and r.json()["org_id"] is None, r.text
        new = (await pg_session.execute(select(TikTokAccount).where(TikTokAccount.open_id == "oid-new"))).scalar_one()
        assert new.owner_user_id == boss.id and new.organization_id is None
        tiktok.open_id = "oid-old-link"
        r = await c.as_(boss).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(boss.id, org.id, app="cm")})
        assert r.status_code == 200 and r.json()["org_id"] is None, r.text           # ancien lien d'équipe : traduit
        old = (await pg_session.execute(select(TikTokAccount).where(TikTokAccount.open_id == "oid-old-link"))).scalar_one()
        assert old.owner_user_id == boss.id and old.organization_id is None
    assert await cm_access.home_org(pg_session, boss) is None
    assert await cm_access.home_org(pg_session, boss, group_id=theirs.id) == -other.id   # groupe d'une autre personne
    assert await cm_access.home_org(pg_session, boss, group_id=999999) is None           # groupe inconnu
