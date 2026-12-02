"""cm.chapote.fr : références des publications ({url_music}…) — clés, valeurs (publication, ref, média), publications
sans valeur, PATCH/GET /posts, résolution depuis un commentaire (cible, fiche vidéo, version d'essai, média), modèles
des mots-clés. Vraie base jetable ; aucune API externe."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmComment, CmPost, CmRefValue, CmTarget, CmVideo
from src.services import cm_references as refs

from test_cm import _ig_routine, _service, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user

URL = "https://music.chapote.fr/s/clair-de-lune?i=piano"


async def _post(db, u, acc, ref, media, *, variant_of=None, status="PUBLISHED", post_status="READY"):
    p = CmPost(owner_user_id=u.id, title=f"Vidéo {ref}", video_size=1, status=post_status, ref=ref, variant_of=variant_of)
    db.add(p)
    await db.flush()
    t = CmTarget(post_id=p.id, platform="instagram", account_id=acc.id, scheduled_at=utcnow(), options={}, status=status,
                 external_id=media, published_at=utcnow() if status == "PUBLISHED" else None)
    db.add(t)
    await db.flush()
    return p


def _c(u, acc, ext, media, text="SHEET", author="lea"):
    return CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id=ext, text=text, author=author,
                     author_id=f"id-{author}", status="new", published_at=utcnow() - timedelta(minutes=5), media_id=media)


def _as(c, user):
    """Cookie de cette personne (id lu une fois : l'objet peut être expiré par un commit de l'API)."""
    from types import SimpleNamespace
    c.http.headers.pop("Authorization", None)
    return c.as_(SimpleNamespace(id=user) if isinstance(user, int) else user)


def test_render_and_placeholders():
    assert refs.render("Hi {pseudo} : {url_music}", "@lea", {"url_music": URL}) == f"Hi lea : {URL}"
    assert refs.render("Hi {pseudo} : {url_music}", "lea", {}) is None              # référence sans valeur
    assert refs.render("Hi {pseudo} : {url_music}", "lea", {"url_music": "  "}) is None
    assert refs.render("{ pas une clé } {URL}", "lea") == "{ pas une clé } {URL}"
    assert refs.ref_keys_of(["{pseudo} {url_music} {url_music} {lien_2}"]) == ["url_music", "lien_2"]
    with pytest.raises(refs.RefError):
        refs.clean_value("url", "http://x")
    with pytest.raises(refs.RefError):
        refs.clean_key("pseudo")
    assert refs.clean_value("url", f" {URL} ") == URL and refs.clean_value("text", "  ") is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_keys_crud_values_missing_and_posts(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    other = (await _user(pg_session, "b@t.dev")).id
    acc = await _ig_routine(pg_session, owner=u)
    p1 = await _post(pg_session, u, acc, "ghost-hands/2026-11-20_12h20", "m1")
    p2 = await _post(pg_session, u, acc, "ghost-hands/2026-11-21_12h20", "m2")
    v2 = await _post(pg_session, u, acc, "ghost-hands/2026-11-21_12h20~b", "m2b", variant_of=p2.id)
    p3 = await _post(pg_session, u, acc, "kiwi/2026-11-22", "m3", status="SCHEDULED")
    await pg_session.commit()
    # Ids lus maintenant : un rollback de l'API (409) expire les objets de la session partagée.
    from types import SimpleNamespace as NS
    u, acc = u.id, NS(id=acc.id)
    p1, p2, v2, p3 = NS(id=p1.id), NS(id=p2.id), NS(id=v2.id), NS(id=p3.id)
    async with Client(pg_session) as c:
        h = _as(c, u)
        assert (await h.post("/api/cm/references", json={"key": "pseudo"})).json()["detail"]["code"] == "reserved_key"
        assert (await h.post("/api/cm/references", json={"key": "Bad-Key"})).status_code == 400
        r = await h.post("/api/cm/references", json={"key": "url_music", "label": "Page de la partition", "kind": "url"})
        assert r.status_code == 201, r.text
        k = r.json()
        assert k["key"] == "url_music" and k["kind"] == "url" and k["used_by_rules"] == [] and k["missing_count"] == 4
        assert (await h.post("/api/cm/references", json={"key": "url_music"})).status_code == 409
        assert (await h.patch(f"/api/cm/references/{k['id']}", json={"label": "Partition"})).json()["label"] == "Partition"
        assert (await _as(c, other).get("/api/cm/references")).json() == []                # autre tiroir
        assert (await _as(c, other).patch(f"/api/cm/references/{k['id']}", json={"label": "x"})).status_code == 404
        # Valeurs en lot, par le jeton de service : post_id, ref (variante non visée : elle hérite), média.
        s = _service(c.http)
        items = [{"key": "url_music", "post_id": p1.id, "value": URL},
                 {"key": "url_music", "ref": "ghost-hands/2026-11-21_12h20", "value": URL + "&b=2"},
                 {"key": "url_music", "account": "instagram:@ghosthands.music", "media_id": "old1", "value": URL + "&b=3"},
                 {"key": "url_music", "post_id": p3.id, "value": "http://pas-https"},
                 {"key": "inconnue", "post_id": p1.id, "value": URL},
                 {"key": "url_music", "ref": "ghost-hands/absente", "value": URL},
                 {"key": "url_music", "post_id": p1.id, "ref": "x/y", "value": URL}]
        r = await s.put("/api/cm/references/values", json={"items": items})
        assert r.status_code == 200, r.text
        got = r.json()
        assert [(x["ok"], x.get("error"), x["changed"]) for x in got] == [
            (True, None, True), (True, None, True), (True, None, True), (False, "invalid", False),
            (False, "not_found", False), (False, "not_found", False), (False, "invalid", False)]
        assert got[1]["posts"] == [p2.id]
        again = (await s.put("/api/cm/references/values", json={"items": items[:1]})).json()
        assert again[0]["ok"] and again[0]["changed"] is False                          # inchangée : rien n'est réécrit
        row = (await pg_session.execute(select(CmRefValue).where(CmRefValue.post_id == p1.id))).scalar_one()
        assert row.set_by == "ai:routine"
        # Sans valeur : p3 (kiwi) seulement ; la variante hérite de sa publication principale.
        h = _as(c, u)
        miss = (await h.get("/api/cm/references/missing?key=url_music")).json()
        assert [m["post_id"] for m in miss] == [p3.id] and miss[0]["targets"][0]["status"] == "SCHEDULED"
        assert (await h.get("/api/cm/references/missing?key=url_music&ref_prefix=ghost-hands/")).json() == []
        assert (await h.get("/api/cm/references/missing?key=url_music&status=published")).json() == []
        assert [m["post_id"] for m in (await h.get("/api/cm/references/missing?key=url_music&status=upcoming")).json()] == [p3.id]
        assert (await h.get("/api/cm/references/missing?key=nope")).status_code == 404
        assert (await h.get("/api/cm/references")).json()[0]["missing_count"] == 1
        # Publications : references dans GET /posts (les siennes), PATCH fusionne, null efface.
        posts = {p["id"]: p for p in (await h.get("/api/cm/posts?ref_prefix=ghost-hands/")).json()}
        assert posts[p1.id]["references"] == {"url_music": URL} and posts[v2.id]["references"] == {}
        r = await h.patch(f"/api/cm/posts/{p3.id}", json={"references": {"url_music": "https://kiwi.example/1"}})
        assert r.status_code == 200 and r.json()["references"] == {"url_music": "https://kiwi.example/1"}
        assert (await h.patch(f"/api/cm/posts/{p3.id}", json={"references": {"nope": "x"}})).json()["detail"]["code"] == "unknown_reference"
        assert (await h.patch(f"/api/cm/posts/{p3.id}", json={"references": {"url_music": "ftp://x"}})).json()["detail"]["code"] == "invalid"
        r = await h.patch(f"/api/cm/posts/{p3.id}", json={"references": {"url_music": None}})
        assert r.json()["references"] == {}
        assert (await h.get(f"/api/cm/posts/{p1.id}")).json()["references"] == {"url_music": URL}
        # Suppression : refusée tant qu'un mot-clé cite la référence.
        rule = await h.post("/api/cm/inbox/keyword-rules", json={"words": ["sheet"], "messages": ["{url_music}"],
                                                                 "accounts": [f"instagram:{acc.id}"]})
        assert rule.status_code == 201, rule.text
        assert rule.json()["references"] == ["url_music"]
        assert (await h.get("/api/cm/references")).json()[0]["used_by_rules"] == [rule.json()["id"]]
        r = await h.delete(f"/api/cm/references/{k['id']}")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "reference_in_use"
        assert (await h.delete(f"/api/cm/inbox/keyword-rules/{rule.json()['id']}")).status_code == 200
        assert (await h.delete(f"/api/cm/references/{k['id']}")).status_code == 200
        assert (await pg_session.execute(select(CmRefValue))).scalars().all() == []    # valeurs supprimées avec la clé


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_created_with_references_and_unknown_refused(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _as(c, u)
        assert (await h.post("/api/cm/references", json={"key": "url_music", "kind": "url"})).status_code == 201
        body = {"title": "Clair de lune", "file_name": "clip.mp4", "video_size": 10, "ref": "ghost-hands/x",
                "targets": [{"platform": "instagram", "account_id": acc.id, "options": {"caption": "x"}}]}
        r = await h.post("/api/cm/posts", json={**body, "references": {"lien": "x"}})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "unknown_reference"
        r = await h.post("/api/cm/posts", json={**body, "references": {"url_music": URL}})
        assert r.status_code == 200, r.text
        assert (await refs.post_values(pg_session, [r.json()["post_id"]]))[r.json()["post_id"]] == {"url_music": URL}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_resolve_from_comment_target_video_variant_and_media(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    main = await _post(pg_session, u, acc, "ghost-hands/a", "111")
    variant = await _post(pg_session, u, acc, "ghost-hands/a~b", "222", variant_of=main.id)
    short = await _post(pg_session, u, acc, "ghost-hands/c", "Cshort")       # cible gardée sous l'id court
    t_short = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == short.id))).scalar_one()
    pg_session.add(CmVideo(platform="instagram", account_id=acc.id, external_id="333", target_id=t_short.id))
    cancelled = await _post(pg_session, u, acc, "ghost-hands/z", "444", status="CANCELLED", post_status="CANCELLED")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _as(c, u)
        await h.post("/api/cm/references", json={"key": "url_music", "kind": "url"})
        await h.post("/api/cm/references", json={"key": "titre", "kind": "text"})
        r = await h.put("/api/cm/references/values", json={"items": [
            {"key": "url_music", "post_id": main.id, "value": URL},
            {"key": "titre", "post_id": variant.id, "value": "Version B"},
            {"key": "url_music", "post_id": short.id, "value": URL + "&s=1"},
            {"key": "url_music", "post_id": cancelled.id, "value": URL + "&z=1"},
            {"key": "url_music", "account": f"instagram:{acc.id}", "media_id": "555", "value": URL + "&old=1"}]})
        assert [x["ok"] for x in r.json()] == [True, True, True, False, True]           # publication annulée : introuvable
    rows = [_c(u, acc, "c1", "111"), _c(u, acc, "c2", "222"), _c(u, acc, "c3", "333"), _c(u, acc, "c4", "444"),
            _c(u, acc, "c5", "555"), _c(u, acc, "c6", "999")]
    pg_session.add_all(rows)
    await pg_session.commit()
    got = await refs.resolve(pg_session, rows)
    assert got[rows[0].id] == {"url_music": URL}
    assert got[rows[1].id] == {"url_music": URL, "titre": "Version B"}                 # hérite de la principale
    assert got[rows[2].id] == {"url_music": URL + "&s=1"}                               # par la fiche vidéo
    assert got[rows[3].id] == {}                                                         # annulée : rien
    assert got[rows[4].id] == {"url_music": URL + "&old=1"}                             # valeur du média
    assert got[rows[5].id] == {}
    assert (await refs.resolve(pg_session, rows, ["titre"]))[rows[1].id] == {"titre": "Version B"}
    # La liste des commentaires porte video_refs.
    async with Client(pg_session) as c:
        items = {x["external_id"]: x for x in (await _as(c, u).get("/api/cm/inbox/comments?limit=50")).json()}
        assert items["c2"]["video_refs"] == {"url_music": URL, "titre": "Version B"} and items["c6"]["video_refs"] == {}
        assert items["c1"]["keyword"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_templates_need_known_references(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _as(c, u)
        base = {"words": ["sheet"], "accounts": [f"instagram:{acc.id}"]}
        r = await h.post("/api/cm/inbox/keyword-rules", json={**base, "messages": ["Voici : {url_music}"]})
        assert r.status_code == 400 and r.json()["detail"] == {
            "code": "unknown_reference", "key": "url_music",
            "message": "Référence inconnue dans ce message : {url_music} (créez-la d'abord)."}
        r = await h.post("/api/cm/inbox/keyword-rules", json={**base, "messages": ["ok {pseudo}"],
                                                              "public_replies": ["@{pseudo} {lien}"]})
        assert r.status_code == 400 and r.json()["detail"]["key"] == "lien"
        await h.post("/api/cm/references", json={"key": "url_music", "kind": "url"})
        r = await h.post("/api/cm/inbox/keyword-rules", json={**base, "messages": ["Voici {pseudo} : {url_music}"]})
        assert r.status_code == 201
        rid = r.json()["id"]
        r = await h.patch(f"/api/cm/inbox/keyword-rules/{rid}", json={"messages": ["{autre}"]})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "unknown_reference"
