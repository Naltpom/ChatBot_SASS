"""Registre des plateformes : une plateforme factice ajoutée au registre apparaît dans les comptes et le planning.

Le code générique de Chapote CM ne connaît les plateformes que par le registre (`src.services.platforms`). Ce test
enregistre une plateforme « Fakeplat » (adaptateur minimal + modèle de compte propre au test, table créée dans la base
de test puis supprimée : aucune migration), puis vérifie PAR L'API HTTP, sur la vraie base :

- qu'un compte Fakeplat apparaît dans la liste des comptes (GET /api/cm/accounts) ;
- qu'on peut le cibler dans le planning (POST /api/cm/posts + envoi de la vidéo + submit) et que la publication
  est visible dans la liste des publications et le calendrier ;
- qu'après désenregistrement, il ne reste rien : registre identique à l'origine, compte absent de la liste,
  plateforme refusée (422) comme toute plateforme inconnue.

Vraie base jetable.
"""
from __future__ import annotations

from datetime import timedelta

import pytest
import pytest_asyncio

from src.core.time import utcnow
from src.services import platforms
from src.services.platforms import base

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user, mp4_bytes
from helpers.cm import _send
from helpers.platforms_fake import FakeplatAccount, FakeplatAdapter, NAME, _FakeBase


# --------------------------------------------------------------------------
# Modèle de compte propre au test (métadonnées séparées : ni create_all ni TRUNCATE de la suite ne la voient)
# --------------------------------------------------------------------------


@pytest_asyncio.fixture
async def fake_table(pg_engine, pg_session):
    """Table du compte factice, créée dans la base de test le temps du test puis supprimée (aucune migration)."""
    async with pg_engine.begin() as conn:
        await conn.run_sync(_FakeBase.metadata.drop_all)
        await conn.run_sync(_FakeBase.metadata.create_all)
    try:
        yield FakeplatAccount
    finally:
        await pg_session.close()        # rend ses verrous (sinon DROP TABLE attend la transaction du test)
        async with pg_engine.begin() as conn:
            await conn.run_sync(_FakeBase.metadata.drop_all)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_fake_platform_in_accounts_and_planning(pg_session, fake_table, cmenv):  # noqa: F811
    before = platforms.NAMES
    me = await _user(pg_session, "fake@t.dev")
    acc = FakeplatAccount(owner_user_id=me.id, connected_by_user_id=me.id, fake_id="fk-1", username="studio.fake")
    pg_session.add(acc)
    await pg_session.commit()

    async with Client(pg_session) as c:
        h = c.as_(me)
        # Plateforme inconnue tant qu'elle n'est pas enregistrée : ni listée, ni ciblable.
        assert NAME not in [a["platform"] for a in (await h.get("/api/cm/accounts")).json()]

        adapter = FakeplatAdapter()
        with platforms.registered(adapter):
            assert platforms.NAMES == before + (NAME,)
            assert platforms.get(NAME) is adapter

            # 1. Comptes : le compte Fakeplat est listé, avec la forme commune et ses clés propres.
            r = await h.get("/api/cm/accounts")
            assert r.status_code == 200, r.text
            mine = [a for a in r.json() if a["platform"] == NAME]
            assert len(mine) == 1
            view = mine[0]
            assert view["id"] == acc.id and view["name"] == "@studio.fake"
            assert view["slug"] == f"{NAME}:@studio.fake"
            assert view["status"] == "connected" and view["can_publish"] is True
            assert view["username"] == "studio.fake" and view["mine"] is True

            # 2. Planning : une publication programmée qui cible le compte Fakeplat.
            at = (utcnow() + timedelta(days=2)).replace(microsecond=0)
            data = mp4_bytes(8_000)
            r = await h.post("/api/cm/posts", json={
                "title": "Nocturne", "caption": "Chopin", "file_name": "c.mp4", "video_size": len(data),
                "targets": [{"platform": NAME, "account_id": acc.id, "scheduled_at": at.isoformat() + "Z",
                             "options": {"caption": "Nocturne en mi bémol"}}]})
            assert r.status_code == 200, r.text
            post_id = r.json()["post_id"]
            await _send(h, post_id, data)
            r = await h.post(f"/api/cm/posts/{post_id}/submit")
            assert r.status_code == 200, r.text

            r = await h.get("/api/cm/posts?status=upcoming")
            assert r.status_code == 200, r.text
            posts = [p for p in r.json() if p["id"] == post_id]
            assert len(posts) == 1
            targets = posts[0]["targets"]
            assert [(t["platform"], t["account_id"]) for t in targets] == [(NAME, acc.id)]
            assert targets[0]["status"] == "SCHEDULED"
            assert targets[0]["options"] == {"caption": "Nocturne en mi bémol"}

            r = await h.get("/api/cm/calendar")
            assert r.status_code == 200, r.text
            items = [i for i in r.json()["items"] if i["kind"] == "target" and i["group"] == f"p{post_id}"]
            assert [(i["platform"], i["account_id"], i["title"]) for i in items] == [(NAME, acc.id, "Nocturne")]

            r = await h.get(f"/api/cm/posts/{post_id}")
            assert r.status_code == 200, r.text
            assert [t["platform"] for t in r.json()["targets"]] == [NAME]

            # Annulée avant de désenregistrer (rien ne part vers la plateforme factice).
            r = await h.delete(f"/api/cm/posts/{post_id}")
            assert r.status_code == 200, r.text

        # 3. Après désenregistrement : registre d'origine, compte absent, plateforme refusée.
        assert platforms.NAMES == before
        assert platforms.find(NAME) is None
        assert NAME not in [a["platform"] for a in (await h.get("/api/cm/accounts")).json()]
        r = await h.post("/api/cm/posts", json={
            "title": "x", "file_name": "c.mp4", "video_size": 8_000,
            "targets": [{"platform": NAME, "account_id": acc.id}]})
        assert r.status_code == 422, r.text


def test_has_rights_policy_matches_rights_refused():
    """`has_rights_policy` (routers/cm_posts.update_post) suit la redéfinition de `rights_refused` (YouTube seul)."""
    for a in platforms.ALL:
        assert a.has_rights_policy == (type(a).rights_refused is not base.PlatformAdapter.rights_refused), a.name
    assert [a.name for a in platforms.ALL if a.has_rights_policy] == ["youtube"]
    assert FakeplatAdapter.has_rights_policy is False


def test_platform_name_follows_registry():
    """PlatformName relit le registre à chaque validation : plateforme enregistrée acceptée, retirée refusée
    (même erreur literal_error que pour toute plateforme inconnue)."""
    from pydantic import BaseModel, ValidationError

    class M(BaseModel):
        platform: platforms.PlatformName

    with pytest.raises(ValidationError) as before:
        M(platform=NAME)
    with platforms.registered(FakeplatAdapter()):
        assert M(platform=NAME).platform == NAME
        with pytest.raises(ValidationError) as during:
            M(platform="myspace")
        assert during.value.errors()[0]["ctx"]["expected"].endswith("'linkedin' or 'fakeplat'")
    with pytest.raises(ValidationError) as after:
        M(platform=NAME)
    assert after.value.errors() == before.value.errors()
    assert before.value.errors()[0]["type"] == "literal_error"
