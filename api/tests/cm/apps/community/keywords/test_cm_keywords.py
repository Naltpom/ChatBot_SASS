"""cm.chapote.fr : réponses automatiques par mot-clé (onglet Commentaires → Mot-clé). API Instagram simulée ; vraie base."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmComment, CmKeywordRule, CmKeywordSend, CmPost, CmTarget
from src.cm.apps.community.keywords import service as kw
from src.services import instagram_service as ig

from helpers.cm import _ig_api, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user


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
                     media_id=kw_.pop("media_id", "m1"), **kw_)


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
    await kw.auto_due(pg_session, account_ids={("instagram", acc.id + 1000)})          # webhook d'un autre compte : rien
    assert sent == []
    await kw.auto_due(pg_session, account_ids={("instagram", acc.id)})                 # webhook de ce compte : envoi immédiat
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
async def test_auto_without_messages_permission_goes_to_routine(pg_session, cmenv, monkeypatch):
    """Instagram officiel sans la permission « messages » : comme inbox.act (effective_caps), la réponse privée de la
    règle est confiée à la routine (en file, via « rule:<id> »), jamais envoyée par l'API."""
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
        r = await h.post("/api/cm/inbox/keyword-rules", json={"words": ["beta"], "messages": ["lien"], "auto": True,
                                                              "accounts": [f"instagram:{acc.id}"]})
        assert r.status_code == 201
        rid = r.json()["id"]
    await kw.auto_due(pg_session)
    assert sent == []
    rows = (await pg_session.execute(select(CmKeywordSend))).scalars().all()
    assert [(x.author, x.error) for x in rows] == [("lea", None)]
    c1 = (await pg_session.execute(select(CmComment).where(CmComment.external_id == "c1"))).scalar_one()
    await pg_session.refresh(c1)
    assert c1.pending_action["type"] == "private_reply" and c1.pending_action["via"] == f"rule:{rid}"
    assert c1.pending_action["text"] == "lien" and c1.status == "new"
    assert ("instagram", acc.id) in await kw.auto_accounts(pg_session)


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
        got = (await t.get(f"/api/cm/inbox/keyword-targets?org_id={org}")).json()
        assert {k: got[k] for k in ("accounts", "groups")} == {"accounts": [], "groups": []}
        assert (await t.post(f"/api/cm/inbox/keyword-rules?org_id={org}", json={**base, "accounts": [f"instagram:{pro.id}"]})).status_code == 403
        # Toto lui donne la permission « mots-clés » : Tata modifie le mot-clé de @pro et en crée sur @pro ou le groupe.
        r = await c.as_(toto).patch("/api/cm/sharing/people/tata@t.dev", json={"role": "editor", "group_ids": [gid], "keywords": True})
        assert r.status_code == 200, r.text
        assert next(g for g in r.json()["groups"] if g["group_id"] == gid)["keywords"] is True
        t = c.as_(tata)
        got = (await t.get(f"/api/cm/inbox/keyword-targets?org_id={org}")).json()
        assert {k: got[k] for k in ("accounts", "groups")} == {"accounts": [f"instagram:{pro.id}"], "groups": [gid]}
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


# --------------------------------------------------------------------------
# Correspondance exacte, références, par publication, étiquettes, garde « never » (02/12/2026)
# --------------------------------------------------------------------------

def test_exact_match_rejects_real_false_positives():
    words = ["SHEET"]
    # Les 4 commentaires qui ont reçu le lien de la partition alors qu'ils la critiquaient (routine, 02/12/2026).
    for t in ("SHEET MUSIC SHOULD BE SPACED", "what is this sheet music there are no bar lines",
              "I have actual sheet, its different", "The sheet: 1+1"):
        assert not kw.matches_exact(t, words), t
        assert kw.matches(t, words), t                       # le mode « word » les prenait
    for t in ("SHEET", "Sheet please", "@ghosthands.music SHEET", "sheet!!", "SHEET 🙏🙏", "Shéet svp", "por favor sheet",
              "sheet, thanks", "  SHEET.  ", "sheet bitte"):
        assert kw.matches_exact(t, words), t
    for t in ("", None, "please", "sheets", "🙏", "@ghosthands.music"):
        assert not kw.matches_exact(t, words), t
    assert kw.matches_exact("Sheet music please", ["sheet music"]) and not kw.matches_exact("sheet", ["sheet music"])
    r = CmKeywordRule(words=["SHEET"], match="exact")
    assert kw.matches_rule("Sheet please", r) and not kw.matches_rule("The sheet: 1+1", r)
    r.match = "word"
    assert kw.matches_rule("The sheet: 1+1", r)
    assert kw.render("Hi {pseudo} {url_music}", "@lea", {"url_music": "https://m/1"}) == "Hi lea https://m/1"
    assert kw.render("Hi {pseudo} {url_music}", "@lea", {}) is None
    assert kw.pick(["a {url_music}", "b"], "lea", {}) == "b"                     # seule variante utilisable
    assert kw.pick(["a {url_music}"], "lea", {}) is None
    assert kw.pick(["x" * 400], "lea", None, 300) is None                        # trop longue une fois rendue


async def _ref_post(db, u, acc, ref, media, variant_of=None):
    p = CmPost(owner_user_id=u.id, title=ref, video_size=1, status="READY", ref=ref, variant_of=variant_of)
    db.add(p)
    await db.flush()
    db.add(CmTarget(post_id=p.id, platform="instagram", account_id=acc.id, scheduled_at=utcnow(), options={},
                    status="PUBLISHED", external_id=media, published_at=utcnow()))
    await db.flush()
    return p.id


def _rc(u, acc, ext, media, text, author, minutes):
    return CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id=ext, text=text, author=author,
                     author_id=f"id-{author}", status="new", published_at=utcnow() - timedelta(minutes=minutes), media_id=media)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_references_per_post_variant_media_and_missing(pg_session, cmenv):
    """Règle SHEET (exacte, par publication, {url_music}) sur un compte « routine » : la valeur vient de la
    publication, de sa publication principale (version d'essai) ou du média ; sans valeur : rien n'est envoyé ni noté,
    et la règle envoie dès que la valeur est posée."""
    from types import SimpleNamespace as NS
    from helpers.cm import _ig_routine, _service
    URL = "https://music.chapote.fr/s/clair-de-lune?i=piano"
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    main = await _ref_post(pg_session, u, acc, "ghost-hands/a", "111")
    await _ref_post(pg_session, u, acc, "ghost-hands/a~b", "222", variant_of=main)
    bare_post = await _ref_post(pg_session, u, acc, "ghost-hands/c", "333")
    pg_session.add_all([
        _rc(u, acc, "c1", "111", "SHEET", "lea", 50),
        _rc(u, acc, "c2", "222", "Sheet please", "lea", 40),                # autre publication : 2ᵉ message (per_post)
        _rc(u, acc, "c3", "333", "SHEET", "tom", 30),                       # publication sans valeur
        _rc(u, acc, "c4", "555", "@ghosthands.music SHEET", "ana", 20),     # ancien Reel : valeur du média
        _rc(u, acc, "c5", "111", "sheet!!", "lea", 10),                     # même personne, même publication
        _rc(u, acc, "c6", "111", "SHEET MUSIC SHOULD BE SPACED", "bob", 5),  # critique : pas une demande
    ])
    await pg_session.commit()
    uid, acc_id = u.id, acc.id
    async with Client(pg_session) as c:
        h = c.as_(NS(id=uid))
        assert (await h.post("/api/cm/references", json={"key": "url_music", "kind": "url"})).status_code == 201
        r = await h.put("/api/cm/references/values", json={"items": [
            {"key": "url_music", "post_id": main, "value": URL},
            {"key": "url_music", "account": f"instagram:{acc_id}", "media_id": "555", "value": URL + "&old=1"}]})
        assert all(x["ok"] for x in r.json())
        r = await h.post("/api/cm/inbox/keyword-rules", json={
            "words": ["SHEET"], "match": "exact", "per_post": True, "messages": ["Hi {pseudo}! Your sheet: {url_music}"],
            "public_replies": ["@{pseudo} check your DMs"], "accounts": [f"instagram:{acc_id}"], "auto": True})
        assert r.status_code == 201, r.text
        rule = r.json()
        assert rule["match"] == "exact" and rule["per_post"] is True and rule["flags"] == [] and rule["references"] == ["url_music"]
        prev = (await h.get(f"/api/cm/inbox/keyword-rules/{rule['id']}/preview")).json()
        assert {(x["external_id"], x["message"]) for x in prev["will_send"]} == {
            ("c1", f"Hi lea! Your sheet: {URL}"), ("c2", f"Hi lea! Your sheet: {URL}"),
            ("c4", f"Hi ana! Your sheet: {URL}&old=1")}
        assert [(x["external_id"], x["reason"]) for x in prev["skipped"]] == [("c3", "missing_reference:url_music")]
        states = {x["external_id"]: x["keyword"] for x in (await h.get("/api/cm/inbox/comments?limit=50")).json()}
        assert states["c1"] == {"rule_id": rule["id"], "state": "will_send"}
        assert states["c3"] == {"rule_id": rule["id"], "state": "missing_reference:url_music"}
        assert states["c6"] is None
        people = {p["author"]: p for p in (await h.get(f"/api/cm/inbox/keyword?rule_id={rule['id']}")).json()}
        assert people["tom"]["message"] is None and people["tom"]["missing_refs"] == ["url_music"]
        assert people["ana"]["message"] == f"Hi ana! Your sheet: {URL}&old=1" and people["ana"]["missing_refs"] == []
        assert "bob" not in people
    await kw.auto_due(pg_session)
    sends = (await pg_session.execute(select(CmKeywordSend).order_by(CmKeywordSend.id))).scalars().all()
    assert sorted((x.author, x.scope_key, x.error) for x in sends) == [("ana", "555", None), ("lea", "111", None),
                                                                       ("lea", "222", None)]
    rows = {x.external_id: x for x in (await pg_session.execute(select(CmComment))).scalars().all()}
    for x in rows.values():
        await pg_session.refresh(x)
    assert rows["c1"].pending_action["text"] == f"Hi lea! Your sheet: {URL}" and rows["c1"].pending_action["via"] == f"rule:{rule['id']}"
    assert rows["c2"].pending_action["text"] == f"Hi lea! Your sheet: {URL}"
    assert rows["c4"].pending_action["text"] == f"Hi ana! Your sheet: {URL}&old=1"
    assert rows["c3"].pending_action is None and rows["c3"].status == "new"           # rien en file, rien de noté
    assert rows["c5"].pending_action is None and rows["c6"].pending_action is None
    async with Client(pg_session) as c:
        h = c.as_(NS(id=uid))
        states = {x["external_id"]: x["keyword"] for x in (await h.get("/api/cm/inbox/comments?limit=50")).json()}
        assert states["c1"]["state"] == "queued" and states["c5"]["state"] == "already_sent"
        assert states["c3"]["state"] == "missing_reference:url_music"
        # La routine livre la réponse privée de la règle : cm lui-même → « contactée » (statut d'interface).
        s = _service(c.http)
        todo = {a["comment_id"]: a for a in (await s.get("/api/cm/routine/actions")).json()}
        assert todo["c1"]["via"] == f"rule:{rule['id']}" and todo["c1"]["type"] == "private_reply"
        assert (await s.post(f"/api/cm/routine/actions/{rows['c1'].id}/done", json={"ok": True})).status_code == 200
        # La valeur arrive pour la publication de tom : la règle envoie au tour suivant.
        r = await s.put("/api/cm/references/values", json={"items": [{"key": "url_music", "post_id": bare_post, "value": URL + "&c=1"}]})
        assert r.json()[0]["ok"]
    await pg_session.refresh(rows["c1"])
    assert rows["c1"].status == "contacted" and rows["c1"].agent_processed_at is None
    await kw.auto_due(pg_session)
    await pg_session.refresh(rows["c3"])
    assert rows["c3"].pending_action["text"] == f"Hi tom! Your sheet: {URL}&c=1"
    assert len((await pg_session.execute(select(CmKeywordSend))).scalars().all()) == 4


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_flag_trigger_and_never_guard(pg_session, cmenv, monkeypatch):
    """Une règle se déclenche sur ses mots OU une étiquette ; un commentaire « never » (spam…) ne reçoit jamais rien."""
    from types import SimpleNamespace as NS
    from src.models.cm import CmCommentFlag
    from src.cm.apps.community.flags import service as cm_flags
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    pg_session.add_all([
        _c(u, acc, "f1", "could you share the music sheet for this one?", "lea", 30),   # pas le mot seul : étiquette
        _c(u, acc, "f2", "SHEET", "spammer", 20),                                       # le mot, mais « spam »
        _c(u, acc, "f3", "SHEET", "tom", 10),
        _c(u, acc, "f4", "nice", "ana", 5),
    ])
    await pg_session.commit()
    flags = await cm_flags.ensure_system_flags(pg_session)
    ids = {x.external_id: x.id for x in (await pg_session.execute(select(CmComment))).scalars().all()}
    pg_session.add_all([CmCommentFlag(comment_id=ids["f1"], flag_id=flags["demande_contenu"].id, source="ai", value="sheet"),
                        CmCommentFlag(comment_id=ids["f2"], flag_id=flags["spam"].id, source="ai")])
    await pg_session.commit()
    sent = []

    async def private(token, uid_, cid, text):
        sent.append(cid)

    async def conv_with(*a):
        return []
    monkeypatch.setattr(ig, "private_reply", private)
    monkeypatch.setattr(ig, "conversation_with", conv_with)
    uid, acc_id = u.id, acc.id
    async with Client(pg_session) as c:
        h = c.as_(NS(id=uid))
        base = {"messages": ["lien"], "accounts": [f"instagram:{acc_id}"]}
        r = await h.post("/api/cm/inbox/keyword-rules", json={**base, "words": [], "flags": []})
        assert r.status_code == 400                                     # ni mot ni étiquette
        r = await h.post("/api/cm/inbox/keyword-rules", json={**base, "flags": ["inconnue"]})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "unknown_flag"
        r = await h.post("/api/cm/inbox/keyword-rules", json={**base, "words": ["sheet"], "match": "exact",
                                                              "flags": ["demande_contenu"], "auto": True})
        assert r.status_code == 201, r.text
        rid = r.json()["id"]
        assert r.json()["flags"] == ["demande_contenu"]
        prev = (await h.get(f"/api/cm/inbox/keyword-rules/{rid}/preview")).json()
        assert sorted(x["external_id"] for x in prev["will_send"]) == ["f1", "f3"]
        assert [(x["external_id"], x["reason"]) for x in prev["skipped"]] == [("f2", "reply_never")]
        states = {x["external_id"]: x["keyword"] for x in (await h.get("/api/cm/inbox/comments?limit=50")).json()}
        assert states["f2"]["state"] == "reply_never" and states["f1"]["state"] == "will_send" and states["f4"] is None
        # Une règle d'étiquettes seulement : mots vides permis.
        r = await h.patch(f"/api/cm/inbox/keyword-rules/{rid}", json={"words": []})
        assert r.status_code == 200 and r.json()["words"] == []
        prev = (await h.get(f"/api/cm/inbox/keyword-rules/{rid}/preview")).json()
        assert [x["external_id"] for x in prev["will_send"]] == ["f1"]
        r = await h.patch(f"/api/cm/inbox/keyword-rules/{rid}", json={"words": ["sheet"]})
    await kw.auto_due(pg_session)
    assert sorted(sent) == ["f1", "f3"]                                  # jamais f2 (spam)
    rows = (await pg_session.execute(select(CmKeywordSend))).scalars().all()
    assert sorted(x.author for x in rows) == ["lea", "tom"]
    f1 = await pg_session.get(CmComment, ids["f1"])
    await pg_session.refresh(f1)
    assert f1.status == "contacted" and f1.private_replied_at and f1.agent_processed_at is None    # cm lui-même


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_reply_cancelled_when_flag_turns_never(pg_session, cmenv, monkeypatch):
    """Réponse privée de la règle en file pour la routine, puis une personne pose « spam » : jamais livrée, envoi en
    échec (reply_blocked_by_flag)."""
    from types import SimpleNamespace as NS
    from helpers.cm import _ig_routine, _service
    from src.models.cm_admin import CmFeatureDefault
    pg_session.add(CmFeatureDefault(key="flags", enabled=True, updated_at=utcnow()))     # étiquettes pour tous
    await pg_session.commit()
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    pg_session.add(_c(u, acc, "k1", "SHEET", "lea", 5))
    await pg_session.commit()
    uid, acc_id = u.id, acc.id
    async with Client(pg_session) as c:
        h = c.as_(NS(id=uid))
        rid = (await h.post("/api/cm/inbox/keyword-rules", json={"words": ["sheet"], "messages": ["lien"], "auto": True,
                                                                 "accounts": [f"instagram:{acc_id}"]})).json()["id"]
    await kw.auto_due(pg_session)
    k1 = (await pg_session.execute(select(CmComment).where(CmComment.external_id == "k1"))).scalar_one()
    await pg_session.refresh(k1)
    assert k1.pending_action["via"] == f"rule:{rid}"
    kid = k1.id
    async with Client(pg_session) as c:
        h = c.as_(NS(id=uid))
        r = await h.post(f"/api/cm/inbox/comments/{kid}/flags", json={"flags": [{"key": "spam"}]})
        assert r.status_code == 200, r.text
        assert r.json()["pending"] is None and r.json()["error"] == "reply_blocked_by_flag"
        assert (await _service(c.http).get("/api/cm/routine/actions")).json() == []
        c.http.headers.pop("Authorization", None)
        st = {x["external_id"]: x["keyword"] for x in (await c.as_(NS(id=uid)).get("/api/cm/inbox/comments?status=all")).json()}
        assert st["k1"] == {"rule_id": rid, "state": "failed:reply_blocked_by_flag"}
    row = (await pg_session.execute(select(CmKeywordSend))).scalar_one()
    await pg_session.refresh(row)
    assert row.error == "reply_blocked_by_flag"


# --------------------------------------------------------------------------
# Relecture (02/12/2026) : traité par un agent, per_post changé, envoi automatique possible, échec de la routine
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_skips_comments_the_agent_hid_or_answered(pg_session, cmenv, monkeypatch):
    """Avec le jeton, masquer ou répondre laisse le statut « new » : la règle ne les prend pas pour autant (ni message
    privé à un spam masqué, ni seconde réponse publique)."""
    from types import SimpleNamespace as NS
    from helpers.cm import _service
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    pg_session.add_all([_c(u, acc, "g1", "SHEET", "spammer", 30), _c(u, acc, "g2", "SHEET", "lea", 20),
                        _c(u, acc, "g3", "SHEET", "tom", 10)])
    await pg_session.commit()
    ids = {x.external_id: x.id for x in (await pg_session.execute(select(CmComment))).scalars().all()}
    sent = []

    async def private(token, uid_, cid, text):
        sent.append(("private", cid))

    async def reply(token, cid, text):
        sent.append(("reply", cid))
        return "r"

    async def hide(token, cid, hidden):
        sent.append(("hide", cid))

    async def conv_with(*a):
        return []
    monkeypatch.setattr(ig, "private_reply", private)
    monkeypatch.setattr(ig, "reply_comment", reply)
    monkeypatch.setattr(ig, "hide_comment", hide)
    monkeypatch.setattr(ig, "conversation_with", conv_with)
    uid, acc_id = u.id, acc.id
    async with Client(pg_session) as c:
        s = _service(c.http)
        assert (await s.post(f"/api/cm/comments/{ids['g1']}/hide")).json()["status"] == "new"
        assert (await s.post(f"/api/cm/comments/{ids['g2']}/reply", json={"text": "Lien en DM"})).json()["status"] == "new"
        c.http.headers.pop("Authorization", None)
        h = c.as_(NS(id=uid))
        rid = (await h.post("/api/cm/inbox/keyword-rules", json={"words": ["sheet"], "match": "exact", "messages": ["lien"],
                                                                 "public_replies": ["@{pseudo} DM"], "auto": True,
                                                                 "accounts": [f"instagram:{acc_id}"]})).json()["id"]
        prev = (await h.get(f"/api/cm/inbox/keyword-rules/{rid}/preview")).json()
        assert [x["external_id"] for x in prev["will_send"]] == ["g3"]
        people = {p["author"] for p in (await h.get(f"/api/cm/inbox/keyword?rule_id={rid}")).json()}
        assert people == {"lea", "tom"}                                   # masqué : comme un masqué ; répondu : listé
    sent.clear()
    await kw.auto_due(pg_session)
    assert sent == [("private", "g3"), ("reply", "g3")]
    assert [x.author for x in (await pg_session.execute(select(CmKeywordSend))).scalars().all()] == ["tom"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_per_post_switch_counts_earlier_sends(pg_session, cmenv):
    """per_post changé sur une règle existante : les envois déjà faits comptent dans la nouvelle portée."""
    from types import SimpleNamespace as NS
    from helpers.cm import _ig_routine
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    old1 = _c(u, acc, "o1", "SHEET", "lea", 300, media_id="P1")
    old2 = _c(u, acc, "o2", "SHEET", "lea", 200, media_id="P2")
    pg_session.add_all([old1, old2])
    await pg_session.commit()
    uid, acc_id = u.id, acc.id
    async with Client(pg_session) as c:
        h = c.as_(NS(id=uid))
        rid = (await h.post("/api/cm/inbox/keyword-rules", json={"words": ["sheet"], "messages": ["lien"], "per_post": True,
                                                                 "accounts": [f"instagram:{acc_id}"]})).json()["id"]
    pg_session.add_all([CmKeywordSend(rule_id=rid, comment_id=old1.id, platform="instagram", account_id=acc_id,
                                      author_key="lea", author="lea", scope_key="P1", sent_at=utcnow()),
                        CmKeywordSend(rule_id=rid, comment_id=old2.id, platform="instagram", account_id=acc_id,
                                      author_key="lea", author="lea", scope_key="P2", sent_at=utcnow()),
                        _c(u, acc, "n3", "SHEET", "lea", 10, media_id="P3")])
    old1.status = old2.status = "contacted"
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(NS(id=uid))
        prev = (await h.get(f"/api/cm/inbox/keyword-rules/{rid}/preview")).json()
        assert [x["external_id"] for x in prev["will_send"]] == ["n3"]                 # par publication : P3 est neuve
        assert (await h.patch(f"/api/cm/inbox/keyword-rules/{rid}", json={"per_post": False})).status_code == 200
        prev = (await h.get(f"/api/cm/inbox/keyword-rules/{rid}/preview")).json()
        assert prev["will_send"] == [] and [(x["external_id"], x["reason"]) for x in prev["skipped"]] == [("n3", "already_sent")]
    # Dans l'autre sens : un envoi « une fois par personne » (scope '') compte pour le média de son commentaire.
    r2 = CmKeywordRule(owner_user_id=uid, words=["sheet"], messages=["lien"], accounts=[f"instagram:{acc_id}"], per_post=True)
    pg_session.add(r2)
    await pg_session.flush()
    pg_session.add_all([CmKeywordSend(rule_id=r2.id, comment_id=old1.id, platform="instagram", account_id=acc_id,
                                      author_key="lea", author="lea", scope_key="", sent_at=utcnow()),
                        _c(u, acc, "n1", "SHEET", "lea", 5, media_id="P1")])
    await pg_session.commit()
    res = await kw.scan(pg_session, r2)
    assert sorted(c.external_id for c, *_ in res.ok) == ["n3"]
    assert [(c.external_id, why) for c, why in res.skipped] == [("n1", "already_sent")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_auto_does_not_queue_for_api_account_that_reads_without_messages(pg_session, cmenv, monkeypatch):
    """Instagram officiel qui lit les commentaires (cm les relève lui-même) sans la permission « messages » : pas de
    routine garantie, rien n'est tenté (l'envoi unique n'est pas consommé)."""
    from types import SimpleNamespace as NS
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS])
    pg_session.add(_c(u, acc, "c1", "BETA", "lea"))
    await pg_session.commit()
    uid, acc_id = u.id, acc.id
    async with Client(pg_session) as c:
        assert (await c.as_(NS(id=uid)).post("/api/cm/inbox/keyword-rules", json={
            "words": ["beta"], "messages": ["lien"], "auto": True, "accounts": [f"instagram:{acc_id}"]})).status_code == 201
    await kw.auto_due(pg_session)
    assert (await pg_session.execute(select(CmKeywordSend))).scalars().all() == []
    c1 = (await pg_session.execute(select(CmComment).where(CmComment.external_id == "c1"))).scalar_one()
    await pg_session.refresh(c1)
    assert c1.pending_action is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_dm_failed_by_routine_reads_failed(pg_session, cmenv):
    from types import SimpleNamespace as NS
    from helpers.cm import _ig_routine, _service
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    pg_session.add(_c(u, acc, "c1", "SHEET", "lea"))
    await pg_session.commit()
    uid, acc_id = u.id, acc.id
    async with Client(pg_session) as c:
        rid = (await c.as_(NS(id=uid)).post("/api/cm/inbox/keyword-rules", json={
            "words": ["sheet"], "messages": ["lien"], "auto": True, "accounts": [f"instagram:{acc_id}"]})).json()["id"]
    await kw.auto_due(pg_session)
    cid = (await pg_session.execute(select(CmComment.id).where(CmComment.external_id == "c1"))).scalar_one()
    async with Client(pg_session) as c:
        s = _service(c.http)
        assert (await s.post(f"/api/cm/routine/actions/{cid}/done", json={"ok": False, "error": "DM refusé"})).status_code == 200
        c.http.headers.pop("Authorization", None)
        got = (await c.as_(NS(id=uid)).get("/api/cm/inbox/comments?limit=10")).json()
    assert got[0]["keyword"] == {"rule_id": rid, "state": "failed:DM refusé"}
    row = (await pg_session.execute(select(CmKeywordSend))).scalar_one()
    await pg_session.refresh(row)
    assert row.error == "DM refusé"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_music_link_gets_a_tracking_code_per_person(pg_session, cmenv, monkeypatch):
    """Un lien music.chapote.fr du message privé part avec un ?b=… propre à la personne, déclaré dans la boutique
    (pseudo, source cm_rule, référence de la publication — la principale pour une version d'essai —, aucune pour un
    média sans publication) ; code=… et les autres liens restent tels quels ; la réponse publique garde le lien de la
    vidéo ; un envoi repris ne déclare pas un 2ᵉ code ; déclaration impossible : le lien de la vidéo part."""
    import re as _re
    from types import SimpleNamespace as NS
    from urllib.parse import parse_qs, urlsplit
    from src.core.config import settings
    from src.models.music import MusicTrackLink
    from src.services import music_service as ms
    monkeypatch.setattr(settings, "MUSIC_URL", "https://music.chapote.fr")
    URL = "https://music.chapote.fr/s/clair-de-lune?i=piano&b=vid12345&code=INSTA20"
    u = await _user(pg_session, "a@t.dev", is_superadmin=True)       # tiroir de la boutique (shop_drawer)
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    main = await _ref_post(pg_session, u, acc, "ghost-hands/a", "111")
    await _ref_post(pg_session, u, acc, "ghost-hands/a~b", "222", variant_of=main)
    pg_session.add_all([_rc(u, acc, "c1", "111", "SHEET", "lea", 30), _rc(u, acc, "c2", "222", "SHEET", "tom", 20),
                        _rc(u, acc, "c3", "555", "SHEET", "ana", 10)])
    await pg_session.commit()
    sent = []

    async def private(token, uid, cid, text):
        sent.append(("private", cid, text))
        return "dm"

    async def reply(token, cid, text):
        sent.append(("reply", cid, text))
        return "r"

    async def conv_with(token, ig_user_id, user_id):
        return []
    monkeypatch.setattr(ig, "private_reply", private)
    monkeypatch.setattr(ig, "reply_comment", reply)
    monkeypatch.setattr(ig, "conversation_with", conv_with)
    uid, acc_id = u.id, acc.id
    other = "https://example.com/x?b=keep and https://music.chapote.fr.evil.com/s?b=x"
    async with Client(pg_session) as c:
        h = c.as_(NS(id=uid))
        assert (await h.post("/api/cm/references", json={"key": "url_music", "kind": "url"})).status_code == 201
        r = await h.put("/api/cm/references/values", json={"items": [
            {"key": "url_music", "post_id": main, "value": URL},
            {"key": "url_music", "account": f"instagram:{acc_id}", "media_id": "555", "value": URL}]})
        assert all(x["ok"] for x in r.json())
        r = await h.post("/api/cm/inbox/keyword-rules", json={
            "words": ["SHEET"], "match": "exact", "messages": ["Hi {pseudo}! {url_music}. Also " + other],
            "public_replies": ["@{pseudo} {url_music}"], "accounts": [f"instagram:{acc_id}"], "auto": True})
        assert r.status_code == 201, r.text
        rule_id = r.json()["id"]
        # Aperçu : le lien de la vidéo (le code par personne n'est posé qu'à l'envoi).
        prev = (await h.get(f"/api/cm/inbox/keyword-rules/{rule_id}/preview")).json()
        assert {x["message"] for x in prev["will_send"]} >= {f"Hi lea! {URL}. Also {other}"}
    await kw.auto_due(pg_session)
    dms = {cid: text for kind, cid, text in sent if kind == "private"}
    assert set(dms) == {"c1", "c2", "c3"}
    codes = {}
    for cid, text in dms.items():
        assert text.endswith(". Also " + other)                                     # autres liens : intacts
        link = _re.search(r"https://music\.chapote\.fr/\S+?(?=\. Also)", text).group(0)
        q = parse_qs(urlsplit(link).query)
        assert q["code"] == ["INSTA20"] and q["i"] == ["piano"] and len(q["b"]) == 1
        assert q["b"][0] != "vid12345" and _re.fullmatch(r"[0-9a-f]{8}", q["b"][0])
        codes[cid] = q["b"][0]
    assert len(set(codes.values())) == 3                                            # un code par personne
    publics = [text for kind, cid, text in sent if kind == "reply"]
    assert publics and all("b=vid12345" in t for t in publics)                      # réponse publique : inchangée
    links = {x.code: x for x in (await pg_session.execute(select(MusicTrackLink))).scalars().all()}
    assert {(links[codes[c_]].instagram_username, links[codes[c_]].source, links[codes[c_]].sheet_ref) for c_ in codes} == {
        ("lea", "cm_rule", "ghost-hands/a"), ("tom", "cm_rule", "ghost-hands/a"), ("ana", "cm_rule", None)}
    assert all(links[x].variant in ("sub", "sheet") for x in codes.values())
    sends = {x.author: x for x in (await pg_session.execute(select(CmKeywordSend))).scalars().all()}
    assert sends["lea"].tracking_code == codes["c1"] and sends["ana"].tracking_code == codes["c3"]
    # Envoi repris : même code, aucun nouveau lien déclaré.
    c1 = (await pg_session.execute(select(CmComment).where(CmComment.external_id == "c1"))).scalar_one()
    rule = await pg_session.get(CmKeywordRule, rule_id)
    again = await kw.tracked_message(pg_session, rule, sends["lea"], c1, acc, f"Hi lea! {URL}")
    assert again == f"Hi lea! {URL.replace('b=vid12345', 'b=' + codes['c1'])}"
    assert len((await pg_session.execute(select(MusicTrackLink))).scalars().all()) == 3
    # Déclaration impossible : le lien de la vidéo part, rien n'est bloqué.
    async def boom(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(ms, "register_track_link", boom)
    pg_session.add_all([_rc(u, acc, "c4", "111", "SHEET", "max", 2), _rc(u, acc, "c5", "222", "SHEET", "zoe", 1)])
    await pg_session.commit()
    sent.clear()
    await kw.auto_due(pg_session)
    assert sorted((cid, t) for k_, cid, t in sent if k_ == "private") == [
        ("c4", f"Hi max! {URL}. Also {other}"), ("c5", f"Hi zoe! {URL}. Also {other}")]
    row = (await pg_session.execute(select(CmKeywordSend).where(CmKeywordSend.author == "max"))).scalar_one()
    await pg_session.refresh(row)
    assert row.error is None and row.tracking_code is None
    assert len((await pg_session.execute(select(MusicTrackLink))).scalars().all()) == 3
    monkeypatch.undo()
    monkeypatch.setattr(settings, "MUSIC_URL", "https://music.chapote.fr")
    monkeypatch.setattr(ig, "private_reply", private)
    monkeypatch.setattr(ig, "reply_comment", reply)
    monkeypatch.setattr(ig, "conversation_with", conv_with)
    # Déclaration faite mais commit final impossible : le lien de la vidéo part quand même (objets relus), l'envoi
    # est noté sans code et sans erreur.
    real_register, real_commit, fail = ms.register_track_link, pg_session.commit, {"n": 0}

    async def register_then_break(*a, **k):
        out = await real_register(*a, **k)
        fail["n"] = 2                                   # les deux commits suivants échouent (base perdue)
        return out

    async def commit():
        if fail["n"]:
            fail["n"] -= 1
            await pg_session.rollback()
            raise RuntimeError("commit perdu")
        await real_commit()
    monkeypatch.setattr(ms, "register_track_link", register_then_break)
    monkeypatch.setattr(pg_session, "commit", commit)
    pg_session.add(_rc(u, acc, "c6", "111", "SHEET", "liv", 1))
    await real_commit()
    sent.clear()
    await kw.auto_due(pg_session)
    assert [(cid, t) for k_, cid, t in sent if k_ == "private"] == [("c6", f"Hi liv! {URL}. Also {other}")]
    row = (await pg_session.execute(select(CmKeywordSend).where(CmKeywordSend.author == "liv"))).scalar_one()
    await pg_session.refresh(row)
    assert row.error is None and row.tracking_code is None
    assert len((await pg_session.execute(select(MusicTrackLink))).scalars().all()) == 3
    monkeypatch.setattr(pg_session, "commit", real_commit)
    # Données du compte supprimées : les liens déclarés par ses mots-clés perdent le pseudo (code et groupe gardés).
    from src.cm.core import account_data as cm_account_data
    acc = await pg_session.get(type(acc), acc_id)
    acc.revoked_at = utcnow()
    await pg_session.commit()
    await cm_account_data.erase(pg_session, "instagram", acc, "future", False, keep=False)
    for x in (await pg_session.execute(select(MusicTrackLink))).scalars().all():
        await pg_session.refresh(x)
        assert x.instagram_username is None and x.variant in ("sub", "sheet") and x.code in codes.values()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_music_tracking_only_for_shop_drawers_and_within_dm_limit(pg_session, cmenv, monkeypatch):
    """Seuls les tiroirs de la boutique (super-admin, organisations de MUSIC_CM_ORG_IDS) déclarent des codes ; un
    message que le code ferait dépasser DM_MAX part tel quel, sans rien déclarer."""
    from src.core.config import settings
    from src.models.music import MusicTrackLink
    from helpers.tiktok import _org
    monkeypatch.setattr(settings, "MUSIC_URL", "https://music.chapote.fr")
    monkeypatch.setattr(settings, "MUSIC_CM_ORG_IDS", "")
    URL = "https://music.chapote.fr/s/x?code=INSTA20"
    boss = await _user(pg_session, "boss@t.dev", is_superadmin=True)
    other = await _user(pg_session, "other@t.dev")
    org = await _org(pg_session, other)
    acc = await _ig_api(pg_session, boss)
    c = _rc(boss, acc, "c1", "111", "SHEET", "lea", 5)
    mine = CmKeywordRule(owner_user_id=boss.id, words=["sheet"], messages=["x"], accounts=[f"instagram:{acc.id}"])
    theirs = CmKeywordRule(owner_user_id=other.id, words=["sheet"], messages=["x"], accounts=[])
    orgs = CmKeywordRule(organization_id=org.id, words=["sheet"], messages=["x"], accounts=[])
    pg_session.add_all([c, mine, theirs, orgs])
    await pg_session.commit()

    def send(r):
        return CmKeywordSend(rule_id=r.id, comment_id=c.id, platform="instagram", account_id=acc.id, author_key="lea",
                             author="lea", scope_key="", sent_at=utcnow())
    for r in (theirs, orgs):                                     # autre client de cm : lien tel quel
        assert await kw.tracked_message(pg_session, r, send(r), c, acc, f"Hi {URL}") == f"Hi {URL}"
    long_msg = "x" * (kw.DM_MAX - len(URL) - 5) + " " + URL     # tient, mais plus avec « &b=xxxxxxxx »
    assert len(long_msg) <= kw.DM_MAX
    assert await kw.tracked_message(pg_session, mine, send(mine), c, acc, long_msg) == long_msg
    assert (await pg_session.execute(select(MusicTrackLink))).scalars().all() == []
    monkeypatch.setattr(settings, "MUSIC_CM_ORG_IDS", f" 999, {org.id} ")
    out = await kw.tracked_message(pg_session, orgs, send(orgs), c, acc, f"Hi {URL}")
    assert out.startswith(f"Hi {URL}&b=") and len(out) == len(f"Hi {URL}") + 11
    out = await kw.tracked_message(pg_session, mine, send(mine), c, acc, f"Hi {URL}")
    assert out.startswith(f"Hi {URL}&b=")
    assert len((await pg_session.execute(select(MusicTrackLink))).scalars().all()) == 2


def test_with_track_code_keeps_other_params():
    assert kw.with_track_code("https://m.x/s/a?i=piano&b=old&code=INSTA20", "abcd1234") == \
        "https://m.x/s/a?i=piano&b=abcd1234&code=INSTA20"
    assert kw.with_track_code("https://m.x/s/a", "abcd1234") == "https://m.x/s/a?b=abcd1234"
    assert kw.with_track_code("https://m.x/s/a?code=X#p2", "abcd1234") == "https://m.x/s/a?code=X&b=abcd1234#p2"


# --------------------------------------------------------------------------
# Règle exacte multilingue (SHEET dans toutes les langues courantes), 80 mots par règle (03/12/2026)
# --------------------------------------------------------------------------

SHEET_WORDS = ["sheet", "sheets", "sheet music", "music sheet", "pdf", "notes", "tabs", "partition", "partitura", "notas",
               "folha", "spartito", "noten", "ноты", "楽譜", "악보", "乐谱", "求谱", "نوتة", "النوتة", "παρτιτούρα", "โน้ต"]
# Liste de la règle 2 de cm (SHEET, mode exact), 80 mots : sans « noter » (« à noter ») ni « النوتة » (article arabe
# collé reconnu tout seul), avec les accusatifs « partyturę », « партитуру ».
SHEET_RULE_2 = ["sheet", "sheets", "sheet music", "sheetmusic", "music sheet", "music sheets", "pdf", "notes",
                "tabs", "tab", "tablature", "tablatures", "partition", "partitions", "partoche", "求譜", "partitura",
                "partituras", "notas", "hoja", "hojas", "tablatura", "tablaturas", "folha", "folhas", "cifra",
                "cifras", "spartito", "spartiti", "partiture", "foglio", "noten", "notenblatt", "notenblätter",
                "partitur", "partituren", "bladmuziek", "partituur", "nuty", "partytura", "partyturę", "noty",
                "ноты", "нотки", "партитура", "партитуру", "табы", "ноти", "nota", "notalar", "notaları", "notası",
                "partituri", "kotta", "kottát", "noder", "noterna", "sheet nhạc", "παρτιτούρα", "παρτιτούρες",
                "νότες", "楽譜", "譜面", "악보", "乐谱", "曲谱", "琴谱", "樂譜", "曲譜", "琴譜", "谱子", "求谱", "نوتة", "نوتات", "نوته",
                "תווים", "नोट्स", "not balok", "โน้ต", "โน้ตเพลง"]


def test_exact_match_multilingual_requests():
    for t in ("partitura por favor", "spartito per favore", "Folha!🙌", "Noten bitte", "ноты пожалуйста", "НОТЫ ПЖ",
              "楽譜 お願いします", "楽譜をください", "악보 주세요", "악보를 주세요", "악보 좀 부탁드립니다", "求谱谢谢",
              "钢琴谱", "请给我乐谱", "mándame la partitura", "Can I have the sheet please?", "sheet pdf", "楽譜pdf",
              "sheeeet plsss", "s'il vous plaît la partition 🙏", "die Noten, danke", "نوتة من فضلك", "ممكن النوتة",
              "παρτιτούρα παρακαλώ", "ขอโน้ตหน่อยครับ", "cho mình xin sheet với ạ", "@ghosthands.music partitura pfv"):
        assert kw.matches_exact(t, SHEET_WORDS), t
    for t in ("what is this sheet music", "nota 10", "the notes are wrong", "partition très jolie", "I have the sheet",
              "I like the notes", "i got the sheet", "sheetsheet", "please", "お願いします", "주세요", "🙏", "离谱",
              "太离谱了", "SHEET MUSIC SHOULD BE SPACED", "I have actual sheet, its different", "The sheet: 1+1",
              "could you share the music sheet for this one?", "partitura " * 60):
        assert not kw.matches_exact(t, SHEET_WORDS), t
    # Écritures sans espaces : formules retirées dans le mot, hangeul jamais coupé au milieu d'une syllabe.
    assert kw.bare("악보 주세요") == kw.fold("악보") and kw.bare("楽譜をください") == "楽譜"
    assert kw.bare("욕") == kw.fold("욕") and kw.bare("악보요") == kw.fold("악보")      # 욕 = 요 + finale : intact
    # Un mot de règle qui est lui-même une formule (« merci », « piano ») reste trouvable tel quel.
    assert kw.matches_exact("Merci !", ["merci"]) and kw.matches_exact("piano", ["piano"])
    assert not kw.matches_exact("merci", ["sheet"])
    # Thaï, devanagari : voyelles et tons (marques) retirés des deux côtés, le mot n'est plus coupé.
    assert kw.fold("โน้ต") == "โนต" and kw.matches_exact("नोट्स भेजो", ["नोट्स"])
    # Filtre SQL : les formes réduites aussi (« 钢琴谱 » ne contient pas « 求谱 »), hangeul recomposé.
    terms = kw.exact_terms(["求谱", "악보 주세요", "SHEET"])
    assert terms[:3] == ["求谱", "악보 주세요", "SHEET"] and "谱" in terms and "악보" in terms and "sheet" not in terms


def test_exact_match_review_guards():
    """Revue du 03/12/2026 : merci, mots ambigus, mots entre deux mots de la règle, verbes de constat, turc, lettres
    répétées, graphies (ae, article arabe), japonais, chinois."""
    assert len(SHEET_RULE_2) == 80 and kw.clean_words(SHEET_RULE_2) == SHEET_RULE_2      # sans doublon une fois replié
    yes = ("SHEET", "Notes?", "Hoja", "Folha!🙌", "SHEET 🔥", "Sheet, thank you!", "notes thx", "die Noten, danke",
           "樂譜謝謝", "partitura grazie", "thanks! sheet please", "je veux la partition merci", "Noten für Klavier",
           "notas para violão", "notas por favor", "Kannst du mir die Noten schicken?", "hast du die Noten?",
           "NOTASI", "notası", "NOTALARI", "NOTA ATAR MISIN", "notesss", "sheettt", "pdfff", "notasss pls",
           "partitura porfavooor", "SHEEEET", "楽譜欲しいです", "楽譜が欲しいです", "楽譜は？", "有谱吗", "有乐谱吗？",
           "乐谱呢", "النوته", "ممكن النوتات", "بالنوتة", "Gibt es Noten?", "ноты будут?", "Notenblaetter bitte",
           "ピアノの楽譜ください", "partitura para guitarra", "spartito per pianoforte", "ноты для фортепиано",
           "악보 공유해주세요", "SHEET again", "SHEET BUT VIOLIN", "Partyturę poproszę", "Партитуру пж", "有曲谱吗",
           "sheet too", "sheet also", "sheet on piano", "sheet expert level", "is there a sheet", "any sheet?",
           "sheet for this song please", "ΝΌΤΕΣ")
    no = ("thanks for the sheet", "thank you for the sheet music", "merci pour la partition", "악보 감사합니다",
          "谢谢乐谱", "楽譜ありがとう", "ty for the notes", "pfff les notes", "pff partition", "nota per nota",
          "nota a nota", "notes 🔥", "the notes 😍", "Les notes", "la nota", "notas 🔥", "my notes", "easy notes 😂",
          "this sheet", "this sheet 🔥", "the sheet 🔥", "my tab", "a tab", "à noter", "noter", "ich kann die Noten",
          "du hast die Noten", "Die Noten sind da", "el tiene la partitura", "楽譜です", "楽譜が", "where is the sheet",
          "free sheet", "где ноты?", "Holy sheet", "sheet 2", "Nota 10", "gute Noten", "离谱")
    for t in yes:
        assert kw.matches_exact(t, SHEET_RULE_2), t
    for t in no:
        assert not kw.matches_exact(t, SHEET_RULE_2), t
    # Filtre SQL : toutes les formes (turc sans point, article arabe, ae), une seule expression ~*, lettres répétables.
    terms = kw.exact_terms(SHEET_RULE_2)
    assert {"notasi", "notalari", "notenblaetter", "النوته", "بالنوتة"} <= set(terms)
    assert kw._pg_regex("νότες") == "ν+ό+τ+ε+[σς]+" and kw._pg_regex("sheet music") == r"s+h+e+e+t+\s+m+u+s+i+c+"


def test_word_limit_raised_to_80():
    assert kw.MAX_WORDS == 80
    words = [f"mot{i}" for i in range(100)]
    assert kw.clean_words(words) == words[:80]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_multilingual_exact_rule_api_and_preview(pg_session, cmenv):
    """80 mots acceptés (81 : 422) ; l'aperçu d'une règle exacte trouve « 钢琴谱 » (forme réduite de « 求谱 »)."""
    from types import SimpleNamespace as NS
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    pg_session.add_all([
        _c(u, acc, "m1", "partitura por favor 🙏", "lea", 30),
        _c(u, acc, "m2", "钢琴谱", "wang", 25),
        _c(u, acc, "m3", "악보 주세요", "min", 20),
        _c(u, acc, "m4", "the notes are wrong", "tom", 15),
        _c(u, acc, "m5", "Ноты пожалуйста", "ivan", 10),
        # Le filtre SQL laisse passer ce que matches_exact accepte (revue du 03/12/2026) : lettres répétées, Σ final
        # grec en majuscules, turc sans point, article arabe collé ; et les remerciements restent écartés.
        _c(u, acc, "m6", "SHEEEET", "ana", 9),
        _c(u, acc, "m7", "ΝΌΤΕΣ", "nikos", 8),
        _c(u, acc, "m8", "NOTASI", "ayse", 7),
        _c(u, acc, "m9", "النوته", "omar", 6),
        _c(u, acc, "m10", "thanks for the sheet", "bob", 5),
        _c(u, acc, "m11", "nota per nota", "gio", 4),
        _c(u, acc, "m12", "Notenblaetter bitte", "jan", 3),
    ])
    await pg_session.commit()
    uid, acc_id = u.id, acc.id
    words = SHEET_RULE_2
    async with Client(pg_session) as c:
        h = c.as_(NS(id=uid))
        base = {"messages": ["lien"], "accounts": [f"instagram:{acc_id}"], "match": "exact"}
        r = await h.post("/api/cm/inbox/keyword-rules", json={**base, "words": words + ["mot_de_trop"]})
        assert r.status_code == 422
        r = await h.post("/api/cm/inbox/keyword-rules", json={**base, "words": words})
        assert r.status_code == 201, r.text
        rid = r.json()["id"]
        assert len(r.json()["words"]) == 80
        prev = (await h.get(f"/api/cm/inbox/keyword-rules/{rid}/preview")).json()
        assert sorted(x["external_id"] for x in prev["will_send"]) == ["m1", "m12", "m2", "m3", "m5", "m6", "m7",
                                                                       "m8", "m9"]
        r = await h.patch(f"/api/cm/inbox/keyword-rules/{rid}", json={"words": words + ["mot_de_trop"]})
        assert r.status_code == 422


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_send_one_emits_keyword_sent_only_on_success(pg_session, cmenv, monkeypatch):
    from src.models.cm_events import CmEvent
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    rule = CmKeywordRule(owner_user_id=u.id, words=["BETA"], messages=["Salut {pseudo} !"], accounts=[f"instagram:{acc.id}"],
                         created_by_user_id=u.id)
    ok, ko = _c(u, acc, "ok", "BETA", "lea"), _c(u, acc, "ko", "BETA", "tom")
    pg_session.add_all([rule, ok, ko])
    await pg_session.commit()

    async def private(token, uid, cid, text):
        if cid == "ko":
            raise ig.InstagramError("boom", code="x")
        return "dm"

    async def conv_with(token, ig_user_id, user_id):
        return []
    monkeypatch.setattr(ig, "private_reply", private)
    monkeypatch.setattr(ig, "conversation_with", conv_with)
    ok_id = ok.id
    assert await kw.send_one(pg_session, rule, ok, acc) is None
    assert await kw.send_one(pg_session, rule, ko, acc) is not None
    send = (await pg_session.execute(select(CmKeywordSend).where(CmKeywordSend.comment_id == ok_id))).scalar_one()
    events = (await pg_session.execute(select(CmEvent))).scalars().all()
    assert [(e.key, e.subject_kind, e.subject_id, e.owner_user_id, e.dedup) for e in events] == \
        [("community.keyword.sent", "comment", ok_id, u.id, f"keyword:{send.id}:sent")]
    assert events[0].data == {"rule_id": rule.id, "platform": "instagram", "account_id": acc.id}
