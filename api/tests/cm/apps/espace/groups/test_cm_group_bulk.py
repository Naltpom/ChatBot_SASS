"""cm.chapote.fr — « Ajouter à un groupe » en lot (page Comptes, à partir de 50 comptes) : POST /api/cm/groups/add-accounts.

Un seul appel, une seule transaction, un résultat par compte : added, already (rejouer l'appel ne change rien),
not_yours (admin d'un groupe partagé : seulement ses propres comptes), not_found (compte d'un autre propriétaire,
déconnecté, inconnu), full (plafond du groupe). Créer un groupe par son nom reste à la propriétaire du tiroir.
Vraie base jetable, authentification réelle par le cookie de session.
"""
import pytest
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.cm import CmGroupAccount
from src.cm.apps.espace.groups import router as cm_groups_router

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.cm_rights import _shared
from helpers.tiktok import Client, _account, _shared_group, _user, tiktok  # noqa: F401  (fixture)

URL = "/api/cm/groups/add-accounts"


def _acc(a):
    return {"platform": "tiktok", "account_id": a.id}


def _status(r):
    return {(x["platform"], x["account_id"]): x["status"] for x in r.json()["results"]}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_owner_adds_in_one_call_and_replay_changes_nothing(pg_session, cmenv):
    sophie = await _user(pg_session, "sophie@t.dev")
    other = await _user(pg_session, "other@t.dev")
    a1 = await _account(pg_session, owner=sophie, open_id="s1")
    a2 = await _account(pg_session, owner=sophie, open_id="s2")
    a3 = await _account(pg_session, owner=sophie, open_id="s3")
    gone = await _account(pg_session, owner=sophie, open_id="s4", revoked_at=utcnow())
    foreign = await _account(pg_session, owner=other, open_id="o1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(sophie)
        g = (await h.post("/api/cm/groups", json={"name": "Client A", "accounts": [_acc(a1)]})).json()
        body = {"group_id": g["id"], "accounts": [_acc(a1), _acc(a2), _acc(a3), _acc(a2), _acc(gone), _acc(foreign),
                                                  {"platform": "youtube", "account_id": 999_999}]}
        r = await h.post(URL, json=body)
        assert r.status_code == 200, r.text
        assert _status(r) == {("tiktok", a1.id): "already", ("tiktok", a2.id): "added", ("tiktok", a3.id): "added",
                              ("tiktok", gone.id): "not_found", ("tiktok", foreign.id): "not_found",
                              ("youtube", 999_999): "not_found"}
        assert len(r.json()["results"]) == 6                         # doublon de la demande : une seule ligne
        assert r.json()["counts"] == {"added": 2, "already": 1, "not_yours": 0, "not_found": 3, "full": 0}
        assert r.json()["created"] is False
        assert {x["id"] for x in r.json()["group"]["accounts"]} == {a1.id, a2.id, a3.id}

        # Rejouer le même appel : tout est « already », aucune ligne en double.
        r = await h.post(URL, json=body)
        assert r.json()["counts"]["added"] == 0 and r.json()["counts"]["already"] == 3
        n = (await pg_session.execute(select(func.count()).select_from(CmGroupAccount)
                                      .where(CmGroupAccount.group_id == g["id"]))).scalar()
        assert n == 3

        # Le groupe d'un autre : introuvable, rien n'est ajouté.
        g_other = (await c.as_(other).post("/api/cm/groups", json={"name": "Autre", "accounts": [_acc(foreign)]})).json()
        h = c.as_(sophie)                                            # as_() change la personne du client
        assert (await h.post(URL, json={"group_id": g_other["id"], "accounts": [_acc(a1)]})).status_code == 404
        # Ni groupe ni nom, ou les deux : refusé ; liste vide : refusée.
        assert (await h.post(URL, json={"accounts": [_acc(a1)]})).status_code == 400
        assert (await h.post(URL, json={"group_id": g["id"], "group_name": "X", "accounts": [_acc(a1)]})).status_code == 400
        assert (await h.post(URL, json={"group_id": g["id"], "accounts": []})).status_code == 422


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_create_group_by_name_with_accounts(pg_session, cmenv):
    sophie = await _user(pg_session, "sophie@t.dev")
    a1 = await _account(pg_session, owner=sophie, open_id="s1")
    a2 = await _account(pg_session, owner=sophie, open_id="s2")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(sophie)
        r = await h.post(URL, json={"group_name": "  Client   B ", "accounts": [_acc(a1), _acc(a2)]})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["created"] is True and out["group"]["name"] == "Client B" and out["group"]["color"]
        assert out["counts"]["added"] == 2 and out["group"]["can_rename"] is True
        assert [g["name"] for g in (await h.get("/api/cm/groups")).json()] == ["Client B"]
        assert (await h.post(URL, json={"group_name": "   ", "accounts": [_acc(a1)]})).status_code == 400


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_group_admin_adds_only_his_own_accounts(pg_session, cmenv, tiktok):
    """Admin d'un groupe partagé (qui voit aussi d'autres comptes du tiroir par un autre groupe) : il y ajoute les
    comptes qu'il a connectés ; ceux du propriétaire sont signalés (not_yours), pas ignorés en silence ; il ne crée pas
    de groupe ; un invité en Lecture seule n'ajoute rien."""
    boss = await _user(pg_session, "boss@t.dev")
    mate = await _user(pg_session, "mate@t.dev")
    reader = await _user(pg_session, "reader@t.dev")
    b1 = await _account(pg_session, owner=boss, open_id="b1")
    b2 = await _account(pg_session, owner=boss, open_id="b2")
    m1 = await _account(pg_session, owner=boss, by=mate, open_id="m1")
    m2 = await _account(pg_session, owner=boss, by=mate, open_id="m2")
    await _shared_group(pg_session, boss, mate, b2, m1, m2, name="Autres")
    await pg_session.commit()
    drawer = -boss.id
    async with Client(pg_session) as c:
        g = (await c.as_(boss).post("/api/cm/groups", json={"name": "G", "accounts": [_acc(b1)]})).json()
        await _shared(c, boss, mate, g["id"], "admin")
        r = await c.as_(mate).post(f"{URL}?org_id={drawer}", json={"group_id": g["id"], "accounts": [_acc(b1), _acc(b2), _acc(m1), _acc(m2)]})
        assert r.status_code == 200, r.text
        assert _status(r) == {("tiktok", b1.id): "already", ("tiktok", b2.id): "not_yours",
                              ("tiktok", m1.id): "added", ("tiktok", m2.id): "added"}
        assert (await c.as_(mate).post(f"{URL}?org_id={drawer}", json={"group_name": "Moi", "accounts": [_acc(m1)]})).status_code == 403

        # Lecture seule sur le groupe : 403, rien n'est ajouté.
        await _shared(c, boss, reader, g["id"], "viewer")
        r = await c.as_(reader).post(f"{URL}?org_id={drawer}", json={"group_id": g["id"], "accounts": [_acc(b1)]})
        assert r.status_code == 403
        members = {a["id"] for a in next(x for x in (await c.as_(boss).get("/api/cm/groups")).json() if x["id"] == g["id"])["accounts"]}
        assert members == {b1.id, m1.id, m2.id}

        # La propriétaire du tiroir, elle, ajoute le compte refusé plus haut.
        r = await c.as_(boss).post(URL, json={"group_id": g["id"], "accounts": [_acc(b2), _acc(m1)]})
        assert _status(r) == {("tiktok", b2.id): "added", ("tiktok", m1.id): "already"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_group_full_reports_the_rest(pg_session, cmenv, monkeypatch):
    monkeypatch.setattr(cm_groups_router, "MAX_GROUP_ACCOUNTS", 2)
    sophie = await _user(pg_session, "sophie@t.dev")
    accs = [await _account(pg_session, owner=sophie, open_id=f"f{i}") for i in range(4)]
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(sophie)
        g = (await h.post("/api/cm/groups", json={"name": "Plein", "accounts": [_acc(accs[0])]})).json()
        r = await h.post(URL, json={"group_id": g["id"], "accounts": [_acc(a) for a in accs]})
        assert r.status_code == 200, r.text
        assert [x["status"] for x in r.json()["results"]] == ["already", "added", "full", "full"]
