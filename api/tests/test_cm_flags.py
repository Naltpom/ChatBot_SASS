"""cm.chapote.fr : étiquettes des commentaires (docs/CM_FLAGS.md, lot 1). Vraie base jetable ; aucune API externe."""
import uuid
from datetime import timedelta

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select, update

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmComment, CmCommentFlag, CmFlag, CmFlagSettings
from src.models.cm_admin import CmFeatureDefault
from src.routers import cm_flags as flags_router
from src.services import cm_account_data, cm_features
from src.services import cm_flags as fl
from src.services.rate_limit import RateLimiter

from test_cm import _ig_routine, _service, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _shared_group, _user
from test_youtube import _account as _yt_account

PLATFORMS_OPEN = {key: name != "twitch" for name, key in cm_features.PLATFORM_FEATURES.items()}


async def _flags_for_all(db, on):
    """Réglage global de la fonctionnalité « flags » (Administration → Utilisateurs) : vrai, faux, ou None (règle
    automatique : équipe Chapote seulement)."""
    await db.execute(delete(CmFeatureDefault).where(CmFeatureDefault.key == "flags"))
    if on is not None:
        db.add(CmFeatureDefault(key="flags", enabled=on, updated_at=utcnow()))
    await db.commit()


@pytest_asyncio.fixture
async def flagsenv(cmenv, pg_session, monkeypatch):
    """Étiquettes ouvertes à tous (la porte est testée à part) ; limiteur neuf à chaque test."""
    await _flags_for_all(pg_session, True)
    monkeypatch.setattr(flags_router, "batch_limiter", RateLimiter(f"rl:cmflags-test-{uuid.uuid4().hex}:", 600, 600))
    return cmenv


def _c(u, acc, ext, text="Bravo", author="lea", minutes=5, platform="instagram", **kw):
    return CmComment(owner_user_id=u.id, platform=platform, account_id=acc.id, external_id=ext, text=text, author=author,
                     author_id=kw.pop("author_id", f"id-{author}"), status=kw.pop("status", "new"),
                     published_at=utcnow() - timedelta(minutes=minutes), media_id=kw.pop("media_id", "m1"), **kw)


async def _add(db, *rows):
    db.add_all(rows)
    await db.commit()
    return rows


def _as(c, user):
    """Cookie de cette personne, sans le jeton de service d'un appel précédent (même client HTTP)."""
    c.http.headers.pop("Authorization", None)
    return c.as_(user)


def _keys(comment: dict) -> list[str]:
    return [f["key"] for f in comment["flags"]]


# --------------------------------------------------------------------------
# Catalogue
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_system_flags_idempotent_and_updated(pg_session, flagsenv):
    first = await fl.ensure_system_flags(pg_session)
    assert set(first) == fl.SYSTEM_KEYS and len(first) == 21
    assert first["spam"].reply_mode == "never" and first["spam"].moderation_weight == 1 and first["menace"].moderation_weight == 5
    assert first["demande_contenu"].value_label == "Sujet" and first["remerciement"].reply_mode == "auto"
    await pg_session.execute(update(CmFlag).where(CmFlag.key == "spam").values(label="Vieux libellé", status="archived"))
    await pg_session.commit()
    again = await fl.ensure_system_flags(pg_session)
    assert len(again) == 21 and again["spam"].label == "Spam" and again["spam"].status == "active"
    assert (await pg_session.execute(select(func.count()).select_from(CmFlag))).scalar_one() == 21
    # La contrainte du propriétaire : une étiquette d'utilisateur sans tiroir est refusée.
    from sqlalchemy.exc import IntegrityError
    pg_session.add(CmFlag(key="x", label="X", created_by="user"))
    with pytest.raises(IntegrityError):
        await pg_session.commit()
    await pg_session.rollback()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_catalog_scopes_rights_and_isolation(pg_session, flagsenv):
    u = await _user(pg_session, "a@t.dev")
    other = await _user(pg_session, "b@t.dev")
    viewer = await _user(pg_session, "v@t.dev")
    editor = await _user(pg_session, "e@t.dev")
    gh = await _ig_routine(pg_session, owner=u)
    en = await _ig_routine(pg_session, owner=u, username="easy.neuron")
    yt = await _yt_account(pg_session, owner=u)
    group = await _shared_group(pg_session, u, editor, en, role="editor")
    await _shared_group(pg_session, u, viewer, gh, role="viewer", name="Lecture")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _as(c, u)
        r = await h.get("/api/cm/flags")
        assert r.status_code == 200 and len(r.json()) == 21 and all(f["system"] and not f["can_edit"] for f in r.json())
        r = await h.post("/api/cm/flags", json={"label": "Demande de morceau", "value_label": "Morceau", "color": "violet",
                                                 "kind": "intent", "accounts": [f"instagram:{gh.id}", f"youtube:{yt.id}"]})
        assert r.status_code == 201, r.text
        song = r.json()
        assert song["key"] == "demande_de_morceau" and song["status"] == "active" and song["created_by"] == "user"
        assert song["can_edit"] and not song["system"] and song["existing"] is False and song["position"] == 0
        r = await h.post("/api/cm/flags", json={"label": "Sujet de cours", "groups": [group.id]})
        topic = r.json()
        assert r.status_code == 201 and topic["groups"] == [group.id] and topic["position"] == 1
        assert (await h.post("/api/cm/flags", json={"label": "Partout"})).status_code == 201
        # Refus : clé système, clé prise, couleur inconnue, compte d'un autre tiroir, clé invalide.
        assert (await h.post("/api/cm/flags", json={"label": "x", "key": "spam"})).status_code == 409
        assert (await h.post("/api/cm/flags", json={"label": "Demande de morceau"})).status_code == 409
        assert (await h.post("/api/cm/flags", json={"label": "x", "color": "fuchsia"})).status_code == 400
        assert (await h.post("/api/cm/flags", json={"label": "x", "accounts": ["instagram:99999"]})).status_code == 400
        assert (await h.post("/api/cm/flags", json={"label": "x", "key": "Pas Bon"})).status_code == 422
        # Par compte : système + tout le tiroir + ce qui vise ce compte (groupe suivi en direct).
        keys = lambda r: [f["key"] for f in r.json() if not f["system"]]  # noqa: E731
        assert keys(await h.get("/api/cm/flags")) == ["demande_de_morceau", "sujet_de_cours", "partout"]
        assert keys(await h.get(f"/api/cm/flags?account=instagram:{gh.id}")) == ["demande_de_morceau", "partout"]
        assert keys(await h.get(f"/api/cm/flags?account=instagram:{en.id}")) == ["sujet_de_cours", "partout"]
        assert keys(await h.get(f"/api/cm/flags?account=youtube:{yt.id}")) == ["demande_de_morceau", "partout"]
        assert (await h.get("/api/cm/flags?account=instagram:99999")).status_code == 404
        from src.models.cm import CmGroupAccount
        pg_session.add(CmGroupAccount(group_id=group.id, platform="instagram", account_id=gh.id))
        await pg_session.commit()
        assert keys(await h.get(f"/api/cm/flags?account=instagram:{gh.id}")) == ["demande_de_morceau", "sujet_de_cours", "partout"]
        await pg_session.execute(delete(CmGroupAccount).where(CmGroupAccount.group_id == group.id, CmGroupAccount.account_id == gh.id,
                                                              CmGroupAccount.platform == "instagram"))
        await pg_session.commit()
        assert keys(await h.get(f"/api/cm/flags?account=instagram:{gh.id}")) == ["demande_de_morceau", "partout"]
        # Modifier : admin, cookie ; jamais une étiquette système.
        r = await h.patch(f"/api/cm/flags/{song['id']}", json={"reply_mode": "never", "position": 5, "label": "Morceau demandé"})
        assert r.status_code == 200 and r.json()["reply_mode"] == "never" and r.json()["key"] == "demande_de_morceau"
        sys_id = next(f["id"] for f in (await h.get("/api/cm/flags")).json() if f["key"] == "spam")
        assert (await h.patch(f"/api/cm/flags/{sys_id}", json={"label": "x"})).status_code == 403
        assert (await h.patch(f"/api/cm/flags/{song['id']}", json={"status": "archived"})).json()["status"] == "archived"
        assert "demande_de_morceau" not in keys(await h.get("/api/cm/flags"))
        assert keys(await h.get("/api/cm/flags?status=archived")) == ["demande_de_morceau"]
        assert (await h.patch(f"/api/cm/flags/{song['id']}", json={"status": "active"})).json()["status"] == "active"
        # Personne partagée : celles pour tous et celles de ses comptes ; ni créer, ni modifier.
        h = _as(c, editor)
        r = await h.get("/api/cm/flags?org_id=-%d" % u.id)
        assert keys(r) == ["sujet_de_cours", "partout"] and all(not f["can_edit"] for f in r.json())
        assert (await h.post(f"/api/cm/flags?org_id=-{u.id}", json={"label": "Nouvelle"})).status_code == 403
        assert (await h.patch(f"/api/cm/flags/{topic['id']}", json={"label": "x"})).status_code == 403
        assert (await h.patch(f"/api/cm/flags/{song['id']}", json={"label": "x"})).status_code == 404     # pas visible
        h = _as(c, viewer)
        assert keys(await h.get(f"/api/cm/flags?org_id=-{u.id}")) == ["partout", "demande_de_morceau"]
        # Un autre tiroir ne voit rien de tout cela.
        h = _as(c, other)
        assert keys(await h.get("/api/cm/flags")) == []
        assert (await h.patch(f"/api/cm/flags/{song['id']}", json={"label": "x"})).status_code == 404
        assert (await h.post(f"/api/cm/flags/{topic['id']}/approve")).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_routine_proposals_dedup_cap_approve_reject(pg_session, flagsenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    (cm1,) = await _add(pg_session, _c(u, acc, "c1", "Joue Vivaldi !"))
    async with Client(pg_session) as c:
        s = _service(c.http)
        r = await s.post("/api/cm/flags", json={"label": "Demande de morceau", "value_label": "Morceau", "kind": "intent"})
        assert r.status_code == 201, r.text
        prop = r.json()
        assert prop["status"] == "proposed" and prop["created_by"] == "ai" and prop["client"] == "routine" and not prop["can_edit"]
        # Même libellé replié (casse, accents) ou même clé : l'existante, jamais une deuxième.
        for label in ("demande de MORCEAU", "Demande dé morceau"):
            r = await s.post("/api/cm/flags", json={"label": label})
            assert r.status_code == 200 and r.json()["existing"] is True and r.json()["id"] == prop["id"]
        r = await s.post("/api/cm/flags", json={"label": "SPAM"})
        assert r.status_code == 200 and r.json()["existing"] and r.json()["system"]
        # Une proposée se pose tout de suite (affichée « proposée »).
        r = await s.post(f"/api/cm/inbox/comments/{cm1.id}/flags",
                         json={"flags": [{"key": "demande_de_morceau", "value": "Vivaldi – Les Quatre Saisons", "confidence": 0.9}]})
        assert r.status_code == 200, r.text
        f = r.json()["flags"][0]
        assert f["proposed"] is True and f["source"] == "ai" and f["confirmed"] is False and f["value"] == "Vivaldi – Les Quatre Saisons"
        # Le site seulement : valider, refuser, modifier.
        assert (await s.post(f"/api/cm/flags/{prop['id']}/approve")).status_code == 403
        assert (await s.patch(f"/api/cm/flags/{prop['id']}", json={"label": "x"})).status_code == 403
        h = _as(c, u)
        listing = (await h.get("/api/cm/flags")).json()
        assert any(x["key"] == "demande_de_morceau" and x["status"] == "proposed" for x in listing)     # badge admin
        assert (await h.patch(f"/api/cm/flags/{prop['id']}", json={"status": "active"})).status_code == 409
        r = await h.post(f"/api/cm/flags/{prop['id']}/reject")
        assert r.status_code == 200 and r.json()["status"] == "rejected"
        assert (await pg_session.execute(select(func.count()).select_from(CmCommentFlag))).scalar_one() == 0
        assert (await h.post(f"/api/cm/flags/{prop['id']}/reject")).status_code == 409
        # Refusée : jamais reproposée, ni posable.
        s = _service(c.http)
        r = await s.post("/api/cm/flags", json={"label": "Demande de morceau"})
        assert r.status_code == 200 and r.json()["status"] == "rejected" and r.json()["existing"]
        r = await s.post(f"/api/cm/inbox/comments/{cm1.id}/flags", json={"flags": [{"key": "demande_de_morceau"}]})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "unknown_flag"
        # Plafond des propositions en attente.
        ids = []
        for i in range(fl.MAX_PROPOSED):
            r = await s.post("/api/cm/flags", json={"label": f"Proposition {i}"})
            assert r.status_code == 201
            ids.append(r.json()["id"])
        assert (await s.post("/api/cm/flags", json={"label": "Une de trop"})).status_code == 429
        h = _as(c, u)
        r = await h.post(f"/api/cm/flags/{ids[0]}/approve")
        assert r.status_code == 200 and r.json()["status"] == "active" and r.json()["can_edit"]
        s = _service(c.http)
        assert (await s.post("/api/cm/flags", json={"label": "Une de plus"})).status_code == 201


# --------------------------------------------------------------------------
# Poses
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_set_remove_confirm_tombstone_and_sources(pg_session, flagsenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    a, b = await _add(pg_session, _c(u, acc, "c1", "Merci, joue Vivaldi"), _c(u, acc, "c2", "lol"))
    async with Client(pg_session) as c:
        s = _service(c.http)
        r = await s.post(f"/api/cm/inbox/comments/{a.id}/flags", json={"flags": [
            {"key": "remerciement", "confidence": 0.8}, {"key": "demande_contenu", "value": "  Vivaldi  Les 4 saisons ", "confidence": 0.7},
            {"key": "question", "value": "jamais gardée"}]})
        assert r.status_code == 200, r.text
        got = r.json()
        assert _keys(got) == ["remerciement", "question", "demande_contenu"]
        assert all(f["source"] == "ai" and f["client"] == "routine" and not f["confirmed"] for f in got["flags"])
        by = {f["key"]: f for f in got["flags"]}
        assert by["demande_contenu"]["value"] == "Vivaldi Les 4 saisons" and by["question"]["value"] is None
        assert got["reply_mode"] == "suggest" and got["classified_at"] and got["own"] is False
        row = (await pg_session.execute(select(CmCommentFlag).join(CmFlag).where(CmFlag.key == "demande_contenu"))).scalar_one()
        assert row.value_norm == "vivaldi les 4 saisons"
        await pg_session.refresh(a)
        assert a.classified_by == "ai:routine"
        # Rejouée (même appel) : rien ne double ; la confiance suit la dernière pose IA.
        r = await s.post(f"/api/cm/inbox/comments/{a.id}/flags", json={"flags": [{"key": "remerciement", "confidence": 0.95}]})
        assert len(r.json()["flags"]) == 3 and next(f for f in r.json()["flags"] if f["key"] == "remerciement")["confidence"] == 0.95
        assert (await pg_session.execute(select(func.count()).select_from(CmCommentFlag))).scalar_one() == 3
        # Une clé inconnue : rien n'est écrit.
        r = await s.post(f"/api/cm/inbox/comments/{b.id}/flags", json={"flags": [{"key": "spam"}, {"key": "nexiste_pas"}]})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "unknown_flag"
        assert (await pg_session.execute(select(func.count()).select_from(CmCommentFlag).where(CmCommentFlag.comment_id == b.id))).scalar_one() == 0
        # « replace » : personnes seulement.
        assert (await s.post(f"/api/cm/inbox/comments/{b.id}/flags", json={"replace": True})).status_code == 403
        h = _as(c, u)
        # Une personne retire « question » (pierre tombale), confirme « remerciement ».
        r = await h.delete(f"/api/cm/inbox/comments/{a.id}/flags/question")
        assert r.status_code == 200 and _keys(r.json()) == ["remerciement", "demande_contenu"]
        r = await h.post(f"/api/cm/inbox/comments/{a.id}/flags/remerciement/confirm")
        assert next(f for f in r.json()["flags"] if f["key"] == "remerciement")["confirmed"] is True
        assert (await h.post(f"/api/cm/inbox/comments/{a.id}/flags/question/confirm")).status_code == 404
        await pg_session.refresh(a)
        assert a.classified_by == "human"
        s = _service(c.http)
        assert (await s.post(f"/api/cm/inbox/comments/{a.id}/flags/remerciement/confirm")).status_code == 403
        # La routine ne repose jamais une étiquette retirée par une personne, ni ne touche une pose confirmée.
        r = await s.post(f"/api/cm/inbox/comments/{a.id}/flags", json={"flags": [{"key": "question", "confidence": 1},
                                                                                  {"key": "remerciement", "confidence": 0.1}]})
        assert _keys(r.json()) == ["remerciement", "demande_contenu"]
        assert next(f for f in r.json()["flags"] if f["key"] == "remerciement")["confidence"] == 0.95
        await pg_session.refresh(a)
        assert a.classified_by == "human"                      # une IA n'écrase pas le classement d'une personne
        r = await s.delete(f"/api/cm/inbox/comments/{a.id}/flags/remerciement")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "flag_locked"
        # Retrait IA : sa propre pose non confirmée, sans pierre tombale (elle peut la reposer).
        r = await s.delete(f"/api/cm/inbox/comments/{a.id}/flags/demande_contenu")
        assert r.status_code == 200 and _keys(r.json()) == ["remerciement"]
        r = await s.post(f"/api/cm/inbox/comments/{a.id}/flags", json={"flags": [{"key": "demande_contenu", "value": "Vivaldi"}]})
        assert _keys(r.json()) == ["remerciement", "demande_contenu"]
        assert (await s.delete(f"/api/cm/inbox/comments/{a.id}/flags/spam")).status_code == 200      # absente : rien
        # Une personne repose « question » : active de nouveau, et humaine ; elle l'emporte sur l'IA.
        h = _as(c, u)
        r = await h.post(f"/api/cm/inbox/comments/{a.id}/flags", json={"flags": [{"key": "question"}, {"key": "demande_contenu"}]})
        by = {f["key"]: f for f in r.json()["flags"]}
        assert set(by) == {"remerciement", "question", "demande_contenu"}
        assert by["question"]["source"] == "human" and by["question"]["confirmed"] and by["demande_contenu"]["source"] == "human"
        assert by["demande_contenu"]["value"] == "Vivaldi"            # valeur gardée quand la personne n'en donne pas
        # replace : retire les autres (pierre tombale) ; « rien à signaler » classe sans étiquette.
        r = await h.post(f"/api/cm/inbox/comments/{a.id}/flags", json={"flags": [{"key": "question"}], "replace": True})
        assert _keys(r.json()) == ["question"]
        r = await h.post(f"/api/cm/inbox/comments/{b.id}/flags", json={"none": True})
        assert r.status_code == 200 and r.json()["flags"] == [] and r.json()["classified_at"] and r.json()["reply_mode"] is None
        await pg_session.refresh(b)
        assert b.classified_by == "human"
        s = _service(c.http)
        r = await s.post(f"/api/cm/inbox/comments/{a.id}/flags", json={"flags": [{"key": "remerciement"}]})
        assert _keys(r.json()) == ["question"]                       # retirée par replace : pierre tombale


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_own_comments_refused_even_from_another_account(pg_session, flagsenv):
    u = await _user(pg_session, "a@t.dev")
    gh = await _ig_routine(pg_session, owner=u)
    en = await _ig_routine(pg_session, owner=u, username="easy.neuron")
    yt = await _yt_account(pg_session, owner=u, channel_id="UCghost")
    mine_same, mine_other, mine_yt, theirs, homonym, yt_homonym = await _add(
        pg_session,
        _c(u, gh, "o1", "Merci !", author="ghosthands.music"),
        _c(u, gh, "o2", "Super vidéo de mon autre compte", author="@Easy.Neuron"),
        _c(u, yt, "o3", "Ma chaîne répond", author="Quelqu'un", author_id="UCghost", platform="youtube"),
        _c(u, gh, "t1", "Trop bien", author="lea"),
        _c(u, yt, "t2", "easy.neuron sur YouTube n'est pas mon compte Instagram", author="easy.neuron", platform="youtube"),
        # YouTube ne compare que l'id de chaîne : un visiteur nommé comme le titre de la chaîne n'est pas « moi ».
        _c(u, yt, "t3", "Même nom que la chaîne", author="@Ghost Hands", author_id="UCvisiteur", platform="youtube"),
    )
    async with Client(pg_session) as c:
        h = _as(c, u)
        for cm_ in (mine_same, mine_other, mine_yt):
            r = await h.post(f"/api/cm/inbox/comments/{cm_.id}/flags", json={"flags": [{"key": "remerciement"}]})
            assert r.status_code == 409 and r.json()["detail"]["code"] == "own_comment", cm_.external_id
            assert (await h.post(f"/api/cm/inbox/comments/{cm_.id}/flags", json={"none": True})).status_code == 409
        assert (await h.post(f"/api/cm/inbox/comments/{homonym.id}/flags", json={"none": True})).status_code == 200
        rows = (await h.get("/api/cm/inbox/comments?status=all")).json()
        assert {x["external_id"]: x["own"] for x in rows} == {"o1": True, "o2": True, "o3": True, "t1": False, "t2": False,
                                                              "t3": False}
        todo = (await h.get("/api/cm/inbox/comments?status=all&unclassified=1")).json()
        assert sorted(x["external_id"] for x in todo) == ["t1", "t3"]
        assert (await h.post(f"/api/cm/inbox/comments/{yt_homonym.id}/flags", json={"none": True})).status_code == 200
        s = _service(c.http)
        r = await s.post("/api/cm/inbox/comments/flags/batch", json={"items": [{"id": mine_other.id, "flags": [{"key": "spam"}]},
                                                                               {"id": theirs.id, "flags": [{"key": "remerciement"}]}]})
        assert r.json() == [{"id": mine_other.id, "ok": False, "error": "own_comment"},
                            {"id": theirs.id, "ok": True, "flags": r.json()[1]["flags"]}]


# --------------------------------------------------------------------------
# Filtres de la boîte de réception
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_list_filters_compose_with_status_sort_and_cursor(pg_session, flagsenv):
    u = await _user(pg_session, "a@t.dev")
    gh = await _ig_routine(pg_session, owner=u)
    en = await _ig_routine(pg_session, owner=u, username="easy.neuron")
    rows = await _add(
        pg_session,
        _c(u, gh, "a", "merci", minutes=10, like_count=5),
        _c(u, gh, "b", "spam spam", minutes=20, like_count=1),
        _c(u, gh, "c", "question ?", minutes=30, like_count=9, status="replied"),
        _c(u, gh, "d", "vieux", minutes=60 * 24 * 40, like_count=3),
        _c(u, en, "e", "autre compte", minutes=40, like_count=7),
        _c(u, en, "f", "ancien autre compte", minutes=60 * 24 * 20, like_count=2),
    )
    ids = {r.external_id: r.id for r in rows}
    async with Client(pg_session) as c:
        s = _service(c.http)
        res = await s.post("/api/cm/inbox/comments/flags/batch", json={"items": [
            {"id": ids["a"], "flags": [{"key": "remerciement"}]},
            {"id": ids["b"], "flags": [{"key": "spam"}]},
            {"id": ids["c"], "flags": [{"key": "question"}, {"key": "remerciement"}]}]})
        assert [x["ok"] for x in res.json()] == [True, True, True]
        h = _as(c, u)
        await h.post(f"/api/cm/inbox/comments/{ids['c']}/flags/question/confirm")
        ext = lambda r: [x["external_id"] for x in r.json()]  # noqa: E731
        assert ext(await h.get("/api/cm/inbox/comments?status=all&flags=remerciement")) == ["a", "c"]
        assert ext(await h.get("/api/cm/inbox/comments?flags=remerciement")) == ["a"]                  # « à traiter »
        assert ext(await h.get("/api/cm/inbox/comments?status=all&flags=spam,question&sort=likes")) == ["c", "b"]
        assert ext(await h.get("/api/cm/inbox/comments?status=all&no_flags=spam,remerciement")) == ["e", "f", "d"]
        assert ext(await h.get("/api/cm/inbox/comments?status=all&unconfirmed=1")) == ["a", "b", "c"]  # c : remerciement IA
        await h.post(f"/api/cm/inbox/comments/{ids['c']}/flags/remerciement/confirm")
        assert ext(await h.get("/api/cm/inbox/comments?status=all&unconfirmed=1")) == ["a", "b"]
        assert ext(await h.get("/api/cm/inbox/comments?status=all&unclassified=1")) == ["e", "f", "d"]
        assert ext(await h.get(f"/api/cm/inbox/comments?status=all&unclassified=1&account=instagram:{en.id}")) == ["e", "f"]
        # Pages keyset : X-Next-Cursor inchangé.
        r = await h.get("/api/cm/inbox/comments?status=all&no_flags=spam&sort=likes&limit=2")
        assert ext(r) == ["c", "e"] and r.headers.get("x-next-cursor")
        r2 = await h.get(f"/api/cm/inbox/comments?status=all&no_flags=spam&sort=likes&limit=2&cursor={r.headers['x-next-cursor']}")
        assert ext(r2) == ["a", "d"] and r2.headers.get("x-next-cursor")
        r3 = await h.get(f"/api/cm/inbox/comments?status=all&no_flags=spam&sort=likes&limit=2&cursor={r2.headers['x-next-cursor']}")
        assert ext(r3) == ["f"] and not r3.headers.get("x-next-cursor")
        # classify_since : du tiroir, puis d'un compte (null = tout l'historique pour ce compte).
        since = (utcnow() - timedelta(days=30)).isoformat() + "Z"
        r = await h.put("/api/cm/flags/settings", json={"classify_since": since})
        assert r.status_code == 200 and r.json()["default"]["classify_since"]
        assert ext(await h.get("/api/cm/inbox/comments?status=all&unclassified=1")) == ["e", "f"]
        r = await h.put("/api/cm/flags/settings", json={"account": f"instagram:{en.id}",
                                                         "classify_since": (utcnow() - timedelta(days=1)).isoformat()})
        assert r.json()["accounts"] == [{"account": f"instagram:{en.id}", "classify_since": r.json()["accounts"][0]["classify_since"]}]
        assert ext(await h.get("/api/cm/inbox/comments?status=all&unclassified=1")) == ["e"]
        await h.put("/api/cm/flags/settings", json={"account": f"instagram:{gh.id}", "classify_since": None})
        assert ext(await h.get("/api/cm/inbox/comments?status=all&unclassified=1")) == ["e", "d"]
        assert (await h.put("/api/cm/flags/settings", json={"account": "instagram:99999", "classify_since": None})).status_code == 404
        s = _service(c.http)
        assert (await s.put("/api/cm/flags/settings", json={"classify_since": None})).status_code == 403
        assert (await s.get("/api/cm/flags/settings")).status_code == 200
        # Synthèse.
        h = _as(c, u)
        await h.post(f"/api/cm/inbox/comments/{ids['e']}/flags", json={"flags": [{"key": "demande_contenu", "value": "Les LLM"}]})
        await h.post(f"/api/cm/inbox/comments/{ids['d']}/flags", json={"flags": [{"key": "demande_contenu", "value": "les llm "}]})
        sm = (await h.get("/api/cm/inbox/flags/summary?days=60")).json()
        assert sm["unclassified"] == 0 and sm["proposed"] == 0
        assert {x["key"]: x["count"] for x in sm["by_flag"]} == {"remerciement": 2, "demande_contenu": 2, "spam": 1, "question": 1}
        assert sm["by_flag"][0]["label"] in ("Remerciement", "Demande de contenu") and sm["by_flag"][0]["color"]
        assert sm["top_values"][0]["key"] == "demande_contenu" and sm["top_values"][0]["count"] == 2
        sm = (await h.get("/api/cm/inbox/flags/summary?days=30")).json()
        assert {x["key"]: x["count"] for x in sm["by_flag"]}["demande_contenu"] == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_read_batch_and_videos_honour_flag_filters(pg_session, flagsenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    rows = await _add(pg_session, _c(u, acc, "a", minutes=3), _c(u, acc, "b", minutes=4),
                      _c(u, acc, "c", minutes=5, media_id="m2"), _c(u, acc, "d", minutes=6, media_id="m2"))
    ids = {r.external_id: r.id for r in rows}
    async with Client(pg_session) as c:
        h = _as(c, u)
        await h.post(f"/api/cm/inbox/comments/{ids['a']}/flags", json={"flags": [{"key": "vide_emoji"}]})
        await h.post(f"/api/cm/inbox/comments/{ids['c']}/flags", json={"flags": [{"key": "vide_emoji"}]})
        vids = (await h.get("/api/cm/inbox/videos?flags=vide_emoji")).json()
        assert sorted((v["media_id"], v["new"]) for v in vids) == [("m1", 1), ("m2", 1)]
        vids = (await h.get("/api/cm/inbox/videos?unclassified=1")).json()
        assert sorted((v["media_id"], v["new"]) for v in vids) == [("m1", 1), ("m2", 1)]
        r = await h.post("/api/cm/inbox/comments/read", json={"flags": "vide_emoji"})
        assert r.status_code == 200 and r.json()["count"] == 2
        st = dict((await pg_session.execute(select(CmComment.external_id, CmComment.status))).all())
        assert st == {"a": "ignored", "b": "new", "c": "ignored", "d": "new"}
        assert (await h.post("/api/cm/inbox/comments/read", json={"unclassified": True, "media": f"instagram:{acc.id}:m2"})).json()["count"] == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_batch_cap_errors_shared_drawer_and_rate_limit(pg_session, flagsenv, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    other = await _user(pg_session, "b@t.dev")
    editor = await _user(pg_session, "e@t.dev")
    viewer = await _user(pg_session, "v@t.dev")
    gh = await _ig_routine(pg_session, owner=u)
    en = await _ig_routine(pg_session, owner=u, username="easy.neuron")
    foreign = await _ig_routine(pg_session, owner=other, username="other.account")
    await _shared_group(pg_session, u, editor, gh, role="editor")
    await _shared_group(pg_session, u, viewer, gh, en, role="viewer", name="Lecture")
    mine = await _add(pg_session, *[_c(u, gh, f"c{i}", author=f"p{i}") for i in range(200)])
    (on_en,) = await _add(pg_session, _c(u, en, "x1"))
    (theirs,) = await _add(pg_session, _c(other, foreign, "y1"))
    async with Client(pg_session) as c:
        s = _service(c.http)
        too_many = [{"id": x.id, "flags": [{"key": "remerciement"}]} for x in mine] + [{"id": on_en.id, "none": True}]
        assert (await s.post("/api/cm/inbox/comments/flags/batch", json={"items": too_many})).status_code == 422
        r = await s.post("/api/cm/inbox/comments/flags/batch", json={"items": too_many[:200]})
        assert r.status_code == 200 and all(x["ok"] for x in r.json()) and len(r.json()) == 200
        assert r.json()[0]["flags"][0]["key"] == "remerciement"
        r = await s.post("/api/cm/inbox/comments/flags/batch", json={"items": too_many[:200]})          # rejouée
        assert all(x["ok"] for x in r.json())
        assert (await pg_session.execute(select(func.count()).select_from(CmCommentFlag))).scalar_one() == 200
        items = [{"id": theirs.id, "flags": [{"key": "spam"}]}, {"id": 987654, "none": True},
                 {"id": mine[0].id, "flags": [{"key": "nope"}]}, {"id": on_en.id, "none": True}]
        assert (await s.post("/api/cm/inbox/comments/flags/batch", json={"items": items})).json() == [
            {"id": theirs.id, "ok": False, "error": "not_found"}, {"id": 987654, "ok": False, "error": "not_found"},
            {"id": mine[0].id, "ok": False, "error": "unknown_flag:nope"}, {"id": on_en.id, "ok": True, "flags": []}]
        # Personne invitée (Peut publier sur gh seulement), sans org_id : chaque commentaire dans son tiroir.
        h = _as(c, editor)
        r = await h.post("/api/cm/inbox/comments/flags/batch", json={"items": [
            {"id": mine[1].id, "flags": [{"key": "question"}]}, {"id": on_en.id, "flags": [{"key": "spam"}]}]})
        assert r.json()[0]["ok"] and r.json()[0]["flags"][-1]["source"] == "human"
        assert r.json()[1] == {"id": on_en.id, "ok": False, "error": "not_found"}
        r = await h.post(f"/api/cm/inbox/comments/{mine[2].id}/flags", json={"flags": [{"key": "question"}]})
        assert r.status_code == 200 and "question" in _keys(r.json())
        h = _as(c, viewer)
        r = await h.post("/api/cm/inbox/comments/flags/batch", json={"items": [{"id": on_en.id, "flags": [{"key": "spam"}]}]})
        assert r.json() == [{"id": on_en.id, "ok": False, "error": "forbidden"}]
        r = await h.post(f"/api/cm/inbox/comments/{on_en.id}/flags", json={"flags": [{"key": "spam"}]})
        assert r.status_code == 403
        assert "flags" in (await h.get(f"/api/cm/inbox/comments?org_id=-{u.id}&status=all&limit=1")).json()[0]      # lecture : oui
        # Un autre tiroir : un id deviné reste introuvable ; une clé de son tiroir ne se résout pas chez moi.
        h = _as(c, other)
        assert (await h.post(f"/api/cm/inbox/comments/{mine[3].id}/flags", json={"flags": [{"key": "spam"}]})).status_code == 404
        assert (await h.post("/api/cm/flags", json={"label": "Chez moi"})).status_code == 201
        assert (await h.post(f"/api/cm/inbox/comments/{theirs.id}/flags", json={"flags": [{"key": "chez_moi"}]})).status_code == 200
        h = _as(c, u)
        r = await h.post(f"/api/cm/inbox/comments/{mine[3].id}/flags", json={"flags": [{"key": "chez_moi"}]})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "unknown_flag"
        # Vue combinée (?scope=) : lecture seule.
        assert (await h.post(f"/api/cm/inbox/comments/{mine[3].id}/flags?scope=all", json={"none": True})).status_code == 403
        assert (await h.post("/api/cm/inbox/comments/flags/batch?scope=all", json={"items": [{"id": mine[3].id, "none": True}]})).status_code == 403
        assert len((await h.get("/api/cm/flags?scope=all")).json()) == 21
        r = await h.post("/api/cm/flags", json={"label": "Lecture seule"})
        assert r.status_code == 201
        fid = r.json()["id"]
        assert (await h.patch(f"/api/cm/flags/{fid}?scope=all", json={"label": "Autre"})).status_code == 403
        assert (await h.post(f"/api/cm/flags/{fid}/approve?scope=all")).status_code == 403
        assert (await h.post(f"/api/cm/flags/{fid}/reject?scope=all")).status_code == 403
        assert (await h.patch(f"/api/cm/flags/{fid}", json={"label": "Autre"})).status_code == 200
    # Limiteur : 600 commentaires / 10 min par tiroir.
    monkeypatch.setattr(flags_router, "batch_limiter", RateLimiter(f"rl:cmflags-test-{uuid.uuid4().hex}:", 1, 600))
    async with Client(pg_session) as c:
        s = _service(c.http)
        r = await s.post("/api/cm/inbox/comments/flags/batch", json={"items": [{"id": mine[4].id, "none": True},
                                                                               {"id": mine[5].id, "none": True}]})
        assert [x.get("error") for x in r.json()] == [None, "rate_limited"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_paths_not_swallowed_and_actions_still_work(pg_session, flagsenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    (x,) = await _add(pg_session, _c(u, acc, "c1"))
    async with Client(pg_session) as c:
        h = _as(c, u)
        assert (await h.post(f"/api/cm/inbox/comments/{x.id}/flags", json={"flags": [{"key": "spam"}]})).status_code == 200
        assert (await h.post("/api/cm/inbox/comments/flags/batch", json={"items": [{"id": x.id, "none": True}]})).status_code == 200
        assert (await h.post(f"/api/cm/inbox/comments/{x.id}/flags/spam/confirm")).status_code == 200
        r = await h.post(f"/api/cm/comments/{x.id}/hide")
        assert r.status_code == 200 and r.json()["pending"] == "hide" and _keys(r.json()) == ["spam"] and r.json()["reply_mode"] == "never"
        r = await h.get(f"/api/cm/inbox/comments/{x.id}/thread")
        assert r.status_code == 200 and _keys(r.json()[0]) == ["spam"]
        assert (await h.delete(f"/api/cm/inbox/comments/{x.id}/flags/spam")).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_strictest_reply_mode_and_reply_guard_for_routines_only(pg_session, flagsenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2"))
    assert fl.strictest(["auto", "suggest"]) == "suggest" and fl.strictest(["auto", "never", "suggest"]) == "never"
    assert fl.strictest([]) is None
    async with Client(pg_session) as c:
        s = _service(c.http)
        r = await s.post(f"/api/cm/inbox/comments/{x.id}/flags", json={"flags": [{"key": "remerciement"}, {"key": "spam"}]})
        assert r.json()["reply_mode"] == "never"
        r = await s.post(f"/api/cm/comments/{x.id}/reply", json={"text": "Merci"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "reply_blocked_by_flag"
        assert (await s.post(f"/api/cm/comments/{x.id}/private-reply", json={"text": "Merci"})).status_code == 409
        await s.delete(f"/api/cm/inbox/comments/{x.id}/flags/spam")
        r = await s.post(f"/api/cm/comments/{x.id}/reply", json={"text": "Merci"})
        assert r.status_code == 200 and r.json()["pending"] == "reply" and r.json()["reply_mode"] == "auto"
        await s.post(f"/api/cm/inbox/comments/{y.id}/flags", json={"flags": [{"key": "insulte"}]})
        h = _as(c, u)
        r = await h.post(f"/api/cm/comments/{y.id}/reply", json={"text": "Restons polis"})
        assert r.status_code == 200 and r.json()["pending"] == "reply"            # une personne peut toujours répondre


# --------------------------------------------------------------------------
# Effacement
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_cascade_on_bulk_delete_and_account_erase(pg_session, flagsenv):
    u = await _user(pg_session, "a@t.dev")
    gh = await _ig_routine(pg_session, owner=u)
    en = await _ig_routine(pg_session, owner=u, username="easy.neuron")
    a, b, e = await _add(pg_session, _c(u, gh, "a"), _c(u, gh, "b"), _c(u, en, "e"))
    async with Client(pg_session) as c:
        h = _as(c, u)
        for x in (a, b, e):
            assert (await h.post(f"/api/cm/inbox/comments/{x.id}/flags", json={"flags": [{"key": "question"}]})).status_code == 200
        assert (await h.post("/api/cm/flags", json={"label": "Cours", "accounts": [f"instagram:{en.id}", f"instagram:{gh.id}"]})).status_code == 201
        assert (await h.post("/api/cm/flags", json={"label": "Seul en", "accounts": [f"instagram:{en.id}"]})).status_code == 201
        await h.put("/api/cm/flags/settings", json={"account": f"instagram:{en.id}", "classify_since": None})
        await h.put("/api/cm/flags/settings", json={"classify_since": None})
    await pg_session.execute(delete(CmComment).where(CmComment.id == a.id))          # purge SQL en lot (cm_jobs.cleanup)
    await pg_session.commit()
    count = lambda: pg_session.execute(select(func.count()).select_from(CmCommentFlag))  # noqa: E731
    assert (await count()).scalar_one() == 2
    en.revoked_at = utcnow()
    await pg_session.commit()
    await cm_account_data.erase(pg_session, "instagram", en, "all", False, keep=False)
    assert (await count()).scalar_one() == 1
    left = (await pg_session.execute(select(CmFlagSettings))).scalars().all()
    assert [(x.platform, x.account_id) for x in left] == [(None, None)]
    cours = (await pg_session.execute(select(CmFlag).where(CmFlag.key == "cours"))).scalar_one()
    await pg_session.refresh(cours)
    assert cours.accounts == [f"instagram:{gh.id}"]
    # Une étiquette qui ne visait que le compte effacé ne s'élargit pas à tout le tiroir : archivée.
    seul = (await pg_session.execute(select(CmFlag).where(CmFlag.key == "seul_en"))).scalar_one()
    await pg_session.refresh(seul)
    assert seul.accounts == [] and seul.status == "archived"
    async with Client(pg_session) as c:
        keys = [x["key"] for x in (await _as(c, u).get(f"/api/cm/flags?account=instagram:{gh.id}")).json()]
        assert "cours" in keys and "seul_en" not in keys


# --------------------------------------------------------------------------
# Porte de la fonction
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_feature_gate_tests_drawer_owner_never_service_user(pg_session, flagsenv, monkeypatch):
    await _flags_for_all(pg_session, None)
    staff = await _user(pg_session, "a@t.dev")                 # = CM_SERVICE_USER_EMAIL : staff
    b = await _user(pg_session, "b@t.dev")
    acc_b = await _ig_routine(pg_session, owner=b, username="b.account")
    acc_s = await _ig_routine(pg_session, owner=staff)
    await _shared_group(pg_session, b, staff, acc_b, role="editor")       # le compte de service est invité chez b
    xb, xs = await _add(pg_session, _c(b, acc_b, "b1"), _c(staff, acc_s, "s1"))
    async with Client(pg_session) as c:
        h = _as(c, b)
        r = await h.get("/api/cm/flags")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "feature_off"
        assert (await h.post(f"/api/cm/inbox/comments/{xb.id}/flags", json={"none": True})).status_code == 403
        assert (await h.get("/api/cm/inbox/flags/summary")).status_code == 403
        assert (await h.get("/api/cm/config")).json()["features"] == {"flags": False, "references": True, "agent_status": True,
                                                                    "dm_routine": True, "stats_v2": True,
                                                                    "copyright_check": True, "ig_trials_unlimited": False,
                                                                        "predictions": True, "clip_relay": False,
                                                                        "youtube_long": True, "youtube_edit": True,
                                                                        "youtube_captions": True, "youtube_playlists": True,
                                                                        "youtube_format": True,
                                                                        **PLATFORMS_OPEN}
        # Le jeton de service (staff) ne décide pas : c'est le propriétaire du tiroir, b, qui compte.
        s = _service(c.http)
        r = await s.post(f"/api/cm/inbox/comments/{xb.id}/flags", json={"flags": [{"key": "spam"}]})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "feature_off"
        r = await s.post("/api/cm/inbox/comments/flags/batch", json={"items": [{"id": xb.id, "none": True},
                                                                               {"id": xs.id, "flags": [{"key": "spam"}]}]})
        assert [x.get("error") for x in r.json()] == ["feature_off", None]
        assert (await s.get(f"/api/cm/flags?org_id=-{b.id}")).status_code == 403
        assert (await s.get("/api/cm/flags")).status_code == 200                # son propre tiroir : staff
        # Tiroir fermé : les champs restent présents, mais vides (même si des poses existent).
        pg_session.add(CmCommentFlag(comment_id=xb.id, flag_id=(await fl.ensure_system_flags(pg_session))["spam"].id,
                                     source="human", confirmed_at=utcnow()))
        await pg_session.commit()
        h = _as(c, b)
        got = (await h.get("/api/cm/inbox/comments")).json()[0]
        assert got["flags"] == [] and got["reply_mode"] is None and got["classified_at"] is None and got["own"] is False
        # Garde de réponse : tiroir fermé, la routine ne voit ni ne retire les étiquettes → pas de 409.
        s = _service(c.http)
        r = await s.post(f"/api/cm/comments/{xb.id}/reply?org_id=-{b.id}", json={"text": "Merci"})
        assert r.status_code == 200 and r.json()["pending"] == "reply"
        h = _as(c, staff)
        assert (await h.get("/api/cm/config")).json()["features"] == {"flags": True, "references": True, "agent_status": True,
                                                                    "dm_routine": True, "stats_v2": True,
                                                                    "copyright_check": True, "ig_trials_unlimited": False,
                                                                        "predictions": True, "clip_relay": False,
                                                                        "youtube_long": True, "youtube_edit": True,
                                                                        "youtube_captions": True, "youtube_playlists": True,
                                                                        "youtube_format": True,
                                                                        **PLATFORMS_OPEN}
        await cm_features.set_user(pg_session, b.id, "flags", True, None)       # exception : ouvert pour b
        s = _service(c.http)
        r = await s.post(f"/api/cm/comments/{xb.id}/reply?org_id=-{b.id}", json={"text": "Merci"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "reply_blocked_by_flag"      # ouvert : garde
        h = _as(c, b)
        assert (await h.get("/api/cm/flags")).status_code == 200
        assert _keys((await h.get("/api/cm/inbox/comments")).json()[0]) == ["spam"]
        assert (await h.get("/api/cm/config")).json()["features"] == {"flags": True, "references": True, "agent_status": True,
                                                                    "dm_routine": True, "stats_v2": True,
                                                                    "copyright_check": True, "ig_trials_unlimited": False,
                                                                        "predictions": True, "clip_relay": False,
                                                                        "youtube_long": True, "youtube_edit": True,
                                                                        "youtube_captions": True, "youtube_playlists": True,
                                                                        "youtube_format": True,
                                                                        **PLATFORMS_OPEN}
        await cm_features.set_user(pg_session, b.id, "flags", None)
        await _flags_for_all(pg_session, True)
        assert (await h.get("/api/cm/flags")).status_code == 200


# --------------------------------------------------------------------------
# Compte déplacé, groupe supprimé, propositions d'un accès partagé, réponses en file
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_moved_account_comments_follow_and_old_drawer_flags_go(pg_session, flagsenv):
    from types import SimpleNamespace
    from src.services import cm_access
    old = await _user(pg_session, "o@t.dev")
    new = await _user(pg_session, "n@t.dev")
    acc = await _ig_routine(pg_session, owner=old)
    other = await _ig_routine(pg_session, owner=old, username="reste.ici")
    a, b, cc, d = await _add(pg_session, _c(old, acc, "a", author="p1"), _c(old, acc, "b", author="p2"),
                             _c(old, acc, "c", author="p3"), _c(old, acc, "d", author="p4"))
    async with Client(pg_session) as c:
        h = _as(c, old)
        assert (await h.post("/api/cm/flags", json={"label": "Morceau", "accounts": [f"instagram:{acc.id}"]})).status_code == 201
        assert (await h.post("/api/cm/flags", json={"label": "Deux", "accounts": [f"instagram:{acc.id}", f"instagram:{other.id}"]})).status_code == 201
        assert (await h.post("/api/cm/flags", json={"label": "Partout"})).status_code == 201
        assert (await h.post(f"/api/cm/inbox/comments/{a.id}/flags", json={"flags": [{"key": "morceau"}, {"key": "question"}]})).status_code == 200
        assert (await h.post(f"/api/cm/inbox/comments/{b.id}/flags", json={"flags": [{"key": "partout"}, {"key": "deux"}]})).status_code == 200
        assert (await h.post(f"/api/cm/inbox/comments/{d.id}/flags", json={"none": True})).status_code == 200
        r = await h.put("/api/cm/flags/settings", json={"account": f"instagram:{acc.id}", "classify_since": None})
        assert r.status_code == 200
    assert (await pg_session.execute(select(func.count()).select_from(CmFlagSettings))).scalar_one() == 1
    await cm_access.move_account(pg_session, "instagram", acc, SimpleNamespace(owner_user_id=new.id), new.id)
    for x in (a, b, cc, d):
        await pg_session.refresh(x)
        assert (x.owner_user_id, x.organization_id) == (new.id, None)
    keys = (await pg_session.execute(select(CmFlag.key).join(CmCommentFlag, CmCommentFlag.flag_id == CmFlag.id)
                                     .order_by(CmFlag.key))).scalars().all()
    assert keys == ["question"]                               # poses des étiquettes de l'ancien tiroir supprimées
    assert a.classified_at is not None and b.classified_at is None and b.classified_by is None
    assert d.classified_at is not None                         # « rien à signaler » : rien n'a été retiré
    flags = {f.key: f for f in (await pg_session.execute(select(CmFlag).where(CmFlag.owner_user_id == old.id))).scalars()}
    for f in flags.values():
        await pg_session.refresh(f)
    assert flags["morceau"].status == "archived" and flags["morceau"].accounts == []
    assert flags["deux"].status == "active" and flags["deux"].accounts == [f"instagram:{other.id}"]
    assert flags["partout"].status == "active"
    assert (await pg_session.execute(select(func.count()).select_from(CmFlagSettings))).scalar_one() == 0
    async with Client(pg_session) as c:
        h = _as(c, new)
        got = {x["id"]: x for x in (await h.get("/api/cm/inbox/comments?status=all")).json()}
        assert _keys(got[a.id]) == ["question"] and _keys(got[b.id]) == []
        assert (await h.get("/api/cm/inbox/flags/summary")).json()["unclassified"] == 2
        assert (await h.post(f"/api/cm/inbox/comments/{b.id}/flags", json={"flags": [{"key": "spam"}]})).status_code == 200
        r = await h.post("/api/cm/inbox/comments/flags/batch", json={"items": [{"id": cc.id, "none": True}]})
        assert r.json()[0]["ok"]
        assert (await h.get("/api/cm/inbox/flags/summary")).json()["unclassified"] == 0
        h = _as(c, old)
        assert (await h.post(f"/api/cm/inbox/comments/{a.id}/flags", json={"flags": [{"key": "question"}]})).status_code == 404
        r = await h.post("/api/cm/inbox/comments/flags/batch", json={"items": [{"id": a.id, "none": True}]})
        assert r.json() == [{"id": a.id, "ok": False, "error": "not_found"}]
    # Défense en profondeur : un commentaire resté dans l'ancien tiroir (déplacé avant ce lot) n'est plus modifiable
    # par l'ancien propriétaire, et une pose d'une étiquette d'un autre tiroir ne s'affiche nulle part.
    await pg_session.execute(update(CmComment).where(CmComment.id == d.id).values(owner_user_id=old.id))
    pg_session.add(CmCommentFlag(comment_id=a.id, flag_id=flags["partout"].id, source="human", confirmed_at=utcnow()))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _as(c, old)
        assert (await h.post(f"/api/cm/inbox/comments/{d.id}/flags", json={"flags": [{"key": "question"}]})).status_code == 404
        h = _as(c, new)
        got = {x["id"]: x for x in (await h.get("/api/cm/inbox/comments?status=all")).json()}
        assert _keys(got[a.id]) == ["question"]
        assert [x["id"] for x in (await h.get("/api/cm/inbox/comments?status=all&flags=partout")).json()] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_moved_account_cancels_queued_routine_actions(pg_session, flagsenv):
    """Réponse / masquage en file de l'ancien tiroir : jamais livrés par la routine du nouveau ; erreur « account_moved »."""
    from types import SimpleNamespace
    from src.services import cm_access
    old = await _user(pg_session, "o@t.dev")
    svc = await _user(pg_session, "a@t.dev")                   # = CM_SERVICE_USER_EMAIL
    acc = await _ig_routine(pg_session, owner=old)
    x, y, z = await _add(pg_session, _c(old, acc, "x", author="p1"), _c(old, acc, "y", author="p2"),
                         _c(old, acc, "z", author="p3", action_error="Échec côté routine"))
    async with Client(pg_session) as c:
        h = _as(c, old)
        r = await h.post(f"/api/cm/comments/{x.id}/reply", json={"text": "Écrit par l'ancien propriétaire"})
        assert r.status_code == 200 and r.json()["pending"] == "reply"
        assert (await h.post(f"/api/cm/comments/{y.id}/hide")).json()["pending"] == "hide"
    await cm_access.move_account(pg_session, "instagram", acc, SimpleNamespace(owner_user_id=svc.id), svc.id)
    for t in (x, y, z):
        await pg_session.refresh(t)
        assert (t.owner_user_id, t.organization_id) == (svc.id, None)
    assert x.pending_action is None and x.action_error == cm_access.ACCOUNT_MOVED
    assert y.pending_action is None and y.action_error == cm_access.ACCOUNT_MOVED
    assert z.pending_action is None and z.action_error == "Échec côté routine"     # rien en file : erreur gardée
    async with Client(pg_session) as c:
        assert (await _service(c.http).get("/api/cm/routine/actions")).json() == []
        h = _as(c, svc)
        got = {i["id"]: i for i in (await h.get("/api/cm/inbox/comments?status=all")).json()}
        assert got[x.id]["pending"] is None and got[x.id]["error"] == "account_moved"
        # En course : la routine de l'ancien tiroir a lu l'action, le compte part, puis elle la publie. Son « done »
        # reçoit 404, et la routine du nouveau tiroir ne la publie pas une seconde fois (plus rien en file).
        s = _service(c.http)
        r = await s.post(f"/api/cm/comments/{z.id}/reply", json={"text": "Merci !"})
        assert r.status_code == 200 and r.json()["pending"] == "reply"
        assert [a["id"] for a in (await _service(c.http).get("/api/cm/routine/actions")).json()] == [z.id]
    await cm_access.move_account(pg_session, "instagram", acc, SimpleNamespace(owner_user_id=old.id), old.id)
    async with Client(pg_session) as c:
        r = await _service(c.http).post(f"/api/cm/routine/actions/{z.id}/done", json={"ok": True})
        assert r.status_code == 404
    await pg_session.refresh(z)
    assert z.pending_action is None and z.action_error == cm_access.ACCOUNT_MOVED and z.replied_at is None
    # Même tiroir (déplacement sans effet) : la file n'est pas touchée.
    await pg_session.execute(update(CmComment).where(CmComment.id == y.id)
                             .values(pending_action={"type": "hide", "by": old.id}, action_error=None))
    await pg_session.commit()
    await cm_access.move_account(pg_session, "instagram", acc, SimpleNamespace(owner_user_id=old.id), old.id)
    await pg_session.refresh(y)
    assert y.pending_action == {"type": "hide", "by": old.id} and y.action_error is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_deleted_group_leaves_flags_and_patch_tolerates_stale_ids(pg_session, flagsenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    g1 = await _shared_group(pg_session, u, None, acc, name="Un")
    g2 = await _shared_group(pg_session, u, None, acc, name="Deux")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _as(c, u)
        only = (await h.post("/api/cm/flags", json={"label": "Seul g1", "groups": [g1.id]})).json()
        both = (await h.post("/api/cm/flags", json={"label": "Mixte", "groups": [g1.id, g2.id], "accounts": [f"instagram:{acc.id}"]})).json()
        via2 = (await h.post("/api/cm/flags", json={"label": "Seul g2", "groups": [g2.id]})).json()
        assert (await h.delete(f"/api/cm/groups/{g1.id}")).status_code == 200
        r = {f["key"]: f for f in (await h.get("/api/cm/flags?status=all")).json()}
        assert r["seul_g1"]["status"] == "archived" and r["seul_g1"]["groups"] == []
        assert r["mixte"]["status"] == "active" and r["mixte"]["groups"] == [g2.id]
        # Groupe vidé par l'effacement d'un compte (cm_account_data._drop_group) : même règle.
        await cm_account_data._drop_group(pg_session, g2)
        await pg_session.commit()
        r = {f["key"]: f for f in (await h.get("/api/cm/flags?status=all")).json()}
        assert r["seul_g2"]["status"] == "archived" and r["mixte"]["groups"] == [] and r["mixte"]["status"] == "active"
        # Un id déjà sur l'étiquette mais supprimé (données d'avant) : retiré sans erreur ; un id nouveau inconnu : 400.
        await pg_session.execute(update(CmFlag).where(CmFlag.id == both["id"]).values(groups=[987654]))
        await pg_session.commit()
        r = await h.patch(f"/api/cm/flags/{both['id']}", json={"groups": [987654], "label": "Mixte 2"})
        assert r.status_code == 200 and r.json()["groups"] == [] and r.json()["label"] == "Mixte 2"
        assert (await h.patch(f"/api/cm/flags/{both['id']}", json={"groups": [876543]})).status_code == 400
        assert only["id"] and via2["id"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_shared_access_proposals_need_targets_and_never_leak_hidden_flags(pg_session, flagsenv):
    svc = await _user(pg_session, "a@t.dev")                    # = CM_SERVICE_USER_EMAIL
    b = await _user(pg_session, "b@t.dev")
    shared = await _ig_routine(pg_session, owner=b, username="partage")
    hidden = await _ig_routine(pg_session, owner=b, username="cache")
    group = await _shared_group(pg_session, b, svc, shared, role="editor")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _as(c, b)
        assert (await h.post("/api/cm/flags", json={"label": "Secret", "accounts": [f"instagram:{hidden.id}"]})).status_code == 201
        assert (await h.post("/api/cm/flags", json={"label": "Partout"})).status_code == 201
        r = await h.post("/api/cm/flags", json={"label": "Refusee", "accounts": [f"instagram:{shared.id}"]})
        await pg_session.execute(update(CmFlag).where(CmFlag.id == r.json()["id"]).values(status="rejected"))
        await pg_session.commit()
        s = _service(c.http)
        q = f"?org_id=-{b.id}"
        r = await s.post(f"/api/cm/flags{q}", json={"label": "Nouvelle"})
        assert r.status_code == 400                               # vide = tout le tiroir : refusé à un accès partagé
        r = await s.post(f"/api/cm/flags{q}", json={"label": "Nouvelle", "groups": [group.id]})
        assert r.status_code == 201 and r.json()["status"] == "proposed" and r.json()["groups"] == [group.id]
        for label, key in (("Secret", None), ("Refusée", None), ("Autre", "secret")):
            r = await s.post(f"/api/cm/flags{q}", json={"label": label, "key": key, "groups": [group.id]})
            assert r.status_code == 409 and r.json()["detail"]["code"] == "key_taken", (label, r.text)
            assert "id" not in r.json() and "description" not in str(r.json())
        r = await s.post(f"/api/cm/flags{q}", json={"label": "partout"})
        assert r.status_code == 200 and r.json()["existing"] and r.json()["key"] == "partout"
        r = await s.post(f"/api/cm/flags{q}", json={"label": "Spam"})
        assert r.status_code == 200 and r.json()["existing"] and r.json()["system"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_never_flag_cancels_service_queued_reply_only(pg_session, flagsenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    x, y, z, w = await _add(pg_session, _c(u, acc, "x", author="p1"), _c(u, acc, "y", author="p2"),
                            _c(u, acc, "z", author="p3"), _c(u, acc, "w", author="p4"))
    async with Client(pg_session) as c:
        s = _service(c.http)
        for t in (x, z, w):
            r = await s.post(f"/api/cm/comments/{t.id}/reply", json={"text": "Merci !"})
            assert r.status_code == 200 and r.json()["pending"] == "reply"
        await pg_session.refresh(x)
        assert x.pending_action["via"] == "service"
        h = _as(c, u)
        r = await h.post(f"/api/cm/comments/{y.id}/private-reply", json={"text": "Bonjour"})
        assert r.status_code == 200 and r.json()["pending"] == "private_reply"
        assert {a["id"] for a in (await _service(c.http).get("/api/cm/routine/actions")).json()} == {x.id, y.id, z.id, w.id}
        s = _service(c.http)
        r = await s.post(f"/api/cm/inbox/comments/{x.id}/flags", json={"flags": [{"key": "insulte"}]})
        assert r.status_code == 200 and r.json()["pending"] is None and r.json()["error"] == "reply_blocked_by_flag"
        r = await s.post("/api/cm/inbox/comments/flags/batch", json={"items": [{"id": y.id, "flags": [{"key": "spam"}]},
                                                                               {"id": z.id, "flags": [{"key": "spam"}]}]})
        assert all(i["ok"] for i in r.json())
        # Étiquette passée en « never » après coup : GET /routine/actions annule la réponse au lieu de la livrer.
        h = _as(c, u)
        fid = (await h.post("/api/cm/flags", json={"label": "Fan"})).json()["id"]
        assert (await h.post(f"/api/cm/inbox/comments/{w.id}/flags", json={"flags": [{"key": "fan"}]})).status_code == 200
        assert (await h.patch(f"/api/cm/flags/{fid}", json={"reply_mode": "never"})).status_code == 200
        r = await _service(c.http).get("/api/cm/routine/actions")
        assert [a["id"] for a in r.json()] == [y.id]           # la réponse demandée par une personne reste
        for t in (x, z, w):
            await pg_session.refresh(t)
            assert t.pending_action is None and t.action_error == "reply_blocked_by_flag", t.id
        await pg_session.refresh(y)
        assert y.pending_action["type"] == "private_reply" and "via" not in y.pending_action


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_flags_open_per_account_and_filter(pg_session, flagsenv, monkeypatch):
    """Tri « Trier » : chaque compte dit si ses étiquettes sont ouvertes (`flags_open`), et flags_open=1|0 filtre les
    commentaires (vue combinée : mon tiroir ouvert, celui de b, partagé avec moi, fermé)."""
    await _flags_for_all(pg_session, None)
    staff = await _user(pg_session, "a@t.dev")                 # staff : son tiroir est ouvert
    b = await _user(pg_session, "b@t.dev")
    acc_b = await _ig_routine(pg_session, owner=b, username="b.account")
    acc_s = await _ig_routine(pg_session, owner=staff)
    await _shared_group(pg_session, b, staff, acc_b, role="editor")
    await _add(pg_session, _c(b, acc_b, "b1"), _c(staff, acc_s, "s1"))
    async with Client(pg_session) as c:
        h = _as(c, staff)
        accs = {a["id"]: a["flags_open"] for a in (await h.get("/api/cm/inbox/accounts")).json()}
        assert accs.get(acc_s.id) is True
        ext = lambda r: sorted(x["external_id"] for x in r.json())  # noqa: E731
        assert ext(await h.get("/api/cm/inbox/comments?flags_open=1")) == ["s1"]
        assert "s1" not in ext(await h.get("/api/cm/inbox/comments?flags_open=0"))
        h = _as(c, b)
        assert [a["flags_open"] for a in (await h.get("/api/cm/inbox/accounts")).json()] == [False]
        assert ext(await h.get("/api/cm/inbox/comments?flags_open=1")) == []
        assert ext(await h.get("/api/cm/inbox/comments?flags_open=0")) == ["b1"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_set_flags_emits_flagged(pg_session, flagsenv):
    from src.models.cm_events import CmEvent
    await fl.ensure_system_flags(pg_session)
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    (c,) = await _add(pg_session, _c(u, acc, "c1"))
    await fl.set_flags(pg_session, c, [{"key": "question"}, {"key": "remerciement"}], source="ai", client="routine",
                       user_id=None)
    await fl.set_flags(pg_session, c, [], source="ai", client="routine", user_id=None, none=True)
    await pg_session.commit()
    events = (await pg_session.execute(select(CmEvent))).scalars().all()
    assert [(e.key, e.subject_kind, e.subject_id, e.owner_user_id) for e in events] == \
        [("community.comment.flagged", "comment", c.id, u.id)]
    assert events[0].data == {"platform": "instagram", "account_id": acc.id, "source": "ai",
                              "flags": ["question", "remerciement"]}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_flagged_only_for_newly_posted_flags(pg_session, flagsenv):
    from src.models.cm_events import CmEvent
    await fl.ensure_system_flags(pg_session)
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    (c,) = await _add(pg_session, _c(u, acc, "c1"))

    async def put(keys, source):
        human = source == "human"
        await fl.set_flags(pg_session, c, [{"key": k} for k in keys], source=source,
                           client=None if human else "routine", user_id=u.id if human else None)
        await pg_session.commit()

    await put(["question"], "ai")
    await put(["question"], "ai")                                  # même étiquette reposée
    await put(["question"], "human")                               # confirmée : déjà posée
    await fl.remove_flag(pg_session, c, "question", source="human", user_id=u.id)
    await pg_session.commit()
    await put(["question"], "ai")                                  # retirée par une personne : l'IA ne la repose pas
    await put(["question"], "human")                               # remise par une personne
    await put(["question", "remerciement"], "human")
    events = (await pg_session.execute(select(CmEvent).order_by(CmEvent.id))).scalars().all()
    assert [(e.data["source"], e.data["flags"]) for e in events] == \
        [("ai", ["question"]), ("human", ["question"]), ("human", ["remerciement"])]
