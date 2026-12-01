"""cm.chapote.fr — migration « une personne = un seul tiroir » (docs/CM_FUSION_SPEC.md, « Migration », étape 2) :
services/cm_fusion.py et POST /api/cm/debug/fusion-migrate (jeton de service).

Couvre :
- la production du 01/12/2026 reproduite : équipe 3 (Nathan, membre « Play Review » limité au groupe Neuron, Drive et
  dossier d'archives en double dans le perso de Nathan, publications TikTok / YouTube faites depuis chapote.fr) et
  équipe 4 d'une autre personne (Nathan admin de son groupe, Instagram déconnecté en double dans son perso) :
  simulation sans écriture, application, accès identiques avant et après, publications et cibles intactes,
  idempotence, routines qui envoient encore `org_id=3` ;
- les règles de conversion des membres (administrateur, membre sans limite, rôle « Lecture seule », membre limité à
  un groupe et à des comptes donnés un par un, invitation en attente, comptes rangés dans aucun groupe), un compte
  TikTok en double (index unique), une équipe qui a un chatbot (adhésions gardées) ;
- le refus d'appliquer quand un accès serait perdu sans explication (rien n'est écrit).

Vraie base jetable ; aucune requête vers une plateforme.
"""
from datetime import date, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from jose import jwt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.bot import Bot
from src.models.cm import (
    CmAccountStat,
    CmAsset,
    CmComment,
    CmDriveLink,
    CmGroup,
    CmGroupAccount,
    CmGroupShare,
    CmKeywordRule,
    CmMemberRole,
    CmMigratedTeam,
    CmPost,
    CmProposal,
    CmSource,
    CmTarget,
    InstagramAccount,
    ThreadsAccount,
)
from src.models.tiktok import TikTokAccount, TikTokPost
from src.models.user import Invitation, Membership, Organization
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import cm_access
from src.services.crypto import encrypt_secret

from test_cm import _service, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _account as _tt, _org, _user, tiktok  # noqa: F401  (fixture)
from test_youtube import _account as _yt

URL = "/api/cm/debug/fusion-migrate"


def _who(u):
    """Personne vue par le client de test (seul son identifiant sert) : survit à l'annulation de la session."""
    return SimpleNamespace(id=u.id)


async def _ig(db, *, org=None, owner=None, by=None, ig_id, username, revoked=False):
    acc = InstagramAccount(organization_id=org.id if org else None, owner_user_id=owner.id if owner else None,
                           connected_by_user_id=by.id if by else None, mode="api", ig_user_id=ig_id, username=username,
                           access_token_enc=None if revoked else encrypt_secret("IG"),
                           access_token_expires_at=utcnow() + timedelta(days=50),
                           revoked_at=utcnow() - timedelta(days=3) if revoked else None)
    db.add(acc)
    await db.flush()
    return acc


async def _grp(db, name, *keys, org=None, owner=None):
    g = CmGroup(organization_id=org.id if org else None, owner_user_id=owner.id if owner else None, name=name, color="blue")
    db.add(g)
    await db.flush()
    for p, a in keys:
        db.add(CmGroupAccount(group_id=g.id, platform=p, account_id=a.id))
    await db.flush()
    return g


async def _post(db, *, org=None, owner=None, by, targets, **kw):
    post = CmPost(organization_id=org.id if org else None, owner_user_id=owner.id if owner else None, user_id=by.id,
                  title="Vidéo", file_name="v.mp4", video_size=1, status="ready", **kw)
    db.add(post)
    await db.flush()
    for platform, acc, status, when in targets:
        db.add(CmTarget(post_id=post.id, platform=platform, account_id=acc.id, scheduled_at=utcnow() + when,
                        status=status, options={}))
    await db.flush()
    return post


async def _count(db, model, *conds) -> int:
    return (await db.execute(select(func.count()).select_from(model).where(*conds))).scalar() or 0


async def _production(db) -> SimpleNamespace:
    """L'état de la production au 01/12/2026, en petit (docs/CM_FUSION.md, « Contexte »)."""
    await _user(db, "a@t.dev")                                     # porteur du jeton de service
    nathan = await _user(db, "nathan@t.dev")
    play = await _user(db, "play.review@t.dev")
    review = await _user(db, "meta.review@t.dev")
    t3 = await _org(db, nathan, (play, "member"))
    t4 = await _org(db, review, (nathan, "member"))

    # Équipe 3 : comptes (2 déconnectés gardés), 5 groupes, Neuron partagé en Lecture seule avec Play Review.
    tt = await _tt(db, org=t3, by=nathan, open_id="tt-ghost")
    tt_old = await _tt(db, org=t3, by=nathan, open_id="tt-old", revoked_at=utcnow())
    yt = await _yt(db, org=t3, by=nathan, channel_id="UC-ghost")
    igs = [await _ig(db, org=t3, by=nathan, ig_id=f"ig-{n}", username=n)
           for n in ("ghosthands.music", "kiwi.signal", "contes.d_automne", "easy.neuron", "naltpom")]
    ig_old = await _ig(db, org=t3, by=nathan, ig_id="ig-old", username="ancien", revoked=True)
    th = ThreadsAccount(organization_id=t3.id, connected_by_user_id=nathan.id, threads_user_id="th-1",
                        username="ghosthands.music", access_token_enc=encrypt_secret("TH"))
    db.add(th)
    await db.flush()
    ghost = await _grp(db, "Ghost hands", ("tiktok", tt), ("youtube", yt), ("instagram", igs[0]), ("threads", th), org=t3)
    await _grp(db, "Kiwi", ("instagram", igs[1]), org=t3)
    await _grp(db, "Contes d'automne", ("instagram", igs[2]), org=t3)
    neuron = await _grp(db, "Neuron", ("instagram", igs[3]), org=t3)
    await _grp(db, "Naltpom", ("instagram", igs[4]), org=t3)
    db.add(CmMemberRole(organization_id=t3.id, email="play.review@t.dev", role="viewer", group_ids=[neuron.id]))
    db.add(CmGroupShare(group_id=neuron.id, email="play.review@t.dev", user_id=play.id, role="viewer",
                        status="accepted", invited_by_user_id=nathan.id))

    # Drive de l'équipe (lien 7) et son dossier d'archives retiré (source 7) ; dossier de bibliothèque de Neuron.
    src7 = CmSource(organization_id=t3.id, folder_id="root-cm", name="cm.chapote.fr", revoked_at=utcnow())
    lib = CmSource(organization_id=t3.id, folder_id="fold-neuron", name="easy-neuron", group_id=neuron.id)
    db.add_all([src7, lib])
    await db.flush()
    # Ancien lien de l'équipe vers le même Drive, déconnecté (production : lien 1, id plus petit que le 7) : c'est le
    # lien connecté (7) qui doit absorber le double du tiroir, sinon deux Drive connectés au même dossier.
    db.add(CmDriveLink(organization_id=t3.id, connected_by_user_id=nathan.id, email="nathan@gmail.com",
                       refresh_token_enc=encrypt_secret("rt-old"), root_folder_id="root-cm", name="Google Drive",
                       position=1, revoked_at=utcnow()))
    await db.flush()
    link7 = CmDriveLink(organization_id=t3.id, connected_by_user_id=nathan.id, email="nathan@gmail.com",
                        refresh_token_enc=encrypt_secret("rt-team"), root_folder_id="root-cm", source_id=src7.id,
                        name="Google Drive", position=0)
    db.add(link7)
    a_team = CmAsset(source_id=src7.id, file_id="f-1", name="v1.mp4")
    a_lib = CmAsset(source_id=lib.id, file_id="f-lib", name="cours.mp4")
    db.add_all([a_team, a_lib])
    await db.flush()
    db.add(CmProposal(organization_id=t3.id, source_id=lib.id, asset_id=a_lib.id, accounts=[f"instagram:{igs[3].id}"]))
    # Perso de Nathan : le même Drive et le même dossier d'archives, en double (source 16, encore active).
    src16 = CmSource(owner_user_id=nathan.id, folder_id="root-cm", name="cm.chapote.fr")
    db.add(src16)
    await db.flush()
    link_dup = CmDriveLink(owner_user_id=nathan.id, connected_by_user_id=nathan.id, email="Nathan@gmail.com",
                           refresh_token_enc=encrypt_secret("rt-perso"), root_folder_id="root-cm", source_id=src16.id,
                           name="Google Drive", position=0)
    db.add(link_dup)
    a_dup = CmAsset(source_id=src16.id, file_id="f-1", name="v1.mp4")          # même vidéo que a_team
    a_only = CmAsset(source_id=src16.id, file_id="f-2", name="v2.mp4")
    db.add_all([a_dup, a_only])
    await db.flush()

    # Publications (dont une archivée dans le Drive de l'équipe), mots-clés, commentaires.
    p1 = await _post(db, org=t3, by=nathan, archive={"link_id": link7.id}, asset_id=a_dup.id, targets=[
        ("instagram", igs[0], "PUBLISHED", timedelta(days=-2)), ("tiktok", tt, "SCHEDULED", timedelta(days=1))])
    p2 = await _post(db, org=t3, by=nathan, targets=[("instagram", igs[3], "SCHEDULED", timedelta(hours=5))])
    db.add(CmKeywordRule(organization_id=t3.id, words=["sheet"], messages=["merci"],
                         accounts=[f"instagram:{igs[0].id}"], groups=[ghost.id]))
    db.add(CmComment(organization_id=t3.id, platform="instagram", account_id=igs[0].id, external_id="c1", text="Bravo"))
    # Publications faites depuis chapote.fr (hors cm) : elles suivent leur compte.
    db.add_all([TikTokPost(organization_id=t3.id, tiktok_account_id=tt.id, mode="direct", video_size=1,
                           status="PUBLISH_COMPLETE") for _ in range(2)])
    db.add(YouTubePost(organization_id=t3.id, youtube_account_id=yt.id, title="Short", privacy_status="public",
                       video_size=1, status="PUBLISHED"))

    # Équipe 4 (personne 16) : 1 Instagram actif, 2 déconnectés, groupe « Review account » dont Nathan est admin.
    rev = await _ig(db, org=t4, by=review, ig_id="ig-777", username="chapote.review")
    for i in range(2):
        await _ig(db, org=t4, by=review, ig_id=f"ig-off-{i}", username=f"off{i}", revoked=True)
    review_group = await _grp(db, "Review account", ("instagram", rev), org=t4)
    db.add(CmMemberRole(organization_id=t4.id, email="nathan@t.dev", role="editor", group_ids=[review_group.id]))
    db.add(CmGroupShare(group_id=review_group.id, email="nathan@t.dev", user_id=nathan.id, role="admin",
                        status="accepted", invited_by_user_id=review.id))
    p4 = await _post(db, org=t4, by=nathan, targets=[("instagram", rev, "SCHEDULED", timedelta(days=2))])
    # Son perso : le même Instagram, déconnecté, avec des chiffres (dont un jour aussi relevé par la ligne d'équipe).
    rev_perso = await _ig(db, owner=review, by=review, ig_id="ig-777", username="chapote.review", revoked=True)
    day = date.today() - timedelta(days=10)
    db.add_all([CmAccountStat(platform="instagram", account_id=rev.id, day=day, followers=10),
                CmAccountStat(platform="instagram", account_id=rev_perso.id, day=day, followers=7),
                CmAccountStat(platform="instagram", account_id=rev_perso.id, day=day - timedelta(days=1), followers=6)])
    p_old = await _post(db, owner=review, by=review,
                        targets=[("instagram", rev_perso, "PUBLISHED", timedelta(days=-40))])
    await db.commit()
    return SimpleNamespace(
        nathan=_who(nathan), play=_who(play), review=_who(review), t3=t3.id, t4=t4.id,
        tt=tt.id, tt_old=tt_old.id, yt=yt.id, igs=[a.id for a in igs], ig_old=ig_old.id, th=th.id,
        ghost=ghost.id, neuron=neuron.id, review_group=review_group.id, src7=src7.id, src16=src16.id, lib=lib.id,
        link7=link7.id, link_dup=link_dup.id, a_team=a_team.id, a_dup=a_dup.id, a_only=a_only.id,
        posts=[p1.id, p2.id, p4.id, p_old.id], rev=rev.id, rev_perso=rev_perso.id)


def _person(rep, uid):
    return next(a for a in rep["acces"] if a["personne"] == uid)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_production_migration(pg_session, cmenv, tiktok):
    db = pg_session
    x = await _production(db)
    nb_posts, nb_targets = await _count(db, CmPost), await _count(db, CmTarget)
    async with Client(db) as c:
        assert (await c.as_(x.nathan).post(URL, json={})).status_code == 401      # jamais sans le jeton de service
        s = _service(c.http)

        # Simulation : rapport complet, rien d'écrit.
        r = await s.post(URL, json={})
        assert r.status_code == 200, r.text
        rep = r.json()
        assert rep["simulation"] is True and rep["applique"] is False and rep["applicable"] is True, rep["bloquants"]
        teams = {t["equipe"]: t for t in rep["equipes"]}
        assert sorted(teams) == [x.t3, x.t4]
        t3, t4 = teams[x.t3], teams[x.t4]
        assert t3["deplacees"]["instagram_accounts"] == 6 and t3["deplacees"]["tiktok_accounts"] == 2
        assert t3["deplacees"]["tiktok_posts"] == 2 and t3["deplacees"]["youtube_posts"] == 1
        assert t3["deplacees"]["cm_posts"] == 2 and t3["deplacees"]["cm_groups"] == 5
        assert t3["deplacees"]["threads_accounts"] == 1 and t3["deplacees"]["cm_drive_links"] == 2
        assert sorted(t3["lignes"]["cm_posts"]) == sorted(x.posts[:2])
        assert [(d["gardee"], d["supprimee"]) for d in t3["doublons"]["drive"]] == [(x.link7, x.link_dup)]
        src = t3["doublons"]["dossiers"]
        assert [(d["gardee"], d["supprimee"], d.get("remis_dans_la_bibliotheque")) for d in src] == [(x.src7, x.src16, True)]
        assert src[0]["videos_en_double"] == 1 and src[0]["videos_rattachees"] == 1
        assert t3["doublons"]["comptes"] == []
        dup = t4["doublons"]["comptes"]
        assert [(d["plateforme"], d["gardee"], d["supprimee"]) for d in dup] == [("instagram", x.rev, x.rev_perso)]
        assert dup[0]["references"]["cm_account_stats"] == {"rattachees": 1, "supprimees": 1}
        assert dup[0]["references"]["cm_targets"] == {"rattachees": 1, "supprimees": 0}
        # Les partages existent déjà (acceptés) : rien à créer ; les adhésions des membres sont retirées.
        assert t3["partages"] == [] and t4["partages"] == [] and t3["groupes_crees"] == [] and t4["groupes_crees"] == []
        assert t3["adhesions_retirees"] == [x.play.id] and t4["adhesions_retirees"] == [x.nathan.id]
        assert t3["roles_cm_retires"] == 1 and t4["roles_cm_retires"] == 1
        # Accès identiques avant et après, pour chaque personne concernée.
        assert sorted(a["personne"] for a in rep["acces"]) == sorted([x.nathan.id, x.play.id, x.review.id])
        for a in rep["acces"]:
            assert a["pertes"] == [] and a["gains"] == [], a
        assert [(row["compte"], row["avant"], row["apres"]) for row in _person(rep, x.play.id)["comptes"]] == \
            [(f"instagram:{x.igs[3]}", "viewer", "viewer")]
        nat = {row["compte"]: row for row in _person(rep, x.nathan.id)["comptes"]}
        assert len(nat) == 9 and (nat[f"instagram:{x.rev}"]["avant"], nat[f"instagram:{x.rev}"]["apres"]) == ("admin", "admin")
        assert all(row["avant"] == row["apres"] == "admin" for row in nat.values())
        assert rep["totaux"]["avant"]["cm_posts"] == rep["totaux"]["apres"]["cm_posts"] == nb_posts
        # Simulation annulée : tout est encore dans les équipes.
        assert await _count(db, InstagramAccount, InstagramAccount.organization_id == x.t3) == 6
        assert await _count(db, TikTokPost, TikTokPost.organization_id == x.t3) == 2
        assert await _count(db, Membership) == 4 and await _count(db, CmMemberRole) == 2
        assert await _count(db, CmDriveLink) == 3 and await _count(db, InstagramAccount) == 10

        # Application.
        r = await s.post(URL, json={"dry_run": False})
        assert r.status_code == 200, r.text
        assert r.json()["applique"] is True

    # Plus aucune ligne cm dans une équipe ; les équipes restent (chapote.fr) avec leur seul propriétaire.
    for model in (InstagramAccount, ThreadsAccount, TikTokAccount, YouTubeAccount, TikTokPost, YouTubePost, CmPost,
                  CmGroup, CmSource, CmDriveLink, CmKeywordRule, CmProposal, CmComment):
        assert await _count(db, model, model.organization_id.is_not(None)) == 0, model.__tablename__
    assert await _count(db, Organization) == 2
    assert sorted((await db.execute(select(Membership.organization_id, Membership.user_id))).all()) == \
        sorted([(x.t3, x.nathan.id), (x.t4, x.review.id)])
    assert await _count(db, CmMemberRole) == 0
    assert await _count(db, InstagramAccount, InstagramAccount.owner_user_id == x.nathan.id) == 6
    assert await _count(db, TikTokPost, TikTokPost.owner_user_id == x.nathan.id) == 2
    assert await _count(db, YouTubePost, YouTubePost.owner_user_id == x.nathan.id) == 1
    assert await _count(db, CmGroup, CmGroup.owner_user_id == x.review.id) == 1
    # Publications et cibles intactes ; doublons fusionnés.
    assert await _count(db, CmPost) == nb_posts and await _count(db, CmTarget) == nb_targets
    assert await db.get(InstagramAccount, x.rev_perso) is None
    assert await _count(db, CmTarget, CmTarget.platform == "instagram", CmTarget.account_id == x.rev) == 2
    stats = (await db.execute(select(CmAccountStat.day, CmAccountStat.followers).where(
        CmAccountStat.account_id == x.rev).order_by(CmAccountStat.day))).all()
    assert [f for _, f in stats] == [6, 10]                         # le jour en double garde le chiffre de l'équipe
    assert await db.get(CmDriveLink, x.link_dup) is None and await db.get(CmSource, x.src16) is None
    src7 = await db.get(CmSource, x.src7)
    assert src7.revoked_at is None and src7.owner_user_id == x.nathan.id
    assert sorted((await db.execute(select(CmAsset.file_id).where(CmAsset.source_id == x.src7))).scalars()) == ["f-1", "f-2"]
    p1 = await db.get(CmPost, x.posts[0])
    assert p1.asset_id == x.a_team and p1.archive == {"link_id": x.link7}

    async with Client(db) as c:
        # Les accès servis par l'API : Play Review voit Neuron en lecture seule, dans le tiroir de Nathan.
        h = c.as_(x.play)
        accs = (await h.get("/api/cm/accounts?scope=all")).json()
        assert [(a["id"], a["org_id"], a["role"]) for a in accs] == [(x.igs[3], -x.nathan.id, "viewer")]
        assert [sp["org_id"] for sp in (await h.get("/api/cm/spaces")).json()] == [None, -x.nathan.id]
        # Nathan : son tiroir (et l'équipe 3 traduite, pour les routines qui envoient encore org_id=3), plus le
        # groupe de la personne 16 dont il est admin.
        h = c.as_(x.nathan)
        mine = (await h.get(f"/api/cm/accounts?org_id={x.t3}")).json()
        assert len(mine) == 8 and {a["org_id"] for a in mine} == {None}
        assert {a["org_id"] for a in (await h.get("/api/cm/accounts")).json()} == {None}
        every = (await h.get("/api/cm/accounts?scope=all")).json()
        assert len(every) == 9 and next(a for a in every if a["id"] == x.rev)["org_id"] == -x.review.id
        assert [sp["org_id"] for sp in (await h.get("/api/cm/spaces")).json()] == [None, -x.review.id]
        assert sorted(p["id"] for p in (await h.get("/api/cm/posts")).json()) == sorted(x.posts[:2])

        # Idempotente : relancer ne trouve plus rien.
        s = _service(c.http)
        for body in ({}, {"dry_run": False}):
            r = await s.post(URL, json=body)
            assert r.status_code == 200, r.text
            assert r.json()["equipes"] == [] and r.json()["applique"] is False
    assert await _count(db, CmPost) == nb_posts and await _count(db, InstagramAccount) == 9

    # Changement de propriétaire de l'équipe 3 fait ensuite sur chapote.fr (transfer-owner) : les comptes restent
    # chez Nathan, donc org_id=3 désigne toujours SON tiroir (celui qui a reçu les données), pas celui du nouveau
    # propriétaire ; Play Review y voit toujours Neuron.
    team3 = await db.get(Organization, x.t3)
    team3.owner_user_id = x.play.id
    await db.commit()
    async with Client(db) as c:
        mine = (await c.as_(x.nathan).get(f"/api/cm/accounts?org_id={x.t3}")).json()
        assert len(mine) == 8 and {a["org_id"] for a in mine} == {None}
        assert len((await c.as_(x.nathan).get(f"/api/cm/accounts?scope=org:{x.t3}")).json()) == 8
        play = (await c.as_(x.play).get(f"/api/cm/accounts?org_id={x.t3}")).json()
        assert [(a["id"], a["org_id"], a["role"]) for a in play] == [(x.igs[3], -x.nathan.id, "viewer")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_member_conversion_rules(pg_session, cmenv, tiktok):
    db = pg_session
    await _user(db, "a@t.dev")
    owner = await _user(db, "owner@t.dev")
    adm = await _user(db, "adm@t.dev")
    ed = await _user(db, "ed@t.dev")
    vw = await _user(db, "vw@t.dev")
    lim = await _user(db, "lim@t.dev")
    gone = await _user(db, "gone@t.dev")          # retiré de l'équipe depuis chapote.fr : sa ligne cm et son partage restent
    team = await _org(db, owner, (adm, "admin"), (ed, "member"), (vw, "member"), (lim, "member"))
    a1 = await _tt(db, org=team, by=owner, open_id="o-1")
    a2 = await _tt(db, org=team, by=owner, open_id="o-2")
    a3 = await _tt(db, org=team, by=owner, open_id="o-3")             # dans aucun groupe
    a4 = await _tt(db, org=team, by=owner, open_id="o-4")             # dans aucun groupe, donné à lim seul
    ga = await _grp(db, "A", ("tiktok", a1), org=team)
    gb = await _grp(db, "B", ("tiktok", a2), org=team)
    db.add_all([
        CmMemberRole(organization_id=team.id, email="vw@t.dev", role="viewer"),
        CmMemberRole(organization_id=team.id, email="lim@t.dev", role="admin", group_ids=[ga.id],
                     account_keys=[f"tiktok:{a4.id}"]),
        CmMemberRole(organization_id=team.id, email="inv@t.dev", role="editor", group_ids=[gb.id]),   # invitation
        Invitation(organization_id=team.id, email="inv@t.dev", role="member"),
        # Ligne cm « sans limite » restée après un retrait (ni adhésion ni invitation) : ne donne plus rien.
        CmMemberRole(organization_id=team.id, email="gone@t.dev", role="admin"),
        CmMemberRole(organization_id=team.id, email="old-inv@t.dev", role="editor"),   # invitation annulée
        CmGroupShare(group_id=ga.id, email="gone@t.dev", user_id=gone.id, role="admin", status="accepted"),
        CmGroupShare(group_id=gb.id, email="ed@t.dev", user_id=ed.id, role="viewer", status="accepted"),
        Bot(name="B", organization_id=team.id),
    ])
    # Le même TikTok déjà dans le perso du propriétaire (déconnecté), avec une publication chapote.fr et un groupe.
    dup = await _tt(db, owner=owner, open_id="o-1", revoked_at=utcnow())
    gp = await _grp(db, "Perso", ("tiktok", dup), owner=owner)
    db.add(TikTokPost(owner_user_id=owner.id, tiktok_account_id=dup.id, mode="direct", video_size=1, status="PUBLISH_COMPLETE"))
    db.add(CmKeywordRule(owner_user_id=owner.id, words=["x"], messages=["y"], accounts=[f"tiktok:{dup.id}"]))
    await db.commit()
    ids = SimpleNamespace(team=team.id, owner=owner.id, adm=adm.id, ed=ed.id, vw=vw.id, lim=lim.id, gone=gone.id,
                          a1=a1.id, a2=a2.id,
                          a3=a3.id, a4=a4.id, ga=ga.id, gb=gb.id, gp=gp.id, dup=dup.id)
    async with Client(db) as c:
        s = _service(c.http)
        r = await s.post(URL, json={"org_ids": [ids.team + 1]})
        assert r.status_code == 200 and r.json()["equipes"] == []          # autre équipe demandée : rien
        r = await s.post(URL, json={"dry_run": False})
        assert r.status_code == 200, r.text
        rep = r.json()
    assert rep["applique"] is True, rep["bloquants"]
    for a in rep["acces"]:
        assert a["pertes"] == [], a
    t = rep["equipes"][0]
    assert t["chatbots"] == 1 and t["adhesions"].startswith("gardées") and "adhesions_retirees" not in t
    # Personne retirée de l'équipe : ni invitation recréée, ni partage gardé ; signalé, sans accès avant ni après.
    assert t["roles_cm_sans_adhesion_ni_invitation"] == {"nombre": 2, "roles": ["admin", "editor"]}
    assert t["partages_sans_adhesion_retires"] == [{"groupe": ids.ga, "personne": ids.gone}]
    checks = {w["controle"] for w in rep["a_verifier"]}
    assert {"roles_cm_sans_adhesion_ni_invitation", "partages_sans_adhesion_retires"} <= checks
    assert (_person(rep, ids.gone)["avant"], _person(rep, ids.gone)["apres"]) == (0, 0)
    assert [(d["gardee"], d["supprimee"]) for d in t["doublons"]["comptes"]] == [(ids.a1, ids.dup)]
    others = next(g["groupe"] for g in t["groupes_crees"] if g["nature"] == "autres_comptes")
    access_for = next(g["groupe"] for g in t["groupes_crees"] if g["nature"] == "acces_compte_par_compte")

    shares = {(s_.group_id, s_.email): s_ for s_ in (await db.execute(select(CmGroupShare))).scalars()}
    got = {(g, e): (s_.role, s_.keywords, s_.status) for (g, e), s_ in shares.items()}
    assert got == {
        # Administrateur de l'équipe : Admin de chaque groupe (et des comptes rangés dans aucun).
        (ids.ga, "adm@t.dev"): ("admin", False, "accepted"), (ids.gb, "adm@t.dev"): ("admin", False, "accepted"),
        (others, "adm@t.dev"): ("admin", False, "accepted"),
        # Membre sans limite : « Peut publier » avec les mots-clés ; le partage en Lecture seule est élevé.
        (ids.ga, "ed@t.dev"): ("editor", True, "accepted"), (ids.gb, "ed@t.dev"): ("editor", True, "accepted"),
        (others, "ed@t.dev"): ("editor", True, "accepted"),
        (ids.ga, "vw@t.dev"): ("viewer", False, "accepted"), (ids.gb, "vw@t.dev"): ("viewer", False, "accepted"),
        (others, "vw@t.dev"): ("viewer", False, "accepted"),
        # Limité : son groupe et ses comptes donnés un par un, rôle plafonné à « Peut publier », sans mots-clés.
        (ids.ga, "lim@t.dev"): ("editor", False, "accepted"), (access_for, "lim@t.dev"): ("editor", False, "accepted"),
        # Invitation pas encore acceptée : invitation au même groupe.
        (ids.gb, "inv@t.dev"): ("editor", False, "pending"),
    }
    assert all(s_.user_id is not None for (g, e), s_ in shares.items() if s_.status == "accepted")
    assert sorted((await db.execute(select(CmGroupAccount.platform, CmGroupAccount.account_id)
                                    .where(CmGroupAccount.group_id == others))).all()) == [("tiktok", ids.a3), ("tiktok", ids.a4)]
    assert (await db.execute(select(CmGroupAccount.account_id).where(CmGroupAccount.group_id == access_for))).scalars().all() == [ids.a4]
    g = await db.get(CmGroup, access_for)
    assert g.name == "Accès de lim@t.dev" and g.owner_user_id == ids.owner and g.organization_id is None
    # Doublon TikTok : publication chapote.fr, groupe et mot-clé rattachés au compte gardé (index unique respecté).
    assert await db.get(TikTokAccount, ids.dup) is None
    assert (await db.execute(select(TikTokPost.tiktok_account_id))).scalars().all() == [ids.a1]
    assert (await db.execute(select(CmGroupAccount.account_id).where(CmGroupAccount.group_id == ids.gp))).scalars().all() == [ids.a1]
    assert (await db.execute(select(CmKeywordRule.accounts))).scalars().all() == [[f"tiktok:{ids.a1}"]]
    assert await _count(db, CmGroupShare, CmGroupShare.email.in_(["gone@t.dev", "old-inv@t.dev"])) == 0
    # Chatbot chapote.fr : adhésions et rôles gardés.
    assert await _count(db, Membership, Membership.organization_id == ids.team) == 5
    assert await _count(db, CmMemberRole) == 5

    async with Client(db) as c:
        h = c.as_(SimpleNamespace(id=ids.lim))
        accs = (await h.get("/api/cm/accounts?scope=all")).json()
        assert sorted((a["id"], a["role"]) for a in accs) == [(ids.a1, "editor"), (ids.a4, "editor")]
        h = c.as_(SimpleNamespace(id=ids.adm))
        assert sorted(a["id"] for a in (await h.get("/api/cm/accounts?scope=all")).json()) == \
            sorted([ids.a1, ids.a2, ids.a3, ids.a4])
        h = c.as_(SimpleNamespace(id=ids.gone))
        assert (await h.get("/api/cm/accounts?scope=all")).json() == []
        assert (await h.get("/api/cm/invitations")).json() == []
        r = await _service(c.http).post(URL, json={"dry_run": False})
        assert r.status_code == 200 and r.json()["equipes"] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refuses_unexplained_access_loss(pg_session, cmenv, tiktok, monkeypatch):
    """Si la conversion des membres ne leur rendait pas leurs comptes, la migration serait refusée et rien ne serait
    écrit (conversion neutralisée ici pour provoquer la perte)."""
    from src.services import cm_fusion

    async def nothing(*args, **kwargs):
        return None

    monkeypatch.setattr(cm_fusion, "_convert_members", nothing)
    db = pg_session
    await _user(db, "a@t.dev")
    owner = await _user(db, "owner@t.dev")
    member = await _user(db, "member@t.dev")
    team = await _org(db, owner, (member, "member"))
    acc = await _tt(db, org=team, by=owner, open_id="x-1")
    await _grp(db, "G", ("tiktok", acc), org=team)
    await db.commit()
    team_id, member_id, acc_id = team.id, member.id, acc.id
    async with Client(db) as c:
        s = _service(c.http)
        rep = (await s.post(URL, json={})).json()
        assert rep["applicable"] is False
        assert [b["controle"] for b in rep["bloquants"]] == ["perte_d_acces_inexpliquee"]
        assert rep["bloquants"][0]["personnes"] == [member_id]
        assert [row["compte"] for row in _person(rep, member_id)["pertes"]] == [f"tiktok:{acc_id}"]
        r = await s.post(URL, json={"dry_run": False})
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["code"] == "fusion_refused"
    assert await _count(db, TikTokAccount, TikTokAccount.organization_id == team_id) == 1
    assert await _count(db, Membership, Membership.organization_id == team_id) == 2
    assert await _count(db, CmMigratedTeam) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_share_accepted_by_someone_else(pg_session, cmenv, tiktok):
    """Partage accepté par une autre personne que celle de l'adresse (et qui n'est pas membre) : l'ancien calcul le
    lisait par adresse pour le membre. Il est retiré, et le membre reçoit son propre partage ; l'autre personne,
    qui n'avait aucun accès, n'en reçoit aucun."""
    db = pg_session
    await _user(db, "a@t.dev")
    owner = await _user(db, "owner@t.dev")
    member = await _user(db, "member@t.dev")
    other = await _user(db, "other@t.dev")
    team = await _org(db, owner, (member, "member"))
    acc = await _tt(db, org=team, by=owner, open_id="x-1")
    g = await _grp(db, "G", ("tiktok", acc), org=team)
    db.add(CmMemberRole(organization_id=team.id, email="member@t.dev", role="viewer", group_ids=[g.id]))
    db.add(CmGroupShare(group_id=g.id, email="member@t.dev", user_id=other.id, role="viewer", status="accepted"))
    await db.commit()
    member_id, other_id, acc_id, gid = member.id, other.id, acc.id, g.id
    async with Client(db) as c:
        rep = (await _service(c.http).post(URL, json={"dry_run": False})).json()
    assert rep["applique"] is True, rep["bloquants"]
    assert [(r["compte"], r["avant"], r["apres"]) for r in _person(rep, member_id)["comptes"]] == \
        [(f"tiktok:{acc_id}", "viewer", "viewer")]
    assert (_person(rep, other_id)["avant"], _person(rep, other_id)["apres"]) == (0, 0)
    rows = (await db.execute(select(CmGroupShare.user_id, CmGroupShare.role, CmGroupShare.status)
                             .where(CmGroupShare.group_id == gid))).all()
    assert rows == [(member_id, "viewer", "accepted")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_chapote_team_and_migrated_team(pg_session, cmenv, tiktok):
    """Équipe de l'Espace client chapote.fr (seulement un TikTok) : pas migrée d'office. Équipe cm migrée : son org_id
    désigne toujours le tiroir de son propriétaire, pour cm comme pour les pages TikTok de chapote.fr, même quand une
    ligne y réapparaît ; une connexion depuis chapote.fr arrive dans ce tiroir."""
    db = pg_session
    await _user(db, "a@t.dev")
    owner = await _user(db, "owner@t.dev")
    member = await _user(db, "member@t.dev")
    lonely = await _user(db, "lonely@t.dev")
    stranger = await _user(db, "stranger@t.dev")
    shop = await _org(db, owner, (member, "member"))
    t_shop = await _tt(db, org=shop, by=owner, open_id="shop-1")
    db.add(TikTokPost(organization_id=shop.id, tiktok_account_id=t_shop.id, mode="direct", video_size=1,
                      status="PUBLISH_COMPLETE"))
    team = await _org(db, owner, (member, "member"), (lonely, "member"))
    t1 = await _tt(db, org=team, by=owner, open_id="cm-1")
    t2 = await _tt(db, org=team, by=owner, open_id="cm-2")
    ig = await _ig(db, org=team, by=owner, ig_id="ig-1", username="kiwi")
    g = await _grp(db, "G", ("tiktok", t1), ("instagram", ig), org=team)
    db.add_all([CmMemberRole(organization_id=team.id, email="member@t.dev", role="viewer", group_ids=[g.id]),
                CmMemberRole(organization_id=team.id, email="lonely@t.dev", role="viewer", group_ids=[]),
                Bot(name="B", organization_id=team.id)])
    posts = [TikTokPost(organization_id=team.id, tiktok_account_id=a.id, mode="direct", video_size=1,
                        status="PUBLISH_COMPLETE") for a in (t1, t2)]
    db.add_all(posts)
    await db.commit()
    x = SimpleNamespace(owner=_who(owner), member=_who(member), lonely=_who(lonely), stranger=_who(stranger),
                        shop=shop.id, team=team.id, t_shop=t_shop.id, t1=t1.id, t2=t2.id, ig=ig.id,
                        p1=posts[0].id, p2=posts[1].id)
    async with Client(db) as c:
        s = _service(c.http)
        rep = (await s.post(URL, json={})).json()
        assert [t["equipe"] for t in rep["equipes"]] == [x.team]
        shop_note = next(w for w in rep["a_verifier"] if w.get("equipe") == x.shop)
        assert shop_note["controle"] == "equipe_chapote_sans_donnees_cm"
        assert shop_note["lignes"] == {"tiktok_accounts": 1, "tiktok_posts": 1}
        rep = (await s.post(URL, json={"dry_run": False})).json()
        assert rep["applique"] is True, rep["bloquants"]
        change = next(c_ for c_ in rep["changements_voulus"] if c_.get("lignes"))
        assert change["equipe"] == x.team and change["lignes"] == {"tiktok_accounts": 2, "tiktok_posts": 2}
        assert rep["equipes"][0]["adhesions"].startswith("gardées")
        del c.http.headers["Authorization"]          # la suite : chaque personne avec sa session

        # Espace client chapote.fr, équipe migrée : le tiroir du propriétaire, chaque membre par ses groupes.
        h = c.as_(x.owner)
        r = await h.get(f"/api/tiktok/accounts?org_id={x.team}")
        assert r.status_code == 200, r.text
        assert sorted(a["id"] for a in r.json()) == [x.t1, x.t2]
        assert sorted(p["id"] for p in (await h.get(f"/api/tiktok/posts?org_id={x.team}")).json()) == [x.p1, x.p2]
        h = c.as_(x.member)
        assert [a["id"] for a in (await h.get(f"/api/tiktok/accounts?org_id={x.team}")).json()] == [x.t1]
        assert [p["id"] for p in (await h.get(f"/api/tiktok/posts?org_id={x.team}")).json()] == [x.p1]
        assert (await h.get(f"/api/tiktok/posts/{x.p2}")).status_code == 404
        assert (await h.post("/api/tiktok/oauth/start", json={"org_id": x.team})).status_code == 403
        r = await c.as_(x.lonely).get(f"/api/tiktok/accounts?org_id={x.team}")
        assert r.status_code == 200 and r.json() == []
        assert (await c.as_(x.stranger).get(f"/api/tiktok/accounts?org_id={x.team}")).status_code == 404
        # L'équipe chapote.fr non migrée garde son chemin.
        assert [a["id"] for a in (await c.as_(x.member).get(f"/api/tiktok/accounts?org_id={x.shop}")).json()] == [x.t_shop]

        # Connexion depuis la page TikTok de chapote.fr, équipe migrée sélectionnée : dans le tiroir du propriétaire.
        h = c.as_(x.owner)
        r = await h.post("/api/tiktok/oauth/start", json={"org_id": x.team})
        assert r.status_code == 200, r.text
        state = parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0]
        assert jwt.decode(state, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])["org"] is None
        r = await h.post("/api/tiktok/oauth/exchange", json={"code": "c0de", "state": state})
        assert r.status_code == 200, r.text
        assert r.json()["org_id"] is None
    new = (await db.execute(select(TikTokAccount).where(TikTokAccount.open_id == "oid-1"))).scalar_one()
    assert (new.organization_id, new.owner_user_id) == (None, x.owner.id)
    assert await cm_access.team_has_cm_data(db, x.team) is False

    # Le membre quitte ensuite le groupe partagé.
    await db.execute(CmGroupShare.__table__.delete().where(CmGroupShare.email == "member@t.dev"))
    # Une ligne réapparaît dans l'équipe migrée (ancien client, écriture concurrente) : rien ne rebascule.
    db.add(TikTokAccount(organization_id=x.team, open_id="legacy", scopes="video.publish",
                         access_token_enc=encrypt_secret("a"), refresh_token_enc=encrypt_secret("r")))
    await db.commit()
    assert await cm_access.team_has_cm_data(db, x.team) is False
    async with Client(db) as c:
        h = c.as_(x.owner)
        mine = (await h.get(f"/api/cm/accounts?org_id={x.team}")).json()
        assert {a["org_id"] for a in mine} == {None} and len(mine) == 4          # t1, t2, ig, le nouveau TikTok
        assert x.team not in [sp["org_id"] for sp in (await h.get("/api/cm/spaces")).json()]
        assert sorted(a["id"] for a in (await h.get(f"/api/tiktok/accounts?org_id={x.team}")).json()) == \
            sorted([x.t1, x.t2, new.id])
        # La migration la reprend d'office ; puis plus rien.
        s = _service(c.http)
        rep = (await s.post(URL, json={"dry_run": False})).json()
        assert rep["applique"] is True and [t["equipe"] for t in rep["equipes"]] == [x.team]
        assert rep["equipes"][0]["deplacees"] == {"tiktok_accounts": 1} and rep["equipes"][0]["deja_migree"] is True
        assert (await s.post(URL, json={"dry_run": False})).json()["equipes"] == []
        # Les membres ne sont pas convertis une deuxième fois : le groupe quitté reste quitté.
        assert await _count(db, CmGroupShare, CmGroupShare.email == "member@t.dev") == 0

        # L'équipe chapote.fr, demandée : migrée, ses membres gardés ; le membre garde son compte par un groupe.
        rep = (await s.post(URL, json={"dry_run": False, "org_ids": [x.shop]})).json()
        assert rep["applique"] is True, rep["bloquants"]
        assert rep["equipes"][0]["adhesions"] == "gardées (équipe de l'Espace client chapote.fr)"
        del c.http.headers["Authorization"]
        # Le tiroir du propriétaire, par les groupes du membre : le compte de l'équipe chapote.fr.
        assert [a["id"] for a in (await c.as_(x.member).get(f"/api/tiktok/accounts?org_id={x.shop}")).json()] == [x.t_shop]
    assert await _count(db, Membership, Membership.organization_id == x.shop) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_chained_duplicates_and_recipe(pg_session, cmenv, tiktok):
    """Le même TikTok dans deux équipes du même propriétaire et dans son tiroir : les clés « plateforme:id » (mots-clés,
    recette des brouillons automatiques) mènent au compte finalement gardé, jamais à un compte supprimé."""
    db = pg_session
    await _user(db, "a@t.dev")
    owner = await _user(db, "owner@t.dev")
    ta, tb = await _org(db, owner), await _org(db, owner)
    ka = await _tt(db, org=ta, by=owner, open_id="same")
    kb = await _tt(db, org=tb, by=owner, open_id="same")
    d = await _tt(db, owner=owner, open_id="same")
    await _grp(db, "A", ("tiktok", ka), org=ta)
    await _grp(db, "B", ("tiktok", kb), org=tb)
    rule = CmKeywordRule(owner_user_id=owner.id, words=["x"], messages=["y"], accounts=[f"tiktok:{d.id}"])
    src = CmSource(owner_user_id=owner.id, folder_id="f-kiwi", name="kiwi", auto_drafts=True,
                   recipe={"account": {"map": {"kiwi": [f"tiktok:{d.id}", "group:3"]}}})
    db.add_all([rule, src])
    await db.commit()
    ids = SimpleNamespace(ka=ka.id, kb=kb.id, d=d.id, rule=rule.id, src=src.id, owner=owner.id)
    async with Client(db) as c:
        rep = (await _service(c.http).post(URL, json={"dry_run": False})).json()
    assert rep["applique"] is True, rep["bloquants"]
    assert _person(rep, ids.owner)["pertes"] == []
    assert sorted(a for (a,) in (await db.execute(select(TikTokAccount.id))).all()) == [ids.kb]
    assert (await db.get(CmKeywordRule, ids.rule)).accounts == [f"tiktok:{ids.kb}"]
    assert (await db.get(CmSource, ids.src)).recipe == {"account": {"map": {"kiwi": [f"tiktok:{ids.kb}", "group:3"]}}}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drive_archives_and_duplicate_link_settings(pg_session, cmenv, tiktok):
    """Publications archivées sans stockage retenu : elles restent dans le Drive de leur espace d'origine quand le
    Drive de l'équipe passe en tête. Drive en double : le lien gardé prend les réglages les plus prudents (garder les
    fichiers), réunit les comptes attribués, et l'écart est signalé."""
    db = pg_session
    await _user(db, "a@t.dev")
    owner = await _user(db, "owner@t.dev")
    team = await _org(db, owner)
    t_acc = await _tt(db, org=team, by=owner, open_id="t-1")
    p_acc = await _tt(db, owner=owner, open_id="p-1")
    await _grp(db, "G", ("tiktok", t_acc), org=team)
    t_link = CmDriveLink(organization_id=team.id, email="team@gmail.com", refresh_token_enc=encrypt_secret("t"),
                         root_folder_id="R1", position=0, retention="delete_after_publish",
                         assign={"accounts": [["tiktok", t_acc.id]], "groups": []})
    p_link = CmDriveLink(owner_user_id=owner.id, email="me@gmail.com", refresh_token_enc=encrypt_secret("p"),
                         root_folder_id="RP", position=0)
    d_link = CmDriveLink(owner_user_id=owner.id, email="Team@gmail.com", refresh_token_enc=encrypt_secret("d"),
                         root_folder_id="R1", position=1, assign={"accounts": [["tiktok", p_acc.id]], "groups": []})
    db.add_all([t_link, p_link, d_link])
    await db.flush()
    p1 = await _post(db, owner=owner, by=owner, archive={"video_id": "v1", "video_ours": True}, targets=[])
    p2 = await _post(db, org=team, by=owner, archive={"video_id": "v2", "video_ours": True}, targets=[])
    p3 = await _post(db, owner=owner, by=owner, archive={"video_id": "v3", "link_id": d_link.id}, targets=[])
    p4 = await _post(db, owner=owner, by=owner, archive={"conte": {"titre": "x"}}, targets=[])     # rien dans un Drive
    await db.commit()
    ids = SimpleNamespace(t=t_link.id, p=p_link.id, d=d_link.id, posts=[p1.id, p2.id, p3.id, p4.id],
                          t_acc=t_acc.id, p_acc=p_acc.id)
    async with Client(db) as c:
        rep = (await _service(c.http).post(URL, json={"dry_run": False})).json()
    assert rep["applique"] is True, rep["bloquants"]
    team_rep = rep["equipes"][0]
    assert sorted((a["publication"], a["lien"]) for a in team_rep["archives_rattachees_a_leur_drive"]) == \
        sorted([(ids.posts[0], ids.p), (ids.posts[1], ids.t)])
    links = [(await db.get(CmPost, pid)).archive.get("link_id") for pid in ids.posts]
    assert links == [ids.p, ids.t, ids.t, None]
    t = await db.get(CmDriveLink, ids.t)
    assert await db.get(CmDriveLink, ids.d) is None
    assert t.retention == "keep" and t.position == 0 and (await db.get(CmDriveLink, ids.p)).position == 1
    assert t.assign == {"accounts": [["tiktok", ids.t_acc], ["tiktok", ids.p_acc]], "groups": []}
    item = team_rep["doublons"]["drive"][0]
    assert sorted(item["reglages_differents"]) == ["assign", "retention"]
    assert any(w["controle"] == "drive_en_double_aux_reglages_differents" and w["lien"] == ids.t for w in rep["a_verifier"])


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_waits_for_concurrent_writes(pg_engine, pg_session, cmenv, tiktok, monkeypatch):
    """Tables verrouillées en écriture pendant la migration : une écriture en cours qui ne finit pas à temps fait
    refuser la migration (rien n'est écrit) au lieu de laisser une ligne dans l'équipe ou de fausser les comptes."""
    from src.services import cm_fusion
    monkeypatch.setattr(cm_fusion, "LOCK_TIMEOUT", "300ms")
    db = pg_session
    await _user(db, "a@t.dev")
    owner = await _user(db, "owner@t.dev")
    team = await _org(db, owner)
    acc = await _ig(db, org=team, by=owner, ig_id="ig-1", username="kiwi")
    await db.commit()
    team_id, acc_id = team.id, acc.id
    async with AsyncSession(pg_engine) as other:
        # Une tâche de fond en train d'écrire un commentaire dans l'équipe (transaction pas encore validée).
        other.add(CmComment(organization_id=team_id, platform="instagram", account_id=acc_id, external_id="c-1",
                            text="Bravo"))
        await other.flush()
        async with Client(db) as c:
            r = await _service(c.http).post(URL, json={"dry_run": False})
        assert r.status_code == 409, r.text
        assert [b["controle"] for b in r.json()["detail"]["bloquants"]] == ["tables_occupees"]
        await other.commit()
    assert await _count(db, InstagramAccount, InstagramAccount.organization_id == team_id) == 1
    async with Client(db) as c:
        rep = (await _service(c.http).post(URL, json={"dry_run": False})).json()
    assert rep["applique"] is True, rep["bloquants"]
    assert rep["equipes"][0]["deplacees"]["cm_comments"] == 1
    assert await _count(db, CmComment, CmComment.organization_id.is_not(None)) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_waits_for_a_team_being_changed(pg_engine, pg_session, cmenv, tiktok, monkeypatch):
    """Une équipe modifiée au même moment sur chapote.fr (ligne verrouillée) : même refus « tables_occupees » au bout
    de l'attente, jamais une erreur 500."""
    from src.services import cm_fusion
    monkeypatch.setattr(cm_fusion, "LOCK_TIMEOUT", "300ms")
    db = pg_session
    await _user(db, "a@t.dev")
    owner = await _user(db, "owner@t.dev")
    team = await _org(db, owner)
    await _ig(db, org=team, by=owner, ig_id="ig-1", username="kiwi")
    await db.commit()
    team_id = team.id
    async with AsyncSession(pg_engine) as other:
        org = (await other.execute(select(Organization).where(Organization.id == team_id).with_for_update())).scalar_one()
        org.name = "Renommée"
        await other.flush()
        async with Client(db) as c:
            r = await _service(c.http).post(URL, json={"dry_run": False})
        assert r.status_code == 409, r.text
        assert [b["controle"] for b in r.json()["detail"]["bloquants"]] == ["tables_occupees"]
        await other.commit()
    assert await _count(db, InstagramAccount, InstagramAccount.organization_id == team_id) == 1
