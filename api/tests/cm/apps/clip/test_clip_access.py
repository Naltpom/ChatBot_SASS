"""Clip Maker ouvert sur invitation : accès à l'API de Proto Cut par personne (app Clip, « recherche et liens », admins
de CM), projets et imports séparés, limites des personnes qui ne sont pas admins (429 `clip_quota`), coûts par
personne, notifications au seul propriétaire. Vraie base jetable, vraie session (cookie) sur l'application complète ;
Claude, yt-dlp, le relais du PC et l'API YouTube remplacés par des fonctions qui notent tout appel."""
import asyncio
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.routing import APIRoute

from app_admins import make_admin
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.user import User, UserApp
from src.cm.core import features as cm_features

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

BASE = "/api/cm/admin/proto-cut"
KEY = "sk-ant-test-0123456789"
NOT_FOUND = "Projet introuvable."
# Corps valides des routes qui en demandent un : la réponse attendue vient de l'accès, jamais de la validation.
BODIES = {
    ("PUT", "/settings"): {"clips": 3},
    ("POST", "/probe"): {"url": "https://x.test/v"},
    ("POST", "/suggestions"): {"source": {"title": "V"}},
    ("POST", "/uploads"): {"name": "v.mp4", "size": 10},
    ("POST", "/jobs"): {"url": "https://x.test/v"},
    ("PUT", "/jobs/{job_id}/draft"): {"clips": []},
    ("POST", "/jobs/{job_id}/finalize"): {"clips": []},
    ("POST", "/jobs/{job_id}/clips/{cid}/validate"): {"clip": {"start": 10, "end": 40}},
    ("POST", "/jobs/{job_id}/track"): {"t": 1, "box": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}, "start": 0, "end": 5},
    ("POST", "/jobs/{job_id}/detect"): {"start": 0, "end": 5},
    ("POST", "/jobs/{job_id}/derush"): {"start": 10, "end": 40, "derush": {"rhythm": "light"}},
    ("POST", "/jobs/{job_id}/clips/{cid}/scheduled"): {"post_id": 1, "at": "2026-12-06T10:00:00Z"},
    ("POST", "/jobs/{job_id}/clips/{cid}/template"): {"name": "plein_cadre"},
}


@pytest.fixture
def pc(tmp_path, monkeypatch, pg_session):
    """Proto Cut sur un dossier jetable, sans processus de travail ; appels sortants et notifications notés."""
    from src.cm.apps.clip import analyze, config, montage, notify, pipeline, source
    from src.services import youtube_service
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(config, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "HEAVY_LOCK", tmp_path / ".heavy.lock")
    calls = SimpleNamespace(launched=[], notices=[], outside=[], claude=[])
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": calls.launched.append((job_id, mode)))
    monkeypatch.setattr(pipeline, "launch_review", lambda job_id: calls.launched.append((job_id, "review-render")))
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False:
                        calls.notices.append((job.get("id"), event, job.get("owner_user_id"))))

    def outside(name):
        def fn(*a, **k):
            calls.outside.append(name)
            raise AssertionError(f"{name} ne doit pas être appelé")
        return fn
    for name in ("search", "probe", "download", "pc_ping", "_download_local"):
        monkeypatch.setattr(source, name, outside(f"source.{name}"))
    monkeypatch.setattr(youtube_service, "most_popular", outside("youtube.most_popular"))
    monkeypatch.setattr(youtube_service, "valid_access_token", outside("youtube.valid_access_token"))

    def suggest(api_key, model, src):
        calls.claude.append("idees")
        return [{"label": "L", "instruction": "I"}], {"model": model, "input_tokens": 10, "output_tokens": 5, "usd": 0.001}

    def for_clip(*a, **k):
        calls.claude.append("montage")
        return {"layers": []}, {"model": "claude-sonnet-5-5", "input_tokens": 10, "output_tokens": 5, "usd": 0.002}
    monkeypatch.setattr(analyze, "suggest_instructions", suggest)
    monkeypatch.setattr(montage, "for_clip", for_clip)

    async def _db():
        yield pg_session
    app.dependency_overrides[get_db] = _db
    calls.root = tmp_path
    yield calls
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email, *features, admin=False) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    if admin:
        await make_admin(db, u, ("cm",))
    await db.commit()
    for key in features:
        await cm_features.set_user(db, u.id, key, True)
    return u


def _client(user: User) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                          headers={"X-Chapote-App": "cm"})
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


def _job(owner=None, status="done", clips=True, **source):
    """Projet fini avec un clip rendu, sa transcription, sa copie légère et sa vignette."""
    from src.cm.apps.clip import store
    job = store.new_job({"kind": "upload", "title": "V", "duration": 300, **source},
                        {"clips": 3, "min_sec": 20, "max_sec": 60, "style": "karaoke", "layout": "auto", "review": True},
                        owner_user_id=owner.id if owner else None)
    clip = {"id": "c1", "start": 10, "end": 40, "title": "C", "hook": "", "status": "done", "kpis": {}, "montage_kpi": {}}

    def fn(j):
        j.update(status=status, baselines={}, clips=[clip] if clips else [])
        for s in j["steps"]:
            j["steps"][s] = {"status": "done", "progress": 1.0}
    store.update_job(job["id"], fn)
    d = store.job_dir(job["id"])
    store.write_json(job["id"], "transcript.json", {"segments": [{"s": 0, "e": 5, "t": "Bonjour"}],
                                                    "words": [{"w": "Bonjour", "s": 0, "e": 1}]})
    for name in ("proxy.mp4", "thumb.jpg"):
        (d / name).write_bytes(b"x" * 10)
    (d / "clips" / "c1").mkdir(parents=True)
    (d / "clips" / "c1" / "clip.mp4").write_bytes(b"y" * 10)
    return job["id"]


async def _upload(c, data=b"0123456789") -> str:
    r = await c.post(f"{BASE}/uploads", json={"name": "v.mp4", "size": len(data)})
    assert r.status_code == 200, r.text
    uid = r.json()["upload_id"]
    assert (await c.put(f"{BASE}/uploads/{uid}?offset=0", content=data)).json()["complete"] is True
    return uid


def _routes():
    from src.cm.apps.clip.router import router
    for r in router.routes:
        if isinstance(r, APIRoute):
            for m in sorted(r.methods - {"HEAD"}):
                yield m, r.path[len(BASE):]


def _fill(path, job_id="20261205-000000-abcdef", uid="abc123"):
    return path.replace("{job_id}", job_id).replace("{cid}", "c1").replace("{name}", "clip.mp4").replace("{uid}", uid)


async def _call(c, method, path, job_id="20261205-000000-abcdef", uid="abc123"):
    url = BASE + _fill(path, job_id, uid) + ("?offset=0" if path == "/uploads/{uid}" and method == "PUT" else "")
    if path.startswith("/search"):
        url += "?q=x"
    body = BODIES.get((method, path))
    if method in ("POST", "PUT", "PATCH"):
        if path == "/uploads/{uid}" and method == "PUT":
            return await c.request(method, url, content=b"01234")
        return await c.request(method, url, json=body if body is not None else {})
    return await c.request(method, url)


def _tree(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if not p.name.endswith(".lock"))


def _code(r) -> str:
    d = r.json().get("detail")
    return d.get("code") if isinstance(d, dict) else d



async def test_without_app_clip_every_route_is_refused(pg_session, pc):
    """CA1, CA2 : sans app Clip (avec ou sans « recherche et liens »), chaque route répond 403 `clip_off`, liste tirée
    des routes de l'application ; aucun fichier créé."""
    anna = await _user(pg_session, "anna@t.dev")
    relay_only = await _user(pg_session, "rel@t.dev", "clip_relay")
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    jid = _job(boss)
    before = _tree(pc.root)
    routes = list(_routes())
    assert len(routes) >= 35 and ("GET", "/jobs/{job_id}/clips/{cid}/{name}") in routes
    for who in (anna, relay_only):
        async with _client(who) as c:
            for method, path in routes:
                r = await _call(c, method, path, jid)
                assert r.status_code == 403 and _code(r) == "clip_off", (who.email, method, path, r.text)
    assert _tree(pc.root) == before
    assert pc.launched == [] and pc.outside == [] and pc.claude == []


async def test_clip_without_relay_cannot_reach_internet(pg_session, pc):
    """CA3 : app Clip sans « recherche et liens » → recherche, tendances, fiche, projet par lien (avec ou sans fichier)
    et relance d'un lien pas encore téléchargé refusés (403 `clip_relay_off`) ; rien n'est appelé, aucun projet créé."""
    from src.cm.apps.clip import store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    old = _job(anna, status="error", kind="url", url="https://x.test/old")
    store.update_job(old, lambda j: j["steps"]["download"].update(status="todo"))
    async with _client(anna) as c:
        uid = await _upload(c)
        for method, url, body in (("GET", "/search?q=chat", None), ("GET", "/trending?region=FR", None),
                                  ("POST", "/probe", {"url": "https://x.test/v"}),
                                  ("POST", "/jobs", {"url": "https://x.test/v"}),
                                  ("POST", "/jobs", {"url": "https://x.test/v", "upload_id": uid}),
                                  ("POST", f"/jobs/{old}/retry", None)):
            r = await c.request(method, BASE + url, json=body)
            assert r.status_code == 403 and _code(r) == "clip_relay_off", (url, r.text)
            assert "importez un fichier" in r.json()["detail"]["message"]
    assert pc.outside == [] and pc.launched == []
    assert [j["id"] for j in store.list_jobs()] == [old]


async def test_clip_without_relay_imports_a_file(pg_session, pc):
    """CA4 : import par morceaux puis projet lancé, propriétaire noté, notification « lancé » à cette personne."""
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    async with _client(anna) as c:
        uid = await _upload(c)
        assert (await c.get(f"{BASE}/uploads/{uid}")).json() == {"received": 10, "size": 10}
        r = await c.post(f"{BASE}/jobs", json={"upload_id": uid})
        assert r.status_code == 200, r.text
        job = r.json()
    assert job["owner_user_id"] == anna.id and job["limited"] is True and "usage" not in job
    assert pc.launched == [(job["id"], "full")] and pc.notices == [(job["id"], "started", anna.id)]


async def test_settings_are_admin_only_and_hidden_from_guests(pg_session, pc, monkeypatch):
    """CA5 : réglages, essais et dépenses refusés à une personne qui a Clip sans être admin ; ses réglages et l'état
    du serveur sans aucun secret, chemin ni modèle ; ce qui lui reste aujourd'hui et ses droits."""
    from src.cm.apps.clip import store
    store.save_settings({"anthropic_key": KEY, "pc_url": "https://pc.test", "pc_token": "SECRETPC", "cookies": "# c",
                         "proxy": "http://p.test"})
    anna = await _user(pg_session, "anna@t.dev", "app_clip", "clip_relay")
    async with _client(anna) as c:
        for method, url in (("PUT", "/settings"), ("POST", "/settings/test-key"), ("POST", "/settings/test-pc"),
                            ("GET", "/costs")):
            r = await c.request(method, BASE + url, json={"clips": 3} if method == "PUT" else None)
            assert r.status_code == 403 and _code(r) == "admin_only", (url, r.text)
        body = (await c.get(f"{BASE}/settings")).json()
        status = (await c.get(f"{BASE}/status")).json()
    hidden = {"key_hint", "has_key", "pc_url", "pc_always", "has_cookies", "has_proxy", "has_pc_token", "effort", "models"}
    assert not hidden & set(body) and not [k for k in body if k.startswith(("model", "guest_"))]
    assert "sk-ant" not in json.dumps(body) and "pc.test" not in json.dumps(body)
    assert body["access"] == {"admin": False, "relay": True} and body["clips"] == 0
    assert body["quota"]["limits"] == {"projects_day": 3, "active": 1, "minutes_day": 120, "minutes_video": 60,
                                       "claude_day": 20, "keep": 10}
    assert body["quota"]["left"] == {"projects": 3, "minutes": 120, "claude": 20, "active": 1}
    assert set(status) == {"tools", "ready"}
    assert pc.outside == []


async def test_cm_admin_keeps_everything_and_2fa_guards_settings_only(pg_session, pc, monkeypatch):
    """CA6, CA18 : un admin de CM garde toutes les routes, sans limite (4 projets en file, appels de Claude au-delà de
    la limite des invités) ; la 2FA de l'administration est exigée sur les réglages, pas sur les projets."""
    from src.cm.apps.clip import store
    from src.services import memberships
    store.save_settings({"anthropic_key": KEY, "guest_claude_day": 2})
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    async with _client(boss) as c:
        s = (await c.get(f"{BASE}/settings")).json()
        assert s["has_key"] and s["key_hint"] and s["guest_keep"] == 10 and s["access"] == {"admin": True, "relay": True}
        assert s["quota"] is None and "dir" in (await c.get(f"{BASE}/status")).json()
        assert (await c.put(f"{BASE}/settings", json={"clips": 4})).status_code == 200
        for _ in range(4):
            assert (await c.post(f"{BASE}/jobs", json={"upload_id": await _upload(c)})).status_code == 200
        for _ in range(3):
            r = await c.post(f"{BASE}/suggestions", json={"source": {"title": "V"}})
            assert r.status_code == 200 and r.json()["cost"]["usd"] == 0.001

        async def no_2fa(request, db, user):
            from fastapi import HTTPException
            raise HTTPException(403, "twofa_session_required")
        monkeypatch.setattr(memberships, "enforce_admin_2fa", no_2fa)
        assert (await c.put(f"{BASE}/settings", json={"clips": 2})).json()["detail"] == "twofa_session_required"
        assert (await c.get(f"{BASE}/costs")).status_code == 403
        assert (await c.get(f"{BASE}/jobs")).status_code == 200
        assert (await c.post(f"{BASE}/uploads", json={"name": "v.mp4", "size": 3})).status_code == 200
    assert len(pc.launched) == 4 and len(pc.claude) == 3



async def test_another_persons_project_is_not_found_on_every_route(pg_session, pc):
    """CA8 : chaque route /jobs/{id}… (liste tirée du routeur) appelée par B sur le projet de A répond 404
    « Projet introuvable. », comme un id inexistant ; job.json et fichiers de A inchangés, rien de lancé ni d'appelé."""
    from src.cm.apps.clip import store
    store.save_settings({"anthropic_key": KEY})
    a = await _user(pg_session, "a@t.dev", "app_clip", "clip_relay")
    b = await _user(pg_session, "b@t.dev", "app_clip", "clip_relay")
    jid = _job(a)
    before = (store.job_file(jid).read_bytes(), _tree(pc.root))
    routes = [(m, p) for m, p in _routes() if "{job_id}" in p]
    assert len(routes) >= 20
    async with _client(b) as c:
        for method, path in routes:
            r = await _call(c, method, path, jid)
            missing = await _call(c, method, path, "20261205-000000-000000")
            assert r.status_code == 404 and r.json() == missing.json(), (method, path, r.text)
            assert r.json()["detail"] == NOT_FOUND, (method, path)
    assert (store.job_file(jid).read_bytes(), _tree(pc.root)) == before
    assert pc.launched == [] and pc.claude == []


async def test_lists_and_uploads_are_per_person(pg_session, pc):
    """CA9, CA10 : chacun ne liste que ses projets ; un admin, les siens et ceux sans propriétaire ; l'import d'un
    autre est introuvable (lecture, envoi d'un morceau, lancement)."""
    a = await _user(pg_session, "a@t.dev", "app_clip")
    b = await _user(pg_session, "b@t.dev", "app_clip")
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    ja, jb, jboss, orphan = _job(a), _job(b), _job(boss), _job(None)
    async with _client(a) as ca, _client(b) as cb, _client(boss) as cboss:
        assert [j["id"] for j in (await ca.get(f"{BASE}/jobs")).json()["items"]] == [ja]
        assert [j["id"] for j in (await cb.get(f"{BASE}/jobs")).json()["items"]] == [jb]
        assert {j["id"] for j in (await cboss.get(f"{BASE}/jobs")).json()["items"]} == {jboss, orphan}
        assert (await cb.get(f"{BASE}/jobs/{orphan}")).status_code == 404
        uid = await _upload(ca)
        assert (await cb.get(f"{BASE}/uploads/{uid}")).status_code == 404
        assert (await cb.put(f"{BASE}/uploads/{uid}?offset=0", content=b"zz")).status_code == 404
        assert (await cb.post(f"{BASE}/jobs", json={"upload_id": uid})).status_code == 404
        assert (await cboss.get(f"{BASE}/uploads/{uid}")).status_code == 404
        assert (await ca.get(f"{BASE}/uploads/{uid}")).json()["received"] == 10


async def test_costs_never_attached_to_another_persons_project(pg_session, pc):
    """CA11 : B ne rattache ni une idée de consignes au projet de A (ni à un projet inexistant : coût sans projet,
    pas de 404), ni les coûts de A à son propre projet ; le coût est relevé avec la personne et son montant n'est
    montré qu'aux admins."""
    from src.cm.apps.clip import costs, store
    store.save_settings({"anthropic_key": KEY})
    a = await _user(pg_session, "a@t.dev", "app_clip")
    b = await _user(pg_session, "b@t.dev", "app_clip")
    ja = _job(a)
    async with _client(a) as ca, _client(b) as cb:
        mine = (await ca.post(f"{BASE}/suggestions", json={"source": {"title": "V"}})).json()["cost"]
        assert set(mine) == {"id"}
        loose = []
        for job_id in (ja, "20261205-000000-000000"):
            r = await cb.post(f"{BASE}/suggestions", json={"source": {"title": "V"}, "job_id": job_id})
            assert r.status_code == 200, r.text
            loose.append(r.json()["cost"]["id"])
        assert pc.claude == ["idees"] * 3
        theirs = (await cb.post(f"{BASE}/suggestions", json={"source": {"title": "V"}})).json()["cost"]
        r = await cb.post(f"{BASE}/jobs", json={"upload_id": await _upload(cb), "cost_ids": [mine["id"], theirs["id"]]})
        assert r.status_code == 200
        jb = r.json()["id"]
        assert "costs" not in (await cb.get(f"{BASE}/jobs/{jb}")).json()
    rows = {e["id"]: e for e in costs.entries()}
    assert rows[mine["id"]]["job_id"] is None and rows[mine["id"]]["user_id"] == a.id
    assert all(rows[i]["job_id"] is None and rows[i]["user_id"] == b.id for i in loose)
    assert rows[theirs["id"]]["job_id"] == jb and rows[theirs["id"]]["user_id"] == b.id
    assert costs.of_job(ja)["calls"] == 0


async def test_pruning_keeps_each_persons_projects(pg_session, pc):
    """CA13 : le 11ᵉ projet de B efface le plus ancien de B, jamais un projet de A, d'un admin ou sans propriétaire,
    même plus anciens."""
    from src.cm.apps.clip import store
    store.save_settings({"guest_projects_day": 50})
    a = await _user(pg_session, "a@t.dev", "app_clip")
    b = await _user(pg_session, "b@t.dev", "app_clip")
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    others = [_job(a), _job(boss), _job(None)]
    mine = []
    for i in range(10):
        jid = _job(b)
        store.patch_job(jid, created_at=store.now() - 100 + i)
        mine.append(jid)
    for jid in others:
        store.patch_job(jid, created_at=store.now() - 1000)
    async with _client(b) as c:
        r = await c.post(f"{BASE}/jobs", json={"upload_id": await _upload(c)})
        assert r.status_code == 200, r.text
        listed = [j["id"] for j in (await c.get(f"{BASE}/jobs")).json()["items"]]
    assert len(listed) == 10 and mine[0] not in listed and set(mine[1:]) < set(listed)
    assert all(store.raw_job(j) for j in others)



async def test_three_projects_a_day(pg_session, pc):
    """CA14 : 4ᵉ projet du jour refusé (429 `clip_quota`, message qui dit la limite et quand elle se libère) ; effacer
    un projet ne rend rien ; ce qui reste suit les lancements."""
    from src.cm.apps.clip import store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    async with _client(anna) as c:
        for left in (2, 1, 0):
            r = await c.post(f"{BASE}/jobs", json={"upload_id": await _upload(c)})
            assert r.status_code == 200, r.text
            store.patch_job(r.json()["id"], status="done")
            assert (await c.get(f"{BASE}/settings")).json()["quota"]["left"]["projects"] == left
        assert (await c.delete(f"{BASE}/jobs/{r.json()['id']}")).status_code == 200
        r = await c.post(f"{BASE}/jobs", json={"upload_id": await _upload(c)})
    assert r.status_code == 429
    d = r.json()["detail"]
    assert d["code"] == "clip_quota" and d["limit"] == "projects_day"
    assert d["message"] == "Limite du jour atteinte : 3 projets par jour. De nouveau possible demain."
    assert d["retry_at"].endswith(("+01:00", "+02:00")) and "T00:00:00" in d["retry_at"]
    assert len(pc.launched) == 3


async def test_one_project_at_a_time(pg_session, pc):
    """CA15 : un projet en file → nouveau projet et relance d'un autre refusés (429) ; une fois fini, c'est possible."""
    from src.cm.apps.clip import store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    old = _job(anna, status="error")
    async with _client(anna) as c:
        first = (await c.post(f"{BASE}/jobs", json={"upload_id": await _upload(c)})).json()["id"]
        r = await c.post(f"{BASE}/jobs", json={"upload_id": await _upload(c)})
        assert r.status_code == 429 and r.json()["detail"]["limit"] == "active" and r.json()["detail"]["retry_at"] is None
        assert "en file ou en cours" in r.json()["detail"]["message"]
        assert (await c.post(f"{BASE}/jobs/{old}/retry")).status_code == 429
        store.patch_job(first, status="done")
        assert (await c.post(f"{BASE}/jobs/{old}/retry")).status_code == 200
    assert pc.launched == [(first, "full"), (old, "full")]


async def test_simultaneous_launches_let_one_through(pg_session, pc):
    """Deux lancements en même temps (même worker, puis deux fils comme deux workers) : un seul passe la limite « un
    projet à la fois »."""
    from src.cm.apps.clip import store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    async with _client(anna) as c:
        uids = [await _upload(c), await _upload(c)]
        got = await asyncio.gather(*(c.post(f"{BASE}/jobs", json={"upload_id": u}) for u in uids))
    assert sorted(r.status_code for r in got) == [200, 429]
    for j in store.list_jobs():
        store.patch_job(j["id"], status="done")
    out: list = []
    barrier = threading.Barrier(2)

    def launch():
        barrier.wait()
        try:
            out.append(store.new_job({"kind": "upload"}, {}, owner_user_id=anna.id, limits=store.limits())["id"])
        except store.QuotaError as e:
            out.append(e.limit)
    threads = [threading.Thread(target=launch) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert out.count("active") == 1
    assert store.raw_job(next(x for x in out if x != "active"))["owner_user_id"] == anna.id


async def test_minutes_per_video_and_per_day(pg_session, pc, monkeypatch):
    """CA16 : à la création (durée lue sur le fichier importé) : plus de 60 min → 429 ; total du jour au-delà de
    120 min → 429 ; une vidéo refusée ne compte pas."""
    from src.cm.apps.clip import render, store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    durations = iter([61 * 60, 50 * 60, 50 * 60, 30 * 60])
    monkeypatch.setattr(render, "probe_media", lambda path: {"duration": next(durations), "width": 1920, "height": 1080})
    async with _client(anna) as c:
        r = await c.post(f"{BASE}/jobs", json={"upload_id": await _upload(c)})
        assert r.status_code == 429 and r.json()["detail"]["limit"] == "minutes_video"
        assert r.json()["detail"]["message"] == "Vidéo trop longue (61 min) : 60 min au plus par vidéo."
        for _ in range(2):
            r = await c.post(f"{BASE}/jobs", json={"upload_id": await _upload(c)})
            assert r.status_code == 200, r.text
            store.patch_job(r.json()["id"], status="done")
        r = await c.post(f"{BASE}/jobs", json={"upload_id": await _upload(c)})
        assert r.status_code == 429 and r.json()["detail"]["limit"] == "minutes_day"
        assert "120 min de vidéo par jour (il reste 20 min" in r.json()["detail"]["message"]
        assert (await c.get(f"{BASE}/settings")).json()["quota"]["left"] == {"projects": 1, "minutes": 20, "claude": 20,
                                                                              "active": 1}


async def test_long_video_blocks_before_transcription(pg_session, pc, monkeypatch):
    """CA16 : durée inconnue au lancement → projet arrêté « bloqué » à la fiche ou au téléchargement, avec la raison,
    sans transcription ; ses minutes ne comptent pas. Projet d'un admin : aucune limite."""
    from src.cm.apps.clip import config, pipeline, render, store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    transcribed = []
    monkeypatch.setattr(pipeline, "step_transcribe", lambda job: transcribed.append(job.id))
    monkeypatch.setattr(render, "probe_media", lambda path: {"duration": 70 * 60, "width": 1920, "height": 1080})
    monkeypatch.setattr(render, "make_proxy", lambda *a, **k: None)
    monkeypatch.setattr(pipeline, "subprocess", SimpleNamespace(run=lambda *a, **k: None))   # miniature : pas de ffmpeg en CI
    monkeypatch.setattr(pipeline, "step_analyze", lambda job: None)
    monkeypatch.setattr(pipeline, "step_montage", lambda job: None)
    monkeypatch.setattr(pipeline, "step_derush", lambda job: None)

    def upload_job(owner, limits):
        up = config.UPLOADS / f"up{owner.id}"
        up.mkdir(parents=True)
        (up / "data").write_bytes(b"x")
        return store.new_job({"kind": "upload", "upload_id": up.name, "file_name": "v.mp4"}, {"review": True},
                             owner_user_id=owner.id, limits=limits)["id"]
    by_sheet = store.new_job({"kind": "upload", "duration": 65 * 60}, {}, owner_user_id=anna.id,
                             limits={**store.limits(), "active": 5})["id"]
    pipeline.run(by_sheet)
    by_file = upload_job(anna, {**store.limits(), "active": 5})
    pipeline.run(by_file)
    sheet, file = store.raw_job(by_sheet), store.raw_job(by_file)
    assert sheet["status"] == "error" and sheet["error"] == "Vidéo trop longue (65 min) : 60 min au plus par vidéo."
    assert sheet["steps"]["source"]["status"] == "error"
    assert file["status"] == "error" and file["error"] == "Vidéo trop longue (70 min) : 60 min au plus par vidéo."
    assert file["steps"]["source"]["status"] == "done" and file["steps"]["download"]["status"] == "error"
    assert transcribed == [] and store.quota(anna.id)["used"]["minutes"] == 0
    assert [(j, e) for j, e, _ in pc.notices] == [(by_sheet, "blocked"), (by_file, "blocked")]
    mine = upload_job(boss, None)
    pipeline.run(mine)
    assert transcribed == [mine]


async def test_claude_calls_a_day(pg_session, pc, monkeypatch):
    """CA17 : 20 appels de Claude à la demande par jour (idées, montage, nouvelle sélection) ; le 21ᵉ → 429, Claude
    jamais appelé ; un appel raté ne compte pas."""
    from src.cm.apps.clip import analyze, store
    store.save_settings({"anthropic_key": KEY})
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    jid = _job(anna)
    async with _client(anna) as c:
        for _ in range(18):
            assert (await c.post(f"{BASE}/suggestions", json={"source": {"title": "V"}})).status_code == 200
        assert (await c.post(f"{BASE}/jobs/{jid}/clips/c1/montage", json={})).status_code == 200
        assert (await c.post(f"{BASE}/jobs/{jid}/analyze", json={})).status_code == 200
        assert pc.launched == [(jid, "analyze")]
        store.patch_job(jid, status="done")
        for method, url, body in (("POST", "/suggestions", {"source": {"title": "V"}}),
                                  ("POST", f"/jobs/{jid}/clips/c1/montage", {}), ("POST", f"/jobs/{jid}/analyze", {})):
            r = await c.request(method, BASE + url, json=body)
            assert r.status_code == 429 and r.json()["detail"]["limit"] == "claude_day", url
            assert r.json()["detail"]["message"] == ("Limite du jour atteinte : 20 appels de Claude par jour. De nouveau "
                                                     "possible demain.")
    assert len(pc.claude) == 19 and pc.launched == [(jid, "analyze")]
    store.save_settings({"guest_claude_day": 21})

    def broken(*a, **k):
        raise analyze.AnalyzeError("Claude indisponible")
    monkeypatch.setattr(analyze, "suggest_instructions", broken)
    async with _client(anna) as c:
        assert (await c.post(f"{BASE}/suggestions", json={"source": {"title": "V"}})).status_code == 502
    assert store.quota(anna.id)["left"]["claude"] == 1


async def test_guest_limits_set_by_an_admin_apply_at_once(pg_session, pc):
    """CA31 : un admin règle les limites des invités ; la requête suivante de l'invité les applique."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    async with _client(boss) as cb:
        assert (await cb.put(f"{BASE}/settings", json={"guest_projects_day": 0})).status_code == 422
        r = await cb.put(f"{BASE}/settings", json={"guest_projects_day": 1, "guest_minutes_video": 30})
        assert r.status_code == 200 and r.json()["guest_projects_day"] == 1
    async with _client(anna) as c:
        assert (await c.get(f"{BASE}/settings")).json()["quota"]["limits"]["minutes_video"] == 30
        assert (await c.post(f"{BASE}/jobs", json={"upload_id": await _upload(c)})).status_code == 200
        r = await c.post(f"{BASE}/jobs", json={"upload_id": await _upload(c)})
        assert r.status_code == 429 and "1 projet par jour" in r.json()["detail"]["message"]


async def test_costs_total_per_person(pg_session, pc):
    """CA30 : Dépenses IA (admins) : total par personne, avec son nom, en plus des totaux existants."""
    from src.cm.apps.clip import store
    store.save_settings({"anthropic_key": KEY})
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    async with _client(anna) as c:
        for _ in range(2):
            await c.post(f"{BASE}/suggestions", json={"source": {"title": "V"}})
    async with _client(boss) as c:
        await c.post(f"{BASE}/suggestions", json={"source": {"title": "V"}})
        body = (await c.get(f"{BASE}/costs")).json()
    assert body["total"]["calls"] == 3
    assert body["users"] == [{"user_id": anna.id, "usd": 0.002, "calls": 2, "name": "Anna", "email": "anna@t.dev"},
                             {"user_id": boss.id, "usd": 0.001, "calls": 1, "name": "Boss", "email": "boss@t.dev"}]


async def test_notification_goes_to_the_owner_with_the_clip_maker_link(monkeypatch):
    """CA28 : avis envoyé au seul propriétaire, lien /clip-maker/<id> ; projet sans propriétaire : rien."""
    from src.cm.apps.clip import notify
    from src.cm.core import push as cm_push
    sent = []

    async def notify_person(db, user_id, kind, **kw):
        sent.append((user_id, kind, kw["link"]))
    monkeypatch.setattr(cm_push, "notify_person", notify_person)
    job = {"id": "20261205-101010-abcdef", "source": {"title": "V"}}
    for owner in (None, 0):
        notify.send({**job, "owner_user_id": owner}, "done", wait=True)
    notify.send(job, "done", wait=True)
    assert sent == []
    notify.send({**job, "owner_user_id": 7}, "done", wait=True)
    assert sent == [(7, "protocut", "/clip-maker/20261205-101010-abcdef")]


WORDS = [{"w": f"m{i}", "s": i * 0.5, "e": i * 0.5 + 0.4} for i in range(600)]   # parole continue sur 300 s


async def test_derush_counts_as_a_claude_call(pg_session, pc, monkeypatch):
    """CA17 : le dérush d'une plage qui demande Claude (faux départs, hors sujet, avec une clé) compte dans les appels
    du jour ; au-delà → 429, Claude jamais appelé. Réponse gardée, rythme sans Claude ou Claude indisponible : ne
    compte pas."""
    from src.cm.apps.clip import analyze, derush, store
    store.save_settings({"anthropic_key": KEY, "guest_claude_day": 2})
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    jid = _job(anna)
    store.write_json(jid, "transcript.json", {"segments": [], "words": WORDS})
    asked = []

    def ask(key, model, words, context):
        asked.append(len(words))
        return [], {"model": model, "input_tokens": 10, "output_tokens": 5, "usd": 0.001}
    monkeypatch.setattr(derush, "ask_claude", ask)

    async def run(c, start, end, rhythm="normal"):
        return await c.post(f"{BASE}/jobs/{jid}/derush", json={"start": start, "end": end, "derush": {"rhythm": rhythm}})
    async with _client(anna) as c:
        assert (await run(c, 10, 40)).json()["ai"] == "claude"
        assert (await run(c, 10, 40)).json()["ai"] == "cache"
        assert (await run(c, 50, 80, "light")).status_code == 200
        monkeypatch.setattr(derush, "ask_claude", lambda *a: (_ for _ in ()).throw(analyze.AnalyzeError("panne")))
        assert (await run(c, 50, 80)).json()["ai"] == "error"
        assert store.quota(anna.id)["used"]["claude"] == 1
        monkeypatch.setattr(derush, "ask_claude", ask)
        assert (await run(c, 50, 80)).json()["ai"] == "claude"
        r = await run(c, 100, 130)
        assert r.status_code == 429 and r.json()["detail"]["limit"] == "claude_day"
        assert (await run(c, 100, 130, "light")).status_code == 200
    assert len(asked) == 2 and store.quota(anna.id)["used"]["claude"] == 2


async def test_renders_wait_for_the_running_project(pg_session, pc):
    """CA15 : un projet en cours → sur un autre projet, ajout d'un clip, retouche qui refait le rendu, validation d'un
    clip et de tous les moments refusés (429 `active`), rien n'est changé ni lancé ; une retouche sans nouveau rendu
    passe. Le rendu des clips validés dans l'éditeur compte comme un projet en cours."""
    from src.cm.apps.clip import store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    a = _job(anna, status="running")
    b = _job(anna, status="review")
    async with _client(anna) as c:
        assert (await c.patch(f"{BASE}/jobs/{b}/clips/c1", json={"title": "Titre"})).status_code == 200
        before = store.job_file(b).read_bytes()
        for method, url, body in (("POST", f"/jobs/{b}/clips", {"start": 50, "end": 80}),
                                  ("PATCH", f"/jobs/{b}/clips/c1", {"hook": "Nouveau"}),
                                  ("POST", f"/jobs/{b}/clips/c2/validate", {"clip": {"start": 100, "end": 130}}),
                                  ("POST", f"/jobs/{b}/finalize", {"clips": [{"start": 100, "end": 130}]})):
            r = await c.request(method, BASE + url, json=body)
            assert r.status_code == 429 and r.json()["detail"]["limit"] == "active", (url, r.text)
        assert store.job_file(b).read_bytes() == before and pc.launched == []
        store.patch_job(a, status="done")
        r = await c.post(f"{BASE}/jobs/{b}/clips/c2/validate", json={"clip": {"start": 100, "end": 130}})
        assert r.status_code == 200, r.text
        assert pc.launched == [(b, "review-render")] and store.raw_job(b)["render_active"] is True
        r = await c.post(f"{BASE}/jobs/{a}/clips", json={"start": 50, "end": 80})
        assert r.status_code == 429 and r.json()["detail"]["limit"] == "active"
    assert pc.launched == [(b, "review-render")]


async def test_validation_with_ai_review_counts_claude_calls(pg_session, pc):
    """CA17 : avec les réglages choisis par l'IA, chaque clip validé sera relu par Claude : deux appels par clip
    (relecture et seconde relecture possible), refusés au-delà de la limite du jour (429, rien n'est changé ni
    lancé)."""
    from src.cm.apps.clip import store
    store.save_settings({"anthropic_key": KEY, "guest_claude_day": 3})
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    b = _job(anna, status="review")
    store.update_job(b, lambda j: j["options"].update(auto_settings=True))
    store.take_claude(anna.id, store.limits())
    before = store.job_file(b).read_bytes()
    async with _client(anna) as c:
        r = await c.post(f"{BASE}/jobs/{b}/finalize", json={"clips": [{"start": 100, "end": 130}, {"start": 150, "end": 180}]})
        assert r.status_code == 429 and r.json()["detail"]["limit"] == "claude_day"
        assert store.job_file(b).read_bytes() == before and pc.launched == []
        r = await c.post(f"{BASE}/jobs/{b}/clips/c2/validate", json={"clip": {"start": 100, "end": 130}})
        assert r.status_code == 200, r.text
    assert store.quota(anna.id)["used"]["claude"] == 3 and pc.launched == [(b, "review-render")]


async def test_guest_duration_never_comes_from_the_client(pg_session, pc, monkeypatch):
    """CA16 : la durée d'une fiche envoyée par un invité est ignorée (la fiche est relue par le serveur) ; celle d'un
    admin est gardée. Le téléchargement par yt-dlp est plafonné à ce qui reste à la personne et à `max_source_min`."""
    from src.cm.apps.clip import pipeline, source, store
    from src.services import safe_fetch

    async def public(url):
        return "93.184.215.14"
    monkeypatch.setattr(safe_fetch, "resolve_public_ip", public)
    store.save_settings({"max_source_min": 45, "guest_minutes_day": 30})
    anna = await _user(pg_session, "anna@t.dev", "app_clip", "clip_relay")
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    url = "https://x.test/v"
    sheet = {"url": url, "title": "Courte ?", "duration": 1}
    jobs = {}
    for who in (anna, boss):
        async with _client(who) as c:
            r = await c.post(f"{BASE}/jobs", json={"url": url, "source": sheet})
            assert r.status_code == 200, r.text
            jobs[who.id] = r.json()["id"]
    guest, admin = store.raw_job(jobs[anna.id])["source"], store.raw_job(jobs[boss.id])["source"]
    assert "duration" not in guest and not guest.get("probed") and guest["title"] == "Courte ?"
    assert admin["duration"] == 1 and admin["probed"] is True
    assert store.quota(anna.id)["used"]["minutes"] == 0
    caps = []

    def download(url, dest, progress, max_seconds=None, limited=False):
        caps.append((max_seconds, limited))
        raise source.SourceError("arrêt")
    monkeypatch.setattr(source, "download", download)
    for jid in (jobs[anna.id], jobs[boss.id]):
        store.update_job(jid, lambda j: j["steps"]["source"].update(status="done"))
        with pytest.raises(source.SourceError):
            pipeline.step_download(pipeline.Job(jid))
    assert caps == [(30 * 60, True), (45 * 60, False)]


async def test_guest_links_must_lead_to_public_addresses(pg_session, pc):
    """Un invité ne fait lire par le serveur (yt-dlp, relais du PC) qu'une adresse publique en https : fiche, projet
    par lien (avec ou sans fichier) et relance d'un lien pas encore téléchargé refusés (422), yt-dlp jamais appelé."""
    from src.cm.apps.clip import store
    anna = await _user(pg_session, "anna@t.dev", "app_clip", "clip_relay")
    bad = ["https://127.0.0.1/v", "https://10.1.2.3/v", "https://169.254.169.254/latest/meta-data/",
           "https://[::1]/v", "http://93.184.215.14/v"]
    old = _job(anna, status="error", kind="url", url=bad[2])
    store.update_job(old, lambda j: j["steps"]["download"].update(status="todo"))
    async with _client(anna) as c:
        uid = await _upload(c)
        for url in bad:
            for path, body in (("/probe", {"url": url}), ("/jobs", {"url": url}), ("/jobs", {"url": url, "upload_id": uid})):
                r = await c.post(BASE + path, json=body)
                assert r.status_code == 422 and "adresse publique" in r.json()["detail"], (path, url, r.text)
        r = await c.post(f"{BASE}/jobs/{old}/retry")
        assert r.status_code == 422 and "adresse publique" in r.json()["detail"]
    assert pc.outside == [] and pc.launched == [] and [j["id"] for j in store.list_jobs()] == [old]


async def test_minutes_of_a_relaunched_project_count_today(pg_session, pc):
    """Un projet créé un autre jour et relancé : ses minutes comptent sur le jour du contrôle."""
    from src.cm.apps.clip import store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    jid = store.new_job({"kind": "upload"}, {}, owner_user_id=anna.id, limits=store.limits())["id"]
    store.patch_job(jid, created_at=store.now() - 3 * 86400)
    store.check_minutes(jid, 600)
    assert store.quota(anna.id)["used"]["minutes"] == 10


async def test_resume_stops_a_link_when_the_person_lost_links(pg_session, pc, monkeypatch):
    """Reprise automatique d'un projet limité dont le lien n'est pas encore lu : la personne n'a plus « recherche et
    liens » → projet en erreur avec la raison, rien de relancé ; avec, ou si la vidéo est un fichier importé : repris."""
    from src.cm.apps.clip import pipeline, store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    lim = {**store.limits(), "active": 5}

    def stale(source):
        jid = store.new_job(source, {}, owner_user_id=anna.id, limits=lim)["id"]
        store.patch_job(jid, status="running", heartbeat=store.now() - 1000)
        return jid
    link = stale({"kind": "url", "url": "https://x.test/v"})
    with_file = stale({"kind": "url", "url": "https://x.test/w", "upload_id": "abc", "probed": True})
    asked = []
    monkeypatch.setattr(pipeline, "owner_has_relay", lambda user_id: asked.append(user_id) or False)
    assert pipeline.resume_stale() == [with_file]
    assert store.raw_job(link)["status"] == "error" and store.raw_job(link)["error"] == pipeline.RELAY_LOST
    assert asked == [anna.id] and pc.launched == [(with_file, "full")]
    again = stale({"kind": "url", "url": "https://x.test/z"})
    monkeypatch.setattr(pipeline, "owner_has_relay", lambda user_id: True)
    assert again in pipeline.resume_stale()


async def test_owner_has_relay_reads_the_database(pg_session, pc, monkeypatch):
    """Droits lus en base par le fil de reprise : « recherche et liens » ou admin de CM ; personne inconnue : non."""
    from src.core.config import settings
    from src.cm.apps.clip import pipeline
    monkeypatch.setattr(settings, "DATABASE_URL", str(pg_session.bind.url.render_as_string(hide_password=False)))
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    rel = await _user(pg_session, "rel@t.dev", "app_clip", "clip_relay")
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    got = await asyncio.to_thread(lambda: [pipeline.owner_has_relay(u) for u in (anna.id, rel.id, boss.id, 999999)])
    assert got == [False, True, True, False]


async def test_two_unfinished_imports_at_a_time(pg_session, pc):
    """Un invité a au plus 2 imports pas finis (429 `clip_quota`, `limit: "uploads"`) ; un import fini, ou abandonné
    depuis un jour (alors effacé), libère la place ; un admin n'a pas de limite."""
    import os
    from src.cm.apps.clip import config
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    async with _client(anna) as c:
        ids = [(await c.post(f"{BASE}/uploads", json={"name": "v.mp4", "size": 10})).json()["upload_id"] for _ in range(2)]
        r = await c.post(f"{BASE}/uploads", json={"name": "v.mp4", "size": 10})
        assert r.status_code == 429 and _code(r) == "clip_quota" and r.json()["detail"]["limit"] == "uploads"
        assert "2 imports en cours" in r.json()["detail"]["message"]
        assert (await c.put(f"{BASE}/uploads/{ids[0]}?offset=0", content=b"0123456789")).json()["complete"] is True
        assert (await c.post(f"{BASE}/uploads", json={"name": "v.mp4", "size": 10})).status_code == 200
        assert (await c.post(f"{BASE}/uploads", json={"name": "v.mp4", "size": 10})).status_code == 429
        old = config.UPLOADS / ids[1] / "data"
        os.utime(old, (old.stat().st_atime - 2 * 86400, old.stat().st_mtime - 2 * 86400))
        assert (await c.post(f"{BASE}/uploads", json={"name": "v.mp4", "size": 10})).status_code == 200
        assert not old.parent.exists()
    async with _client(boss) as c:
        for _ in range(3):
            assert (await c.post(f"{BASE}/uploads", json={"name": "v.mp4", "size": 10})).status_code == 200


async def test_chunk_beyond_the_announced_size_is_refused(pg_session, pc):
    """Un morceau qui dépasserait la taille annoncée → 413, rien n'est écrit (le fichier ne grossit pas)."""
    from src.cm.apps.clip import config
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    async with _client(anna) as c:
        uid = (await c.post(f"{BASE}/uploads", json={"name": "v.mp4", "size": 10})).json()["upload_id"]
        assert (await c.put(f"{BASE}/uploads/{uid}?offset=0", content=b"012345")).json()["received"] == 6
        data = config.UPLOADS / uid / "data"
        for offset, chunk in ((6, b"6789X"), (6, b"6" * 100), (0, b"0" * 11)):
            r = await c.put(f"{BASE}/uploads/{uid}?offset={offset}", content=chunk)
            assert r.status_code == 413 and r.json()["detail"] == "Plus d'octets que prévu."
            assert data.read_bytes() == b"012345"
        assert (await c.put(f"{BASE}/uploads/{uid}?offset=6", content=b"6789")).json()["complete"] is True


async def test_stale_render_in_the_editor_no_longer_counts(pg_session, pc):
    """Un rendu dans l'éditeur sans signe de vie depuis plus de 2 min ne compte plus comme un projet en cours."""
    from src.cm.apps.clip import store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    b = _job(anna, status="review")
    store.patch_job(b, render_active=True, heartbeat=store.now())
    assert store.busy_count(anna.id) == 1
    store.patch_job(b, heartbeat=store.now() - store.STALE_AFTER - 5)
    assert store.busy_count(anna.id) == 0 and store.quota(anna.id)["left"]["active"] == 1


async def test_relay_lost_on_resume_notifies_the_owner(pg_session, pc, monkeypatch):
    """Projet arrêté à la reprise faute de « recherche et liens » : avis « bloqué » à son propriétaire, avec la raison."""
    from src.cm.apps.clip import pipeline, store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    jid = store.new_job({"kind": "url", "url": "https://x.test/v"}, {}, owner_user_id=anna.id, limits=store.limits())["id"]
    store.patch_job(jid, status="running", heartbeat=store.now() - 1000)
    monkeypatch.setattr(pipeline, "owner_has_relay", lambda user_id: False)
    assert pipeline.resume_stale() == []
    assert pc.notices == [(jid, "blocked", anna.id)] and pc.launched == []


async def test_old_imports_are_removed_unless_a_project_uses_them(pg_session, pc):
    """Un import (fini ou non) sans envoi depuis plus d'un jour est effacé à la création d'un import, sauf s'il sert à
    un projet qui ne l'a pas encore pris ; les imports récents restent."""
    import os
    from src.cm.apps.clip import config, store
    anna = await _user(pg_session, "anna@t.dev", "app_clip")
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    async with _client(boss) as c:
        done = await _upload(c)
        used = await _upload(c)
        fresh = await _upload(c)
    store.new_job({"kind": "upload", "upload_id": used, "file_name": "v.mp4"}, {}, owner_user_id=boss.id)
    for uid in (done, used):
        data = config.UPLOADS / uid / "data"
        os.utime(data, (data.stat().st_atime - 2 * 86400, data.stat().st_mtime - 2 * 86400))
    async with _client(anna) as c:
        assert (await c.post(f"{BASE}/uploads", json={"name": "v.mp4", "size": 10})).status_code == 200
    assert not (config.UPLOADS / done).exists()
    assert (config.UPLOADS / used / "data").exists() and (config.UPLOADS / fresh / "data").exists()
