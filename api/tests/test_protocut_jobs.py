"""Démarrage d'un projet de Proto Cut (protocut/jobs.py) : options par défaut, projet lancé pour une personne avec le
bloc `chain` d'une automatisation, projet retrouvé par la référence de l'étape (jamais un second), empreinte entière
de l'id, tiroir du projet, élagage à part des projets lancés par une automatisation. Dossier jetable, sans processus
de travail ; la liste par GET /jobs sur une vraie base, vraie session."""
import httpx
import pytest

from app_admins import make_admin
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.user import User, UserApp
from src.protocut import config, costs, jobs, notify, pipeline, store

BASE = "/api/cm/admin/proto-cut"
SOURCE = {"kind": "url", "url": "https://www.youtube.com/watch?v=abc", "title": "V"}


@pytest.fixture
def pc(tmp_path, monkeypatch):
    for name, sub in (("ROOT", ""), ("JOBS", "jobs"), ("UPLOADS", "uploads"), ("MODELS", "models"),
                      ("SETTINGS_FILE", "settings.json"), ("HEAVY_LOCK", ".heavy.lock")):
        monkeypatch.setattr(config, name, tmp_path / sub if sub else tmp_path)
    calls = {"launched": [], "notices": [], "costs": []}
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": calls["launched"].append(job_id))
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False:
                        calls["notices"].append((job.get("id"), event, job.get("owner_user_id"))))
    monkeypatch.setattr(costs, "attach", lambda ids, job_id, user_id=None: calls["costs"].append((ids, job_id, user_id)))
    clock = iter(range(1_000_000, 2_000_000))
    monkeypatch.setattr(store, "now", lambda: float(next(clock)))
    return calls


def _chain(ref="chain/7/42/0", org=None):
    return {"rule_id": 7, "run_id": 42, "org_id": org, "ref": ref}


def test_defaults_from_settings(pc):
    store.save_settings({"clips": 4, "review": False, "montage_auto": False, "model": "inconnu",
                         "whisper_model": "geant"})
    opts = jobs.defaults()
    assert list(opts) == ["clips", "min_sec", "max_sec", "style", "layout", "language", "whisper_model",
                          "instructions", "review", "derush", "model", "montage"]
    assert opts["clips"] == 4 and opts["review"] is False and opts["montage"] == "simple"
    assert opts["model"] == "claude-opus-5-5" and opts["whisper_model"] == "base"


@pytest.mark.asyncio
async def test_start_by_hand(pc):
    job = await jobs.start(None, dict(SOURCE), jobs.defaults(), 5, cost_ids=["c1"])
    assert job["owner_user_id"] == 5 and "chain" not in job
    assert job["baselines"] == {}
    assert pc["launched"] == [job["id"]]
    assert pc["notices"] == [(job["id"], "started", 5)]
    assert pc["costs"] == [(["c1"], job["id"], 5)]


@pytest.mark.asyncio
async def test_start_for_a_rule_step_never_twice(pc):
    opts = {**jobs.defaults(), "review": True}
    first = await jobs.start(None, dict(SOURCE), opts, 5, chain={**_chain(org=3), "extra": "ignoré"})
    assert first["chain"] == _chain(org=3)
    assert first["owner_user_id"] == 5 and first["options"]["review"] is True

    again = await jobs.start(None, dict(SOURCE), opts, 5, chain=_chain(org=3))
    assert again["id"] == first["id"]
    assert pc["launched"] == [first["id"]] and len(pc["notices"]) == 1
    assert [j["id"] for j in store.list_jobs(5)] == [first["id"]]
    assert jobs.find_by_ref(5, "chain/7/42/0")["id"] == first["id"]

    other_step = await jobs.start(None, dict(SOURCE), opts, 5, chain=_chain(ref="chain/7/42/1"))
    other_person = await jobs.start(None, dict(SOURCE), opts, 6, chain=_chain())
    assert len({first["id"], other_step["id"], other_person["id"]}) == 3
    assert jobs.find_by_ref(5, "chain/7/43/0") is None
    assert jobs.find_by_ref(6, "chain/7/42/0")["id"] == other_person["id"]


@pytest.mark.asyncio
async def test_start_without_step_ref_creates_nothing(pc):
    with pytest.raises(ValueError):
        await jobs.start(None, dict(SOURCE), jobs.defaults(), 5, chain=_chain(ref=""))
    assert store.list_jobs(5) == [] and pc["launched"] == []


def test_subject_id_stable_positive_63_bits():
    ids = ["20261207-101500-a1b2c3", "20261207-101500-a1b2c4", "20261207-101501-a1b2c3"]
    values = [jobs.subject_id(i) for i in ids]
    assert values == [jobs.subject_id(i) for i in ids]
    assert len(set(values)) == 3
    assert all(0 <= v < 2 ** 63 for v in values)


def test_org_of_job():
    assert jobs.org_id({"chain": _chain(org=3), "options": {"auto_schedule": {"org_id": 9}}}) == 3
    assert jobs.org_id({"chain": _chain(), "options": {"auto_schedule": {"org_id": 9}}}) == 9
    assert jobs.org_id({"options": {"auto_schedule": {"org_id": None}}}) is None
    assert jobs.org_id({"options": {}}) is None


def _done(owner, chain=None):
    job = store.new_job(dict(SOURCE), {}, owner_user_id=owner, chain=chain)
    store.patch_job(job["id"], status="done")
    return job["id"]


def test_chain_jobs_pruned_apart(pc, monkeypatch):
    monkeypatch.setattr(config, "KEEP_JOBS", 3)
    monkeypatch.setattr(config, "KEEP_CHAIN_JOBS", 2)
    manual = [_done(5) for _ in range(3)]
    auto = [_done(5, _chain(ref=f"chain/7/{n}/0")) for n in range(3)]
    left = {j["id"] for j in store.list_jobs(5)}
    assert left == set(manual) | set(auto[1:])

    newer = _done(5)
    left = {j["id"] for j in store.list_jobs(5)}
    assert left == set(manual[1:]) | {newer} | set(auto[1:])


def test_busy_chain_job_kept(pc, monkeypatch):
    monkeypatch.setattr(config, "KEEP_CHAIN_JOBS", 1)
    busy = store.new_job(dict(SOURCE), {}, owner_user_id=5, chain=_chain(ref="chain/7/1/0"))["id"]
    newer = _done(5, _chain(ref="chain/7/2/0"))
    assert {j["id"] for j in store.list_jobs(5)} == {busy, newer}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_chain_job_listed_for_its_owner(pc, pg_session):
    u = User(email="clip-chain@test.local", hashed_password="x", name="Clip", is_active=True)
    pg_session.add(u)
    await pg_session.flush()
    pg_session.add(UserApp(user_id=u.id, app="cm"))
    await pg_session.flush()
    await make_admin(pg_session, u, ("cm",))
    await pg_session.commit()
    job = await jobs.start(pg_session, dict(SOURCE), {**jobs.defaults(), "review": True}, u.id, chain=_chain())

    async def _db():
        yield pg_session
    app.dependency_overrides[get_db] = _db
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers={"X-Chapote-App": "cm"}) as c:
            c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(u.id))
            r = await c.get(f"{BASE}/jobs")
            assert r.status_code == 200, r.text
            assert [j["id"] for j in r.json()["items"]] == [job["id"]]
            r = await c.get(f"{BASE}/jobs/{job['id']}")
            assert r.status_code == 200, r.text
            assert r.json()["chain"] == _chain() and r.json()["options"]["review"] is True
    finally:
        app.dependency_overrides.pop(get_db, None)
