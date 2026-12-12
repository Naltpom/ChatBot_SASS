"""cm.chapote.fr — fusion « une personne = un seul tiroir » (docs/CM_FUSION_SPEC.md, étapes 1 et 3 côté API).

Couvre :
- tiroir partagé : une personne voit le tiroir d'une autre restreint aux groupes partagés avec elle (acceptés) ;
  « Lecture seule » n'écrit rien, « Peut publier » ne gère rien, aucun accès aux comptes hors des groupes partagés,
  404 sans partage ;
- identifiants de tiroir : null (le mien), -N (celui de la personne N), traduction d'un org_id > 0 (équipe) en son
  propriétaire, toujours (plus de chemin d'équipe dans cm) ; équipe migrée (cm_migrated_teams) : le tiroir de qui a
  reçu ses données, avant organizations.owner_user_id, pour cm et pour les modules TikTok / YouTube de chapote.fr ;
- « Donner accès » refusé sur un compte d'une équipe de l'Espace client chapote.fr ;
- partager sans équipe : ni Organization ni Membership, à l'envoi comme à l'acceptation ;
- photo et description des groupes (défauts, PATCH, image envoyée, accès) ;
- connexion d'un compte dans le groupe d'une autre personne (TikTok, YouTube, Instagram, Threads, Facebook).

TikTok, Google et Meta sont simulés ; vraie base jetable.
"""
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
import jwt
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.cm import CmGroup, CmGroupAccount, CmGroupShare, FacebookPage, InstagramAccount, ThreadsAccount
from src.models.tiktok import TikTokAccount
from src.models.user import Membership, Organization
from src.models.youtube import YouTubeAccount

from test_cm import _send, _tt_target, cmenv, meta  # noqa: F401  (fixtures)
from test_cm_meta import PAGE_A, metaenv  # noqa: F401  (fixture)
from test_tiktok import Client, _account, _org, _state, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)
from test_youtube import google  # noqa: F401  (fixture)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 64


async def _group(c, owner, name, *accounts, **extra):
    r = await c.as_(owner).post("/api/cm/groups", json={"name": name, "accounts": [
        {"platform": "tiktok", "account_id": a.id} for a in accounts], **extra})
    assert r.status_code == 200, r.text
    return r.json()


async def _share(c, owner, guest, group_id, role):
    """Partage accepté ; rend l'identifiant du tiroir du propriétaire vu par l'invité (-N)."""
    r = await c.as_(owner).post(f"/api/cm/groups/{group_id}/shares", json={"email": guest.email, "role": role})
    assert r.status_code == 200, r.text
    inv = next(i for i in (await c.as_(guest).get("/api/cm/invitations")).json() if i["group_id"] == group_id)
    r = await c.as_(guest).post(f"/api/cm/invitations/{inv['id']}/accept")
    assert r.status_code == 200, r.text
    return r.json()["org_id"]


async def _post(h, org_id, targets):
    data = mp4_bytes(8_000)
    r = await h.post("/api/cm/posts", json={"org_id": org_id, "title": "x", "file_name": "c.mp4",
                                            "video_size": len(data), "targets": targets})
    if r.status_code != 200:
        return r
    await _send(h, r.json()["post_id"], data)
    return await h.post(f"/api/cm/posts/{r.json()['post_id']}/submit")


def _ids(r):
    assert r.status_code == 200, r.text
    return sorted(a["id"] for a in r.json())


# --------------------------------------------------------------------------
# Tiroir partagé : droits
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_shared_drawer_rights(pg_session, cmenv, tiktok):
    owner = await _user(pg_session, "owner@t.dev")
    reader = await _user(pg_session, "reader@t.dev")
    poster = await _user(pg_session, "poster@t.dev")
    stranger = await _user(pg_session, "stranger@t.dev")
    a1 = await _account(pg_session, owner=owner, open_id="d1")
    a2 = await _account(pg_session, owner=owner, open_id="d2")
    a3 = await _account(pg_session, owner=owner, open_id="d3")          # dans aucun groupe
    await pg_session.commit()
    later = (utcnow() + timedelta(days=1)).isoformat() + "Z"
    async with Client(pg_session) as c:
        g1 = await _group(c, owner, "Partagé", a1)
        g2 = await _group(c, owner, "Privé", a2)
        drawer = await _share(c, owner, reader, g1["id"], "viewer")
        assert drawer == -owner.id
        assert await _share(c, owner, poster, g1["id"], "editor") == drawer

        # Ce que voit la personne en lecture seule : un seul tiroir partagé, ses comptes partagés seulement.
        sp = (await c.as_(reader).get("/api/cm/spaces")).json()
        assert [s["org_id"] for s in sp] == [None, drawer]
        assert (sp[1]["name"], sp[1]["owner"], sp[1]["cm_role"], sp[1]["accounts"], sp[1]["owner_name"]) == \
            ("Comptes de owner", False, "viewer", 1, "owner")
        assert sp[1]["group_ids"] == [g1["id"]] and sp[1]["storage"]["state"] != "missing"
        accs = (await c.as_(reader).get(f"/api/cm/accounts?org_id={drawer}")).json()
        assert [(a["id"], a["org_id"], a["role"], a["mine"], a["groups"]) for a in accs] == [(a1.id, drawer, "viewer", False, [g1["id"]])]
        assert _ids(await c.as_(reader).get("/api/cm/accounts?scope=all")) == [a1.id]
        assert [g["id"] for g in (await c.as_(reader).get(f"/api/cm/groups?org_id={drawer}")).json()] == [g1["id"]]
        caps = (await c.as_(reader).get("/api/cm/me/capabilities")).json()["accounts"]
        assert [(x["key"], x["role"], x["org_id"], x["mine"]) for x in caps] == [(f"tiktok:{a1.id}", "viewer", drawer, False)]

        # Aucun accès aux comptes hors des groupes partagés, ni aux autres groupes.
        for who in (reader, poster):
            h = c.as_(who)
            assert (await h.get(f"/api/tiktok/accounts/{a2.id}/creator-info")).status_code == 404
            assert (await h.get(f"/api/tiktok/accounts/{a3.id}/creator-info")).status_code == 404
            assert (await h.post(f"/api/cm/accounts/tiktok/{a2.id}/sync?org_id={drawer}")).status_code == 404
            assert (await h.get(f"/api/cm/accounts?scope=acc:tiktok:{a3.id}")).status_code == 404
            assert (await h.get(f"/api/cm/accounts?scope=group:{g2['id']}")).status_code == 404
            assert (await h.get(f"/api/cm/groups/{g2['id']}/avatar")).status_code == 404
            assert (await h.post(f"/api/cm/groups/{g2['id']}/shares", json={"email": "x@t.dev"})).status_code == 404
        r = await _post(c.as_(poster), drawer, [_tt_target(a2.id, scheduled_at=later)])
        assert r.status_code == 404                                       # compte hors de ses groupes : introuvable
        # Un id d'équipe ou de personne inventé, ou un tiroir sans partage : 404.
        for h in (c.as_(stranger),):
            assert (await h.get(f"/api/cm/accounts?org_id={drawer}")).status_code == 404
            assert (await h.get(f"/api/cm/groups?org_id={drawer}")).status_code == 404
            assert (await h.get(f"/api/cm/posts?org_id={drawer}")).status_code == 404
            assert (await h.get(f"/api/cm/accounts?scope=user:{owner.id}")).status_code == 404
            assert (await h.get(f"/api/tiktok/accounts/{a1.id}/creator-info")).status_code == 404
        assert (await c.as_(reader).get("/api/cm/accounts?org_id=-999999")).status_code == 404

        # Lecture seule : ne publie, ne modifie, ne partage rien.
        h = c.as_(reader)
        assert (await _post(h, drawer, [_tt_target(a1.id, scheduled_at=later)])).status_code == 403
        assert (await h.post(f"/api/cm/accounts/tiktok/{a1.id}/sync?org_id={drawer}")).status_code == 403
        assert (await h.post("/api/cm/groups", json={"org_id": drawer, "name": "Moi"})).status_code == 403
        assert (await h.patch(f"/api/cm/groups/{g1['id']}?org_id={drawer}", json={"name": "X"})).status_code == 403
        assert (await h.patch(f"/api/cm/groups/{g1['id']}?org_id={drawer}", json={"description": "x"})).status_code == 403
        assert (await h.delete(f"/api/cm/groups/{g1['id']}?org_id={drawer}")).status_code == 403
        assert (await h.post(f"/api/cm/groups/{g1['id']}/shares", json={"email": "x@t.dev"})).status_code == 403
        assert (await h.post(f"/api/cm/groups/{g1['id']}/invite-link", json={"role": "viewer"})).status_code == 403
        assert (await h.put(f"/api/cm/groups/{g1['id']}/avatar", content=PNG)).status_code == 403
        assert (await h.delete(f"/api/tiktok/accounts/{a1.id}")).status_code == 403
        assert (await h.post("/api/cm/sharing/give", json={"email": "x@t.dev", "accounts": [
            {"platform": "tiktok", "account_id": a1.id}]})).status_code == 403

        # Peut publier : publie sur le compte partagé, ne gère ni le tiroir, ni le groupe, ni le compte.
        h = c.as_(poster)
        r = await _post(h, drawer, [_tt_target(a1.id, scheduled_at=later)])
        assert r.status_code == 200, r.text
        post = r.json()
        assert post["org_id"] == drawer
        # La publication est rangée chez la propriétaire du compte (elle la voit dans son planning).
        assert [p["id"] for p in (await c.as_(owner).get("/api/cm/posts")).json()] == [post["id"]]
        assert (await c.as_(owner).get("/api/cm/posts")).json()[0]["org_id"] is None
        h = c.as_(poster)                    # (le client garde un seul cookie : on revient sur la personne qui publie)
        assert (await h.post("/api/cm/groups", json={"org_id": drawer, "name": "Moi"})).status_code == 403
        assert (await h.patch(f"/api/cm/groups/{g1['id']}?org_id={drawer}", json={"name": "X"})).status_code == 403
        assert (await h.delete(f"/api/cm/groups/{g1['id']}?org_id={drawer}")).status_code == 403
        assert (await h.post(f"/api/cm/groups/{g1['id']}/shares", json={"email": "x@t.dev"})).status_code == 403
        assert (await h.post("/api/cm/shares", json={"org_id": drawer, "email": "x@t.dev", "all": True})).status_code == 403
        assert (await h.post("/api/cm/people/remove", json={"org_id": drawer, "email": "reader@t.dev"})).status_code == 403
        assert (await h.delete(f"/api/tiktok/accounts/{a1.id}")).status_code == 403
        r = await h.post(f"/api/cm/accounts/tiktok/{a1.id}/transfer", json={"org_id": drawer, "to_email": "x@t.dev"})
        assert r.status_code == 403
        assert (await h.post("/api/tiktok/oauth/start", json={"org_id": drawer, "app": "cm", "group_id": g1["id"]})).status_code == 403
        # Ses droits suivent le partage : retiré, plus rien (404).
        share = next(s for s in (await c.as_(owner).get(f"/api/cm/groups/{g1['id']}/shares")).json() if s["email"] == "poster@t.dev")
        assert (await c.as_(owner).delete(f"/api/cm/groups/{g1['id']}/shares/{share['id']}")).status_code == 200
        h = c.as_(poster)
        assert (await h.get(f"/api/cm/accounts?org_id={drawer}")).status_code == 404
        assert (await h.get(f"/api/cm/posts/{post['id']}")).status_code == 404
        assert [s["org_id"] for s in (await h.get("/api/cm/spaces")).json()] == [None]
    # Rien n'a été écrit pour une équipe.
    assert (await pg_session.execute(select(func.count()).select_from(Organization))).scalar() == 0
    assert (await pg_session.execute(select(func.count()).select_from(Membership))).scalar() == 0


# --------------------------------------------------------------------------
# Identifiants de tiroir
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drawer_ids_and_team_translation(pg_session, cmenv, tiktok):
    owner = await _user(pg_session, "owner@t.dev")
    guest = await _user(pg_session, "guest@t.dev")
    member = await _user(pg_session, "member@t.dev")
    # Équipe vide côté cm (ex. équipe 3 après la migration) : son id désigne le tiroir de sa propriétaire.
    empty_team = await _org(pg_session, owner, (member, "member"))
    # Équipe où une ligne propre à cm serait restée : plus de chemin d'équipe, son id est traduit comme les autres.
    old_team = await _org(pg_session, guest, (member, "member"))
    t1 = await _account(pg_session, org=old_team, by=guest, open_id="team-1")
    pg_session.add(CmGroup(organization_id=old_team.id, name="Équipe", color="blue"))
    # Équipe de l'Espace client chapote.fr (seulement du TikTok) : hors de cm, jamais un espace dans cm.
    chapote_team = await _org(pg_session, guest, (member, "member"))
    await _account(pg_session, org=chapote_team, by=guest, open_id="chapote-1")
    a1 = await _account(pg_session, owner=owner, open_id="o1")
    a2 = await _account(pg_session, owner=owner, open_id="o2")
    await pg_session.commit()
    async with Client(pg_session) as c:
        g1 = await _group(c, owner, "Partagé", a1)
        drawer = await _share(c, owner, guest, g1["id"], "editor")
        # Propriétaire : null, -<moi> et l'id de son équipe vide désignent le même tiroir.
        mine = _ids(await c.as_(owner).get("/api/cm/accounts"))
        assert mine == [a1.id, a2.id]
        assert _ids(await c.as_(owner).get(f"/api/cm/accounts?org_id={-owner.id}")) == mine
        assert _ids(await c.as_(owner).get(f"/api/cm/accounts?org_id={empty_team.id}")) == mine
        assert {a["org_id"] for a in (await c.as_(owner).get(f"/api/cm/accounts?org_id={empty_team.id}")).json()} == {None}
        # Invitée : l'id de l'équipe vide est traduit en -<propriétaire>, restreint à ses groupes partagés.
        assert _ids(await c.as_(guest).get(f"/api/cm/accounts?org_id={empty_team.id}")) == [a1.id]
        out = (await c.as_(guest).get(f"/api/cm/accounts?org_id={empty_team.id}")).json()
        assert out[0]["org_id"] == drawer == -owner.id
        assert _ids(await c.as_(guest).get(f"/api/cm/accounts?scope=org:{empty_team.id}")) == [a1.id]
        assert _ids(await c.as_(guest).get(f"/api/cm/accounts?scope=user:{owner.id}")) == [a1.id]
        assert _ids(await c.as_(guest).get(f"/api/cm/accounts?scope={drawer}")) == [a1.id]
        assert _ids(await c.as_(guest).get(f"/api/cm/accounts?scope=group:{g1['id']}")) == [a1.id]
        assert _ids(await c.as_(guest).get(f"/api/cm/accounts?scope=user:{owner.id}/group:{g1['id']}")) == [a1.id]
        # Membre chapote.fr de l'équipe vide, sans partage cm : rien (cm ne lit plus les Memberships).
        assert (await c.as_(member).get(f"/api/cm/accounts?org_id={empty_team.id}")).status_code == 404
        # Équipe avec une ligne propre à cm : son id désigne le tiroir de sa propriétaire, jamais l'équipe (ses membres
        # n'y voient rien sans partage, ni ses comptes rangés dans l'équipe).
        assert (await c.as_(member).get(f"/api/cm/accounts?org_id={old_team.id}")).status_code == 404
        assert (await c.as_(member).get(f"/api/cm/accounts?scope=org:{old_team.id}")).status_code == 404
        sp = {s["org_id"]: s for s in (await c.as_(member).get("/api/cm/spaces")).json()}
        assert set(sp) == {None}
        assert (await c.as_(owner).get(f"/api/cm/accounts?org_id={old_team.id}")).status_code == 404
        r = await c.as_(guest).get(f"/api/cm/accounts?org_id={old_team.id}")
        assert _ids(r) == [] and t1.id not in _ids(await c.as_(guest).get("/api/cm/accounts?scope=all"))
        # Vue « Tous » de l'invitée : son tiroir + le tiroir partagé.
        assert _ids(await c.as_(guest).get("/api/cm/accounts?scope=all")) == [a1.id]
        sp = {s["org_id"]: s for s in (await c.as_(guest).get("/api/cm/spaces")).json()}
        assert set(sp) == {None, drawer} and sp[drawer]["owner"] is False
        # Groupes, publications, partages : toujours l'identifiant relatif à la personne qui lit.
        assert [g["org_id"] for g in (await c.as_(guest).get(f"/api/cm/groups?org_id={drawer}")).json()] == [drawer]
        assert [g["org_id"] for g in (await c.as_(owner).get("/api/cm/groups")).json()] == [None]
        mine_shared = (await c.as_(guest).get("/api/cm/sharing/shared-with-me")).json()
        assert [(x["org_id"], x["org_name"], x["owner"]) for x in mine_shared] == [(drawer, "Comptes de owner", "owner")]
        ppl = (await c.as_(owner).get("/api/cm/sharing/people")).json()
        assert [(p["email"], [g["org_id"] for g in p["groups"]]) for p in ppl] == [("guest@t.dev", [None])]
        # Quitter le tiroir partagé, par -N ou par l'id d'équipe traduit.
        assert (await c.as_(owner).post("/api/cm/sharing/leave", json={"org_id": empty_team.id})).status_code == 400
        assert (await c.as_(guest).post("/api/cm/sharing/leave", json={"org_id": empty_team.id, "group_id": g1["id"]})).status_code == 200
        assert (await c.as_(guest).get(f"/api/cm/accounts?org_id={drawer}")).status_code == 404
        assert (await c.as_(guest).post("/api/cm/sharing/leave", json={"org_id": drawer})).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_migrated_team_drawer_on_chapote_and_cm(pg_session, cmenv, tiktok, google):
    """Équipe migrée (cm_migrated_teams, migration du 01/12/2026) : son org_id désigne pour toujours le tiroir de la
    personne qui a reçu ses données, même après un transfer-owner sur chapote.fr, pour cm comme pour les modules
    TikTok / YouTube de l'Espace client chapote.fr (`teams=True`, _team_drawer) ; le nouveau propriétaire de
    l'équipe n'y gagne rien."""
    from src.models.cm import CmMigratedTeam
    from src.models.tiktok import TikTokPost
    from src.models.youtube import YouTubePost
    from src.services import cm_access
    from test_tiktok import _shared_group
    from test_youtube import _account as _yt
    db = pg_session
    owner = await _user(db, "owner@t.dev")
    member = await _user(db, "member@t.dev")
    lonely = await _user(db, "lonely@t.dev")
    stranger = await _user(db, "stranger@t.dev")
    team = await _org(db, owner, (member, "member"), (lonely, "member"))
    # Données de l'équipe déjà rangées dans le tiroir du propriétaire ; le membre voit le groupe partagé en lecture seule.
    t1 = await _account(db, owner=owner, open_id="cm-1")
    t2 = await _account(db, owner=owner, open_id="cm-2")
    y1 = await _yt(db, owner=owner, channel_id="UC-1")
    y2 = await _yt(db, owner=owner, channel_id="UC-2")
    m1 = await _account(db, owner=member, open_id="member-own")          # le tiroir du membre, à lui
    g = await _shared_group(db, owner, member, t1, y1, role="viewer", name="G")
    posts = [TikTokPost(owner_user_id=owner.id, tiktok_account_id=a.id, mode="direct", video_size=1,
                        status="PUBLISH_COMPLETE") for a in (t1, t2)]
    yposts = [YouTubePost(owner_user_id=owner.id, youtube_account_id=y.id, title="Short", privacy_status="public",
                          video_size=1, status="PUBLISHED") for y in (y1, y2)]
    db.add_all(posts + yposts + [CmMigratedTeam(organization_id=team.id, owner_user_id=owner.id)])
    await db.commit()
    assert await cm_access.migrated_owner(db, team.id) == owner.id
    async with Client(db) as c:
        # Espace client chapote.fr, équipe migrée : le tiroir du propriétaire, chaque membre par ses groupes.
        h = c.as_(owner)
        assert sorted(_ids(await h.get(f"/api/tiktok/accounts?org_id={team.id}"))) == sorted([t1.id, t2.id])
        assert sorted(_ids(await h.get(f"/api/tiktok/posts?org_id={team.id}"))) == sorted(p.id for p in posts)
        assert sorted(_ids(await h.get(f"/api/youtube/accounts?org_id={team.id}"))) == sorted([y1.id, y2.id])
        h = c.as_(member)
        assert _ids(await h.get(f"/api/tiktok/accounts?org_id={team.id}")) == [t1.id]
        assert _ids(await h.get(f"/api/tiktok/posts?org_id={team.id}")) == [posts[0].id]
        assert (await h.get(f"/api/tiktok/posts/{posts[1].id}")).status_code == 404
        assert (await h.post("/api/tiktok/oauth/start", json={"org_id": team.id})).status_code == 403
        assert _ids(await h.get(f"/api/youtube/accounts?org_id={team.id}")) == [y1.id]
        assert _ids(await h.get(f"/api/youtube/posts?org_id={team.id}")) == [yposts[0].id]
        assert (await h.get(f"/api/youtube/posts/{yposts[1].id}")).status_code == 404
        assert (await h.post("/api/youtube/oauth/start", json={"org_id": team.id})).status_code == 403
        # Membre de l'équipe sans aucun groupe : une liste vide ; qui n'est pas membre : 404.
        for path in ("tiktok", "youtube"):
            r = await c.as_(lonely).get(f"/api/{path}/accounts?org_id={team.id}")
            assert r.status_code == 200 and r.json() == [], r.text
            assert (await c.as_(lonely).post(f"/api/{path}/oauth/start", json={"org_id": team.id})).status_code == 403
            assert (await c.as_(stranger).get(f"/api/{path}/accounts?org_id={team.id}")).status_code == 404
            assert (await c.as_(stranger).post(f"/api/{path}/oauth/start", json={"org_id": team.id})).status_code == 404

        # Connexion depuis la page TikTok de chapote.fr, équipe migrée sélectionnée : dans le tiroir du propriétaire.
        h = c.as_(owner)
        r = await h.post("/api/tiktok/oauth/start", json={"org_id": team.id})
        assert r.status_code == 200, r.text
        state = parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0]
        assert _claims(r)["org"] is None and _claims(r)["app"] == "chapote"
        r = await h.post("/api/tiktok/oauth/exchange", json={"code": "c0de", "state": state})
        assert r.status_code == 200, r.text
        assert r.json()["org_id"] is None
    new = (await db.execute(select(TikTokAccount).where(TikTokAccount.open_id == "oid-1"))).scalar_one()
    assert (new.organization_id, new.owner_user_id) == (None, owner.id)

    # Changement de propriétaire de l'équipe fait ensuite sur chapote.fr (transfer-owner) : les comptes restent chez
    # le propriétaire d'origine (cm_migrated_teams passe avant organizations.owner_user_id).
    team.owner_user_id = member.id
    await db.commit()
    assert await cm_access.org_drawer_owner(db, team.id) == owner.id
    async with Client(db) as c:
        h = c.as_(owner)
        mine = (await h.get(f"/api/cm/accounts?org_id={team.id}")).json()
        assert sorted(a["id"] for a in mine) == sorted([t1.id, t2.id, new.id, y1.id, y2.id])
        assert {a["org_id"] for a in mine} == {None}
        assert len((await h.get(f"/api/cm/accounts?scope=org:{team.id}")).json()) == 5
        assert sorted(_ids(await h.get(f"/api/tiktok/accounts?org_id={team.id}"))) == sorted([t1.id, t2.id, new.id])
        # Le nouveau propriétaire de l'équipe : toujours son seul groupe partagé, en Lecture seule (pas son tiroir à lui).
        h = c.as_(member)
        out = (await h.get(f"/api/cm/accounts?org_id={team.id}")).json()
        assert sorted((a["id"], a["org_id"], a["role"]) for a in out) == \
            sorted([(t1.id, -owner.id, "viewer"), (y1.id, -owner.id, "viewer")])
        assert m1.id not in [a["id"] for a in out]
        assert sorted(a["id"] for a in (await h.get(f"/api/cm/accounts?scope=org:{team.id}")).json()) == sorted([t1.id, y1.id])
        assert _ids(await h.get(f"/api/tiktok/accounts?org_id={team.id}")) == [t1.id]
        assert (await h.get(f"/api/tiktok/posts/{posts[1].id}")).status_code == 404
        assert (await h.post("/api/tiktok/oauth/start", json={"org_id": team.id})).status_code == 403
        assert (await h.post(f"/api/cm/groups/{g.id}/shares", json={"email": "x@t.dev", "role": "viewer"})).status_code in (403, 404)
        # Quitter par l'id d'équipe : le partage du propriétaire d'origine.
        assert (await c.as_(owner).post("/api/cm/sharing/leave", json={"org_id": team.id})).status_code == 400
        h = c.as_(member)
        assert (await h.post("/api/cm/sharing/leave", json={"org_id": team.id, "group_id": g.id})).status_code == 200
        assert (await h.get(f"/api/cm/accounts?org_id={team.id}")).status_code == 404
        r = await h.get(f"/api/tiktok/accounts?org_id={team.id}")
        assert r.status_code == 200 and r.json() == []      # toujours membre de l'équipe, plus aucun groupe


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_give_access_refuses_chapote_team_account(pg_session, cmenv, tiktok):
    """« Donner accès » sur un compte d'une équipe de l'Espace client chapote.fr (pas un tiroir) : 404, aucun groupe
    ni partage créé, même pour un administrateur de l'équipe."""
    from src.models.cm import CmGroupShare
    db = pg_session
    admin = await _user(db, "admin@t.dev")
    team = await _org(db, admin)
    t = await _account(db, org=team, by=admin, open_id="shop-1")
    await db.commit()
    async with Client(db) as c:
        r = await c.as_(admin).post("/api/cm/sharing/give", json={"email": "x@t.dev", "accounts": [
            {"platform": "tiktok", "account_id": t.id}]})
        assert r.status_code == 404, r.text
    assert (await db.execute(select(func.count()).select_from(CmGroup))).scalar() == 0
    assert (await db.execute(select(func.count()).select_from(CmGroupShare))).scalar() == 0
    assert (await db.execute(select(func.count()).select_from(CmGroupAccount))).scalar() == 0


# --------------------------------------------------------------------------
# Partager sans équipe
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sharing_creates_no_team(pg_session, cmenv, tiktok):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    x = await _user(pg_session, "x@t.dev")
    a1 = await _account(pg_session, owner=a, open_id="s1")
    a2 = await _account(pg_session, owner=a, open_id="s2")
    await pg_session.commit()

    async def no_team():
        assert (await pg_session.execute(select(func.count()).select_from(Organization))).scalar() == 0
        assert (await pg_session.execute(select(func.count()).select_from(Membership))).scalar() == 0
        await pg_session.refresh(a1)
        await pg_session.refresh(a2)
        assert (a1.organization_id, a1.owner_user_id, a2.organization_id, a2.owner_user_id) == (None, a.id, None, a.id)

    async with Client(pg_session) as c:
        g = await _group(c, a, "Groupe", a1)
        # Partage par e-mail, puis acceptation.
        r = await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares", json={"email": "b@t.dev", "role": "editor"})
        assert r.status_code == 200 and r.json()["status"] == "pending"
        await no_team()
        inv = (await c.as_(b).get("/api/cm/invitations")).json()
        assert [(i["org_id"], i["owner"]) for i in inv] == [(-a.id, "a")]
        r = await c.as_(b).post(f"/api/cm/invitations/{inv[0]['id']}/accept")
        assert r.status_code == 200 and r.json()["org_id"] == -a.id
        await no_team()
        s = (await pg_session.execute(select(CmGroupShare))).scalar_one()
        assert (s.status, s.user_id) == ("accepted", b.id)
        # Lien d'invitation.
        link = (await c.as_(a).post(f"/api/cm/groups/{g['id']}/invite-link", json={"role": "viewer"})).json()
        r = await c.as_(x).post(f"/api/cm/invite-links/{link['token']}/accept")
        assert r.status_code == 200 and r.json()["org_id"] == -a.id
        assert _ids(await c.as_(x).get(f"/api/cm/accounts?org_id={-a.id}")) == [a1.id]
        await no_team()
        # « Donner accès » et ancienne route d'un compte seul : un groupe visible de mon tiroir, créé ou réutilisé.
        # Un seul compte coché, sans nom : le groupe prend le nom du compte (règle des groupes), réutilisé ensuite.
        r = await c.as_(a).post("/api/cm/sharing/give", json={"email": "c@t.dev", "accounts": [
            {"platform": "tiktok", "account_id": a2.id}]})
        assert r.status_code == 200 and r.json()["org_id"] is None
        assert r.json()["group"]["name"] == a2.display_name
        again = await c.as_(a).post("/api/cm/sharing/give", json={"email": "c@t.dev", "accounts": [
            {"platform": "tiktok", "account_id": a2.id}]})
        assert again.json()["group"]["id"] == r.json()["group"]["id"]
        # Ancienne route d'un compte seul : groupe visible « Accès de <e-mail> », créé puis réutilisé.
        r2 = await c.as_(a).post("/api/cm/shares", json={"email": "c@t.dev", "platform": "tiktok", "account_id": a1.id})
        assert r2.status_code == 200 and r2.json()["org_id"] is None
        r3 = await c.as_(a).post("/api/cm/shares", json={"email": "c@t.dev", "platform": "tiktok", "account_id": a2.id})
        assert r3.json()["group_id"] == r2.json()["group_id"] != r.json()["group"]["id"]
        groups = {gr["name"]: gr for gr in (await c.as_(a).get("/api/cm/groups")).json()}
        acc_group = groups["Accès de c@t.dev"]
        assert acc_group["mine"] is True and acc_group["can_rename"] is True
        assert sorted(x["id"] for x in acc_group["accounts"]) == sorted([a1.id, a2.id])
        assert [x["id"] for x in groups[a2.display_name]["accounts"]] == [a2.id]
        await no_team()
        # Retirer une personne partout : seulement ses partages.
        assert (await c.as_(a).delete("/api/cm/sharing/people/b@t.dev")).status_code == 200
        assert (await c.as_(b).get(f"/api/cm/accounts?org_id={-a.id}")).status_code == 404
        await no_team()


# --------------------------------------------------------------------------
# Groupes : photo et description
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_group_photo_and_description(pg_session, cmenv, tiktok):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    stranger = await _user(pg_session, "z@t.dev")
    a1 = await _account(pg_session, owner=a, open_id="p1", display_name="Ghost Hands", avatar_url="https://p16.tiktok/gh.jpg")
    a2 = await _account(pg_session, owner=a, open_id="p2", display_name="Kiwi", avatar_url="https://p16.tiktok/kiwi.jpg")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(a)
        # Créé depuis un seul compte, sans nom : le nom du compte. Jamais de copie de sa photo (adresse signée qui
        # expire) : les interfaces montrent la photo ACTUELLE du premier compte.
        g = await _group(c, a, None, a1)
        assert (g["name"], g["avatar_url"], g["description"], g["mine"], g["org_id"]) == \
            ("Ghost Hands", None, None, True, None)
        assert (await h.post("/api/cm/groups", json={"accounts": []})).status_code == 400      # sans nom ni compte
        # Groupe vide, puis un premier compte ajouté : toujours pas de photo gardée.
        empty = await _group(c, a, "Vide")
        assert empty["avatar_url"] is None
        r = await h.post("/api/cm/groups/add-accounts", json={"group_id": empty["id"], "accounts": [
            {"platform": "tiktok", "account_id": a2.id}]})
        assert r.status_code == 200 and r.json()["group"]["avatar_url"] is None
        # Photo par adresse : refusée, quelle qu'elle soit (même celle d'un compte du groupe) ; une adresse quelconque
        # serait chargée par chaque invité (son serveur verrait leur IP).
        for url in ("https://cdn.test/logo.png", "https://p16.tiktok/kiwi.jpg", "http://cdn.test/a.png",
                    "javascript:alert(1)"):
            r = await h.patch(f"/api/cm/groups/{g['id']}", json={"avatar_url": url})
            assert r.status_code == 400, url
        r = await h.patch(f"/api/cm/groups/{g['id']}", json={"description": "  Les mains fantômes  ",
                                                             "accounts": [{"platform": "tiktok", "account_id": a1.id},
                                                                          {"platform": "tiktok", "account_id": a2.id}]})
        assert r.status_code == 200, r.text
        assert (r.json()["description"], r.json()["avatar_url"]) == ("Les mains fantômes", None)
        assert (await h.patch(f"/api/cm/groups/{g['id']}", json={"description": "x" * 501})).status_code == 422
        r = await h.patch(f"/api/cm/groups/{g['id']}", json={"avatar_url": None, "description": "",
                                                             "accounts": [{"platform": "tiktok", "account_id": a1.id}]})
        assert (r.json()["avatar_url"], r.json()["description"]) == (None, None)
        # À la création aussi : aucune adresse.
        for url in ("https://cdn.test/logo.png", "https://p16.tiktok/kiwi.jpg"):
            r = await h.post("/api/cm/groups", json={"name": "Autre", "avatar_url": url,
                                                     "accounts": [{"platform": "tiktok", "account_id": a2.id}]})
            assert r.status_code == 400, url
        # Image envoyée : PNG / JPEG / WebP de 2 Mo au plus, servie avec le même contrôle d'accès que le groupe.
        assert (await h.put(f"/api/cm/groups/{g['id']}/avatar", content=b"GIF89a" + b"\x00" * 10)).status_code == 400
        assert (await h.put(f"/api/cm/groups/{g['id']}/avatar", content=PNG + b"\x00" * (2 * 1024 * 1024))).status_code == 400
        assert (await h.get(f"/api/cm/groups/{g['id']}/avatar")).status_code == 404               # pas encore envoyée
        r = await h.put(f"/api/cm/groups/{g['id']}/avatar", content=WEBP)
        assert r.status_code == 200, r.text
        r = await h.put(f"/api/cm/groups/{g['id']}/avatar", content=PNG)
        url = r.json()["avatar_url"]
        assert url.startswith(f"/api/cm/groups/{g['id']}/avatar?v=")
        got = await h.get(url)
        assert got.status_code == 200 and got.content == PNG and got.headers["content-type"] == "image/png"
        # Renvoyer la même adresse ne change rien ; null efface le fichier.
        assert (await h.patch(f"/api/cm/groups/{g['id']}", json={"avatar_url": url})).json()["avatar_url"] == url
        await _share(c, a, b, g["id"], "admin")
        assert (await c.as_(a).get(url)).status_code == 200
        assert (await c.as_(b).get(url)).status_code == 200                                         # membre du groupe
        assert (await c.as_(stranger).get(url)).status_code == 404                                  # personne d'autre
        assert (await c.as_(b).get(f"/api/cm/groups/{empty['id']}/avatar")).status_code == 404       # groupe non partagé
        # Un admin du groupe (pas son créateur) ne change ni la photo ni la description.
        assert (await c.as_(b).put(f"/api/cm/groups/{g['id']}/avatar", content=PNG)).status_code == 403
        r = await c.as_(b).patch(f"/api/cm/groups/{g['id']}?org_id={-a.id}", json={"description": "x"})
        assert r.status_code == 403
        shared = (await c.as_(b).get(f"/api/cm/groups?org_id={-a.id}")).json()[0]
        assert (shared["avatar_url"], shared["mine"], shared["owner_name"], shared["can_rename"]) == (url, False, "a", False)
        # Une personne invitée (invitation en attente à son adresse) voit la photo envoyée ; après un refus, non.
        h = c.as_(a)
        assert (await h.post(f"/api/cm/groups/{g['id']}/shares", json={"email": stranger.email, "role": "viewer"})).status_code == 200
        inv = next(i for i in (await c.as_(stranger).get("/api/cm/invitations")).json() if i["group_id"] == g["id"])
        assert (inv["group_avatar_url"], inv["group_description"]) == (url, None)
        assert (await c.as_(stranger).get(url)).status_code == 200
        assert (await c.as_(stranger).post(f"/api/cm/invitations/{inv['id']}/decline")).status_code == 200
        assert (await c.as_(stranger).get(url)).status_code == 404
        # Lien d'invitation : l'aperçu donne la photo avec le jeton du lien, lisible par qui a le lien.
        other = await _user(pg_session, "lien@t.dev")
        h = c.as_(a)
        r = await h.post(f"/api/cm/groups/{g['id']}/invite-link", json={"role": "viewer"})
        assert r.status_code == 200, r.text
        token = r.json()["token"]
        prev = (await c.as_(other).get(f"/api/cm/invite-links/{token}")).json()
        assert prev["group_avatar_url"].startswith(url + "&t=")
        assert (await c.as_(other).get(prev["group_avatar_url"])).status_code == 200
        assert (await c.as_(other).get(url)).status_code == 404                                     # sans le jeton
        assert (await c.as_(other).get(url + "&t=faux")).status_code == 404
        assert (await c.as_(other).get(f"/api/cm/groups/{empty['id']}/avatar?t={token}")).status_code == 404  # autre groupe
        h = c.as_(a)
        r = await h.patch(f"/api/cm/groups/{g['id']}", json={"avatar_url": None})
        assert r.json()["avatar_url"] is None
        assert (await h.get(f"/api/cm/groups/{g['id']}/avatar")).status_code == 404
        # Supprimer le groupe efface l'image.
        await h.put(f"/api/cm/groups/{g['id']}/avatar", content=PNG)
        assert (await h.delete(f"/api/cm/groups/{g['id']}")).status_code == 200
        assert (await pg_session.execute(select(CmGroup).where(CmGroup.id == g["id"]))).first() is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_group_description_in_sharing_outputs(pg_session, cmenv, tiktok):
    """La description d'un groupe suit partout où il est montré à quelqu'un : invitation, aperçu d'un lien,
    « Partagé avec moi », personnes de Partage."""
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    x = await _user(pg_session, "x@t.dev")
    a1 = await _account(pg_session, owner=a, open_id="desc-1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        g = await _group(c, a, "Clients", a1, description="Les comptes des clients")
        assert g["description"] == "Les comptes des clients"
        assert (await c.as_(a).post(f"/api/cm/groups/{g['id']}/shares", json={"email": b.email, "role": "viewer"})).status_code == 200
        inv = next(i for i in (await c.as_(b).get("/api/cm/invitations")).json() if i["group_id"] == g["id"])
        assert inv["group_description"] == "Les comptes des clients"
        token = (await c.as_(a).post(f"/api/cm/groups/{g['id']}/invite-link", json={"role": "viewer"})).json()["token"]
        assert (await c.as_(x).get(f"/api/cm/invite-links/{token}")).json()["group_description"] == "Les comptes des clients"
        assert (await c.as_(b).post(f"/api/cm/invitations/{inv['id']}/accept")).status_code == 200
        mine = (await c.as_(b).get("/api/cm/sharing/shared-with-me")).json()
        assert [gr["group_description"] for gr in mine[0]["groups"]] == ["Les comptes des clients"]
        ppl = (await c.as_(a).get("/api/cm/sharing/people")).json()
        assert [gr["group_description"] for p in ppl for gr in p["groups"]] == ["Les comptes des clients"]


# --------------------------------------------------------------------------
# Connexion d'un compte dans le groupe d'une autre personne
# --------------------------------------------------------------------------

def _claims(r) -> dict:
    assert r.status_code == 200, r.text
    return jwt.decode(parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0], options={"verify_signature": False})


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_connect_in_someone_elses_group(pg_session, cmenv, tiktok, google, meta, metaenv):
    owner = await _user(pg_session, "owner@t.dev")
    admin = await _user(pg_session, "admin@t.dev")
    viewer = await _user(pg_session, "viewer@t.dev")
    a1 = await _account(pg_session, owner=owner, open_id="g1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        g = await _group(c, owner, "Clients", a1)
        drawer = await _share(c, owner, admin, g["id"], "admin")
        await _share(c, owner, viewer, g["id"], "viewer")
        h = c.as_(admin)

        # TikTok : le lien vise le tiroir de la propriétaire du groupe ; le compte y entre, connecté par l'admin.
        claims = _claims(await h.post("/api/tiktok/oauth/start", json={"app": "cm", "group_id": g["id"]}))
        assert (claims["org"], claims["grp"]) == (drawer, g["id"])
        tiktok.open_id = "admin-tiktok"
        r = await h.post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(admin.id, drawer, app="cm", grp=g["id"])})
        assert r.status_code == 200, r.text
        assert r.json()["org_id"] == drawer
        tt = (await pg_session.execute(select(TikTokAccount).where(TikTokAccount.open_id == "admin-tiktok"))).scalar_one()
        assert (tt.organization_id, tt.owner_user_id, tt.connected_by_user_id) == (None, owner.id, admin.id)

        # YouTube.
        claims = _claims(await h.post("/api/youtube/oauth/start", json={"app": "cm", "group_id": g["id"]}))
        assert (claims["org"], claims["grp"]) == (drawer, g["id"])
        r = await h.post("/api/youtube/oauth/exchange", json={"code": "ok", "state": parse_qs(urlparse(
            (await h.post("/api/youtube/oauth/start", json={"app": "cm", "group_id": g["id"]})).json()["authorize_url"]).query)["state"][0]})
        assert r.status_code == 200, r.text
        yt = (await pg_session.execute(select(YouTubeAccount))).scalar_one()
        assert (yt.organization_id, yt.owner_user_id, yt.connected_by_user_id) == (None, owner.id, admin.id)

        # Instagram.
        claims = _claims(await h.post("/api/cm/instagram/oauth/start", json={"group_id": g["id"]}))
        assert (claims["org"], claims["grp"]) == (drawer, g["id"])
        state = parse_qs(urlparse((await h.post("/api/cm/instagram/oauth/start", json={"group_id": g["id"]})).json()["authorize_url"]).query)["state"][0]
        r = await h.post("/api/cm/instagram/oauth/exchange", json={"code": "AQ123", "state": state})
        assert r.status_code == 200, r.text
        assert r.json()["org_id"] == drawer
        ig = (await pg_session.execute(select(InstagramAccount))).scalar_one()
        assert (ig.organization_id, ig.owner_user_id, ig.connected_by_user_id) == (None, owner.id, admin.id)

        # Threads.
        state = parse_qs(urlparse((await h.post("/api/cm/threads/oauth/start", json={"group_id": g["id"]})).json()["authorize_url"]).query)["state"][0]
        assert jwt.decode(state, options={"verify_signature": False})["org"] == drawer
        r = await h.post("/api/cm/threads/oauth/exchange", json={"code": "AQ1", "state": state})
        assert r.status_code == 200, r.text
        assert r.json()["org_id"] == drawer
        th = (await pg_session.execute(select(ThreadsAccount))).scalar_one()
        assert (th.organization_id, th.owner_user_id, th.connected_by_user_id) == (None, owner.id, admin.id)

        # Facebook (choix des Pages).
        q = parse_qs(urlparse((await h.post("/api/cm/facebook/oauth/start", json={"group_id": g["id"]})).json()["authorize_url"]).query)
        out = (await h.post("/api/cm/facebook/oauth/exchange", json={"code": "FB1", "state": q["state"][0]})).json()
        r = await h.post("/api/cm/facebook/pages/connect", json={"selection": out["selection"], "page_ids": [PAGE_A]})
        assert r.status_code == 200, r.text
        assert r.json()["org_id"] == drawer
        fb = (await pg_session.execute(select(FacebookPage))).scalar_one()
        assert (fb.organization_id, fb.owner_user_id, fb.connected_by_user_id) == (None, owner.id, admin.id)

        # Tous dans le groupe, chez la propriétaire ; l'admin du groupe les voit, la propriétaire aussi.
        group = next(x for x in (await c.as_(owner).get("/api/cm/groups")).json() if x["id"] == g["id"])
        assert {(m["platform"], m["id"]) for m in group["accounts"]} == {
            ("tiktok", a1.id), ("tiktok", tt.id), ("youtube", yt.id), ("instagram", ig.id), ("threads", th.id), ("facebook", fb.id)}
        mine = {(a["platform"], a["id"]): a for a in (await c.as_(owner).get("/api/cm/accounts")).json()}
        assert len(mine) == 6 and all(a["org_id"] is None and a["mine"] for a in mine.values())
        h = c.as_(admin)
        seen = {(a["platform"], a["id"]): a for a in (await h.get(f"/api/cm/accounts?org_id={drawer}")).json()}
        assert set(seen) == set(mine) and all(a["org_id"] == drawer and not a["mine"] for a in seen.values())
        # Le compte est à la propriétaire du groupe, même pour l'admin qui l'a connecté : lui ne le déconnecte pas, ne le
        # transfère pas (ni chez lui, ni à quelqu'un d'autre) et ne change pas ses réglages ; elle, oui.
        assert seen[("tiktok", tt.id)]["can_manage"] is False and seen[("tiktok", a1.id)]["can_manage"] is False
        assert mine[("tiktok", tt.id)]["can_manage"] is True
        for body in ({"org_id": drawer, "to_perso": True}, {"org_id": drawer, "to_email": "ailleurs@t.dev"}):
            r = await h.post(f"/api/cm/accounts/tiktok/{tt.id}/transfer", json=body)
            assert r.status_code == 403, (body, r.text)
        assert (await h.delete(f"/api/tiktok/accounts/{tt.id}")).status_code == 403
        assert (await h.patch(f"/api/cm/accounts/youtube/{yt.id}?org_id={drawer}", json={"public_domain_only": True})).status_code == 403
        await pg_session.refresh(tt)
        assert (tt.owner_user_id, tt.revoked_at) == (owner.id, None)
        assert (await pg_session.execute(select(func.count()).select_from(CmGroup).join(
            CmGroupAccount, CmGroupAccount.group_id == CmGroup.id).where(
            CmGroupAccount.platform == "tiktok", CmGroupAccount.account_id == tt.id))).scalar() == 1

        # Lecture seule : ne connecte rien dans le groupe ; sans groupe, la connexion va dans SON tiroir.
        hv = c.as_(viewer)
        assert (await hv.post("/api/tiktok/oauth/start", json={"app": "cm", "group_id": g["id"]})).status_code == 403
        assert (await hv.post("/api/cm/instagram/oauth/start", json={"group_id": g["id"]})).status_code == 403
        assert (await hv.post("/api/cm/threads/oauth/start", json={"group_id": g["id"]})).status_code == 403
        r = await hv.post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(viewer.id, drawer, app="cm", grp=g["id"])})
        assert r.status_code == 403
        claims = _claims(await hv.post("/api/tiktok/oauth/start", json={"app": "cm", "org_id": drawer}))
        assert claims["org"] is None and claims["grp"] is None
        tiktok.open_id = "viewer-own"
        r = await hv.post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(viewer.id, None, app="cm")})
        assert r.status_code == 200 and r.json()["org_id"] is None
        own = (await pg_session.execute(select(TikTokAccount).where(TikTokAccount.open_id == "viewer-own"))).scalar_one()
        assert (own.organization_id, own.owner_user_id) == (None, viewer.id)


# --------------------------------------------------------------------------
# Rôle par compte dans un tiroir partagé (relecture du 01/12) : « Lecture seule » sur un groupe et « Peut publier » sur
# un autre ne donnent jamais le droit d'écrire sur les comptes du premier, ni de voir ceux d'aucun groupe.
# --------------------------------------------------------------------------

async def _two_groups(db, c, owner, guest):
    """a1 dans un groupe partagé en Lecture seule, a2 dans un groupe partagé en « Peut publier », a3 dans aucun."""
    a1 = await _account(db, owner=owner, open_id="r1")
    a2 = await _account(db, owner=owner, open_id="r2")
    a3 = await _account(db, owner=owner, open_id="r3")
    await db.commit()
    g1 = await _group(c, owner, "Lecture", a1)
    g2 = await _group(c, owner, "Publier", a2)
    drawer = await _share(c, owner, guest, g1["id"], "viewer")
    await _share(c, owner, guest, g2["id"], "editor")
    return a1, a2, a3, g1, g2, drawer


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_tiktok_youtube_modules_follow_account_roles(pg_session, cmenv, tiktok, google):
    from src.models.tiktok import TikTokPost
    from src.models.youtube import YouTubePost
    from test_youtube import _account as _yt
    db = pg_session
    owner = await _user(db, "owner@t.dev")
    guest = await _user(db, "guest@t.dev")
    async with Client(db) as c:
        a1, a2, a3, g1, g2, drawer = await _two_groups(db, c, owner, guest)
        y1 = await _yt(db, owner=owner, channel_id="UC-1")
        y2 = await _yt(db, owner=owner, channel_id="UC-2")
        y3 = await _yt(db, owner=owner, channel_id="UC-3")
        posts = [TikTokPost(owner_user_id=owner.id, tiktok_account_id=a.id, mode="direct", video_size=1,
                            status="PUBLISH_COMPLETE") for a in (a1, a2, a3)]
        yposts = [YouTubePost(owner_user_id=owner.id, youtube_account_id=y.id, title="Short", privacy_status="public",
                              video_size=1, status="PUBLISHED") for y in (y1, y2, y3)]
        db.add_all(posts + yposts)
        await db.commit()
        for gid, accs in ((g1["id"], [("tiktok", a1.id), ("youtube", y1.id)]), (g2["id"], [("tiktok", a2.id), ("youtube", y2.id)])):
            r = await c.as_(owner).post("/api/cm/groups/add-accounts", json={"group_id": gid, "accounts": [
                {"platform": p, "account_id": i} for p, i in accs]})
            assert r.status_code == 200, r.text
        h = c.as_(guest)
        # Publier : seulement sur le compte du groupe « Peut publier ».
        body = {"mode": "direct", "privacy_level": "SELF_ONLY", "title": "x", "video_size": 10}
        assert (await h.post("/api/tiktok/posts", json={**body, "account_id": a1.id})).status_code == 403
        assert (await h.post("/api/tiktok/posts", json={**body, "account_id": a3.id})).status_code == 404
        r = await h.post("/api/tiktok/posts", json={**body, "account_id": a2.id})
        assert r.status_code == 200, r.text
        ybody = {"title": "Short", "privacy_status": "private", "made_for_kids": False, "video_size": 10}
        assert (await h.post("/api/youtube/posts", json={**ybody, "account_id": y1.id})).status_code == 403
        assert (await h.post("/api/youtube/posts", json={**ybody, "account_id": y3.id})).status_code == 404
        # Publications : seulement celles des comptes partagés ; une autre n'existe pas ; Lecture seule n'y touche pas.
        got = (await h.get(f"/api/tiktok/posts?org_id={drawer}")).json()
        assert sorted(p["id"] for p in got) == sorted([posts[0].id, posts[1].id, r.json()["post_id"]])
        got = (await h.get(f"/api/youtube/posts?org_id={drawer}")).json()
        assert sorted(p["id"] for p in got) == sorted([yposts[0].id, yposts[1].id])
        assert (await h.get(f"/api/tiktok/posts/{posts[2].id}")).status_code == 404
        assert (await h.delete(f"/api/tiktok/posts/{posts[2].id}")).status_code == 404
        assert (await h.post(f"/api/tiktok/posts/{posts[2].id}/submit")).status_code in (404, 503)
        assert (await h.put(f"/api/tiktok/posts/{posts[2].id}/parts/0", content=b"x")).status_code == 404
        assert (await h.get(f"/api/tiktok/posts/{posts[0].id}")).status_code == 200
        assert (await h.delete(f"/api/tiktok/posts/{posts[0].id}")).status_code == 403
        assert (await h.delete(f"/api/tiktok/posts/{posts[1].id}")).status_code == 409          # permis, mais déjà parti
        assert (await h.get(f"/api/youtube/posts/{yposts[2].id}")).status_code == 404
        assert (await h.delete(f"/api/youtube/posts/{yposts[2].id}")).status_code == 404
        assert (await h.delete(f"/api/youtube/posts/{yposts[0].id}")).status_code == 403
        # Le propriétaire voit tout.
        assert len((await c.as_(owner).get("/api/tiktok/posts")).json()) == 4


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_whole_post_writes_need_every_account(pg_session, cmenv, tiktok):
    """Couverture, référence, vidéo renvoyée : elles touchent toute la publication, donc chacun de ses comptes."""
    db = pg_session
    owner = await _user(db, "owner@t.dev")
    guest = await _user(db, "guest@t.dev")
    later = (utcnow() + timedelta(days=1)).isoformat() + "Z"
    async with Client(db) as c:
        a1, a2, a3, g1, g2, drawer = await _two_groups(db, c, owner, guest)
        ho = c.as_(owner)
        only_hidden = (await _post(ho, None, [_tt_target(a3.id, scheduled_at=later)])).json()["id"]
        mixed = (await _post(ho, None, [_tt_target(a1.id, scheduled_at=later), _tt_target(a2.id, scheduled_at=later)])).json()["id"]
        mine = (await _post(ho, None, [_tt_target(a2.id, scheduled_at=later)])).json()["id"]
        h = c.as_(guest)
        assert (await h.put(f"/api/cm/posts/{only_hidden}/cover", content=PNG)).status_code == 404
        assert (await h.put(f"/api/cm/posts/{mixed}/cover", content=PNG)).status_code == 403
        assert (await h.patch(f"/api/cm/posts/{mixed}", json={"ref": "kiwi/1"})).status_code == 403
        assert (await h.put(f"/api/cm/posts/{mixed}/video", json={"video_size": 10})).status_code == 403
        assert (await h.put(f"/api/cm/posts/{only_hidden}/parts/0", content=b"x")).status_code == 404
        r = await h.put(f"/api/cm/posts/{mine}/cover", content=PNG)
        assert r.status_code == 200, r.text
        r = await h.patch(f"/api/cm/posts/{mine}", json={"ref": "kiwi/2"})
        assert r.status_code == 200, r.text
        assert (await c.as_(owner).put(f"/api/cm/posts/{mixed}/cover", content=PNG)).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_writes_follow_group_roles(pg_session, cmenv, tiktok):
    """Écritures qui ne dépendaient que du rôle sur le tiroir (le plus haut de mes groupes) : bibliothèque (vidéos,
    relecture d'un dossier, brouillons), relance de l'archivage, compléter une publication. « Peut publier » sur un
    groupe ne donne rien sur ce qui relève d'un groupe partagé en « Lecture seule »."""
    from src.models.cm import CmAsset, CmPost, CmProposal, CmSource
    db = pg_session
    owner = await _user(db, "owner@t.dev")
    guest = await _user(db, "guest@t.dev")
    later = (utcnow() + timedelta(days=1)).isoformat() + "Z"
    async with Client(db) as c:
        a1, a2, a3, g1, g2, drawer = await _two_groups(db, c, owner, guest)
        ho = c.as_(owner)
        read_post = (await _post(ho, None, [_tt_target(a1.id, scheduled_at=later)])).json()["id"]
        edit_post = (await _post(ho, None, [_tt_target(a2.id, scheduled_at=later)])).json()["id"]
        mixed = (await _post(ho, None, [_tt_target(a2.id, scheduled_at=later), _tt_target(a3.id, scheduled_at=later)])).json()["id"]
    # Un dossier par groupe, une vidéo et un brouillon dans chacun.
    ids = {}
    for name, g, acc in (("lecture", g1, a1), ("publier", g2, a2)):
        src = CmSource(owner_user_id=owner.id, created_by_user_id=owner.id, provider="gdrive", folder_id=f"F-{name}",
                       name=name, verified=True, group_id=g["id"])
        db.add(src)
        await db.flush()
        asset = CmAsset(source_id=src.id, file_id=f"v-{name}", name=f"{name}.mp4")
        db.add(asset)
        await db.flush()
        prop = CmProposal(owner_user_id=owner.id, source_id=src.id, asset_id=asset.id, accounts=[f"tiktok:{acc.id}"])
        db.add(prop)
        await db.flush()
        ids[name] = (src.id, asset.id, prop.id)
    for pid in (read_post, edit_post):
        (await db.get(CmPost, pid)).archive_state = "error"
    await db.commit()
    async with Client(db) as c:
        h = c.as_(guest)
        # Bibliothèque : le dossier du groupe en lecture seule ne s'écrit pas.
        src_r, asset_r, prop_r = ids["lecture"]
        src_w, asset_w, prop_w = ids["publier"]
        assert (await h.patch(f"/api/cm/assets/{asset_r}?org_id={drawer}", json={"title": "x"})).status_code == 403
        assert (await h.patch(f"/api/cm/assets/{asset_w}?org_id={drawer}", json={"title": "x"})).status_code == 200
        assert (await h.post(f"/api/cm/sources/{src_r}/scan?org_id={drawer}")).status_code == 403
        assert (await h.post(f"/api/cm/proposals/{prop_r}/dismiss?org_id={drawer}")).status_code == 403
        assert (await h.post(f"/api/cm/proposals/archive?org_id={drawer}", json={"source_id": src_r})).status_code == 403
        r = await h.post(f"/api/cm/proposals/archive?org_id={drawer}", json={})
        assert r.status_code == 200 and r.json()["archived"] == 1
        st = dict((await db.execute(select(CmProposal.id, CmProposal.status).where(CmProposal.id.in_([prop_r, prop_w])))).all())
        assert (st[prop_r], st[prop_w]) == ("open", "archived")
        # Archivage relancé : seulement les publications dont je peux modifier chaque compte.
        r = await h.post("/api/cm/archive/retry", json={"org_id": drawer})
        assert r.status_code == 200 and r.json()["relaunched"] == 1
        st = dict((await db.execute(select(CmPost.id, CmPost.archive_state).where(CmPost.id.in_([read_post, edit_post])))).all())
        assert (st[read_post], st[edit_post]) == ("error", "pending")
        # Compléter une publication : il faut pouvoir publier sur un de ses comptes, pas seulement la voir.
        r = await h.post(f"/api/cm/posts/{read_post}/targets", json={"targets": [_tt_target(a2.id, scheduled_at=later)]})
        assert r.status_code == 403, r.text
        # Une cible d'un compte que je ne vois pas : ni son id ni son état dans `skipped`.
        r = await h.post(f"/api/cm/posts/{mixed}/targets", json={"targets": [_tt_target(a2.id, scheduled_at=later)]})
        assert r.status_code == 200, r.text
        visible = {t["id"] for t in r.json()["post"]["targets"]}
        for sk in r.json()["skipped"]:
            assert sk["target_id"] is None or sk["target_id"] in visible, sk


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_routine_routes_in_shared_drawer(pg_session, cmenv, tiktok):
    """Jeton de service d'une personne invitée (ex. Nathan, admin du groupe « Review account ») : les routes de
    routine ne lisent et n'écrivent que les comptes de ses groupes partagés, au rôle de chacun."""
    from src.models.cm import IG_MODE_ROUTINE, CmComment
    from test_cm import _service
    db = pg_session
    svc = await _user(db, "a@t.dev")                     # personne du jeton de service (cmenv)
    owner = await _user(db, "owner@t.dev")
    igs = []
    for name in ("lu", "publie", "cache"):
        acc = InstagramAccount(owner_user_id=owner.id, connected_by_user_id=owner.id, mode=IG_MODE_ROUTINE, username=name)
        db.add(acc)
        await db.flush()
        igs.append(acc)
    comments = []
    for acc in igs:
        cmt = CmComment(owner_user_id=owner.id, platform="instagram", account_id=acc.id, external_id=f"c-{acc.id}",
                        text="Bravo", author="fan", pending_action={"type": "reply", "text": "Merci !"})
        db.add(cmt)
        comments.append(cmt)
    await db.commit()
    async with Client(db) as c:
        for acc, role in ((igs[0], "viewer"), (igs[1], "editor")):
            r = await c.as_(owner).post("/api/cm/groups", json={"name": acc.username, "accounts": [
                {"platform": "instagram", "account_id": acc.id}]})
            await _share(c, owner, svc, r.json()["id"], role)
    drawer = -owner.id
    async with Client(db) as c:
        s = _service(c.http)
        got = (await s.get(f"/api/cm/routine/actions?org_id={drawer}")).json()
        assert sorted(a["id"] for a in got) == sorted([comments[0].id, comments[1].id])
        done = f"/api/cm/routine/actions/{{}}/done?org_id={drawer}"
        assert (await s.post(done.format(comments[2].id), json={"ok": True})).status_code == 404
        assert (await s.post(done.format(comments[0].id), json={"ok": True})).status_code == 403
        assert (await s.post(done.format(comments[1].id), json={"ok": True})).status_code == 200
        stats = {"org_id": drawer, "followers": 10}
        assert (await s.post("/api/cm/routine/stats", json={**stats, "username": "cache"})).status_code == 404
        assert (await s.post("/api/cm/routine/stats", json={**stats, "username": "nouveau"})).status_code == 403
        assert (await s.post("/api/cm/routine/stats", json={**stats, "username": "lu"})).status_code == 403
        assert (await s.post("/api/cm/routine/stats", json={**stats, "username": "publie"})).status_code == 200
        hist = {"org_id": drawer, "days": [{"day": "2026-11-01", "views": 3}]}
        assert (await s.post("/api/cm/routine/stats/history", json={**hist, "username": "cache"})).status_code == 404
        assert (await s.post("/api/cm/routine/stats/history", json={**hist, "username": "lu"})).status_code == 403
        assert (await s.post("/api/cm/routine/comments", json={"org_id": drawer, "username": "cache", "items": []})).status_code == 404
        assert (await s.post("/api/cm/routine/comments", json={"org_id": drawer, "username": "lu", "items": []})).status_code == 403
    assert (await db.execute(select(func.count()).select_from(InstagramAccount))).scalar() == 3


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_disconnect_erases_guest_assistant_conversations(pg_session, cmenv, tiktok, monkeypatch):
    """Compte déconnecté : les conversations « mes données » de l'assistant sont effacées pour son propriétaire ET
    pour chaque personne qui le voyait par un groupe partagé (obligation de Google, Meta et TikTok)."""
    from src.core.config import settings
    from src.models.bot import Bot
    from src.models.conversation import Conversation
    from src.services import cm_assistant
    monkeypatch.setattr(settings, "CM_ASSISTANT_TOKEN_KEY", "k" * 32)
    db = pg_session
    owner = await _user(db, "owner@t.dev")
    guest = await _user(db, "guest@t.dev")
    other = await _user(db, "other@t.dev")
    acc = await _account(db, owner=owner, open_id="z1")
    await db.commit()
    async with Client(db) as c:
        g = await _group(c, owner, "G", acc)
        await _share(c, owner, guest, g["id"], "viewer")
    bot = Bot(name="Assistant", owner_user_id=owner.id)
    db.add(bot)
    await db.flush()
    for u in (owner, guest, other):
        db.add(Conversation(bot_id=bot.id, visitor_id=f"v{u.id}", domain="cm.chapote.test", data_mode=True,
                            user_hash=cm_assistant.user_hash(u.id)))
    await db.commit()
    async with Client(db) as c:
        r = await c.as_(owner).delete(f"/api/tiktok/accounts/{acc.id}")
        assert r.status_code == 200, r.text
    left = (await db.execute(select(Conversation.user_hash))).scalars().all()
    assert left == [cm_assistant.user_hash(other.id)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_launch_draft_of_a_shared_drawer(pg_session, cmenv, tiktok):
    """« Lancer la programmation » d'un brouillon du tiroir d'une autre personne : programmé dans SON tiroir."""
    from src.models.cm import CmAsset, CmPost, CmProposal, CmSource
    from src.services.cm_assistant_drafts import launch_sig
    db = pg_session
    owner = await _user(db, "owner@t.dev")
    guest = await _user(db, "guest@t.dev")
    acc = await _account(db, owner=owner, open_id="l1")
    await db.commit()
    async with Client(db) as c:
        g = await _group(c, owner, "G", acc)
        await _share(c, owner, guest, g["id"], "editor")
    src = CmSource(owner_user_id=owner.id, created_by_user_id=owner.id, folder_id="f-l", name="kiwi", group_id=g["id"])
    db.add(src)
    await db.flush()
    asset = CmAsset(source_id=src.id, file_id="f1", name="v.mp4", title="Vidéo", size=1000, duration_sec=20.0,
                    mime_type="video/mp4", drive_created_at=utcnow())
    db.add(asset)
    await db.flush()
    key = f"tiktok:{acc.id}"
    p = CmProposal(owner_user_id=owner.id, source_id=src.id, asset_id=asset.id, accounts=[key], status="open",
                   options={key: {"mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE"}},
                   scheduled_at=utcnow() + timedelta(days=1))
    db.add(p)
    await db.commit()
    await db.refresh(p)
    async with Client(db) as c:
        r = await c.as_(guest).post(f"/api/cm/proposals/{p.id}/launch", json={"s": launch_sig(p.id, guest.id, p.updated_at)})
        assert r.status_code == 200, r.text
    post = (await db.execute(select(CmPost))).scalar_one()
    assert (post.owner_user_id, post.organization_id, post.asset_id) == (owner.id, None, asset.id)
