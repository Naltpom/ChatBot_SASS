"""Suivi d'audience de cm (GET /api/cm/admin/analytics, cm/apps/admin/analytics/service.py) : sources non configurées,
source en erreur isolée, chemins à id regroupés, aucun jeton dans la réponse, accès superadmin seulement (session
ou jeton de service), borne de `jours`, cache. Aucun appel réseau : httpx.MockTransport ; aucune base."""
import base64
import json
from datetime import datetime, timezone

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from src.core.config import settings
from src.core.database import get_db
from src.main import app
from src.cm.apps.admin.analytics import router as route
from src.cm.apps.admin.analytics import service as ca
from src.cm.core import deps as cm_deps

SECRETS = {"POSTHOG_PERSONAL_API_KEY": "phx_SECRET_posthog_123456", "CLARITY_EXPORT_TOKEN": "clarity_SECRET_987654",
           "GOOGLE_API_KEY": "AIza_SECRET_google_555"}


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


@pytest.fixture(autouse=True)
def propre(monkeypatch):
    """Toutes les sources éteintes au départ, cache vide, transport qui refuse tout appel imprévu."""
    for nom in ("POSTHOG_PROJECT_ID", "POSTHOG_PERSONAL_API_KEY", "CLARITY_EXPORT_TOKEN", "GOOGLE_API_KEY",
                "GSC_SERVICE_ACCOUNT_FILE", "GSC_SERVICE_ACCOUNT_JSON"):
        monkeypatch.setattr(settings, nom, None)
    monkeypatch.setattr(settings, "POSTHOG_HOST", "https://eu.posthog.com")
    monkeypatch.setattr(settings, "ANALYTICS_SITE_URL", "https://cm.chapote.fr")
    monkeypatch.setattr(settings, "GSC_SITE_URL", "sc-domain:chapote.fr")
    _vide()

    def interdit(req):
        raise AssertionError(f"appel imprévu : {req.url}")
    monkeypatch.setattr(ca, "_transport", httpx.MockTransport(interdit))
    yield
    _vide()


def _vide() -> None:
    ca._cache.clear()
    ca._verrous.clear()
    ca._clarity_cache.clear()
    ca._clarity_appels.update(jour=None, n=0)
    ca._gsc_jeton.clear()


def _cle_service() -> dict:
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                          serialization.NoEncryption()).decode()
    return {"type": "service_account", "client_email": "robot@projet.iam.gserviceaccount.com",
            "private_key": pem, "private_key_id": "abc"}


def _tout_configurer(monkeypatch):
    monkeypatch.setattr(settings, "POSTHOG_PROJECT_ID", "4242")
    for k, v in SECRETS.items():
        monkeypatch.setattr(settings, k, v)
    monkeypatch.setattr(settings, "GSC_SERVICE_ACCOUNT_JSON",
                        base64.b64encode(json.dumps(_cle_service()).encode()).decode())


def _hogql(sql: str) -> dict:
    """Fausse réponse PostHog selon la requête."""
    if "AS jour" in sql:
        return {"columns": ["jour", "visiteurs", "sessions", "pages_vues", "ecrans_app"],
                "results": [["2026-12-02", 12, 15, 40, 3]]}
    if "$web_vitals" in sql and "AS chemin" in sql:
        return {"columns": ["chemin", "mesures", "lcp_ms"], "results": [["/", 8, 1834.4]]}
    if "$web_vitals" in sql:
        return {"columns": ["mesures", "lcp_ms", "cls"], "results": [[20, 2100.7, 0.04567]]}
    if "AS chemin, count() AS pages_vues" in sql:
        return {"columns": ["chemin", "pages_vues", "visiteurs"],
                "results": [["/planning", 50, 9], ["/brouillon/:id", 30, 4], ["/inscription", 20, 10],
                            ["/admin/users", 10, 1], ["/connexion", 9, 8], ["/", 5, 5]]}
    if "'$rageclick'" in sql:
        return {"columns": ["evenement", "chemin", "nombre"],
                "results": [["$rageclick", "/brouillon/12", 3], ["$rageclick", "/brouillon/99", 2],
                            ["$dead_click", "/planning", 1]]}
    if "event = 'erreur_api'" in sql:
        return {"columns": ["chemin", "statut", "nombre"],
                "results": [["/api/cm/posts/5", "500", 2], ["/api/cm/posts/7", "500", 1]]}
    if "liste_attente_ticket" in sql:
        return {"columns": ["intro", "ecran_role", "ticket"], "results": [[10, 6, 2]]}
    if "AS evenements FROM events WHERE timestamp" in sql:
        return {"columns": ["visiteurs", "sessions", "pages_vues", "ecrans_app", "evenements"],
                "results": [[30, 40, 120, 7, 500]]}
    return {"columns": [], "results": []}


def _handler(posthog_status=200, vu=None):
    vu = vu if vu is not None else []

    def handler(req: httpx.Request) -> httpx.Response:
        vu.append(req)
        host, path = req.url.host, req.url.path
        if host == "eu.posthog.com":
            assert req.headers["authorization"] == f"Bearer {SECRETS['POSTHOG_PERSONAL_API_KEY']}"
            assert path == "/api/projects/4242/query/"
            if posthog_status != 200:
                # Le corps renvoie la clé : elle ne doit pas ressortir.
                return httpx.Response(posthog_status, json={"detail": f"clé {SECRETS['POSTHOG_PERSONAL_API_KEY']} refusée"})
            return httpx.Response(200, json=_hogql(json.loads(req.content)["query"]["query"]))
        if host == "www.clarity.ms":
            assert req.url.params["numOfDays"] == "1" and req.url.params["dimension1"] == "URL"
            return httpx.Response(200, json=[
                {"metricName": "DeadClickCount", "information": [
                    {"sessionsCount": "10", "subTotal": "4", "Url": "https://cm.chapote.fr/planning"},
                    {"sessionsCount": "3", "subTotal": "7", "Url": "https://cm.chapote.fr/nouvelle"}]},
                {"metricName": "ScrollDepth", "information": [{"averageScrollDepth": 40.0, "Url": "a"},
                                                             {"averageScrollDepth": 60.0, "Url": "b"}]},
                {"metricName": "Browser", "information": []}])
        if host == "chromeuxreport.googleapis.com":
            assert req.headers["x-goog-api-key"] == SECRETS["GOOGLE_API_KEY"]
            assert "key=" not in str(req.url)
            corps = json.loads(req.content)
            if path.endswith("queryHistoryRecord"):
                return httpx.Response(200, json={"record": {
                    "metrics": {"largest_contentful_paint": {"percentilesTimeseries": {"p75s": [2000, 2100]}}},
                    "collectionPeriods": [{"lastDate": {"year": 2026, "month": 11, "day": 22}},
                                          {"lastDate": {"year": 2026, "month": 11, "day": 29}}]}})
            if "url" in corps:
                return httpx.Response(404, json={"error": {"code": 404, "message": "chrome ux report data not found"}})
            return httpx.Response(200, json={"record": {"metrics": {
                "largest_contentful_paint": {"histogram": [{"start": 0, "end": 2500, "density": 0.81}],
                                             "percentiles": {"p75": 2300}},
                "cumulative_layout_shift": {"histogram": [{"start": "0.00", "density": 0.9}],
                                            "percentiles": {"p75": "0.05"}}}}})
        if host == "pagespeedonline.googleapis.com":
            return httpx.Response(200, json={"lighthouseResult": {
                "categories": {"performance": {"score": 0.72}},
                "audits": {"largest-contentful-paint": {"numericValue": 3456.7},
                           "total-blocking-time": {"numericValue": 120.2},
                           "cumulative-layout-shift": {"numericValue": 0.01234},
                           "render-blocking-resources": {"title": "Bloquants", "score": 0.3,
                                                         "details": {"type": "opportunity", "overallSavingsMs": 750}},
                           "unused-javascript": {"title": "JS inutile", "score": 0.5,
                                                 "details": {"overallSavingsMs": 1200}},
                           "deja-bien": {"title": "OK", "score": 1, "details": {"overallSavingsMs": 999}}}}})
        if host == "oauth2.googleapis.com":
            form = dict(x.split("=", 1) for x in req.content.decode().split("&"))
            assert form["grant_type"] == "urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer"
            return httpx.Response(200, json={"access_token": "ya29.SECRET_gsc_token", "expires_in": 3600})
        if host == "www.googleapis.com":
            assert req.headers["authorization"] == "Bearer ya29.SECRET_gsc_token"
            assert req.url.raw_path == b"/webmasters/v3/sites/sc-domain%3Achapote.fr/searchAnalytics/query"
            corps = json.loads(req.content)
            assert corps["dimensionFilterGroups"][0]["filters"][0]["expression"] == r"^https://cm\.chapote\.fr/"
            if not corps["dimensions"]:
                return httpx.Response(200, json={"rows": [{"clicks": 5, "impressions": 100, "ctr": 0.05,
                                                           "position": 7.345}]})
            return httpx.Response(200, json={"rows": [{"keys": ["chapote cm"], "clicks": 3, "impressions": 20,
                                                       "ctr": 0.15, "position": 2.0}]})
        raise AssertionError(f"hôte inattendu {host}")
    return handler


# --------------------------------------------------------------------------
# Service
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sources_non_configurees_sans_aucun_appel():
    res = await ca.collect(1)
    assert res["posthog"] == {"indisponible": "non configuré (POSTHOG_PROJECT_ID, POSTHOG_PERSONAL_API_KEY manquantes)"}
    assert res["clarity"] == {"indisponible": "non configuré (CLARITY_EXPORT_TOKEN manquante)"}
    assert res["vitesse"] == {"indisponible": "non configuré (GOOGLE_API_KEY manquante)"}
    assert res["recherche"]["indisponible"].startswith("non configuré (GSC_SERVICE_ACCOUNT_JSON")
    assert res["periode"]["jours"] == 1 and res["genere_le"]


@pytest.mark.asyncio
async def test_tout_configure_et_jetons_absents_de_la_reponse(monkeypatch):
    _tout_configurer(monkeypatch)
    vu = []
    monkeypatch.setattr(ca, "_transport", httpx.MockTransport(_handler(vu=vu)))
    res = await ca.collect(1)
    texte = json.dumps(res, ensure_ascii=False)
    for s in [*SECRETS.values(), "ya29.SECRET_gsc_token", "PRIVATE KEY"]:
        assert s not in texte

    ph = res["posthog"]
    assert ph["total"]["visiteurs"] == 30 and ph["par_jour"][0]["jour"] == "2026-12-02"
    assert ph["chemins"]["top"][1]["chemin"] == "/brouillon/:id"
    etapes = ph["entonnoirs"]["liste_attente"]["etapes"]
    assert [e["etape"] for e in etapes][:2] == ["intro", "ecran_role"] and etapes[-1]["etape"] == "ticket"
    assert etapes[1]["part_du_debut"] == 0.6
    assert ph["frustration"]["clics_rageurs"] == {"total": 5, "chemins": [{"chemin": "/brouillon/:id", "nombre": 5}]}
    assert ph["vitesse_reelle"]["global"] == {"mesures": 20, "lcp_ms": 2101, "cls": 0.046}
    assert ph["site"]["erreurs_api"] == [{"chemin": "/api/cm/posts/:id", "statut": "500", "nombre": 3}]

    cl = res["clarity"]["metriques"]
    assert cl["clics_morts"]["total"]["subTotal"] == 11
    assert cl["clics_morts"]["par_url"][0]["url"] == "https://cm.chapote.fr/nouvelle"
    assert cl["profondeur_defilement"]["total"]["averageScrollDepth"] == 50.0
    assert cl["autres_metriques"] == ["Browser"]

    v = res["vitesse"]
    assert v["origine"]["telephone"]["lcp_ms"] == {"p75": 2300, "part_bon": 0.81}
    assert v["origine"]["telephone"]["cls"]["p75"] == 0.05
    assert v["origine"]["historique"]["semaines"][-1] == {"fin": "2026-11-29", "lcp_ms": 2100, "inp_ms": None,
                                                          "cls": None}
    # CrUX par page : les chemins PostHog sans id ni admin ; 404 = pas assez de trafic.
    assert [p["chemin"] for p in v["pages"]] == ["/planning", "/inscription", "/connexion", "/"]
    assert v["pages"][0]["note"].startswith("pas assez de trafic")
    # PageSpeed : accueil + 2 pages publiques les plus vues.
    assert [p["chemin"] for p in v["labo"]] == ["/", "/inscription", "/connexion"]
    assert v["labo"][0]["score"] == 72 and v["labo"][0]["cls"] == 0.012
    assert [o["id"] for o in v["labo"][0]["opportunites"]] == ["unused-javascript", "render-blocking-resources"]

    r = res["recherche"]
    assert r["total"] == {"clics": 5, "impressions": 100, "ctr": 0.05, "position": 7.3}
    assert r["periode"]["jours"] == 7 and r["requetes"][0]["cle"] == "chapote cm"
    assert sum(1 for q in vu if q.url.host == "www.clarity.ms") == 1


@pytest.mark.asyncio
async def test_une_source_en_erreur_ne_casse_pas_les_autres(monkeypatch):
    _tout_configurer(monkeypatch)
    monkeypatch.setattr(ca, "_transport", httpx.MockTransport(_handler(posthog_status=401)))
    res = await ca.collect(1)
    assert res["posthog"]["indisponible"].startswith("PostHog : HTTP 401")
    assert SECRETS["POSTHOG_PERSONAL_API_KEY"] not in json.dumps(res)
    assert "metriques" in res["clarity"] and "total" in res["recherche"]
    # Sans PostHog, la vitesse se rabat sur les pages publiques connues.
    assert [p["chemin"] for p in res["vitesse"]["labo"]] == ["/", "/inscription", "/connexion"]
    assert res["vitesse"]["pages"] == []


@pytest.mark.asyncio
async def test_exception_reseau_et_delai(monkeypatch):
    monkeypatch.setattr(settings, "CLARITY_EXPORT_TOKEN", SECRETS["CLARITY_EXPORT_TOKEN"])

    def panne(req):
        raise httpx.ConnectError("boum", request=req)
    monkeypatch.setattr(ca, "_transport", httpx.MockTransport(panne))
    res = await ca.collect(2)
    assert res["clarity"] == {"indisponible": "erreur réseau (ConnectError)"}
    assert res["posthog"]["indisponible"].startswith("non configuré")


def test_chemins_a_id_regroupes():
    assert ca.normalize_path("/brouillon/123") == "/brouillon/:id"
    assert ca.normalize_path("/brouillon/123/lancer?x=1") == "/brouillon/:id/lancer"
    assert ca.normalize_path("/videos/0b7e6a52-3c1d-4e8f-9a2b-1c2d3e4f5a6b") == "/videos/:id"
    assert ca.normalize_path("/p/12/34") == "/p/:id/:id"
    assert ca.normalize_path("/planning") == "/planning"
    assert ca.normalize_path("/") == "/"
    assert ca.normalize_path(None) == "(inconnu)"
    lignes = ca._merge([{"chemin": "/brouillon/1", "pages_vues": 3, "visiteurs": 2},
                           {"chemin": "/brouillon/2", "pages_vues": 4, "visiteurs": 1},
                           {"chemin": "/planning", "pages_vues": 5, "visiteurs": 5}], "chemin", ("pages_vues", "visiteurs"))
    assert lignes == [{"chemin": "/brouillon/:id", "pages_vues": 7, "visiteurs": 3},
                      {"chemin": "/planning", "pages_vues": 5, "visiteurs": 5}]
    # La requête HogQL regroupe aussi (même motif d'id).
    assert ca.ID_SEGMENT in ca._sql_paths("1")


def test_periode_heure_de_paris_et_changement_d_heure():
    debut, fin, _ = ca.period(1, datetime(2026, 3, 30, 8, 0, tzinfo=timezone.utc))
    assert debut.isoformat() == "2026-03-29T00:00:00+01:00" and fin.isoformat() == "2026-03-30T00:00:00+02:00"
    debut, fin, _ = ca.period(7, datetime(2026, 12, 3, 5, 0, tzinfo=timezone.utc))
    assert debut.isoformat() == "2026-11-26T00:00:00+01:00"
    assert ca._window(debut, fin).startswith("timestamp >= toDateTime('2026-11-25 23:00:00', 'UTC')")


@pytest.mark.asyncio
async def test_cache_dix_minutes(monkeypatch):
    appels = []

    async def collecte(jours, maintenant=None):
        appels.append(jours)
        return {"n": len(appels)}
    monkeypatch.setattr(ca, "collect", collecte)
    assert await ca.analytics(3) == {"n": 1}
    assert await ca.analytics(3) == {"n": 1}
    assert await ca.analytics(4) == {"n": 2}
    assert await ca.analytics(99) == {"n": 3} and appels[-1] == ca.MAX_DAYS
    ca._cache[3] = (0, ca._cache[3][1])                     # expiré
    assert await ca.analytics(3) == {"n": 4}


@pytest.mark.asyncio
async def test_clarity_cache_et_plafond_du_jour(monkeypatch):
    monkeypatch.setattr(settings, "CLARITY_EXPORT_TOKEN", SECRETS["CLARITY_EXPORT_TOKEN"])
    vu = []

    def handler(req):
        vu.append(req.url.params["numOfDays"])
        assert req.headers["authorization"] == f"Bearer {SECRETS['CLARITY_EXPORT_TOKEN']}"
        return httpx.Response(200, json=[])
    monkeypatch.setattr(ca, "_transport", httpx.MockTransport(handler))
    async with ca._client() as c:
        await ca.collect_clarity(c, 1)
        await ca.collect_clarity(c, 1)                     # cache
        await ca.collect_clarity(c, 10)                    # borné à 3 jours
        assert vu == ["1", "3"]
        ca._clarity_cache.clear()
        ca._clarity_appels["n"] = ca.CLARITY_MAX_PER_DAY
        res = await ca.collect_clarity(c, 2)
    assert "quota Clarity" in res["indisponible"] and vu == ["1", "3"]


@pytest.mark.asyncio
async def test_clarity_429(monkeypatch):
    monkeypatch.setattr(settings, "CLARITY_EXPORT_TOKEN", SECRETS["CLARITY_EXPORT_TOKEN"])
    monkeypatch.setattr(ca, "_transport", httpx.MockTransport(lambda r: httpx.Response(429, text="Exceeded daily limit")))
    res = await ca.collect(1)
    assert res["clarity"] == {"indisponible": "Clarity : quota du jour dépassé (HTTP 429)"}


@pytest.mark.asyncio
async def test_cle_search_console_illisible(monkeypatch):
    monkeypatch.setattr(settings, "GSC_SERVICE_ACCOUNT_JSON", "pas du base64 !")
    res = await ca.collect(1)
    assert res["recherche"]["indisponible"].startswith("GSC_SERVICE_ACCOUNT_JSON illisible")


# --------------------------------------------------------------------------
# Route : accès et borne de `jours`
# --------------------------------------------------------------------------

class FakeDB:
    def __init__(self, user=None):
        self.user = user

    async def execute(self, *a, **kw):
        return Obj(scalar_one_or_none=lambda: self.user)


@pytest.fixture
def api(monkeypatch):
    etat = {"db": FakeDB(), "session": None}

    async def _get_db():
        yield etat["db"]

    async def session_user(request, db):
        if etat["session"] is None:
            from fastapi import HTTPException
            raise HTTPException(401, "Authentification requise")
        return etat["session"]

    async def faux_analytics(jours):
        return {"jours": jours}

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(route, "get_current_user", session_user)
    # Adhésions par app (services/memberships.py) : ici, admin de cm = l'attribut `is_superadmin` du faux compte.
    async def admin_cm(db, user, app):
        assert app == "cm"
        return bool(user.is_superadmin)

    async def sans_2fa(request, db, user):
        return None

    monkeypatch.setattr(route.memberships, "is_admin_db", admin_cm)
    monkeypatch.setattr(route.memberships, "enforce_admin_2fa", sans_2fa)
    monkeypatch.setattr(ca, "analytics", faux_analytics)
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", "service-token-xyz")
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "claude@t.dev")
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    yield client, etat
    app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_acces_superadmin_seulement(api):
    client, etat = api
    async with client:
        assert (await client.get("/api/cm/admin/analytics")).status_code == 401
        etat["session"] = Obj(id=1, is_superadmin=False, is_active=True)
        assert (await client.get("/api/cm/admin/analytics")).status_code == 403
        etat["session"] = Obj(id=2, is_superadmin=True, is_active=True)
        r = await client.get("/api/cm/admin/analytics")
        assert r.status_code == 200 and r.json() == {"jours": 1}
        assert r.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
async def test_jeton_de_service(api):
    client, etat = api
    async with client:
        mauvais = await client.get("/api/cm/admin/analytics", headers={"Authorization": "Bearer faux"})
        assert mauvais.status_code == 401
        etat["db"] = FakeDB(Obj(id=3, is_superadmin=False, is_active=True))
        ok = {"Authorization": "Bearer service-token-xyz"}
        assert (await client.get("/api/cm/admin/analytics", headers=ok)).status_code == 403
        etat["db"] = FakeDB(Obj(id=3, is_superadmin=True, is_active=True))
        r = await client.get("/api/cm/admin/analytics?jours=7", headers=ok)
        assert r.status_code == 200 and r.json() == {"jours": 7}
    assert route.cm_deps.bearer is cm_deps.bearer


@pytest.mark.asyncio
async def test_borne_de_jours(api):
    client, etat = api
    etat["session"] = Obj(id=2, is_superadmin=True, is_active=True)
    async with client:
        for j, code in ((0, 422), (29, 422), (-1, 422), (1, 200), (28, 200)):
            assert (await client.get(f"/api/cm/admin/analytics?jours={j}")).status_code == code
