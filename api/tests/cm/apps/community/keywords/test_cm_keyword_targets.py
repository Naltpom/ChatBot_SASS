"""cm.chapote.fr : routes des mots-clés d'après les capacités des adaptateurs (GET /inbox/keyword-targets, règles).
Plateforme factice avec sa table propre (test_cm_keywords_generic.py) ; vraie base."""
from datetime import timedelta

import pytest

from src.core.time import utcnow
from src.models.cm import CmComment, CmGroup, CmGroupAccount, FacebookPage, LinkedInAccount, ThreadsAccount
from src.models.cm_podcast import CmPodcastShow
from src.models.youtube import YouTubeAccount
from src.cm.apps.community.keywords import service as kw
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.cm import platforms
from src.services import threads_service as th
from src.services import youtube_service as yt

from purge_helpers import tiktok_account
from helpers.cm import _ig_api, cmenv  # noqa: F401  (fixture)
from helpers.cm_keywords_generic import KwfakeAccount, kwfake  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user

RULES = "/api/cm/inbox/keyword-rules"
TARGETS = "/api/cm/inbox/keyword-targets"


async def _ig(db, u):
    acc = await _ig_api(db, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    await db.flush()
    return acc


def _yt(u, channel_id="UC1"):
    return YouTubeAccount(owner_user_id=u.id, channel_id=channel_id, title="Ghost", scopes=yt.SCOPE_FORCE_SSL)


# Un compte par plateforme du registre : une plateforme ajoutée sans fabrique fait échouer le test qui les parcourt.
MAKERS = {
    "youtube": lambda u: _yt(u),
    "threads": lambda u: ThreadsAccount(owner_user_id=u.id, threads_user_id="th1", username="ghost.th", scopes=th.SCOPES),
    "facebook": lambda u: FacebookPage(owner_user_id=u.id, page_id="p1", name="Ghost", scopes=fb.SCOPES),
    "tiktok": lambda u: tiktok_account(u.id, "oid-ghost", "a", "r", timedelta(hours=1)),
    "linkedin": lambda u: LinkedInAccount(owner_user_id=u.id, author_urn="urn:li:person:1", member_sub="1", name="Ghost"),
    "podcast": lambda u: CmPodcastShow(owner_user_id=u.id, slug="ghost", guid="00000000-0000-0000-0000-000000000001",
                                       title="Ghost", description="Contes", author="Ghost", owner_email="g@t.dev"),
}


async def _account(db, u, name):
    if name == "instagram":
        return await _ig(db, u)
    acc = MAKERS[name](u)
    db.add(acc)
    await db.flush()
    return acc


def _body(accounts=(), **kw_):
    return {"words": ["beta"], "messages": ["lien"], "public_replies": ["@{pseudo} regarde"], "accounts": list(accounts),
            "auto": True, **kw_}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_registry_accounts_accepted_or_refused(pg_session, cmenv):
    """Chaque plateforme du registre : un compte d'une plateforme à déclencheur est proposé et accepté pour chacun de
    ses déclencheurs ; les autres (TikTok…) ne sont ni proposés ni acceptés."""
    u = await _user(pg_session, "a@t.dev")
    accs = {a.name: await _account(pg_session, u, a.name) for a in platforms.ALL}
    await pg_session.commit()
    keyed = {a.name for a in platforms.ALL if a.keyword_triggers}
    assert {"instagram", "facebook", "youtube", "threads"} <= keyed and "tiktok" not in keyed
    async with Client(pg_session) as c:
        h = c.as_(u)
        got = (await h.get(TARGETS)).json()
        assert sorted(got["accounts"]) == sorted(f"{p}:{accs[p].id}" for p in keyed)
        assert set(got["platforms"]) == keyed
        for a in platforms.ALL:
            key = f"{a.name}:{accs[a.name].id}"
            if not a.keyword_triggers:
                r = await h.post(RULES, json=_body([key]))
                assert r.status_code == 400, (a.name, r.text)
                assert "Instagram" not in r.text
                continue
            for t in a.keyword_triggers:
                r = await h.post(RULES, json=_body([key], triggers=[t]))
                assert r.status_code == 201, (a.name, t, r.text)
                assert r.json()["triggers"] == [t] and r.json()["accounts"] == [key]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_targets_platforms_shape(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        got = (await c.as_(u).get(TARGETS)).json()
    assert got["accounts"] == [] and got["groups"] == []
    assert got["platforms"]["instagram"] == {"triggers": ["comment", "dm"], "replies": {"comment": ["dm", "public"], "dm": ["dm"]}}
    assert got["platforms"]["facebook"] == got["platforms"]["instagram"]
    assert got["platforms"]["youtube"] == {"triggers": ["comment"], "replies": {"comment": ["public"]}}
    assert got["platforms"]["threads"] == got["platforms"]["youtube"]
    assert "tiktok" not in got["platforms"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_fake_platform_rule_created_by_route(pg_session, cmenv, kwfake):
    """Plateforme factice ajoutée au registre (boîte de réception, `reply_comment` seul) : proposée, règle créée par la
    route avec une réponse publique seule, et la réponse part par son adaptateur."""
    u = await _user(pg_session, "a@t.dev")
    acc = KwfakeAccount(owner_user_id=u.id, fake_id="f1", username="studio.fake")
    pg_session.add(acc)
    await pg_session.commit()
    key = f"kwfake:{acc.id}"
    async with Client(pg_session) as c:
        h = c.as_(u)
        got = (await h.get(TARGETS)).json()
        assert got["accounts"] == [key]
        assert got["platforms"]["kwfake"] == {"triggers": ["comment"], "replies": {"comment": ["public"]}}
        r = await h.post(RULES, json={"words": ["beta"], "messages": ["lien"], "accounts": [key]})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "public_missing"
        r = await h.post(RULES, json={"words": ["beta"], "public_replies": ["@{pseudo} ok"], "accounts": [key], "auto": True})
        assert r.status_code == 201, r.text
        assert r.json()["messages"] == [] and r.json()["triggers"] == ["comment"]
    pg_session.add(CmComment(owner_user_id=u.id, platform="kwfake", account_id=acc.id, external_id="k1", text="BETA",
                             author="lea", author_id="id-lea", status="new", published_at=utcnow() - timedelta(minutes=5),
                             media_id="m1"))
    await pg_session.commit()
    await kw.auto_due(pg_session)
    assert kwfake.calls == [("k1", "@lea ok")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_youtube_public_only_and_trigger_checks(pg_session, cmenv):
    """Chaîne YouTube : règle à réponse publique seule enregistrée ; messages privés reçus, message privé seul, aucun
    texte ou déclencheur inconnu : 400. Un groupe Instagram + YouTube sert les deux déclencheurs."""
    u = await _user(pg_session, "a@t.dev")
    ytacc = _yt(u)
    pg_session.add(ytacc)
    igacc = await _ig(pg_session, u)
    yt_group, mixed = CmGroup(owner_user_id=u.id, name="YouTube"), CmGroup(owner_user_id=u.id, name="Tout")
    pg_session.add_all([yt_group, mixed])
    await pg_session.flush()
    pg_session.add_all([CmGroupAccount(group_id=yt_group.id, platform="youtube", account_id=ytacc.id),
                        CmGroupAccount(group_id=mixed.id, platform="youtube", account_id=ytacc.id),
                        CmGroupAccount(group_id=mixed.id, platform="instagram", account_id=igacc.id)])
    await pg_session.commit()
    key = f"youtube:{ytacc.id}"
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.post(RULES, json={"words": ["lien"], "public_replies": ["@{pseudo} dans la description"], "accounts": [key]})
        assert r.status_code == 201, r.text
        assert r.json()["messages"] == [] and r.json()["public_replies"] == ["@{pseudo} dans la description"]

        r = await h.post(RULES, json=_body([key], triggers=["dm"]))
        assert r.status_code == 400 and r.json()["detail"]["code"] == "unsupported_trigger"
        assert r.json()["detail"]["trigger"] == "dm"
        r = await h.post(RULES, json=_body(groups=[yt_group.id], triggers=["comment", "dm"]))
        assert r.status_code == 400 and r.json()["detail"]["code"] == "unsupported_trigger"
        r = await h.post(RULES, json=_body(groups=[mixed.id], triggers=["dm", "comment"]))
        assert r.status_code == 201 and r.json()["triggers"] == ["comment", "dm"]

        r = await h.post(RULES, json={"words": ["beta"], "messages": ["lien"], "accounts": [key]})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "public_missing"
        r = await h.post(RULES, json={"words": ["beta"], "accounts": [key]})
        assert r.status_code == 400
        for bad in ([], ["sms"]):
            r = await h.post(RULES, json=_body([key], triggers=bad))
            assert r.status_code == 400 and r.json()["detail"]["code"] == "unknown_trigger"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_patch_without_triggers_keeps_them(pg_session, cmenv):
    """Un PATCH sans `triggers` (application déjà installée) garde ceux de la règle ; règle Instagram à réponse
    publique seule permise ; déclencheur des messages privés sans message privé : 400."""
    u = await _user(pg_session, "a@t.dev")
    igacc = await _ig(pg_session, u)
    await pg_session.commit()
    key = f"instagram:{igacc.id}"
    async with Client(pg_session) as c:
        h = c.as_(u)
        rule = (await h.post(RULES, json=_body([key], triggers=["comment", "dm"]))).json()
        assert rule["triggers"] == ["comment", "dm"]
        url = f"{RULES}/{rule['id']}"
        for patch in ({"auto": True}, {"words": ["promo"]}, {"accounts": [key]}, {"public_replies": []}):
            r = await h.patch(url, json=patch)
            assert r.status_code == 200 and r.json()["triggers"] == ["comment", "dm"], (patch, r.text)
        assert (await h.get(RULES)).json()[0]["triggers"] == ["comment", "dm"]
        r = await h.patch(url, json={"messages": [], "public_replies": ["@{pseudo} vu"]})
        assert r.status_code == 400 and r.json()["detail"] == {
            "code": "dm_missing", "trigger": "dm", "message": "Écrivez le message privé."}
        r = await h.patch(url, json={"triggers": ["comment"], "messages": [], "public_replies": ["@{pseudo} vu"]})
        assert r.status_code == 200 and r.json()["triggers"] == ["comment"] and r.json()["messages"] == []
        r = await h.post(RULES, json={"words": ["code"], "public_replies": ["@{pseudo} code"], "accounts": [key]})
        assert r.status_code == 201 and r.json()["messages"] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_contact_list_private_reply_from_adapter_window(pg_session, cmenv, monkeypatch):
    """Liste « À contacter » : réponse privée possible d'après la fenêtre de l'adaptateur ; YouTube : jamais."""
    u = await _user(pg_session, "a@t.dev")
    igacc = await _ig(pg_session, u)
    ytacc = _yt(u)
    pg_session.add(ytacc)
    await pg_session.flush()

    def comment(platform, acc, ext, author, minutes):
        return CmComment(owner_user_id=u.id, platform=platform, account_id=acc.id, external_id=ext, text="BETA",
                         author=author, author_id=f"id-{author}", status="new",
                         published_at=utcnow() - timedelta(minutes=minutes), media_id="m1")
    pg_session.add_all([comment("instagram", igacc, "i1", "lea", 5), comment("instagram", igacc, "i2", "tom", 90),
                        comment("youtube", ytacc, "y1", "ana", 5)])
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        rid = (await h.post(RULES, json=_body([f"instagram:{igacc.id}", f"youtube:{ytacc.id}"]))).json()["id"]
        people = {p["author"]: p["can_private_reply"] for p in (await h.get(f"/api/cm/inbox/keyword?rule_id={rid}")).json()}
        assert people == {"lea": True, "tom": True, "ana": False}
        monkeypatch.setattr(type(platforms.get("instagram")), "private_reply_window", timedelta(hours=1))
        people = {p["author"]: p["can_private_reply"] for p in (await h.get(f"/api/cm/inbox/keyword?rule_id={rid}")).json()}
        assert people == {"lea": True, "tom": False, "ana": False}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_rule_needs_auto_and_plain_message(pg_session, cmenv):
    """Messages privés reçus : « Auto » exigé au choix (le couper ensuite reste permis), et un message sans pseudo ni
    référence ; un groupe encore vide peut être visé."""
    u = await _user(pg_session, "a@t.dev")
    igacc = await _ig(pg_session, u)
    empty = CmGroup(owner_user_id=u.id, name="À venir")
    pg_session.add(empty)
    await pg_session.commit()
    key = f"instagram:{igacc.id}"
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.post(RULES, json=_body([key], triggers=["comment", "dm"], auto=False))
        assert r.status_code == 400 and r.json()["detail"]["code"] == "dm_needs_auto"
        r = await h.post(RULES, json=_body([key], triggers=["comment", "dm"], messages=["Salut {pseudo}"]))
        assert r.status_code == 400 and r.json()["detail"]["code"] == "dm_plain_missing"
        r = await h.post(RULES, json=_body([key], triggers=["comment", "dm"], messages=["Salut {pseudo}", "Le lien"]))
        assert r.status_code == 201, r.text
        rid = r.json()["id"]
        assert (await h.patch(f"{RULES}/{rid}", json={"auto": False})).status_code == 200
        r = await h.patch(f"{RULES}/{rid}", json={"triggers": ["dm"]})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "dm_needs_auto"
        r = await h.post(RULES, json=_body(groups=[empty.id]))
        assert r.status_code == 201, r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_contact_list_public_only_rule(pg_session, cmenv):
    """Liste à contacter d'une règle à réponse publique seule : la réponse prête ; règle des messages privés seulement :
    personne (aucun commentaire ne la déclenche)."""
    u = await _user(pg_session, "a@t.dev")
    ytacc = _yt(u)
    igacc = await _ig(pg_session, u)
    pg_session.add(ytacc)
    await pg_session.flush()
    pg_session.add_all([
        CmComment(owner_user_id=u.id, platform="youtube", account_id=ytacc.id, external_id="y1", text="le lien svp",
                  author="lea", author_id="id-lea", status="new", published_at=utcnow() - timedelta(minutes=5), media_id="v1"),
        CmComment(owner_user_id=u.id, platform="instagram", account_id=igacc.id, external_id="i1", text="lien", author="tom",
                  author_id="id-tom", status="new", published_at=utcnow() - timedelta(minutes=5), media_id="m1")])
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.post(RULES, json={"words": ["lien"], "public_replies": ["@{pseudo} dans la description"],
                                      "accounts": [f"youtube:{ytacc.id}"]})
        assert r.status_code == 201, r.text
        people = (await h.get(f"/api/cm/inbox/keyword?rule_id={r.json()['id']}")).json()
        assert [(p["author"], p["message"], p["missing_refs"]) for p in people] == [("lea", "@lea dans la description", [])]
        r = await h.post(RULES, json=_body([f"instagram:{igacc.id}"], words=["lien"], triggers=["dm"]))
        assert r.status_code == 201, r.text
        assert (await h.get(f"/api/cm/inbox/keyword?rule_id={r.json()['id']}")).json() == []
