"""cm.chapote.fr : déconnecter garde le compte, « Supprimer les données » l'efface (services/cm_account_data.py).

- Déconnecter : jetons supprimés, le compte reste (statut « disconnected », dans ses groupes), son planning à venir
  passe en attente et reprend à la reconnexion dans le même espace.
- Reconnexion depuis un autre espace de la personne alors que le compte y est gardé déconnecté : refus 409
  `account_disconnected_elsewhere` (plus de deuxième ligne, plus de groupe « fantôme »).
- Supprimer les données : publications à venir ou toutes, groupe vidé supprimé, Drive seulement sur case cochée
  avec un code reçu par e-mail.
"""
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from jose import jwt
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import T_CANCELLED, T_PUBLISHED, T_SCHEDULED, CmGroup, CmGroupAccount, CmMemberRole, CmPost, CmTarget
from src.models.tiktok import TikTokAccount
from src.services import cm_account_data
from test_cm import cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _account, _org, _state, _user, tiktok  # noqa: F401  (fixture)


async def _post(db, org, acc, *, when, status=T_SCHEDULED, other=None, archive=None):
    post = CmPost(organization_id=org.id, title=f"Vidéo {when.isoformat()}", caption="Légende", video_size=10,
                  status="READY", archive=archive, archive_state="ok" if archive else None)
    db.add(post)
    await db.flush()
    db.add(CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, scheduled_at=when, status=status, options={}))
    if other is not None:
        db.add(CmTarget(post_id=post.id, platform="tiktok", account_id=other.id, scheduled_at=when,
                        status=T_SCHEDULED, options={}))
    await db.flush()
    return post


async def _status(c, user, org, acc_id):
    rows = (await c.as_(user).get(f"/api/cm/accounts?org_id={org.id}&disconnected=1")).json()
    return next((a["status"] for a in rows if a["id"] == acc_id), None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_disconnect_keeps_account_groups_and_planning(pg_session, cmenv, tiktok):
    boss = await _user(pg_session, "boss@t.dev")
    org = await _org(pg_session, boss)
    acc = await _account(pg_session, org=org, by=boss)
    group = CmGroup(organization_id=org.id, name="Musique")
    pg_session.add(group)
    await pg_session.flush()
    pg_session.add(CmGroupAccount(group_id=group.id, platform="tiktok", account_id=acc.id))
    post = await _post(pg_session, org, acc, when=utcnow() + timedelta(days=1))
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert await _status(c, boss, org, acc.id) == "connected"
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{acc.id}")).status_code == 200
        # Anciens clients (sans disconnected=1) : le compte n'apparaît plus, comme avant.
        old = (await c.as_(boss).get(f"/api/cm/accounts?org_id={org.id}")).json()
        assert all(a["id"] != acc.id for a in old)
        assert await _status(c, boss, org, acc.id) == "disconnected"
        groups = (await c.as_(boss).get(f"/api/cm/groups?org_id={org.id}")).json()
        assert groups[0]["accounts"] == []          # rien ne publie dessus
        assert groups[0]["disconnected_accounts"] == [{"platform": "tiktok", "id": acc.id}]
        # Modifier le groupe sans lui (il n'est pas proposé) ne l'en retire pas.
        r = await c.as_(boss).patch(f"/api/cm/groups/{group.id}?org_id={org.id}", json={"accounts": []})
        assert r.status_code == 200, r.text
        assert (await pg_session.execute(select(CmGroupAccount).where(CmGroupAccount.group_id == group.id))).scalar_one()
        target = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalar_one()
        await pg_session.refresh(target)
        assert target.status == T_CANCELLED and target.fail_reason == cm_account_data.DISCONNECTED
        # Reconnexion dans le même espace : même ligne, planning repris.
        r = await c.as_(boss).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(boss.id, org.id)})
        assert r.status_code == 200, r.text
        assert r.json()["account"]["id"] == acc.id
        await pg_session.refresh(target)
        assert target.status == T_SCHEDULED and target.fail_reason is None
        assert await _status(c, boss, org, acc.id) == "connected"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_status_expired_and_reconnect_elsewhere_goes_home(pg_session, cmenv, tiktok):
    boss = await _user(pg_session, "boss@t.dev")
    org = await _org(pg_session, boss)
    acc = await _account(pg_session, org=org, by=boss, needs_reconnect=True)
    group = CmGroup(organization_id=org.id, name="Musique")
    pg_session.add(group)
    await pg_session.flush()
    pg_session.add(CmGroupAccount(group_id=group.id, platform="tiktok", account_id=acc.id))
    post = await _post(pg_session, org, acc, when=utcnow() + timedelta(days=1))
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert await _status(c, boss, org, acc.id) == "expired"
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{acc.id}")).status_code == 200
        # Reconnecté depuis ses comptes perso (vue « Tous ») : il retourne chez son propriétaire, même ligne,
        # mêmes groupes, planning repris ; plus de deuxième ligne (groupes « fantômes »).
        r = await c.as_(boss).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(boss.id)})
        assert r.status_code == 200, r.text
        assert r.json()["account"]["id"] == acc.id and r.json()["org_id"] == org.id
        assert await _status(c, boss, org, acc.id) == "connected"
        groups = (await c.as_(boss).get(f"/api/cm/groups?org_id={org.id}")).json()
        assert groups[0]["accounts"] == [{"platform": "tiktok", "id": acc.id}]
    rows = (await pg_session.execute(select(TikTokAccount))).scalars().all()
    assert [r.id for r in rows] == [acc.id]
    target = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalar_one()
    await pg_session.refresh(target)
    assert target.status == T_SCHEDULED


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drive_follows_the_accounts(pg_session, cmenv, tiktok):
    """Le Drive suit les comptes : resté sur des comptes perso vides (équipe créée au premier partage, ou relié
    depuis la vue « Tous »), il passe dans l'équipe ; et le premier partage le déménage avec le reste."""
    from src.services.crypto import encrypt_secret
    from src.models.cm import CmDriveLink
    from src.routers import cm_team
    from src.routers.tiktok import Tenant
    from src.services import cm_access, cm_archive
    boss = await _user(pg_session, "boss@t.dev")
    org = await _org(pg_session, boss)
    await _account(pg_session, org=org, by=boss)
    pg_session.add(CmMemberRole(organization_id=org.id, email="transition@t.dev", role="editor"))   # donnée propre à cm : équipe d'avant la migration
    link = CmDriveLink(owner_user_id=boss.id, refresh_token_enc=encrypt_secret("r"), root_folder_id="ROOT", name="Drive")
    pg_session.add(link)
    await pg_session.commit()
    async with Client(pg_session) as c:
        spaces = {s["org_id"]: s for s in (await c.as_(boss).get("/api/cm/spaces")).json()}
        assert spaces[org.id]["storage"]["state"] == "missing" and spaces[None]["storage"]["state"] != "missing"
        assert await cm_archive.adopt_orphan_links(pg_session, boss.id) == org.id
        await pg_session.commit()
        spaces = {s["org_id"]: s for s in (await c.as_(boss).get("/api/cm/spaces")).json()}
        assert spaces[org.id]["storage"]["state"] != "missing"
    # Personne qui a encore des comptes perso : son Drive perso ne bouge pas.
    solo = await _user(pg_session, "solo@t.dev")
    await _account(pg_session, owner=solo, open_id="oid-solo")
    solo_link = CmDriveLink(owner_user_id=solo.id, refresh_token_enc=encrypt_secret("r"), root_folder_id="R2", name="Drive")
    pg_session.add(solo_link)
    await pg_session.commit()
    assert await cm_archive.adopt_orphan_links(pg_session, solo.id) is None
    # Fusion cm : partager ne crée plus d'équipe ; comptes et Drive restent dans le tiroir de la personne.
    t = await cm_access.enrich(pg_session, Tenant(None, solo.id, None), solo, None)
    team = await cm_team.ensure_shareable(pg_session, solo, t)
    await pg_session.refresh(solo_link)
    assert team is t and team.org_id is None
    assert solo_link.organization_id is None and solo_link.owner_user_id == solo.id
    from src.models.user import Organization
    assert (await pg_session.execute(select(Organization).where(Organization.owner_user_id == solo.id))).first() is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_erase_future_only_keeps_history_and_drops_empty_group(pg_session, cmenv, tiktok, monkeypatch):
    sent = []
    monkeypatch.setattr("src.services.email_service.send_account_email", lambda to, subject, text, **kw: sent.append(subject))
    boss = await _user(pg_session, "boss@t.dev")
    org = await _org(pg_session, boss)
    acc = await _account(pg_session, org=org, by=boss)
    other = await _account(pg_session, org=org, by=boss, open_id="oid-other")
    solo, shared = CmGroup(organization_id=org.id, name="Solo"), CmGroup(organization_id=org.id, name="Deux")
    pg_session.add_all([solo, shared])
    await pg_session.flush()
    pg_session.add_all([CmGroupAccount(group_id=solo.id, platform="tiktok", account_id=acc.id),
                        CmGroupAccount(group_id=shared.id, platform="tiktok", account_id=acc.id),
                        CmGroupAccount(group_id=shared.id, platform="tiktok", account_id=other.id)])
    future = await _post(pg_session, org, acc, when=utcnow() + timedelta(days=2))
    common = await _post(pg_session, org, acc, when=utcnow() + timedelta(days=3), other=other)
    past = await _post(pg_session, org, acc, when=utcnow() - timedelta(days=3), status=T_PUBLISHED)
    await pg_session.commit()
    ids = (acc.id, future.id, common.id, past.id, solo.id, shared.id)
    other_id = other.id
    async with Client(pg_session) as c:
        # Compte encore connecté : refusé.
        r = await c.as_(boss).post(f"/api/cm/accounts/tiktok/{ids[0]}/erase?org_id={org.id}", json={"posts": "future"})
        assert r.status_code == 409
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{ids[0]}")).status_code == 200
        r = await c.as_(boss).get(f"/api/cm/accounts/tiktok/{ids[0]}/erase?org_id={org.id}&posts=future")
        assert r.status_code == 200, r.text
        p = r.json()
        assert p["counts"]["future"] == 2 and p["counts"]["all"] == 3
        assert p["counts"]["posts_deleted"] == 1 and p["counts"]["posts_kept_for_others"] == 1
        assert {g["name"]: g["deleted"] for g in p["groups"]} == {"Solo": True, "Deux": False}
        url = f"/api/cm/accounts/tiktok/{ids[0]}/erase?org_id={org.id}"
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
    org = await _org(pg_session, boss)
    acc = await _account(pg_session, org=org, by=boss)
    archive = {"via": "robot", "folder_id": "F", "video_id": "V", "video_ours": True, "cover_id": "C",
               "cover_ours": True, "caption_id": "T", "caption_ours": False}
    await _post(pg_session, org, acc, when=utcnow() - timedelta(days=1), status=T_PUBLISHED, archive=archive)
    await pg_session.commit()
    acc_id = acc.id
    async with Client(pg_session) as c:
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{acc_id}")).status_code == 200
        base = f"/api/cm/accounts/tiktok/{acc_id}/erase?org_id={org.id}"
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
    org = await _org(pg_session, boss)
    acc = await _account(pg_session, org=org, by=boss)
    gone_post = await _post(pg_session, org, acc, when=utcnow() + timedelta(days=1))
    past = await _post(pg_session, org, acc, when=utcnow() - timedelta(days=5), status=T_PUBLISHED)
    other = await _account(pg_session, org=org, by=boss, open_id="oid-other")
    await pg_session.commit()
    acc_id, past_id, gone_id, other_id = acc.id, past.id, gone_post.id, other.id
    async with Client(pg_session) as c:
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{acc_id}")).status_code == 200
        url = f"/api/cm/accounts/tiktok/{acc_id}/erase?org_id={org.id}"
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
async def test_empty_perso_space_does_not_ask_for_a_drive(pg_session, cmenv, tiktok):
    """Comptes perso vides, comptes dans l'équipe : l'app ne doit plus réclamer un Drive pour les comptes perso."""
    boss = await _user(pg_session, "boss@t.dev")
    org = await _org(pg_session, boss)
    await _account(pg_session, org=org, by=boss)
    pg_session.add(CmMemberRole(organization_id=org.id, email="transition@t.dev", role="editor"))   # donnée propre à cm : équipe d'avant la migration
    await pg_session.commit()
    async with Client(pg_session) as c:
        spaces = {s["org_id"]: s["storage"] for s in (await c.as_(boss).get("/api/cm/spaces")).json()}
    assert spaces[None]["state"] == "ok" and spaces[None]["not_needed"] is True
    assert spaces[org.id]["state"] == "missing"
    # Nouvelle personne sans aucun compte : rien ne change (le parcours d'accueil gère).
    fresh = await _user(pg_session, "fresh@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        spaces = {s["org_id"]: s["storage"] for s in (await c.as_(fresh).get("/api/cm/spaces")).json()}
    assert spaces[None]["state"] == "missing"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_storage_folder_not_removable_and_restore_source(pg_session, cmenv, tiktok):
    """Le dossier d'archives du stockage ne se retire plus de la bibliothèque (le retirer annulait les publications
    dont la vidéo n'est plus que là) ; et la maintenance remet un dossier retiré par erreur avec ses publications."""
    from src.models.cm import CmAsset, CmDriveLink, CmSource
    from src.services.crypto import encrypt_secret
    from test_cm import _service
    boss = await _user(pg_session, "a@t.dev")          # CM_SERVICE_USER_EMAIL des tests
    org = await _org(pg_session, boss)
    acc = await _account(pg_session, org=org, by=boss)
    src = CmSource(organization_id=org.id, folder_id="ARCH", name="cm.chapote.fr", role="reader", verified=True)
    other = CmSource(organization_id=org.id, folder_id="LIB", name="kiwi", role="reader", verified=True)
    pg_session.add_all([src, other])
    await pg_session.flush()
    pg_session.add(CmDriveLink(organization_id=org.id, refresh_token_enc=encrypt_secret("r"), root_folder_id="ARCH",
                               name="Drive", source_id=src.id))
    asset = CmAsset(source_id=other.id, file_id="F1", name="v.mp4")
    pg_session.add(asset)
    await pg_session.flush()
    post = await _post(pg_session, org, acc, when=utcnow() + timedelta(days=1))
    post.asset_id = asset.id
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(boss).delete(f"/api/cm/sources/{src.id}?org_id={org.id}")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "storage_folder", r.text
        # Un dossier ordinaire se retire toujours (et annule ses publications pas encore parties sans vidéo).
        assert (await c.as_(boss).delete(f"/api/cm/sources/{other.id}?org_id={org.id}")).status_code == 200
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalar_one()
        await pg_session.refresh(t)
        assert t.status == T_CANCELLED
        h = _service(c.as_(boss))
        listed = (await h.get(f"/api/cm/debug/sources?org_id={org.id}")).json()
        assert {s["id"]: (s["storage_folder"], bool(s["revoked_at"])) for s in listed} == {src.id: (True, False), other.id: (False, True)}
        dry = (await h.post("/api/cm/debug/restore-source", json={"source_id": other.id})).json()
        assert dry["targets"] == 1 and dry["dry_run"] is True
        await pg_session.refresh(t)
        assert t.status == T_CANCELLED
        r = await h.post("/api/cm/debug/restore-source", json={"source_id": other.id, "dry_run": False})
        assert r.status_code == 200 and r.json()["targets"] == 1, r.text
    await pg_session.refresh(t)
    await pg_session.refresh(other)
    assert t.status == T_SCHEDULED and other.revoked_at is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_account_joins_the_other_accounts_and_move_from_perso(pg_session, cmenv, tiktok):
    """Fusion cm : un nouveau compte va toujours dans le tiroir de la personne (plus d'heuristique « perso vide →
    équipe ») ; pendant la transition, un lien de connexion émis pour une équipe qui a encore des données cm y range
    encore le compte ; un compte resté en perso peut être déplacé (maintenance)."""
    from test_cm import _service
    boss = await _user(pg_session, "a@t.dev")           # CM_SERVICE_USER_EMAIL des tests
    org = await _org(pg_session, boss)
    await _account(pg_session, org=org, by=boss, open_id="oid-team")
    pg_session.add(CmMemberRole(organization_id=org.id, email="transition@t.dev", role="editor"))   # donnée propre à cm : équipe d'avant la migration
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(boss).post("/api/tiktok/oauth/start", json={"app": "cm"})
        assert r.status_code == 200, r.text
        claims = jwt.get_unverified_claims(parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0])
        assert claims["org"] is None                                                  # mon tiroir
        tiktok.open_id = "oid-new"
        r = await c.as_(boss).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(boss.id, None, app="cm")})
        assert r.status_code == 200 and r.json()["org_id"] is None, r.text
        new = (await pg_session.execute(select(TikTokAccount).where(TikTokAccount.open_id == "oid-new"))).scalar_one()
        assert new.owner_user_id == boss.id and new.organization_id is None
        tiktok.open_id = "oid-old-link"
        r = await c.as_(boss).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(boss.id, org.id, app="cm")})
        assert r.status_code == 200 and r.json()["org_id"] == org.id, r.text           # équipe pas encore migrée
        from src.services import cm_access
        assert await cm_access.home_org(pg_session, boss, None) is None
        assert await cm_access.home_org(pg_session, boss, org.id) == org.id              # transition : équipe gardée
        assert await cm_access.home_org(pg_session, boss, None, group_id=5) is None      # groupe inconnu
        # Compte resté en perso : il rejoint l'équipe (simulation d'abord, puis pour de bon).
        solo = await _account(pg_session, owner=boss, open_id="oid-perso")
        await pg_session.commit()
        assert await cm_access.home_org(pg_session, boss, None) is None
        h = _service(c.as_(boss))
        body = {"platform": "tiktok", "account_id": solo.id, "org_id": org.id}
        assert (await h.post("/api/cm/debug/move-account", json=body)).json()["dry_run"] is True
        r = await h.post("/api/cm/debug/move-account", json={**body, "dry_run": False})
        assert r.status_code == 200, r.text
    await pg_session.refresh(solo)
    assert solo.organization_id == org.id and solo.owner_user_id is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_delete_empty_team_only_when_really_empty(pg_session, cmenv, tiktok):
    from src.models.user import Organization
    from test_cm import _service
    boss = await _user(pg_session, "a@t.dev")           # CM_SERVICE_USER_EMAIL des tests
    other = await _user(pg_session, "b@t.dev")
    empty = await _org(pg_session, boss)
    full = await _org(pg_session, boss)
    await _account(pg_session, org=full, by=boss, revoked_at=utcnow())     # même déconnecté, il bloque
    shared = await _org(pg_session, boss, (other, "member"))
    foreign = await _org(pg_session, other)
    await pg_session.commit()
    ids = (empty.id, full.id, shared.id, foreign.id)
    async with Client(pg_session) as c:
        h = _service(c.as_(boss))
        r = await h.post("/api/cm/debug/delete-empty-team", json={"org_id": ids[1]})
        assert r.status_code == 409 and "tiktok_accounts.organization_id" in r.json()["detail"]["blockers"], r.text
        r = await h.post("/api/cm/debug/delete-empty-team", json={"org_id": ids[2]})
        assert r.status_code == 409 and "memberships.organization_id" in r.json()["detail"]["blockers"]
        assert (await h.post("/api/cm/debug/delete-empty-team", json={"org_id": ids[3]})).status_code == 403
        r = await h.post("/api/cm/debug/delete-empty-team", json={"org_id": ids[0]})
        assert r.status_code == 200 and r.json()["empty"] is True and r.json()["dry_run"] is True
        r = await h.post("/api/cm/debug/delete-empty-team", json={"org_id": ids[0], "dry_run": False})
        assert r.status_code == 200 and r.json()["deleted"] is True, r.text
    pg_session.expire_all()
    assert await pg_session.get(Organization, ids[0]) is None
    assert await pg_session.get(Organization, ids[1]) is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_fusion_inventory_counts_only(pg_session, cmenv, tiktok):
    from test_cm import _service
    boss = await _user(pg_session, "a@t.dev")
    org = await _org(pg_session, boss)
    await _account(pg_session, org=org, by=boss)
    await _account(pg_session, owner=boss, open_id="oid-perso")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await _service(c.as_(boss)).get("/api/cm/debug/fusion-inventory")
        assert r.status_code == 200, r.text
        d = r.json()
    team = next(o for o in d["equipes"] if o["org_id"] == org.id)
    assert team["comptes"] == {"tiktok": {"actifs": 1, "deconnectes": 0}} and team["membres"] == 1
    assert d["personnes_avec_comptes_perso_ET_equipe"][0]["user_id"] == boss.id
    assert "@" not in r.text
