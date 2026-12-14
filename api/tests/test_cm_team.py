"""cm.chapote.fr : rôles par groupe partagé (admin / éditeur / lecteur, tiroir limité à ses groupes), un compte
connecté dans un seul tiroir, transferts et reprise par preuve, anciennes routes de partage.

TikTok est simulé (fixture `tiktok` de test_tiktok) ; vraie base jetable.
"""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmGroupAccount, CmPost, CmTarget, CmTransfer
from src.models.tiktok import TikTokAccount
from src.models.user import Invitation, Membership, Organization
from src.routers.cm_team import TRANSFER_NEEDS_VERIFICATION

from test_cm import _ig_routine, _tt_target, _send, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _account, _org, _shared_group, _state, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)


async def _plan(h, targets, **kw):
    data = mp4_bytes(8_000)
    body = {"title": "x", "file_name": "c.mp4", "video_size": len(data), "targets": targets, **kw}
    r = await h.post("/api/cm/posts", json=body)
    assert r.status_code == 200, r.text
    await _send(h, r.json()["post_id"], data)
    r = await h.post(f"/api/cm/posts/{r.json()['post_id']}/submit")
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------
# Rôles et périmètre
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_roles_and_group_scope(pg_session, cmenv, tiktok):
    boss = await _user(pg_session, "boss@t.dev")
    editor = await _user(pg_session, "edit@t.dev")
    viewer = await _user(pg_session, "voir@t.dev")
    a1 = await _account(pg_session, owner=boss, open_id="o1")
    a2 = await _account(pg_session, owner=boss, open_id="o2")
    g = await _shared_group(pg_session, boss, editor, a1, name="Clients musique")
    await _shared_group(pg_session, boss, viewer, a1, a2, role="viewer", name="Tout")
    await pg_session.commit()
    drawer = -boss.id
    later = (utcnow() + timedelta(days=1)).isoformat() + "Z"
    async with Client(pg_session) as c:
        hb = c.as_(boss)
        await _plan(hb, [_tt_target(a1.id, scheduled_at=later), _tt_target(a2.id, scheduled_at=later)])

        # « Peut publier » sur un groupe : un seul compte visible, planning filtré, pas d'accès à a2.
        he = c.as_(editor)
        assert [a["id"] for a in (await he.get(f"/api/cm/accounts?org_id={drawer}")).json()] == [a1.id]
        posts = (await he.get(f"/api/cm/posts?org_id={drawer}")).json()
        assert [t["account_id"] for t in posts[0]["targets"]] == [a1.id]
        r = await he.post("/api/cm/posts", json={"org_id": drawer, "title": "x", "video_size": 10, "targets": [_tt_target(a2.id)]})
        assert r.status_code == 404
        hidden = (await pg_session.execute(select(CmTarget).where(CmTarget.account_id == a2.id))).scalar_one()
        assert (await he.post(f"/api/cm/targets/{hidden.id}/cancel")).status_code == 404
        assert [x["id"] for x in (await he.get(f"/api/cm/groups?org_id={drawer}")).json()] == [g.id]
        r = await he.post("/api/cm/groups", json={"org_id": drawer, "name": "y", "accounts": []})
        assert r.status_code == 403 and "Peut publier" in r.json()["detail"] and "équipe" not in r.json()["detail"]
        # Connecter sans groupe visé : dans SON tiroir, jamais dans celui du propriétaire.
        r = await he.post("/api/tiktok/oauth/start", json={"org_id": drawer, "app": "cm"})
        assert r.status_code == 200 and r.json()["authorize_url"]

        # Lecteur : voit les comptes de son groupe, ne modifie rien.
        hv = c.as_(viewer)
        assert len((await hv.get(f"/api/cm/accounts?org_id={drawer}")).json()) == 2
        r = await hv.post("/api/cm/posts", json={"org_id": drawer, "title": "x", "video_size": 10, "targets": [_tt_target(a1.id)]})
        assert r.status_code == 403 and "Lecture seule" in r.json()["detail"]
        assert (await hv.post(f"/api/cm/targets/{hidden.id}/cancel")).status_code == 403
        spaces = {s["org_id"]: s for s in (await hv.get("/api/cm/spaces")).json()}
        assert spaces[drawer]["cm_role"] == "viewer"
        # Plus d'équipe dans cm : les anciennes routes d'équipe n'existent plus.
        for method, path in (("post", "/api/cm/team"), ("post", f"/api/cm/team/{boss.id}/members"),
                             ("get", f"/api/cm/team?org_id={drawer}")):
            assert (await getattr(hv, method)(path, **({"json": {"email": "x@t.dev"}} if method == "post" else {}))).status_code in (404, 405)


# --------------------------------------------------------------------------
# Un compte = un seul espace ; transfert ; reprise par preuve
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_account_connected_elsewhere_is_refused_then_claimed(pg_session, cmenv, tiktok):
    stagiaire = await _user(pg_session, "stagiaire@t.dev")
    referent = await _user(pg_session, "cm@t.dev")
    acc = await _account(pg_session, owner=stagiaire, open_id="oid-1")
    await pg_session.commit()
    later = (utcnow() + timedelta(days=2)).isoformat() + "Z"
    async with Client(pg_session) as c:
        await _plan(c.as_(stagiaire), [_tt_target(acc.id, scheduled_at=later)])
        # Le référent connecte le même compte TikTok : refusé, avec la preuve de reprise.
        h = c.as_(referent)
        r = await h.post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(referent.id)})
        assert r.status_code == 409
        d = r.json()["detail"]
        assert d["code"] == "account_taken" and "Rapprochez-vous" in d["message"] and d["claim_token"]
        assert (await pg_session.execute(select(TikTokAccount))).scalars().all() == [acc]
        # Reprise immédiate retirée (410) : le compte ne bouge pas, la reprise passe par une demande au propriétaire.
        r = await c.as_(referent).post("/api/cm/accounts/claim", json={"claim_token": d["claim_token"]})
        assert r.status_code == 410 and r.json()["detail"]["code"] == "claim_removed"
        await pg_session.refresh(acc)
        assert acc.owner_user_id == stagiaire.id
        r = await c.as_(referent).post("/api/cm/account-requests", json={"claim_token": d["claim_token"]})
        assert r.status_code == 200, r.text
        await pg_session.refresh(acc)
        assert acc.owner_user_id == stagiaire.id
        # La propriétaire accepte : le compte et son planning à venir partent chez le référent.
        req = (await c.as_(stagiaire).get("/api/cm/account-requests")).json()["incoming"][0]
        assert (await c.as_(stagiaire).post(f"/api/cm/account-requests/{req['id']}/accept")).status_code == 200
        await pg_session.refresh(acc)
        assert acc.owner_user_id == referent.id
        assert len((await c.as_(referent).get("/api/cm/posts")).json()) == 1
        assert (await c.as_(stagiaire).get("/api/cm/posts")).json() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_old_team_link_and_transfer_splits_mixed_posts(pg_session, cmenv, tiktok):
    u = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    org = await _org(pg_session, u)
    acc = await _account(pg_session, owner=u, open_id="oid-1")
    other = await _account(pg_session, owner=u, open_id="oid-2")
    await pg_session.commit()
    later = (utcnow() + timedelta(days=2)).isoformat() + "Z"
    async with Client(pg_session) as c:
        h = c.as_(u)
        await _plan(h, [_tt_target(acc.id, scheduled_at=later), _tt_target(other.id, scheduled_at=later)])
        # Reconnecter le compte par un ancien lien d'équipe : c'est mon tiroir, la même ligne (jamais un double).
        tiktok.open_id = "oid-1"
        r = await h.post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(u.id, org.id, app="cm")})
        assert r.status_code == 200 and r.json()["account"]["id"] == acc.id and r.json()["org_id"] is None, r.text
        # « Transférer » vers mon ancienne équipe : c'est déjà chez moi.
        r = await h.post(f"/api/cm/accounts/tiktok/{acc.id}/transfer", json={"to_org_id": org.id})
        assert r.status_code == 400
        r = await h.post(f"/api/cm/accounts/tiktok/{acc.id}/transfer", json={"to_perso": True},
                         headers={"X-Chapote-Lang": "en"})
        assert r.status_code == 400 and r.json()["detail"] == "This account is already yours: say who to transfer it to."
        # Transfert à une autre personne, accepté : la publication commune est coupée en deux.
        r = await h.post(f"/api/cm/accounts/tiktok/{acc.id}/transfer", json={"to_email": "b@t.dev"})
        assert r.status_code == 200 and r.json()["pending"] is True
        tr = (await c.as_(b).get("/api/cm/transfers")).json()["incoming"][0]
        r = await c.as_(b).post(f"/api/cm/transfers/{tr['id']}/accept", json={})
        assert r.status_code == 200 and r.json()["moved_targets"] == 1, r.text
        mine = (await c.as_(u).get("/api/cm/posts")).json()
        theirs = (await c.as_(b).get("/api/cm/posts")).json()
        assert [t["account_id"] for t in mine[0]["targets"]] == [other.id]
        assert [t["account_id"] for t in theirs[0]["targets"]] == [acc.id]
        p1, p2 = (await pg_session.execute(select(CmPost).order_by(CmPost.id))).scalars().all()
        assert (p1.owner_user_id, p2.owner_user_id) == (u.id, b.id) and p2.organization_id is None
        assert p1.media_path != p2.media_path and open(p1.media_path, "rb").read() == open(p2.media_path, "rb").read()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_transfer_to_someone_else_needs_acceptance(pg_session, cmenv, tiktok):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    intruder = await _user(pg_session, "x@t.dev")
    acc = await _account(pg_session, owner=a, open_id="oid-1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(a).post(f"/api/cm/accounts/tiktok/{acc.id}/transfer", json={"to_email": "B@t.dev"})
        assert r.status_code == 200 and r.json()["pending"] is True
        # Rien ne bouge avant l'acceptation ; personne d'autre ne peut accepter.
        await pg_session.refresh(acc)
        assert acc.owner_user_id == a.id
        tr = (await c.as_(b).get("/api/cm/transfers")).json()["incoming"][0]
        assert tr["account_name"] == "studio.demo" and tr["from"] == "a"
        assert (await c.as_(intruder).post(f"/api/cm/transfers/{tr['id']}/accept", json={})).status_code == 404
        assert (await c.as_(intruder).get("/api/cm/transfers")).json()["incoming"] == []
        r = await c.as_(b).post(f"/api/cm/transfers/{tr['id']}/accept", json={})
        assert r.status_code == 200, r.text
        await pg_session.refresh(acc)
        assert acc.owner_user_id == b.id
        assert (await c.as_(b).post(f"/api/cm/transfers/{tr['id']}/accept", json={})).status_code == 409
        assert (await pg_session.execute(select(CmTransfer))).scalar_one().status == "accepted"
        # Un compte d'un autre espace ne peut pas être transféré par quelqu'un d'extérieur.
        assert (await c.as_(a).post(f"/api/cm/accounts/tiktok/{acc.id}/transfer", json={"to_email": "a2@t.dev"})).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_transfer_needs_confirmed_address(pg_session, cmenv, tiktok):
    a = await _user(pg_session, "a@t.dev")
    squatter = await _user(pg_session, "b@t.dev", email_verified=False)
    acc = await _account(pg_session, owner=a, open_id="oid-1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert (await c.as_(a).post(f"/api/cm/accounts/tiktok/{acc.id}/transfer", json={"to_email": "b@t.dev"})).status_code == 200
        tr = (await c.as_(squatter).get("/api/cm/transfers")).json()["incoming"][0]
        assert tr["needs_verification"] is True
        for action, body in (("accept", {}), ("decline", None)):
            r = await c.as_(squatter).post(f"/api/cm/transfers/{tr['id']}/{action}", json=body)
            assert r.status_code == 403 and r.json()["detail"] == TRANSFER_NEEDS_VERIFICATION
        await pg_session.refresh(acc)
        assert acc.owner_user_id == a.id
        assert (await pg_session.execute(select(CmTransfer))).scalar_one().status == "pending"
        squatter.email_verified = True
        await pg_session.commit()
        assert (await c.as_(squatter).get("/api/cm/transfers")).json()["incoming"][0]["needs_verification"] is False
        assert (await c.as_(squatter).post(f"/api/cm/transfers/{tr['id']}/accept", json={})).status_code == 200
        await pg_session.refresh(acc)
        assert acc.owner_user_id == squatter.id


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_routine_instagram_username_unique(pg_session, cmenv):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    await _ig_routine(pg_session, owner=a, username="ghosthands.music")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(b).post("/api/cm/instagram/routine-accounts", json={"username": "@GhostHands.music"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "account_taken"


# --------------------------------------------------------------------------
# Partage par compte / par groupe, page Personnes
# --------------------------------------------------------------------------


async def _accept_all(c, who):
    for inv in (await c.as_(who).get("/api/cm/invitations")).json():
        assert (await c.as_(who).post(f"/api/cm/invitations/{inv['id']}/accept")).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_share_account_from_personal_space(pg_session, cmenv, tiktok):
    """Ancienne route /shares (app d'avant la page Partage) : un compte seul passe par le groupe visible « Accès de … »
    de mon tiroir, à accepter, sans créer d'équipe ; PATCH /people ne fait plus que réduire ou changer le niveau."""
    me = await _user(pg_session, "moi@t.dev")
    friend = await _user(pg_session, "ami@t.dev")
    a1 = await _account(pg_session, owner=me, open_id="p1")
    a2 = await _account(pg_session, owner=me, open_id="p2")
    await pg_session.commit()
    later = (utcnow() + timedelta(days=1)).isoformat() + "Z"
    async with Client(pg_session) as c:
        await _plan(c.as_(me), [_tt_target(a1.id, scheduled_at=later)])
        sp = (await c.as_(me).get("/api/cm/spaces")).json()
        assert sp[0]["org_id"] is None and sp[0]["accounts"] == 2
        # Partager un compte : il entre dans un groupe visible de mon tiroir ; aucune équipe, rien ne déménage.
        r = await c.as_(me).post("/api/cm/shares", json={"email": "ami@t.dev", "role": "editor", "platform": "tiktok", "account_id": a1.id})
        assert r.status_code == 200, r.text
        assert r.json()["org_id"] is None and r.json()["invited"] is False and "Invitation envoyée à ami@t.dev" in r.json()["message"]
        assert (await pg_session.execute(select(Organization))).scalars().all() == []
        assert (await pg_session.execute(select(Membership))).scalars().all() == []
        await pg_session.refresh(a2)
        assert a2.organization_id is None and a2.owner_user_id == me.id
        assert len((await c.as_(me).get("/api/cm/posts")).json()) == 1
        sp = (await c.as_(me).get("/api/cm/spaces")).json()
        assert [(s["org_id"], s["accounts"], s["owner"]) for s in sp] == [(None, 2, True)]
        groups = (await c.as_(me).get("/api/cm/groups")).json()
        assert [(g["name"], g["mine"]) for g in groups] == [("Accès de ami@t.dev", True)]

        # Rien avant d'accepter ; ensuite, seulement le compte partagé, dans le tiroir -<moi>.
        drawer = -me.id
        assert (await c.as_(friend).get("/api/cm/accounts?scope=all")).json() == []
        assert (await c.as_(friend).get(f"/api/cm/accounts?org_id={drawer}")).status_code == 404
        inv = (await c.as_(friend).get("/api/cm/invitations")).json()
        assert [(i["group_name"], i["accounts"], i["role"], i["org_id"]) for i in inv] == [("Accès de ami@t.dev", 1, "editor", drawer)]
        await _accept_all(c, friend)
        assert (await pg_session.execute(select(Membership))).scalars().all() == []
        assert [a["id"] for a in (await c.as_(friend).get(f"/api/cm/accounts?org_id={drawer}")).json()] == [a1.id]
        sf = {s["org_id"]: s for s in (await c.as_(friend).get("/api/cm/spaces")).json()}
        assert sf[drawer]["owner_name"] == "moi" and sf[drawer]["cm_role"] == "editor" and sf[drawer]["owner"] is False
        assert sf[drawer]["name"] == "Comptes de moi" and sf[drawer]["accounts"] == 1
        assert (await c.as_(friend).post("/api/cm/shares", json={"org_id": drawer, "email": "x@t.dev", "platform": "tiktok", "account_id": a1.id})).status_code == 403

        # Deuxième partage : même groupe, déjà accepté, accès tout de suite.
        r = await c.as_(me).post("/api/cm/shares", json={"email": "ami@t.dev", "role": "editor", "platform": "tiktok", "account_id": a2.id})
        assert r.status_code == 200 and r.json()["message"] == "Accès de ami@t.dev mis à jour."
        assert len((await c.as_(friend).get(f"/api/cm/accounts?org_id={drawer}")).json()) == 2
        acc = await c.as_(me).get(f"/api/cm/shares/tiktok/{a2.id}")
        assert {p["email"] for p in acc.json()} == {"moi@t.dev", "ami@t.dev"}
        g_id = r.json()["group_id"]

        # Filtre compte unique.
        assert len((await c.as_(me).get(f"/api/cm/accounts?account=tiktok:{a2.id}")).json()) == 1
        assert (await c.as_(me).get("/api/cm/accounts?account=tiktok:x")).status_code == 400

        # Personnes : changer de niveau oui ; étendre non (message traduit) ; réduire oui ; retirer.
        ppl = (await c.as_(me).get("/api/cm/people")).json()
        assert ppl["can_manage"] and {p["email"]: p["role"] for p in ppl["people"]} == {"moi@t.dev": "admin", "ami@t.dev": "editor"}
        friend_row = next(p for p in ppl["people"] if p["email"] == "ami@t.dev")
        assert friend_row["scope"] == {"all": False, "groups": [g_id], "accounts": []}
        assert {p["email"] for p in (await c.as_(friend).get(f"/api/cm/people?org_id={drawer}")).json()["people"]} == {"moi@t.dev", "ami@t.dev"}
        r = await c.as_(me).patch("/api/cm/people", json={"email": "ami@t.dev", "role": "viewer", "all": False, "groups": [g_id]})
        assert r.status_code == 200, r.text
        caps = {x["key"]: x["role"] for x in (await c.as_(friend).get("/api/cm/me/capabilities")).json()["accounts"]}
        assert caps == {f"tiktok:{a1.id}": "viewer", f"tiktok:{a2.id}": "viewer"}
        for extend in ({"all": True}, {"all": False, "groups": [g_id], "accounts": [f"tiktok:{a1.id}"]}):
            r = await c.as_(me).patch("/api/cm/people", json={"email": "ami@t.dev", "role": "viewer", **extend},
                                      headers={"X-Chapote-Lang": "en"})
            assert r.status_code == 400 and "update the app" in r.json()["detail"]
        # Lecture seule : il ne modifie pas les personnes du tiroir.
        assert (await c.as_(friend).patch("/api/cm/people", json={"org_id": drawer, "email": "ami@t.dev", "role": "viewer",
                                                                    "all": False, "groups": [g_id]})).status_code == 403
        r = await c.as_(me).patch("/api/cm/people", json={"email": "ami@t.dev", "role": "viewer", "all": False, "groups": []})
        assert r.status_code == 200
        assert (await c.as_(friend).get(f"/api/cm/accounts?org_id={drawer}")).status_code == 404
        assert (await c.as_(me).patch("/api/cm/people", json={"email": "moi@t.dev", "role": "viewer"})).status_code == 400
        assert (await c.as_(me).post("/api/cm/people/remove", json={"email": "moi@t.dev"})).status_code == 400
        assert (await c.as_(me).post("/api/cm/people/remove", json={"email": "ami@t.dev"})).status_code == 404   # plus rien
        await c.as_(me).post("/api/cm/shares", json={"email": "ami@t.dev", "role": "viewer", "platform": "tiktok", "account_id": a1.id})
        assert (await c.as_(me).post("/api/cm/people/remove", json={"email": "ami@t.dev"})).status_code == 200
        assert (await c.as_(friend).get("/api/cm/invitations")).json() == []
        assert (await c.as_(friend).get(f"/api/cm/accounts?org_id={drawer}")).status_code in (403, 404)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_share_group_and_admin_invite(pg_session, cmenv, tiktok):
    """Ancienne route /shares : un groupe → invitation sur ce groupe ; « tout » en Admin → invitation sur un groupe
    avec tous les comptes, jamais administrateur du tiroir."""
    boss = await _user(pg_session, "chef@t.dev")
    a1 = await _account(pg_session, owner=boss, open_id="g1")
    a2 = await _account(pg_session, owner=boss, open_id="g2")
    g = await _shared_group(pg_session, boss, None, a1, name="Musique")
    mate = await _user(pg_session, "monteur@t.dev")
    await pg_session.commit()
    drawer = -boss.id
    async with Client(pg_session) as c:
        r = await c.as_(boss).post("/api/cm/shares", json={"email": "monteur@t.dev", "role": "viewer", "group_id": g.id})
        assert r.status_code == 200 and r.json()["org_id"] is None and r.json()["share"]["status"] == "pending"
        await _accept_all(c, mate)
        assert [a["id"] for a in (await c.as_(mate).get(f"/api/cm/accounts?org_id={drawer}")).json()] == [a1.id]
        # Invitation (pas encore de compte) en admin sur « tout » : un groupe avec tous les comptes, jamais une équipe.
        r = await c.as_(boss).post("/api/cm/shares", json={"email": "Nouveau@t.dev", "role": "admin", "all": True})
        assert r.status_code == 200 and r.json()["invited"] is True
        assert (await pg_session.execute(select(Invitation))).scalars().all() == []
        assert (await pg_session.execute(select(Organization))).scalars().all() == []
        implicit = r.json()["group_id"]
        keys = set((await pg_session.execute(select(CmGroupAccount.account_id).where(CmGroupAccount.group_id == implicit))).scalars())
        assert keys == {a1.id, a2.id}
        ppl = {p["email"]: p for p in (await c.as_(boss).get("/api/cm/people")).json()["people"]}
        assert ppl["nouveau@t.dev"]["pending"] and ppl["nouveau@t.dev"]["role"] == "admin"
        assert ppl["nouveau@t.dev"]["scope"] == {"all": False, "groups": [implicit], "accounts": []}
        assert ppl["monteur@t.dev"]["scope"] == {"all": False, "groups": [g.id], "accounts": []}
        # Le monteur passe Admin : du groupe seulement ; jamais administrateur du tiroir, sans les autres comptes.
        r = await c.as_(boss).patch("/api/cm/people", json={"email": "monteur@t.dev", "role": "admin", "all": False, "groups": [g.id]})
        assert r.status_code == 200, r.text
        assert [a["id"] for a in (await c.as_(mate).get(f"/api/cm/accounts?org_id={drawer}")).json()] == [a1.id]
        assert {x["key"]: x["role"] for x in (await c.as_(mate).get("/api/cm/me/capabilities")).json()["accounts"]} == {f"tiktok:{a1.id}": "admin"}
        assert {s["org_id"]: s for s in (await c.as_(mate).get("/api/cm/spaces")).json()}[drawer]["cm_role"] == "editor"
        assert (await pg_session.execute(select(Membership))).scalars().all() == []
        assert (await c.as_(boss).patch("/api/cm/people", json={"email": "monteur@t.dev", "role": "admin"})).status_code == 400
