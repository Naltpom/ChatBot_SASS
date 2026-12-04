"""« Notre vision » (user story 62) : la feuille de route des réseaux, lue par tout le monde (GET /api/cm/vision : lignes
publiques seulement, sans les champs internes) et modifiée seulement par l'administration (admin de cm en session,
ou jeton de service d'un compte superadmin, comme /api/cm/admin/analytics). Données de départ de la migration =
contenu de repli de la page (shared/cm-core/vision.ts). Vraie base jetable."""
import importlib.util
import json
import sys
import types
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.i18n import tr
from src.main import app
from src.models.cm_admin import CmVisionEntry
from src.models.user import User, UserApp
from src.services import cm_vision

SERVICE = "svc-vision-token"
PUBLIC = "/api/cm/vision"
ADMIN = "/api/cm/admin/vision"
ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "api/alembic/versions/2027_01_20_c1a0de5e5539_cm_vision.py"
FALLBACK_TS = ROOT / "shared/cm-core/vision.ts"
INTERNAL = {"effort", "story_ref", "note", "public", "position", "created_at", "updated_by"}


def _seed() -> list[dict]:
    """SEED de la migration, sans exécuter alembic (op n'est pas lu à l'import)."""
    spec = importlib.util.spec_from_file_location("cm_vision_migration", MIGRATION)
    mod = importlib.util.module_from_spec(spec)
    real = sys.modules.get("alembic")
    sys.modules["alembic"] = types.SimpleNamespace(op=None)
    try:
        spec.loader.exec_module(mod)
    finally:
        if real is not None:
            sys.modules["alembic"] = real
        else:
            sys.modules.pop("alembic", None)
    return mod.SEED


def _fallback() -> list[dict]:
    """Bloc JSON VISION_DEPART de shared/cm-core/vision.ts (une ligne par réseau, entre les deux marqueurs)."""
    text = FALLBACK_TS.read_text()
    block = text.split("// VISION_DEPART:debut", 1)[1].split("// VISION_DEPART:fin", 1)[0]
    return [json.loads(line.strip().rstrip(",")) for line in block.splitlines() if line.strip()]


@pytest.fixture
def env(pg_session, monkeypatch):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "claude@t.dev")
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email, *, admin=False, superadmin=False) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_superadmin=superadmin,
             is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    if admin:
        from app_admins import make_admin
        await make_admin(db, u, apps=("cm",))
    return u


def _client(user: User | None = None, *, token: str | None = None, lang: str | None = None) -> httpx.AsyncClient:
    headers = {"X-Chapote-App": "cm"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if lang:
        headers["X-Chapote-Lang"] = lang
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


async def _seed_db(db) -> None:
    """Les lignes de départ, posées comme la migration (validées par les règles du service)."""
    for i, row in enumerate(_seed(), start=1):
        e = CmVisionEntry(position=i)
        cm_vision.apply(e, row)
        db.add(e)
    await db.commit()


# --------------------------------------------------------------------------
# Données de départ et repli de la page
# --------------------------------------------------------------------------

def test_seed_follows_the_roadmap_and_matches_the_page_fallback():
    seed = _seed()
    hidden = [r for r in seed if not r["public"]]
    assert {r["network"] for r in hidden} == {"Chine", "Plateformes pour adultes", "WhatsApp"}
    assert all(r["status"] == "dropped" for r in hidden)
    assert all(r["status"] in cm_vision.STATUSES for r in seed)
    assert [r["network"] for r in seed[:3]] == ["Podcasts", "Pinterest", "LinkedIn"]
    # Contenu de repli = version publique des lignes de départ, mêmes textes, même ordre.
    keys = ("status",) + cm_vision.PUBLIC_TEXTS
    public = [{k: r[k] for k in keys} for r in seed if r["public"]]
    fallback = _fallback()
    assert [{k: r[k] for k in keys} for r in fallback] == public
    assert [r["rank"] for r in fallback] == list(range(1, len(public) + 1))
    assert all(not (INTERNAL & set(r)) for r in fallback)


# --------------------------------------------------------------------------
# Lecture publique
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_public_read_hides_masked_rows_and_internal_fields(env):
    db = env
    await _seed_db(db)
    async with _client() as c:
        r = await c.get(PUBLIC)
    assert r.status_code == 200, r.text
    assert "max-age" in r.headers["cache-control"]
    data = r.json()
    entries = data["entries"]
    networks = [e["network"] for e in entries]
    assert "Chine" not in networks and "WhatsApp" not in networks and "Plateformes pour adultes" not in networks
    assert networks == [x["network"] for x in _fallback()]
    assert [e["rank"] for e in entries] == list(range(1, len(entries) + 1))
    for e in entries:
        assert not (INTERNAL & set(e)), e
        assert e["status"] != "dropped"
    assert data["updated_at"]


# --------------------------------------------------------------------------
# Droits
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_only_cm_admins_can_read_or_write_the_admin_routes(env):
    db = env
    await _seed_db(db)
    member = await _user(db, "membre@t.dev")
    await db.commit()
    first = (await db.execute(select(CmVisionEntry).order_by(CmVisionEntry.position))).scalars().first()
    calls = [("GET", ADMIN, None), ("POST", ADMIN, {"network": "Threads 2"}),
             ("PATCH", f"{ADMIN}/{first.id}", {"public": False}), ("PUT", f"{ADMIN}/order", {"ids": [first.id]}),
             ("DELETE", f"{ADMIN}/{first.id}", None)]
    for who, expected in ((None, 401), (member, 403)):
        async with _client(who) as c:
            for method, url, body in calls:
                r = await c.request(method, url, json=body)
                assert r.status_code == expected, (method, url, r.status_code, r.text)
    # Rien n'a changé.
    async with _client() as c:
        assert len((await c.get(PUBLIC)).json()["entries"]) == len(_fallback())
    assert (await db.get(CmVisionEntry, first.id)).public is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_token_follows_the_admin_rule(env):
    db = env
    await _seed_db(db)
    async with _client(token="mauvais") as c:
        assert (await c.get(ADMIN)).status_code == 401
    # Compte du jeton ni superadmin ni admin de cm : refusé.
    svc = await _user(db, "claude@t.dev")
    await db.commit()
    async with _client(token=SERVICE) as c:
        assert (await c.get(ADMIN)).status_code == 403
        assert (await c.post(ADMIN, json={"network": "Threads 2"})).status_code == 403
    # Superadmin : permis, auteur « service ».
    svc.is_superadmin = True
    await db.commit()
    async with _client(token=SERVICE) as c:
        r = await c.post(ADMIN, json={"network": "Threads 2", "status": "planned"})
        assert r.status_code == 201, r.text
        assert r.json()["updated_by"] == {"name": "Claude", "via": "service"}
        assert len((await c.get(ADMIN)).json()) == len(_seed()) + 1


# --------------------------------------------------------------------------
# Administration : créer, modifier, masquer, réordonner, supprimer
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_edits_and_the_public_page_follows(env):
    db = env
    await _seed_db(db)
    boss = await _user(db, "boss@t.dev", admin=True)
    await db.commit()
    async with _client(boss) as c, _client() as anon:
        rows = (await c.get(ADMIN)).json()
        assert [r["position"] for r in rows] == list(range(1, len(rows) + 1))
        assert {"effort", "story_ref", "note", "public"} <= set(rows[0])
        china = next(r for r in rows if r["network"] == "Chine")
        assert china["public"] is False and china["status"] == "dropped" and china["note"]

        # Créer en tête, textes nettoyés.
        r = await c.post(ADMIN, json={"network": "  Threads   2 ", "network_en": "", "status": "in_progress",
                                      "audience": "Beaucoup", "note": "Ligne 1\r\nLigne 2", "story_ref": 99,
                                      "effort": "faible", "position": 1})
        assert r.status_code == 201, r.text
        new = r.json()
        assert new["network"] == "Threads 2" and new["network_en"] is None and new["position"] == 1
        assert new["note"] == "Ligne 1\nLigne 2" and new["public"] is True
        assert new["updated_by"] == {"name": "Boss", "via": "human"}
        pub = (await anon.get(PUBLIC)).json()["entries"]
        assert pub[0]["network"] == "Threads 2" and pub[0]["rank"] == 1 and pub[0]["status"] == "in_progress"
        assert "note" not in pub[0] and "story_ref" not in pub[0] and "effort" not in pub[0]

        # Masquer au public, puis réafficher ; le rang public se recalcule sans trou.
        r = await c.patch(f"{ADMIN}/{new['id']}", json={"public": False, "status": "done", "position": 5})
        assert r.status_code == 200 and r.json()["public"] is False and r.json()["status"] == "done"
        assert r.json()["position"] == 1                      # le rang ne se change que par /order
        pub = (await anon.get(PUBLIC)).json()["entries"]
        assert pub[0]["network"] == "Podcasts" and pub[0]["rank"] == 1
        assert all(e["network"] != "Threads 2" for e in pub)
        # Une ligne écartée peut redevenir publique.
        r = await c.patch(f"{ADMIN}/{china['id']}", json={"public": True, "status": "idea"})
        assert r.status_code == 200
        assert any(e["network"] == "Chine" for e in (await anon.get(PUBLIC)).json()["entries"])

        # Réordonner (monter Pinterest d'un cran).
        rows = (await c.get(ADMIN)).json()
        ids = [r["id"] for r in rows]
        pin = next(r["id"] for r in rows if r["network"] == "Pinterest")
        i = ids.index(pin)
        ids[i - 1], ids[i] = ids[i], ids[i - 1]
        r = await c.put(f"{ADMIN}/order", json={"ids": ids})
        assert r.status_code == 200, r.text
        assert [x["id"] for x in r.json()] == ids and [x["position"] for x in r.json()] == list(range(1, len(ids) + 1))
        pub = (await anon.get(PUBLIC)).json()["entries"]
        assert [e["network"] for e in pub[:2]] == ["Pinterest", "Podcasts"]

        # Ordres invalides : il manque une ligne, une ligne en double, une inconnue.
        for bad in (ids[:-1], ids[:-1] + [ids[0]], ids[:-1] + [999999]):
            r = await c.put(f"{ADMIN}/order", json={"ids": bad})
            assert r.status_code == 400 and r.json()["detail"] == cm_vision.BAD_ORDER

        # Validation.
        assert (await c.post(ADMIN, json={"network": "   "})).json()["detail"] == "Réseau obligatoire."
        assert (await c.post(ADMIN, json={})).status_code == 400
        assert (await c.patch(f"{ADMIN}/{pin}", json={"network": None})).status_code == 400
        assert (await c.post(ADMIN, json={"network": "x" * 121})).status_code == 422
        assert (await c.post(ADMIN, json={"network": "Y", "status": "bientot"})).status_code == 422
        assert (await c.patch(f"{ADMIN}/999999", json={"public": True})).status_code == 404
        assert (await c.delete(f"{ADMIN}/999999")).status_code == 404

        # Supprimer : les rangs se resserrent.
        assert (await c.delete(f"{ADMIN}/{new['id']}")).json() == {"ok": True}
        rows = (await c.get(ADMIN)).json()
        assert all(r["id"] != new["id"] for r in rows)
        assert [r["position"] for r in rows] == list(range(1, len(rows) + 1))

    # Message d'erreur traduit pour le site en anglais.
    async with _client(boss, lang="en") as c:
        r = await c.patch(f"{ADMIN}/999999", json={"public": True})
        assert r.json()["detail"] == "Network not found in the roadmap."


def test_new_strings_are_translated():
    for fr in (cm_vision.NOT_FOUND, cm_vision.BAD_ORDER, cm_vision.TOO_MANY, cm_vision.BAD_STATUS, cm_vision.BAD_STORY,
               "Réseau obligatoire.", "Réseau : 120 caractères au plus.", "Précision : 300 caractères au plus.",
               "Audience : 200 caractères au plus.", "Concurrents : 300 caractères au plus.",
               "Accès à l’API : 400 caractères au plus.", "Effort : 80 caractères au plus.",
               "Note : 4000 caractères au plus."):
        assert tr(fr, "en") != fr, fr
