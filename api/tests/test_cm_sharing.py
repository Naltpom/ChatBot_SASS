"""cm.chapote.fr : page Partage — invitations prévenues (e-mail FR / EN, cloche, renvoi), vue par personne (niveau,
renvoi, retrait partout), « Partagé avec moi » et quitter, assistant « Donner accès » (groupe implicite), nom affiché,
lien d'invitation utilisable sur le site.

TikTok est simulé (fixture `tiktok`) ; vraie base jetable ; aucun e-mail réel (envoi capturé).
"""
import uuid
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from src.models.cm import CmGroupShare, CmMemberRole, CmProfile
from src.models.cm_notifications import CmNotification
from src.models.user import Membership, Organization
from src.routers import cm_team
from src.services.rate_limit import RateLimiter

from test_cm import cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _account, _org, _user, tiktok  # noqa: F401  (fixture)


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr("src.services.cm_share.send_account_email",
                        lambda to, subject, text, **kw: sent.append({"to": to, "subject": subject, "text": text, **kw}))
    monkeypatch.setattr(cm_team, "resend_limiter", RateLimiter(f"rl:test-cmresend:{uuid.uuid4().hex}:", 2, 3600))
    monkeypatch.setattr(cm_team, "resend_person_limiter", RateLimiter(f"rl:test-cmresendp:{uuid.uuid4().hex}:", 3, 3600))
    monkeypatch.setattr(cm_team, "resend_to_limiter", RateLimiter(f"rl:test-cmresendto:{uuid.uuid4().hex}:", 10, 3600))
    return sent


async def _named(db, email, name):
    u = await _user(db, email)
    u.name = name
    return u


async def _group(c, owner, org_id, name, *accounts):
    r = await c.as_(owner).post("/api/cm/groups", json={"org_id": org_id, "name": name, "accounts": [
        {"platform": "tiktok", "account_id": a.id} for a in accounts]})
    assert r.status_code == 200, r.text
    return r.json()


async def _accept(c, who, group_id):
    inv = next(i for i in (await c.as_(who).get("/api/cm/invitations")).json() if i["group_id"] == group_id)
    r = await c.as_(who).post(f"/api/cm/invitations/{inv['id']}/accept")
    assert r.status_code == 200, r.text
    return r.json()["org_id"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_invitation_is_notified_by_email_and_bell(pg_session, cmenv, tiktok, mails):
    a = await _named(pg_session, "a@t.dev", "Sophie Martin")
    b = await _user(pg_session, "b@t.dev")
    pg_session.add(CmProfile(user_id=b.id, language="en", prefs_rev=0))
    a1 = await _account(pg_session, owner=a, open_id="n1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        g = await _group(c, a, None, "Musique", a1)
        # Personne qui a un compte (anglais) : e-mail dans sa langue + cloche, lien vers Partage.
        s = (await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares", json={"email": "B@t.dev", "role": "editor"})).json()
        assert len(mails) == 1 and mails[0]["to"] == ["b@t.dev"] and mails[0]["lang"] == "en" and mails[0]["kind"] == "cm_invite"
        assert mails[0]["subject"] == "Sophie Martin invited you to “Musique”"
        assert "with the “Can post” level" in mails[0]["text"] and "This group has 1 TikTok" in mails[0]["text"]
        assert f"https://cm.chapote.test/partage?invitation={s['id']}" in mails[0]["text"]
        bell = (await pg_session.execute(select(CmNotification).where(CmNotification.user_id == b.id))).scalar_one()
        assert bell.kind == "invitation" and bell.data["link"] == f"/partage?invitation={s['id']}" and "Musique" in bell.title
        inv = (await c.as_(b).get("/api/cm/invitations")).json()[0]
        assert (inv["invited_by"], inv["owner"]) == ("Sophie Martin", "Sophie Martin") and inv["org_id"]
        # Nouveau niveau avant réponse : pas de nouvel e-mail ; renvoi : oui, limité.
        await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares", json={"email": "b@t.dev", "role": "viewer"})
        assert len(mails) == 1
        r = await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares/{s['id']}/resend")
        assert r.status_code == 200 and len(mails) == 2 and "Read-only" in mails[1]["text"]
        assert (await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares/{s['id']}/resend")).status_code == 200
        assert (await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares/{s['id']}/resend")).status_code == 429
        # Pas encore de compte : e-mail en français (langue de la personne qui invite), inscription d'abord ; pas de cloche.
        n = (await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares", json={"email": "new@t.dev", "role": "admin"})).json()
        assert mails[-1]["to"] == ["new@t.dev"] and mails[-1]["lang"] == "fr"
        assert mails[-1]["subject"] == "Sophie Martin vous invite sur « Musique »"
        assert "Créez votre compte Chapote CM avec cette adresse (new@t.dev)" in mails[-1]["text"]
        assert f"https://cm.chapote.test/inscription?suite=%2Fpartage%3Finvitation%3D{n['id']}" in mails[-1]["text"]
        assert {x.user_id for x in (await pg_session.execute(select(CmNotification))).scalars()} == {b.id}
        # Refus, puis nouveau partage : la personne est prévenue à nouveau ; renvoyer une invitation refusée : non.
        hb = c.as_(b)
        await hb.post(f"/api/cm/invitations/{s['id']}/decline")
        assert (await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares/{s['id']}/resend")).status_code == 409
        count = len(mails)
        r = await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares", json={"email": "b@t.dev", "role": "editor"})
        assert r.json()["status"] == "pending" and len(mails) == count + 1
        # Messages en anglais pour un client anglais.
        r = await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares/{s['id']}/resend", headers={"X-Chapote-Lang": "en"})
        assert r.status_code == 429 and r.json()["detail"] == "Invitation already resent several times: try again in an hour."


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_people_view_role_resend_and_remove(pg_session, cmenv, tiktok, mails):
    boss = await _user(pg_session, "boss@t.dev")
    b = await _named(pg_session, "b@t.dev", "Karim")
    d = await _user(pg_session, "d@t.dev")
    e = await _user(pg_session, "e@t.dev")
    org = await _org(pg_session, boss, (d, "member"))
    a1 = await _account(pg_session, org=org, by=boss, open_id="v1")
    a2 = await _account(pg_session, org=org, by=boss, open_id="v2")
    pg_session.add(CmMemberRole(organization_id=org.id, email="transition@t.dev", role="editor"))   # donnée propre à cm : équipe d'avant la migration
    await pg_session.commit()
    async with Client(pg_session) as c:
        g1 = await _group(c, boss, org.id, "Client A", a1)
        g2 = await _group(c, boss, org.id, "Client B", a2)
        hb = c.as_(boss)
        for gid, email, role in ((g1["id"], "b@t.dev", "editor"), (g2["id"], "b@t.dev", "viewer"),
                                 (g1["id"], "c@t.dev", "viewer"), (g1["id"], "e@t.dev", "admin")):
            assert (await c.as_(boss).post(f"/api/cm/groups/{gid}/shares", json={"email": email, "role": role})).status_code == 200
        await _accept(c, b, g1["id"])
        await _accept(c, e, g1["id"])

        ppl = {p["email"]: p for p in (await c.as_(boss).get("/api/cm/sharing/people")).json()}
        assert set(ppl) == {"b@t.dev", "c@t.dev", "d@t.dev", "e@t.dev"}
        pb = ppl["b@t.dev"]
        assert (pb["name"], pb["status"], pb["role"], pb["role_label"], pb["accounts"]) == ("Karim", "accepted", "editor", "Peut publier", 2)
        assert {(x["group_name"], x["role"], x["status"]) for x in pb["groups"]} == {("Client A", "editor", "accepted"), ("Client B", "viewer", "pending")}
        assert (ppl["c@t.dev"]["has_account"], ppl["c@t.dev"]["name"], ppl["c@t.dev"]["status"]) == (False, None, "pending")
        pd = ppl["d@t.dev"]
        assert pd["groups"] == [] and pd["other_access"][0]["all"] is True and pd["role"] == "editor" and pd["accounts"] == 2
        assert all(p["can_manage"] for p in ppl.values())
        assert [p["email"] for p in (await c.as_(boss).get("/api/cm/sharing/people?q=karim")).json()] == ["b@t.dev"]

        # Changer de niveau : sur tous ses groupes ; Admin de tous les comptes : jamais.
        r = await c.as_(boss).patch("/api/cm/sharing/people/b@t.dev", json={"role": "viewer"})
        assert r.status_code == 200 and {x["role"] for x in r.json()["groups"]} == {"viewer"}
        assert (await c.as_(boss).patch("/api/cm/sharing/people/d@t.dev", json={"role": "admin"})).status_code == 400
        r = await c.as_(boss).patch("/api/cm/sharing/people/d@t.dev", json={"role": "viewer"})
        assert r.status_code == 200 and r.json()["role"] == "viewer"
        assert {x["role"] for x in (await c.as_(d).get("/api/cm/me/capabilities")).json()["accounts"]} == {"viewer"}
        assert (await c.as_(boss).patch("/api/cm/sharing/people/x@t.dev", json={"role": "viewer"})).status_code == 404

        # Renvoyer : ses invitations en attente seulement.
        before = len(mails)
        assert (await c.as_(boss).post("/api/cm/sharing/people/c@t.dev/resend")).json()["resent"] == 1
        assert (await c.as_(boss).post("/api/cm/sharing/people/b@t.dev/resend")).json()["resent"] == 1
        assert len(mails) == before + 2
        assert (await c.as_(boss).post("/api/cm/sharing/people/e@t.dev/resend")).status_code == 409

        # L'admin d'un groupe ne voit que les personnes de SES groupes, sans les accès d'avant.
        ppl_e = {p["email"]: p for p in (await c.as_(e).get("/api/cm/sharing/people")).json()}
        assert set(ppl_e) == {"b@t.dev", "c@t.dev"} and [x["group_name"] for x in ppl_e["b@t.dev"]["groups"]] == ["Client A"]
        assert (await c.as_(e).patch("/api/cm/sharing/people/d@t.dev", json={"role": "editor"})).status_code == 404
        assert (await c.as_(e).delete("/api/cm/sharing/people/c@t.dev")).status_code == 200
        assert [s.email for s in (await pg_session.execute(select(CmGroupShare).where(CmGroupShare.email == "c@t.dev"))).scalars()] == []

        # Retirer partout : groupes et équipe ; les comptes restent.
        assert (await c.as_(boss).delete("/api/cm/sharing/people/b@t.dev")).status_code == 200
        assert (await c.as_(b).get("/api/cm/accounts?scope=all")).json() == []
        assert (await pg_session.execute(select(Membership).where(Membership.user_id == b.id))).scalars().all() == []
        assert (await c.as_(boss).delete("/api/cm/sharing/people/d@t.dev")).status_code == 200
        assert {p["email"] for p in (await c.as_(boss).get("/api/cm/sharing/people")).json()} == {"e@t.dev"}
        assert len((await c.as_(boss).get(f"/api/cm/accounts?org_id={org.id}")).json()) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_shared_with_me_leave_and_display_name(pg_session, cmenv, tiktok, mails):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    a1 = await _account(pg_session, owner=a, open_id="w1")
    a2 = await _account(pg_session, owner=a, open_id="w2")
    await pg_session.commit()
    async with Client(pg_session) as c:
        g1 = await _group(c, a, None, "Contes", a1)
        await c.as_(a).post(f"/api/cm/groups/{g1['id']}/shares", json={"email": "b@t.dev", "role": "editor"})
        # Nom affiché : celui que voient les autres (invitations, « Partagé avec moi »).
        prof = (await c.as_(a).patch("/api/cm/profile", json={"display_name": "  Sophie   M. "})).json()
        assert prof["display_name"] == "Sophie M."
        assert (await c.as_(a).patch("/api/cm/profile", json={"display_name": " "})).status_code == 422
        assert (await c.as_(b).get("/api/cm/invitations")).json()[0]["invited_by"] == "Sophie M."
        assert (await c.as_(b).get("/api/cm/sharing/shared-with-me")).json() == []          # pas encore accepté
        org_id = await _accept(c, b, g1["id"])
        g2 = (await c.as_(a).post("/api/cm/groups", json={"org_id": org_id, "name": "Musique", "accounts": [
            {"platform": "tiktok", "account_id": a2.id}]})).json()
        await c.as_(a).post(f"/api/cm/groups/{g2['id']}/shares", json={"email": "b@t.dev", "role": "viewer"})
        await _accept(c, b, g2["id"])
        mine = (await c.as_(b).get("/api/cm/sharing/shared-with-me")).json()
        assert len(mine) == 1 and mine[0]["owner"] == "Sophie M." and mine[0]["accounts"] == 2 and mine[0]["full_access"] is None
        assert [(x["group_name"], x["role"], x["accounts"]) for x in mine[0]["groups"]] == [("Contes", "editor", 1), ("Musique", "viewer", 1)]
        assert mine[0]["role"] == "editor"
        assert (await c.as_(a).get("/api/cm/sharing/shared-with-me")).json() == []           # ses propres comptes
        assert (await c.as_(a).post("/api/cm/sharing/leave", json={"org_id": org_id})).status_code == 400
        # Quitter un groupe, puis le dernier : plus rien, plus membre.
        assert (await c.as_(b).post("/api/cm/sharing/leave", json={"org_id": org_id, "group_id": g2["id"]})).status_code == 200
        assert [a["id"] for a in (await c.as_(b).get("/api/cm/accounts?scope=all")).json()] == [a1.id]
        assert (await c.as_(b).post("/api/cm/sharing/leave", json={"org_id": org_id, "group_id": g1["id"]})).status_code == 200
        assert (await c.as_(b).get("/api/cm/sharing/shared-with-me")).json() == []
        assert (await pg_session.execute(select(Membership).where(Membership.user_id == b.id))).scalars().all() == []
        assert (await c.as_(b).post("/api/cm/sharing/leave", json={"org_id": org_id})).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_give_access_wizard(pg_session, cmenv, tiktok, mails):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    x = await _user(pg_session, "x@t.dev")
    a1 = await _account(pg_session, owner=a, open_id="z1")
    a2 = await _account(pg_session, owner=a, open_id="z2")
    a3 = await _account(pg_session, owner=a, open_id="z3")
    await pg_session.commit()
    acc = lambda *accs: [{"platform": "tiktok", "account_id": y.id} for y in accs]  # noqa: E731
    async with Client(pg_session) as c:
        assert (await c.as_(a).post("/api/cm/sharing/give", json={"email": "b@t.dev", "accounts": []})).status_code == 400
        assert (await c.as_(a).post("/api/cm/sharing/give", json={"email": "a@t.dev", "accounts": acc(a1)})).status_code == 400
        # Comptes cochés : nouveau groupe « Accès de … » dans mon tiroir (aucune équipe), invitation prévenue.
        r = await c.as_(a).post("/api/cm/sharing/give", json={"email": "B@t.dev", "role": "editor", "accounts": acc(a1, a2)})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["group"]["name"] == "Accès de b@t.dev" and len(out["group"]["accounts"]) == 2 and out["org_id"] is None
        assert out["share"]["status"] == "pending" and out["invited"] is False and mails[-1]["to"] == ["b@t.dev"]
        assert (await pg_session.execute(select(Organization))).scalars().all() == []
        org_id = out["org_id"]
        # Même personne, sans nom, un seul compte : le groupe déjà partagé avec elle (comptes ajoutés, pas de nouvel e-mail).
        r = await c.as_(a).post("/api/cm/sharing/give", json={"email": "b@t.dev", "role": "editor", "accounts": acc(a3)})
        assert r.json()["group"]["id"] == out["group"]["id"] and len(r.json()["group"]["accounts"]) == 3 and len(mails) == 1
        # Groupe nommé : nouveau groupe ; groupe existant choisi : comptes ajoutés.
        named = (await c.as_(a).post("/api/cm/sharing/give", json={"email": "x@t.dev", "role": "viewer", "accounts": acc(a1),
                                                                   "group_name": "Client X"})).json()
        assert named["group"]["name"] == "Client X" and named["group"]["id"] != out["group"]["id"]
        r = await c.as_(a).post("/api/cm/sharing/give", json={"email": "x@t.dev", "role": "viewer", "accounts": acc(a2),
                                                               "group_id": named["group"]["id"]})
        assert r.status_code == 200 and len(r.json()["group"]["accounts"]) == 2
        # Ni lecteur ni éditeur d'un groupe ne donnent accès ; l'admin d'un groupe : ses propres comptes seulement.
        await _accept(c, x, named["group"]["id"])
        assert (await c.as_(x).post("/api/cm/sharing/give", json={"email": "y@t.dev", "accounts": acc(a1)})).status_code == 403
        assert (await c.as_(x).post("/api/cm/sharing/give", json={"email": "y@t.dev", "group_id": named["group"]["id"],
                                                                   "accounts": []})).status_code == 403
        await c.as_(a).post(f"/api/cm/groups/{out['group']['id']}/shares", json={"email": "b@t.dev", "role": "admin"})
        await _accept(c, b, out["group"]["id"])
        r = await c.as_(b).post("/api/cm/sharing/give", json={"email": "y@t.dev", "group_id": out["group"]["id"], "accounts": acc(a1)})
        assert r.status_code == 200 and r.json()["share"]["email"] == "y@t.dev"
        r = await c.as_(b).post("/api/cm/sharing/give", json={"email": "y@t.dev", "group_id": named["group"]["id"], "accounts": []})
        assert r.status_code == 404
        b_acc = await _account(pg_session, owner=a, by=b, open_id="z-b")       # dans le tiroir de A, hors de ses groupes
        await pg_session.commit()
        r = await c.as_(b).post("/api/cm/sharing/give", json={"email": "y@t.dev", "group_id": out["group"]["id"], "accounts": acc(b_acc)})
        assert r.status_code == 404                                       # pas dans ses groupes : invisible
        assert (await c.as_(a).get("/api/cm/accounts")).status_code == 200
        assert (await pg_session.execute(select(Membership))).scalars().all() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_invite_link_web_flow(pg_session, cmenv, tiktok):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    a1 = await _account(pg_session, owner=a, open_id="l1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        g = await _group(c, a, None, "Contes", a1)
        link = (await c.as_(a).post(f"/api/cm/groups/{g['id']}/invite-link", json={"role": "editor"})).json()
        token = parse_qs(urlparse(link["url"]).query)["t"][0]
        assert link["web_url"] == f"https://cm.chapote.test/partage?lien={token}"
        page = await c.http.get("/api/cm/join", params={"t": token})
        assert page.status_code == 200 and link["web_url"] in page.text and "Continuer sur le site" in page.text
        assert "Continue on the website" in (await c.http.get("/api/cm/join", params={"t": token, "lang": "en"})).text
        # Le propriétaire n'a rien à rejoindre ; l'invité voit l'aperçu puis rejoint depuis le site.
        assert (await c.as_(a).get(f"/api/cm/invite-links/{token}")).json()["already_member"] is True
        assert (await c.as_(a).post(f"/api/cm/invite-links/{token}/accept")).status_code == 409
        p = (await c.as_(b).get(f"/api/cm/invite-links/{token}")).json()
        assert p["group_id"] == g["id"] and p["already_member"] is False and p["role_label"] == "Peut publier"
        assert (await c.as_(b).post(f"/api/cm/invite-links/{token}/accept")).status_code == 200
        assert (await c.as_(b).get(f"/api/cm/invite-links/{token}")).json()["already_member"] is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_bulk_resend_sends_one_email_and_is_limited_per_recipient(pg_session, cmenv, tiktok, mails, monkeypatch):
    monkeypatch.setattr(cm_team, "resend_limiter", RateLimiter(f"rl:test-cmresend:{uuid.uuid4().hex}:", 10, 3600))
    boss = await _named(pg_session, "boss@t.dev", "Agence")
    accs = [await _account(pg_session, owner=boss, open_id=f"bulk{i}") for i in range(3)]
    await pg_session.commit()
    async with Client(pg_session) as c:
        groups = [await _group(c, boss, None, f"Client {i}", a) for i, a in enumerate(accs)]
        for g in groups:
            assert (await c.as_(boss).post(f"/api/cm/groups/{g['id']}/shares",
                                           json={"email": "victim@t.dev", "role": "viewer"})).status_code == 200
        before = len(mails)
        r = await c.as_(boss).post("/api/cm/sharing/people/victim@t.dev/resend")
        assert r.status_code == 200 and r.json()["resent"] == 3
        assert len(mails) == before + 1 and "2 autre(s) invitation(s)" in mails[-1]["text"]
        for _ in range(2):
            assert (await c.as_(boss).post("/api/cm/sharing/people/victim@t.dev/resend")).status_code == 200
        sent = len(mails)
        r = await c.as_(boss).post("/api/cm/sharing/people/victim@t.dev/resend")
        assert r.status_code == 429 and len(mails) == sent
        # La limite par personne vaut aussi pour le renvoi groupe par groupe.
        shares = (await c.as_(boss).get("/api/cm/sharing/people")).json()
        g0 = next(p for p in shares if p["email"] == "victim@t.dev")["groups"][0]
        r = await c.as_(boss).post(f"/api/cm/groups/{g0['group_id']}/shares/{g0['share_id']}/resend")
        assert r.status_code == 429 and len(mails) == sent


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unverified_address_cannot_accept_an_invitation(pg_session, cmenv, tiktok, mails):
    boss = await _named(pg_session, "boss@t.dev", "Agence")
    squat = await _user(pg_session, "invitee@t.dev", email_verified=False)
    a1 = await _account(pg_session, owner=boss, open_id="uv1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        g = await _group(c, boss, None, "Client", a1)
        await c.as_(boss).post(f"/api/cm/groups/{g['id']}/shares", json={"email": "invitee@t.dev", "role": "admin"})
        await c.as_(boss).post(f"/api/cm/groups/{g['id']}/shares", json={"email": "nobody@t.dev", "role": "viewer"})
        names = {x["email"]: x["name"] for x in (await c.as_(boss).get(f"/api/cm/groups/{g['id']}/shares")).json()}
        assert names == {"invitee@t.dev": "invitee", "nobody@t.dev": None}
        inv = (await c.as_(squat).get("/api/cm/invitations")).json()[0]
        assert inv["needs_verification"] is True
        r = await c.as_(squat).post(f"/api/cm/invitations/{inv['id']}/accept")
        assert r.status_code == 403
        assert (await pg_session.execute(select(CmMemberRole))).scalars().all() == []
        squat.email_verified = True
        await pg_session.commit()
        assert (await c.as_(squat).post(f"/api/cm/invitations/{inv['id']}/accept")).status_code == 200
