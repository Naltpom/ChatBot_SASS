"""cm.chapote.fr : réponses automatiques par mot-clé (onglet Commentaires → Mot-clé). API Instagram simulée ; vraie base."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmComment, CmKeywordSend
from src.services import cm_keywords as kw
from src.services import instagram_service as ig

from test_cm import _ig_api, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user


def test_matching_ignores_case_and_accents_whole_word():
    w = ["BETA"]
    for t in ("BETA", "beta", "Bêta !", "je veux la bêta stp", "#beta", "BETA🙏", "beta, merci"):
        assert kw.matches(t, w), t
    for t in ("alphabetaxx", "betas", "bet a", "", None):
        assert not kw.matches(t, w), t
    assert kw.matches("Je veux la partition", ["sheet", "partition"])
    assert kw.matches("SHEET please", ["sheet"]) and kw.matches("Ça m'intéresse", ["ca m'interesse"])
    assert kw.clean_words([" BETA ", "bêta", "beta", "x", "Sheet music"]) == ["BETA", "Sheet music"]
    assert kw.render("Salut {pseudo} !", "@lea") == "Salut lea !"
    assert kw.pick(["a {pseudo}", "b {pseudo}"], "lea") in ("a lea", "b lea") and kw.pick([], "lea") is None
    assert {kw.pick(["a", "b", "c"], "x") for _ in range(200)} == {"a", "b", "c"}      # tirage au hasard


def _c(u, acc, ext, text, author, minutes=5, **kw_):
    return CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id=ext, text=text, author=author,
                     author_id=kw_.pop("author_id", author), status="new", published_at=utcnow() - timedelta(minutes=minutes),
                     media_id="m1", **kw_)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rules_crud_and_auto_send_once_per_person(pg_session, cmenv, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    other = await _user(pg_session, "b@t.dev")
    pg_session.add_all([
        _c(u, acc, "c1", "BETA 🙏", "lea", 30),
        _c(u, acc, "c2", "je veux la bêta", "lea", 20),              # même personne : un seul message
        _c(u, acc, "c3", "Bêta !", "tom", 10),
        _c(u, acc, "c4", "Magnifique", "ana", 8),                     # pas le mot
        _c(u, acc, "c5", "beta", "old", 60 * 24 * 8),                 # plus de 7 jours : Instagram refuse
        _c(u, acc, "c6", "BETA", "ghosthands.music", 3),              # le compte lui-même
        _c(u, acc, "c7", "alphabetaxx", "zoe", 2),                    # pas en mot entier
    ])
    await pg_session.commit()
    sent = []

    async def private(token, uid, cid, text):
        if cid == "fail":
            raise ig.InstagramError("boom", code="x")
        sent.append(("private", cid, text))
        return "dm"

    async def reply(token, cid, text):
        sent.append(("reply", cid, text))
        return "r"
    async def conv_with(token, ig_user_id, user_id):
        # tom a déjà écrit au compte ; lea jamais (son message privé arrivera dans ses demandes de messages).
        if user_id == "tom":
            return [{"id": "cv1", "messages": {"data": [{"id": "m1", "from": {"id": user_id}}]}}]
        if user_id == "max":
            raise ig.InstagramError("boom", code="x")
        return []
    monkeypatch.setattr(ig, "private_reply", private)
    monkeypatch.setattr(ig, "reply_comment", reply)
    monkeypatch.setattr(ig, "conversation_with", conv_with)
    async with Client(pg_session) as c:
        h = c.as_(u)
        assert (await h.post("/api/cm/inbox/keyword-rules", json={"words": ["x"], "messages": ["m"]})).status_code == 400
        body = {
            "words": ["BETA", "bêta"], "messages": ["Salut {pseudo} ! Le lien : https://cm.chapote.fr", " "],
            "public_replies": ["@{pseudo} check tes messages !", "@{pseudo} regarde tes messages privés"],
            "public_replies_new": ["@{pseudo} regarde tes demandes de messages"], "auto": False}
        # Jamais « tous les comptes » : sans compte ni groupe choisi, refusé.
        assert (await h.post("/api/cm/inbox/keyword-rules", json=body)).status_code == 400
        r = await h.post("/api/cm/inbox/keyword-rules", json={**body, "accounts": [f"instagram:{acc.id}"]})
        assert r.status_code == 201, r.text
        rule = r.json()
        assert rule["words"] == ["BETA"] and rule["accounts"] == [f"instagram:{acc.id}"] and rule["groups"] == [] and rule["sent"] == 0
        assert rule["messages"] == ["Salut {pseudo} ! Le lien : https://cm.chapote.fr"] and len(rule["public_replies"]) == 2
        assert rule["public_replies_new"] == ["@{pseudo} regarde tes demandes de messages"]
        # Liste à contacter à la main : une ligne par personne, accents et casse ignorés.
        people = (await h.get(f"/api/cm/inbox/keyword?rule_id={rule['id']}")).json()
        assert sorted(p["author"] for p in people) == ["lea", "old", "tom"]
        assert {p["author"]: p["count"] for p in people}["lea"] == 2
        assert sorted(p["author"] for p in (await h.get("/api/cm/inbox/keyword?word=beta")).json()) == ["lea", "old", "tom"]
        # Pas d'envoi tant que « Auto » est coupé.
        await kw.auto_due(pg_session)
        assert sent == []
        r = await h.patch(f"/api/cm/inbox/keyword-rules/{rule['id']}", json={"auto": True})
        assert r.status_code == 200 and r.json()["auto"] is True
        # Un autre espace ne voit ni ne modifie la règle.
        h2 = c.as_(other)
        assert (await h2.get("/api/cm/inbox/keyword-rules")).json() == []
        assert (await h2.patch(f"/api/cm/inbox/keyword-rules/{rule['id']}", json={"auto": False})).status_code == 404
        assert (await h2.get(f"/api/cm/inbox/keyword?rule_id={rule['id']}")).status_code == 404
        h = c.as_(u)
    await kw.auto_due(pg_session, account_ids={acc.id + 1000})          # webhook d'un autre compte : rien
    assert sent == []
    await kw.auto_due(pg_session, account_ids={acc.id})                 # webhook de ce compte : envoi immédiat
    privates = [x for x in sent if x[0] == "private"]
    assert sorted(x[1] for x in privates) == ["c1", "c3"]
    assert ("private", "c3", "Salut tom ! Le lien : https://cm.chapote.fr") in sent
    assert {x for x in sent if x[0] == "reply" and x[1] == "c3"} <= {("reply", "c3", "@tom check tes messages !"),
                                                                    ("reply", "c3", "@tom regarde tes messages privés")}
    assert len([x for x in sent if x[0] == "reply"]) == 2
    assert ("reply", "c1", "@lea regarde tes demandes de messages") in sent          # premier contact
    # Rejoué : personne ne reçoit un 2ᵉ message, même pour un nouveau commentaire.
    pg_session.add(_c(u, acc, "c8", "beta encore", "tom", 1))
    pg_session.add(_c(u, acc, "fail", "BETA", "max", 1))
    await pg_session.commit()
    sent.clear()
    await kw.auto_due(pg_session)
    assert [x[1] for x in sent] == []                                   # « max » : envoi refusé, noté
    rows = (await pg_session.execute(select(CmKeywordSend).order_by(CmKeywordSend.id))).scalars().all()
    assert [(r.author, r.error is None, r.first_contact) for r in rows] == [("lea", True, True), ("tom", True, False), ("max", False, None)]
    await kw.auto_due(pg_session)
    assert sent == []                                                   # pas retenté
    async with Client(pg_session) as c:
        h = c.as_(u)
        got = (await h.get("/api/cm/inbox/keyword-rules")).json()[0]
        assert got["sent"] == 2 and got["failed"] == 1 and got["last_sent_at"]
        hist = (await h.get(f"/api/cm/inbox/keyword-rules/{rule['id']}/sends")).json()
        assert [x["author"] for x in hist][-1] == "lea" and any(x["error"] for x in hist)
        assert {x["author"]: x["first_contact"] for x in hist} == {"lea": True, "tom": False, "max": None}
        # Comptes : seulement ceux de l'espace, Instagram.
        assert (await h.patch(f"/api/cm/inbox/keyword-rules/{rule['id']}", json={"accounts": ["instagram:99999"]})).status_code == 400
        r = await h.patch(f"/api/cm/inbox/keyword-rules/{rule['id']}", json={"accounts": [f"instagram:{acc.id}"]})
        assert r.json()["accounts"] == [f"instagram:{acc.id}"]
        assert (await h.patch(f"/api/cm/inbox/keyword-rules/{rule['id']}", json={"accounts": []})).status_code == 400
        assert (await h.delete(f"/api/cm/inbox/keyword-rules/{rule['id']}")).status_code == 200
        assert (await h.get("/api/cm/inbox/keyword-rules")).json() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_auto_waits_for_messages_permission(pg_session, cmenv, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)                                  # sans la permission « messages »
    pg_session.add(_c(u, acc, "c1", "BETA", "lea"))
    await pg_session.commit()
    sent = []

    async def private(*a):
        sent.append(a)
    monkeypatch.setattr(ig, "private_reply", private)
    async with Client(pg_session) as c:
        h = c.as_(u)
        assert (await h.post("/api/cm/inbox/keyword-rules", json={"words": ["beta"], "messages": ["lien"], "auto": True,
                                                                  "accounts": [f"instagram:{acc.id}"]})).status_code == 201
    await kw.auto_due(pg_session)
    assert sent == [] and (await pg_session.execute(select(CmKeywordSend))).scalars().all() == []
    assert acc.id in await kw.auto_accounts(pg_session)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_targets_groups_not_other_accounts(pg_session, cmenv, monkeypatch):
    """Un 2ᵉ compte (gaming) où quelqu'un écrit « gros beta » : la règle de la bêta ne s'y applique pas."""
    from src.models.cm import CmGroup, CmGroupAccount, InstagramAccount
    from src.services.crypto import encrypt_secret
    u = await _user(pg_session, "a@t.dev")
    other = await _user(pg_session, "b@t.dev")
    pro = await _ig_api(pg_session, u)
    pro.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    gaming = InstagramAccount(owner_user_id=u.id, mode="api", ig_user_id="999", username="gaming.clips", scopes=pro.scopes,
                              access_token_enc=encrypt_secret("IG2"), access_token_expires_at=utcnow() + timedelta(days=50))
    pg_session.add(gaming)
    await pg_session.flush()
    g = CmGroup(owner_user_id=u.id, name="Pro")
    g_other = CmGroup(owner_user_id=other.id, name="Ailleurs")
    pg_session.add_all([g, g_other])
    await pg_session.flush()
    pg_session.add(CmGroupAccount(group_id=g.id, platform="instagram", account_id=pro.id))
    pg_session.add_all([_c(u, pro, "p1", "BETA", "lea"), _c(u, gaming, "g1", "t'es un gros beta", "kevin")])
    await pg_session.commit()
    sent = []

    async def private(token, uid, cid, text):
        sent.append(cid)

    async def conv_with(*a):
        return []
    monkeypatch.setattr(ig, "private_reply", private)
    monkeypatch.setattr(ig, "conversation_with", conv_with)
    async with Client(pg_session) as c:
        h = c.as_(u)
        base = {"words": ["beta"], "messages": ["lien"], "auto": True}
        assert (await h.post("/api/cm/inbox/keyword-rules", json={**base, "groups": [g_other.id]})).status_code == 400
        r = await h.post("/api/cm/inbox/keyword-rules", json={**base, "groups": [g.id]})
        assert r.status_code == 201 and r.json()["groups"] == [g.id] and r.json()["accounts"] == []
        rid = r.json()["id"]
        assert [p["author"] for p in (await h.get(f"/api/cm/inbox/keyword?rule_id={rid}")).json()] == ["lea"]
    await kw.auto_due(pg_session)
    assert sent == ["p1"]                                               # le compte gaming n'est pas visé
    # Le compte gaming entre dans le groupe : la règle le suit (sans la modifier).
    pg_session.add(CmGroupAccount(group_id=g.id, platform="instagram", account_id=gaming.id))
    await pg_session.commit()
    await kw.auto_due(pg_session)
    assert sent == ["p1", "g1"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_shared_access_sees_and_edits_keywords_with_permission(pg_session, cmenv, monkeypatch):
    """Toto partage @pro avec Tata : Tata voit les mots-clés de @pro (pas ceux de ses autres comptes) et ne les
    modifie qu'avec la permission « Peut modifier les mots-clés » ; Lecture seule : jamais."""
    from src.models.cm import InstagramAccount
    from src.services.crypto import encrypt_secret
    monkeypatch.setattr("src.services.cm_share.send_account_email", lambda *a, **k: None)
    toto = await _user(pg_session, "toto@t.dev")
    tata = await _user(pg_session, "tata@t.dev")
    pro = await _ig_api(pg_session, toto)
    perso = InstagramAccount(owner_user_id=toto.id, mode="api", ig_user_id="888", username="toto.perso", scopes=ig.SCOPES,
                             access_token_enc=encrypt_secret("IG3"), access_token_expires_at=utcnow() + timedelta(days=50))
    pg_session.add(perso)
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(toto).post("/api/cm/sharing/give", json={"email": "tata@t.dev", "role": "editor",
                                                                 "accounts": [{"platform": "instagram", "account_id": pro.id}]})
        assert r.status_code == 200, r.text
        # Aucune équipe : le groupe est dans le tiroir de Toto (null pour lui) ; -<Toto> le désigne pour tous les deux.
        assert r.json()["org_id"] is None
        org, gid = -toto.id, r.json()["group"]["id"]
        assert r.json()["share"]["keywords"] is False
        inv = next(i for i in (await c.as_(tata).get("/api/cm/invitations")).json() if i["group_id"] == gid)
        assert (await c.as_(tata).post(f"/api/cm/invitations/{inv['id']}/accept")).status_code == 200
        h = c.as_(toto)
        base = {"words": ["beta"], "messages": ["lien"], "auto": True}
        r1 = (await h.post(f"/api/cm/inbox/keyword-rules?org_id={org}", json={**base, "accounts": [f"instagram:{pro.id}"]})).json()
        r2 = (await h.post(f"/api/cm/inbox/keyword-rules?org_id={org}", json={**base, "words": ["promo"],
                                                                             "accounts": [f"instagram:{perso.id}"]})).json()
        assert r1["can_edit"] and r2["can_edit"]
        # Tata, « Peut publier » sans la permission : voit le mot-clé de @pro, en lecture seule.
        t = c.as_(tata)
        seen = (await t.get(f"/api/cm/inbox/keyword-rules?org_id={org}")).json()
        assert [x["id"] for x in seen] == [r1["id"]] and seen[0]["can_edit"] is False
        assert (await t.patch(f"/api/cm/inbox/keyword-rules/{r1['id']}?org_id={org}", json={"auto": False})).status_code == 403
        assert (await t.delete(f"/api/cm/inbox/keyword-rules/{r1['id']}?org_id={org}")).status_code == 403
        assert (await t.patch(f"/api/cm/inbox/keyword-rules/{r2['id']}?org_id={org}", json={"auto": False})).status_code == 404
        assert (await t.get(f"/api/cm/inbox/keyword?rule_id={r2['id']}&org_id={org}")).status_code == 404
        assert (await t.get(f"/api/cm/inbox/keyword-targets?org_id={org}")).json() == {"accounts": [], "groups": []}
        assert (await t.post(f"/api/cm/inbox/keyword-rules?org_id={org}", json={**base, "accounts": [f"instagram:{pro.id}"]})).status_code == 403
        # Toto lui donne la permission « mots-clés » : Tata modifie le mot-clé de @pro et en crée sur @pro ou le groupe.
        r = await c.as_(toto).patch("/api/cm/sharing/people/tata@t.dev", json={"role": "editor", "group_ids": [gid], "keywords": True})
        assert r.status_code == 200, r.text
        assert next(g for g in r.json()["groups"] if g["group_id"] == gid)["keywords"] is True
        t = c.as_(tata)
        assert (await t.get(f"/api/cm/inbox/keyword-targets?org_id={org}")).json() == {"accounts": [f"instagram:{pro.id}"], "groups": [gid]}
        assert (await t.get(f"/api/cm/inbox/keyword-rules?org_id={org}")).json()[0]["can_edit"] is True
        assert (await t.patch(f"/api/cm/inbox/keyword-rules/{r1['id']}?org_id={org}", json={"auto": False})).json()["auto"] is False
        assert (await t.post(f"/api/cm/inbox/keyword-rules?org_id={org}", json={**base, "groups": [gid]})).status_code == 201
        assert (await t.patch(f"/api/cm/inbox/keyword-rules/{r1['id']}?org_id={org}",
                              json={"accounts": [f"instagram:{perso.id}"]})).status_code == 400       # pas partagé
        # Lecture seule : la permission tombe.
        await c.as_(toto).patch("/api/cm/sharing/people/tata@t.dev", json={"role": "viewer", "group_ids": [gid], "keywords": True})
        t = c.as_(tata)
        rules = (await t.get(f"/api/cm/inbox/keyword-rules?org_id={org}")).json()
        assert len(rules) == 2 and not any(x["can_edit"] for x in rules)
        # Toto voit tout, et peut tout modifier.
        assert all(x["can_edit"] for x in (await c.as_(toto).get(f"/api/cm/inbox/keyword-rules?org_id={org}")).json())
