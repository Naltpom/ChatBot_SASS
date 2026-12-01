"""cm.chapote.fr : un rôle reçu sur un groupe partagé ne vaut que pour les comptes de ce groupe.

Régression de l'escalade « admin d'un groupe ⇒ admin de tout l'espace » et matrice des droits :
- admin du groupe (non créateur) : publier, répondre, inviter sur CE groupe et régler les niveaux, y ajouter ses propres
  comptes, en retirer un compte ;
- créateur (administrateur de l'espace) : renommer, supprimer le groupe ;
- propriétaire du compte (administrateur de l'espace ou personne qui l'a connecté) : le déconnecter, en changer le
  propriétaire, changer ses réglages.
TikTok est simulé (fixture `tiktok`) ; vraie base jetable.
"""
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from jose import jwt
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmGroup, CmTarget
from src.models.tiktok import TikTokAccount

from test_cm import _send, _tt_target, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _account, _org, _state, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)


async def _post(h, org_id, targets):
    data = mp4_bytes(8_000)
    r = await h.post("/api/cm/posts", json={"org_id": org_id, "title": "x", "file_name": "c.mp4",
                                            "video_size": len(data), "targets": targets})
    if r.status_code != 200:
        return r
    await _send(h, r.json()["post_id"], data)
    return await h.post(f"/api/cm/posts/{r.json()['post_id']}/submit")


async def _shared(c, owner, guest, group_id, role):
    """Le propriétaire partage le groupe, l'invité accepte : rend l'org du groupe."""
    r = await c.as_(owner).post(f"/api/cm/groups/{group_id}/shares", json={"email": guest.email, "role": role})
    assert r.status_code == 200, r.text
    inv = next(i for i in (await c.as_(guest).get("/api/cm/invitations")).json() if i["group_id"] == group_id)
    r = await c.as_(guest).post(f"/api/cm/invitations/{inv['id']}/accept")
    assert r.status_code == 200, r.text
    return r.json()["org_id"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_group_admin_is_admin_of_its_group_only(pg_session, cmenv, tiktok):
    sophie = await _user(pg_session, "sophie@t.dev")
    karim = await _user(pg_session, "karim@t.dev")
    lea = await _user(pg_session, "lea@t.dev")
    a1 = await _account(pg_session, owner=sophie, open_id="client-a")
    a2 = await _account(pg_session, owner=sophie, open_id="client-b")
    await pg_session.commit()
    later = (utcnow() + timedelta(days=1)).isoformat() + "Z"
    async with Client(pg_session) as c:
        ga = (await c.as_(sophie).post("/api/cm/groups", json={"name": "Client A", "accounts": [{"platform": "tiktok", "account_id": a1.id}]})).json()
        gb = (await c.as_(sophie).post("/api/cm/groups", json={"name": "Client B", "accounts": [{"platform": "tiktok", "account_id": a2.id}]})).json()
        org = await _shared(c, sophie, karim, ga["id"], "admin")

        # Ne voit que les comptes du groupe A ; jamais ceux du groupe B, ni le groupe B.
        assert [a["id"] for a in (await c.as_(karim).get(f"/api/cm/accounts?org_id={org}")).json()] == [a1.id]
        assert [a["id"] for a in (await c.as_(karim).get("/api/cm/accounts?scope=all")).json()] == [a1.id]
        assert [g["id"] for g in (await c.as_(karim).get(f"/api/cm/groups?org_id={org}")).json()] == [ga["id"]]
        assert (await c.as_(karim).get(f"/api/cm/accounts?scope=acc:tiktok:{a2.id}")).status_code == 404
        spaces = {s["org_id"]: s for s in (await c.as_(karim).get("/api/cm/spaces")).json()}
        assert spaces[org]["cm_role"] == "editor" and spaces[org]["group_ids"] == [ga["id"]]
        assert {x["key"]: x["role"] for x in (await c.as_(karim).get("/api/cm/me/capabilities")).json()["accounts"]} == {f"tiktok:{a1.id}": "admin"}
        # Les personnes du groupe B (et la liste de l'équipe) ne lui sont pas montrées.
        await c.as_(sophie).post(f"/api/cm/groups/{gb['id']}/shares", json={"email": "autre@t.dev"})
        ppl = (await c.as_(karim).get(f"/api/cm/people?org_id={org}")).json()["people"]
        assert {p["email"] for p in ppl} == {"sophie@t.dev", "karim@t.dev"}
        team = (await c.as_(karim).get(f"/api/cm/team?org_id={org}")).json()
        assert {m["email"] for m in team["members"]} == {"sophie@t.dev", "karim@t.dev"} and team["invitations"] == []
        assert {p["email"] for p in (await c.as_(karim).get("/api/cm/sharing/people")).json()} == set()

        # Comptes du groupe B : ni transfert, ni déconnexion, ni groupe B partagé.
        assert (await c.as_(karim).post(f"/api/cm/accounts/tiktok/{a2.id}/transfer", json={"org_id": org, "to_email": "x@t.dev"})).status_code == 404
        assert (await c.as_(karim).delete(f"/api/tiktok/accounts/{a2.id}")).status_code == 404
        assert (await c.as_(karim).post(f"/api/cm/groups/{gb['id']}/shares", json={"email": "x@t.dev"})).status_code == 404
        # Comptes du groupe A : il publie, mais ne déconnecte ni ne change le propriétaire (pas à lui).
        r = await _post(c.as_(karim), org, [_tt_target(a1.id, scheduled_at=later)])
        assert r.status_code == 200, r.text
        assert (await c.as_(karim).post(f"/api/cm/accounts/tiktok/{a1.id}/transfer", json={"org_id": org, "to_email": "x@t.dev"})).status_code == 403
        r = await c.as_(karim).delete(f"/api/tiktok/accounts/{a1.id}")
        assert r.status_code == 403
        assert (await c.as_(karim).get(f"/api/tiktok/accounts?org_id={org}")).json()[0]["can_disconnect"] is False
        # Rien au niveau de l'espace : connecter un compte hors groupe, créer / renommer / supprimer un groupe,
        # partager « tout » ou un compte par l'ancienne route, gérer les personnes.
        # Connecter sans groupe visé : toujours dans SON tiroir (jamais dans celui de Sophie) ; un lien qui viserait le
        # tiroir de Sophie hors groupe est refusé au retour.
        r = await c.as_(karim).post("/api/tiktok/oauth/start", json={"org_id": org, "app": "cm"})
        assert r.status_code == 200, r.text
        claims = jwt.get_unverified_claims(parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0])
        assert claims["org"] is None and claims["grp"] is None
        tiktok.open_id = "karim-hors-groupe"
        r = await c.as_(karim).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(karim.id, org, app="cm")})
        assert r.status_code == 403
        assert (await pg_session.execute(select(TikTokAccount).where(TikTokAccount.open_id == "karim-hors-groupe"))).first() is None
        assert (await c.as_(karim).post("/api/cm/groups", json={"org_id": org, "name": "Moi", "accounts": []})).status_code == 403
        r = await c.as_(karim).patch(f"/api/cm/groups/{ga['id']}?org_id={org}", json={"name": "Renommé"})
        assert r.status_code == 403 and "créateur" in r.json()["detail"]
        assert (await c.as_(karim).delete(f"/api/cm/groups/{ga['id']}?org_id={org}")).status_code == 403
        assert (await c.as_(karim).post("/api/cm/shares", json={"org_id": org, "email": "x@t.dev", "all": True, "role": "admin"})).status_code == 403
        assert (await c.as_(karim).post("/api/cm/shares", json={"org_id": org, "email": "x@t.dev", "platform": "tiktok", "account_id": a1.id})).status_code == 403
        assert (await c.as_(karim).post("/api/cm/people/remove", json={"org_id": org, "email": "sophie@t.dev"})).status_code == 403
        assert (await c.as_(karim).get(f"/api/cm/team?org_id={org}")).json()["can_manage_roles"] is False
        # cm n'invite plus à une équipe : ancienne route fermée (partager = ajouter à un groupe).
        assert (await c.as_(karim).post(f"/api/cm/team/{org}/members", json={"email": "x@t.dev"})).status_code == 410

        # Sur CE groupe : il invite, règle les niveaux, retire une personne.
        r = await c.as_(karim).post(f"/api/cm/groups/{ga['id']}/shares", json={"email": "lea@t.dev", "role": "viewer"})
        assert r.status_code == 200 and r.json()["status"] == "pending"
        r = await c.as_(karim).post(f"/api/cm/groups/{ga['id']}/shares", json={"email": "lea@t.dev", "role": "editor"})
        assert r.json()["role"] == "editor"
        await _shared(c, karim, lea, ga["id"], "editor")
        assert [a["id"] for a in (await c.as_(lea).get(f"/api/cm/accounts?org_id={org}")).json()] == [a1.id]
        share = next(s for s in (await c.as_(karim).get(f"/api/cm/groups/{ga['id']}/shares")).json() if s["email"] == "lea@t.dev")
        assert (await c.as_(karim).delete(f"/api/cm/groups/{ga['id']}/shares/{share['id']}")).status_code == 200
        assert (await c.as_(lea).get(f"/api/cm/accounts?org_id={org}")).status_code == 404    # plus aucun partage
        assert (await c.as_(lea).get("/api/cm/accounts?scope=all")).json() == []

        # Il connecte SON compte directement dans le groupe : il en est le propriétaire.
        tiktok.open_id = "karim-perso"
        r = await c.as_(karim).post("/api/tiktok/oauth/start", json={"org_id": org, "app": "cm", "group_id": ga["id"]})
        assert r.status_code == 200, r.text
        assert (await c.as_(karim).post("/api/tiktok/oauth/start", json={"org_id": org, "group_id": gb["id"]})).status_code == 404
        r = await c.as_(karim).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(karim.id, org, grp=ga["id"])})
        assert r.status_code == 200, r.text
        mine = (await pg_session.execute(select(TikTokAccount).where(TikTokAccount.open_id == "karim-perso"))).scalar_one()
        # Rangé dans le tiroir de la propriétaire du groupe (elle en est propriétaire, son Drive reçoit les vidéos).
        assert org == -sophie.id and mine.organization_id is None and mine.owner_user_id == sophie.id
        assert mine.connected_by_user_id == karim.id
        assert {a["id"] for a in (await c.as_(karim).get(f"/api/cm/accounts?org_id={org}")).json()} == {a1.id, mine.id}
        assert {a["id"] for a in (await c.as_(sophie).get(f"/api/cm/accounts?org_id={org}")).json()} == {a1.id, a2.id, mine.id}
        ga_out = next(g for g in (await c.as_(karim).get(f"/api/cm/groups?org_id={org}")).json() if g["id"] == ga["id"])
        assert ga_out["my_role"] == "admin" and ga_out["can_share"] is True and ga_out["can_rename"] is False
        # Reconnecter pour un groupe un compte de l'espace qu'il ne voit pas : refusé, le compte ne bouge pas.
        tiktok.open_id = "client-b"
        r = await c.as_(karim).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(karim.id, org, grp=ga["id"])})
        assert r.status_code == 409
        await pg_session.refresh(a2)
        assert a2.connected_by_user_id == sophie.id
        # Retirer un compte du groupe : oui ; y remettre un compte qui n'est pas le sien : non.
        r = await c.as_(karim).patch(f"/api/cm/groups/{ga['id']}?org_id={org}", json={"accounts": [{"platform": "tiktok", "account_id": mine.id}]})
        assert r.status_code == 200, r.text
        assert (await c.as_(karim).get(f"/api/cm/accounts?org_id={org}")).json()[0]["id"] == mine.id
        r = await c.as_(karim).patch(f"/api/cm/groups/{ga['id']}?org_id={org}", json={"accounts": [
            {"platform": "tiktok", "account_id": mine.id}, {"platform": "tiktok", "account_id": a2.id}]})
        assert r.status_code == 404                                        # pas visible : introuvable
        # Connecté par lui dans le groupe de Sophie, le compte est à Sophie : lui ne le déconnecte pas et n'en change
        # pas le propriétaire ; elle, oui.
        assert (await c.as_(karim).get(f"/api/tiktok/accounts?org_id={org}")).json()[0]["can_disconnect"] is False
        r = await c.as_(karim).post(f"/api/cm/accounts/tiktok/{mine.id}/transfer", json={"org_id": org, "to_perso": True})
        assert r.status_code == 403
        assert next(a for a in (await c.as_(sophie).get("/api/tiktok/accounts")).json() if a["id"] == mine.id)["can_disconnect"] is True

        # La propriétaire garde tout : renommer, remettre le compte, supprimer le groupe.
        r = await c.as_(sophie).patch(f"/api/cm/groups/{ga['id']}?org_id={org}", json={"name": "Client A+", "accounts": [
            {"platform": "tiktok", "account_id": a1.id}, {"platform": "tiktok", "account_id": mine.id}]})
        assert r.status_code == 200 and r.json()["can_rename"] is True
        assert (await c.as_(sophie).post(f"/api/cm/accounts/tiktok/{a1.id}/transfer", json={"org_id": org, "to_email": "x@t.dev"})).status_code == 200
        assert (await c.as_(sophie).delete(f"/api/cm/groups/{gb['id']}?org_id={org}")).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_team_member_with_group_share_is_not_promoted(pg_session, cmenv, tiktok):
    """Membre d'équipe qui voit tous les comptes (éditeur) + groupe partagé en admin : admin sur ce groupe seulement."""
    boss = await _user(pg_session, "boss@t.dev")
    mate = await _user(pg_session, "mate@t.dev")
    org = await _org(pg_session, boss, (mate, "member"))
    a1 = await _account(pg_session, org=org, by=boss, open_id="t1")
    a2 = await _account(pg_session, org=org, by=boss, open_id="t2")
    pg_session.add(CmGroup(organization_id=org.id, name="Équipe"))      # donnée propre à cm : ancien chemin (transition)
    await pg_session.commit()
    async with Client(pg_session) as c:
        g = (await c.as_(boss).post("/api/cm/groups", json={"org_id": org.id, "name": "G", "accounts": [{"platform": "tiktok", "account_id": a1.id}]})).json()
        await _shared(c, boss, mate, g["id"], "admin")
        caps = {x["key"]: x["role"] for x in (await c.as_(mate).get("/api/cm/me/capabilities")).json()["accounts"]}
        assert caps == {f"tiktok:{a1.id}": "admin", f"tiktok:{a2.id}": "editor"}
        sp = {s["org_id"]: s for s in (await c.as_(mate).get("/api/cm/spaces")).json()}
        assert sp[org.id]["cm_role"] == "editor" and sp[org.id]["group_ids"] is None
        assert (await c.as_(mate).post("/api/cm/groups", json={"org_id": org.id, "name": "x", "accounts": []})).status_code == 403
        assert (await c.as_(mate).post(f"/api/cm/accounts/tiktok/{a2.id}/transfer", json={"org_id": org.id, "to_email": "x@t.dev"})).status_code == 403
        assert (await c.as_(mate).post(f"/api/cm/groups/{g['id']}/shares", json={"email": "x@t.dev"})).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_mixed_roles_apply_account_by_account(pg_session, cmenv, tiktok):
    """Lecture seule sur un groupe, « Peut publier » sur l'autre : chaque action vérifie le rôle sur le compte visé."""
    owner = await _user(pg_session, "owner@t.dev")
    guest = await _user(pg_session, "guest@t.dev")
    a1 = await _account(pg_session, owner=owner, open_id="m1")
    a2 = await _account(pg_session, owner=owner, open_id="m2")
    await pg_session.commit()
    later = (utcnow() + timedelta(days=1)).isoformat() + "Z"
    async with Client(pg_session) as c:
        g1 = (await c.as_(owner).post("/api/cm/groups", json={"name": "Lecture", "accounts": [{"platform": "tiktok", "account_id": a1.id}]})).json()
        g2 = (await c.as_(owner).post("/api/cm/groups", json={"name": "Publie", "accounts": [{"platform": "tiktok", "account_id": a2.id}]})).json()
        org = await _shared(c, owner, guest, g1["id"], "viewer")
        await _shared(c, owner, guest, g2["id"], "editor")
        r = await _post(c.as_(owner), org, [_tt_target(a1.id, scheduled_at=later), _tt_target(a2.id, scheduled_at=later)])
        assert r.status_code == 200, r.text
        post_id = r.json()["id"]
        # Pas de publication ni d'actualisation sur le compte en lecture seule.
        assert (await _post(c.as_(guest), org, [_tt_target(a1.id, scheduled_at=later)])).status_code == 403
        assert (await c.as_(guest).post(f"/api/cm/accounts/tiktok/{a1.id}/sync?org_id={org}")).status_code == 403
        # Annuler la vidéo : seulement sa cible sur le compte où il publie.
        assert (await c.as_(guest).delete(f"/api/cm/posts/{post_id}")).status_code == 200
        status = {t.account_id: t.status for t in (await pg_session.execute(select(CmTarget))).scalars()}
        assert status[a2.id] == "CANCELLED" and status[a1.id] != "CANCELLED"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_team_member_leaving_a_group_stays_in_the_team(pg_session, cmenv, tiktok):
    """Membre de l'équipe qui voit tout (avec un rôle cm explicite) : quitter un groupe partagé ne le retire pas de
    l'équipe. Et un administrateur de l'espace qui a aussi reçu un groupe en Lecture seule reste admin de ce groupe."""
    from src.models.cm import CmMemberRole
    from src.models.user import Membership
    sophie = await _user(pg_session, "sophie@t.dev")
    karim = await _user(pg_session, "karim@t.dev")
    nina = await _user(pg_session, "nina@t.dev")
    org = await _org(pg_session, sophie, (karim, "member"), (nina, "member"))
    pg_session.add(CmMemberRole(organization_id=org.id, email="karim@t.dev", role="viewer"))
    pg_session.add(CmMemberRole(organization_id=org.id, email="nina@t.dev", role="admin"))
    a1 = await _account(pg_session, org=org, by=sophie, open_id="t1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        g = (await c.as_(sophie).post("/api/cm/groups", json={"org_id": org.id, "name": "A", "accounts": [
            {"platform": "tiktok", "account_id": a1.id}]})).json()
        await _shared(c, sophie, karim, g["id"], "editor")
        await _shared(c, sophie, nina, g["id"], "viewer")
        mine = next(x for x in (await c.as_(nina).get(f"/api/cm/groups?org_id={org.id}")).json() if x["id"] == g["id"])
        assert mine["my_role"] == "admin" and mine["can_share"] is True
        r = await c.as_(karim).post("/api/cm/sharing/leave", json={"org_id": org.id, "group_id": g["id"]})
        assert r.status_code == 200, r.text
        assert (await pg_session.execute(select(Membership).where(Membership.user_id == karim.id))).scalar_one_or_none() is not None
        assert [a["id"] for a in (await c.as_(karim).get(f"/api/cm/accounts?org_id={org.id}")).json()] == [a1.id]


def test_owns_account_in_combined_view():
    """Vue combinée (?scope=) : le propriétaire se juge dans l'espace du compte (son espace perso : oui)."""
    from types import SimpleNamespace
    from src.services import cm_access
    perso = SimpleNamespace(org_id=None, owner_user_id=7, cm_role="admin", role=None, allowed=None)
    team = SimpleNamespace(org_id=3, owner_user_id=None, cm_role="viewer", role="member", allowed=None)
    multi = cm_access.MultiTenant(7, [perso, team], set())
    me = SimpleNamespace(id=7)
    assert cm_access.owns_account(multi, "tiktok", SimpleNamespace(id=1, organization_id=None, owner_user_id=7,
                                                                     connected_by_user_id=7), me)
    assert not cm_access.owns_account(multi, "tiktok", SimpleNamespace(id=2, organization_id=3, owner_user_id=None,
                                                                         connected_by_user_id=9), me)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_migration_resets_roles_inflated_by_group_admin(pg_session):
    """Données d'avant le correctif : membre de l'équipe passé admin cm en acceptant un groupe Admin → editor.
    Un admin cm donné exprès (sans partage Admin accepté à ce moment-là) ne change pas."""
    import importlib.util
    from pathlib import Path
    from sqlalchemy import text
    from src.models.cm import CmGroup, CmGroupShare, CmMemberRole
    path = next(Path(__file__).resolve().parents[1].glob("alembic/versions/*_c1a0de5e5503_*.py"))
    spec = importlib.util.spec_from_file_location("mig_c1a0de5e5503", path)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    sophie = await _user(pg_session, "sophie@t.dev")
    karim = await _user(pg_session, "karim@t.dev")
    nina = await _user(pg_session, "nina@t.dev")
    org = await _org(pg_session, sophie, (karim, "member"), (nina, "member"))
    g = CmGroup(organization_id=org.id, name="A", color="#000000")
    pg_session.add(g)
    await pg_session.flush()
    now = utcnow()
    pg_session.add_all([
        CmGroupShare(group_id=g.id, email="karim@t.dev", role="admin", status="accepted", responded_at=now),
        CmMemberRole(organization_id=org.id, email="karim@t.dev", role="admin", group_ids=None, account_keys=None, created_at=now),
        CmGroupShare(group_id=g.id, email="nina@t.dev", role="admin", status="accepted", responded_at=now),
        CmMemberRole(organization_id=org.id, email="nina@t.dev", role="admin", created_at=now - timedelta(days=30)),
    ])
    await pg_session.commit()
    await pg_session.execute(text(mig.SQL))
    await pg_session.commit()
    roles = dict((await pg_session.execute(select(CmMemberRole.email, CmMemberRole.role)
                                           .where(CmMemberRole.organization_id == org.id))).all())
    assert roles == {"karim@t.dev": "editor", "nina@t.dev": "admin"}
