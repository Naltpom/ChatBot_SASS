"""cm.chapote.fr : parcours d'inscription cachés — accès bêta par marqueur signé, compte provisoire (session limitée,
connexion ailleurs refusée), zone temporaire (place totale, une vidéo), publication refusée avant la finalisation
(et l'exception du parcours « discussion »), finalisation avec la vidéo rangée dans le Drive (faux Drive), ménage
des comptes expirés, chiffres de /admin/beta. Vraie base jetable."""
import uuid
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs

import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.models.cm import CmDriveLink, CmPost, CmTarget
from src.models.cm_journey import CmJourneyMilestone, CmProvisional
from src.models.tiktok import TikTokPost
from src.models.user import User
from src.routers import cm_journeys as journeys_router
from src.services import auth_sessions, cm_archive, cm_jobs, cm_journeys, cm_provisional, cm_temp_storage, tiktok_jobs
from src.services import email_service
from src.services.rate_limit import RateLimiter, auth_limiter

from test_cm import _ig_routine, _send, cmenv  # noqa: F401  (fixture)
from test_cm_archive import wdrive  # noqa: F401  (fixture)
from test_tiktok import Client, _account, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)


@pytest.fixture
def parcours(monkeypatch, cmenv):
    """Limiteurs neufs (mémoire), bêta privée, petite zone temporaire (10 « Go » de 1 000 octets)."""
    tag = uuid.uuid4().hex[:8]
    monkeypatch.setattr(journeys_router, "start_limiter", RateLimiter(f"rl:t{tag}a:", 30, 3600))
    monkeypatch.setattr(journeys_router, "provisional_limiter", RateLimiter(f"rl:t{tag}b:", 5, 3600))

    async def _ok(_key):
        return True
    monkeypatch.setattr(auth_limiter, "check", _ok)
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", False)
    monkeypatch.setattr(settings, "CM_APP_OPEN_AT", "")
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", "")
    monkeypatch.setattr(cm_temp_storage, "GB", 1000)
    monkeypatch.setattr(settings, "CM_TEMP_POOL_GB", 10)
    return cmenv


def _iso(dt) -> str:
    return dt.isoformat() + "Z"


async def _start(c, journey="planifier"):
    r = await c.http.post(f"/api/cm/journeys/{journey}/start")
    assert r.status_code == 200, r.text
    return r.json()


async def _prov_user(db) -> User:
    prov = (await db.execute(select(CmProvisional))).scalars().all()
    assert len(prov) == 1
    return await db.get(User, prov[0].user_id)


async def _video(c, data: bytes, when=None, title="Clair de lune"):
    r = await c.http.post("/api/cm/journeys/video", json={
        "file_name": "a.mp4", "video_size": len(data), "title": title, "caption": "Debussy #piano",
        "scheduled_at": _iso(when or utcnow() + timedelta(hours=1))})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    await _send(c.http, pid, data)
    return pid


async def _steps(db, journey):
    rows = (await db.execute(select(CmJourneyMilestone).where(CmJourneyMilestone.journey == journey))).scalars().all()
    return {r.step for r in rows}


# --------------------------------------------------------------- classique ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_classique_marker_grants_beta_server_side(pg_session, parcours):
    async with Client(pg_session) as c:
        r = await _start(c, "classique")
        assert r["next"] == "/inscription"
        assert any(k.name == cm_journeys.MARKER_COOKIE for k in c.http.cookies.jar)
        r = await c.http.post("/api/auth/register", json={"email": "Nina@t.dev", "password": "motdepasse1", "name": "nina"})
        assert r.status_code == 200, r.text
        u = (await pg_session.execute(select(User).where(User.email == "nina@t.dev"))).scalar_one()
        await pg_session.refresh(u)
        assert u.cm_access == "beta" and u.cm_signup_journey == "classique"
        assert (await c.http.get("/api/cm/launch/me")).json()["access"] == "ok"
        # Marqueur consommé ; connecté, le parcours renvoie au planning.
        assert not any(k.name == cm_journeys.MARKER_COOKIE for k in c.http.cookies.jar)
        assert (await _start(c, "classique")) == {"redirect": "/planning"}
        assert (await _start(c, "planifier")) == {"redirect": "/planning"}
        # Les étapes suivantes retrouvent le visiteur.
        await cm_journeys.milestone(pg_session, u, cm_journeys.ACCOUNT_CONNECTED)
        assert await _steps(pg_session, "classique") == {"started", "account_created", "account_connected"}
    # Sans marqueur, ou avec un marqueur fabriqué par le site : liste d'attente.
    async with Client(pg_session) as c:
        c.http.cookies.set(cm_journeys.MARKER_COOKIE, "eyJhbGciOiJIUzI1NiJ9.e30.faux", path="/api/auth")
        assert (await c.http.post("/api/auth/register", json={"email": "x@t.dev", "password": "motdepasse1", "name": "x"})).status_code == 200
        assert (await c.http.get("/api/cm/launch/me")).json()["access"] == "waitlist"
    x = (await pg_session.execute(select(User).where(User.email == "x@t.dev"))).scalar_one()
    assert x.cm_access is None and x.cm_signup_journey is None


# ----------------------------------------------------------- provisoire ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_provisional_session_is_limited_and_cannot_sign_in_elsewhere(pg_session, parcours):
    async with Client(pg_session) as c:
        st = (await _start(c))["state"]
        assert st["provisional"] and st["journey"] == "planifier" and st["claimed"] is False
        assert set(st["missing"]) == {"account", "identity", "drive"}
        u = await _prov_user(pg_session)
        assert u.email.endswith("@provisoire.invalid") and u.cm_access is None
        # Session provisoire : jeton marqué, courte.
        claims = auth_sessions.session_claims(type("R", (), {"cookies": {AUTH_COOKIE_NAME: c.http.cookies[AUTH_COOKIE_NAME]}})())
        assert claims["prov"] is True
        assert (await c.http.get("/api/cm/launch/me")).json()["access"] == "provisional"
        assert (await c.http.get("/api/cm/journeys/me")).json()["journey"] == "planifier"
        # Tout le reste : refusé (cm, chapote.fr qui partage le cookie, app mobile, lien navigateur).
        for method, path in (("GET", "/api/cm/config"), ("GET", "/api/cm/posts"), ("GET", "/api/auth/sessions"),
                             ("GET", "/api/bots"), ("POST", "/api/cm/mobile/devices"), ("POST", "/api/cm/mobile/web-link"),
                             ("GET", "/api/tiktok/accounts"), ("POST", "/api/auth/verify-email/request")):
            r = await c.http.request(method, path, json={} if method == "POST" else None)
            assert r.status_code == 403, (path, r.status_code)
            assert r.headers.get("x-cm-access") == "provisional", path
        # Même parcours rouvert : on reprend (pas de nouveau compte).
        again = await _start(c)
        assert again["state"]["provisional"] and (await pg_session.execute(select(CmProvisional))).scalars().all().__len__() == 1
        # Adresse réclamée : connexion par mot de passe refusée ailleurs tant que ce n'est pas finalisé.
        r = await c.http.post("/api/cm/journeys/account", json={"email": "Lea@t.dev", "password": "motdepasse1"})
        assert r.status_code == 200 and r.json()["claimed"] and r.json()["email"] == "lea@t.dev", r.text
    async with Client(pg_session) as other:
        r = await other.http.post("/api/auth/login", json={"email": "lea@t.dev", "password": "motdepasse1"})
        assert r.status_code == 403 and "pas terminée" in r.json()["detail"]
        assert (await other.http.post("/api/auth/password/forgot", json={"email": "lea@t.dev"})).status_code == 200
    assert await _steps(pg_session, "planifier") >= {"started", "account_created"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_journey_starts_rate_limited_per_ip(pg_session, parcours):
    for _ in range(5):
        async with Client(pg_session) as c:
            await _start(c)
    async with Client(pg_session) as c:
        assert (await c.http.post("/api/cm/journeys/planifier/start")).status_code == 429


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_temp_pool_limit_one_video_and_min_lead(pg_session, parcours):
    async with Client(pg_session) as a, Client(pg_session) as b:
        await _start(a)
        r = await a.http.post("/api/cm/journeys/video", json={"video_size": 100, "title": "t",
                                                              "scheduled_at": _iso(utcnow() + timedelta(minutes=5))})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "too_soon"
        r = await a.http.post("/api/cm/journeys/video", json={"video_size": 6000, "title": "t"})
        assert r.status_code == 200
        first = r.json()["post_id"]
        post = await pg_session.get(CmPost, first)
        assert cm_temp_storage.in_area(post.media_path) and not str(post.media_path).startswith(settings.UPLOAD_DIR)
        assert oct(Path(post.media_path).stat().st_mode & 0o777) == "0o600"
        # Une seule vidéo par compte provisoire : la nouvelle remplace l'ancienne (fichier supprimé).
        old_path = post.media_path
        r = await a.http.post("/api/cm/journeys/video", json={"video_size": 6000, "title": "t2"})
        assert r.status_code == 200
        assert not Path(old_path).exists()
        assert await cm_temp_storage.used_bytes(pg_session) == 6000
        # Deuxième personne : la zone (10 000 octets ici) est pleine pour 6 000 de plus.
        users_before = len((await pg_session.execute(select(CmProvisional))).scalars().all())
        b.http.cookies.clear()
        await b.http.post("/api/cm/journeys/planifier/start")
        assert len((await pg_session.execute(select(CmProvisional))).scalars().all()) == users_before + 1
        r = await b.http.post("/api/cm/journeys/video", json={"video_size": 6000, "title": "t"})
        assert r.status_code == 507 and r.json()["detail"]["code"] == "temp_full"
        assert (await b.http.post("/api/cm/journeys/video", json={"video_size": 4000, "title": "t"})).status_code == 200
        # Limite habituelle d'envoi.
        too_big = settings.CM_MAX_UPLOAD_MB * 1024 * 1024 + 1
        assert (await b.http.post("/api/cm/journeys/video", json={"video_size": too_big, "title": "t"})).status_code == 413


# ------------------------------------------------------- tout le parcours ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_planifier_end_to_end_finalise_moves_video_to_drive(pg_session, parcours, wdrive, tiktok):
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        await _start(c)
        u = await _prov_user(pg_session)
        pid = await _video(c, data)
        ig = await _ig_routine(pg_session, owner=u)
        await pg_session.commit()
        st = (await c.http.get("/api/cm/journeys/me")).json()
        assert st["video"]["received_bytes"] == len(data) and [a["platform"] for a in st["accounts"]] == ["instagram"]
        # Programmer : trop tôt refusé, puis l'heure choisie à l'étape 1.
        r = await c.http.post("/api/cm/journeys/schedule", json={
            "targets": [{"platform": "instagram", "account_id": ig.id}], "scheduled_at": _iso(utcnow() + timedelta(minutes=10))})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "too_soon"
        r = await c.http.post("/api/cm/journeys/schedule", json={"targets": [{"platform": "instagram", "account_id": ig.id}]})
        assert r.status_code == 200, r.text
        st = r.json()
        assert st["video"]["scheduled"] and st["video"]["targets"][0]["status"] == "SCHEDULED"
        prov = await pg_session.get(CmProvisional, u.id)
        await pg_session.refresh(prov)
        left = prov.expires_at - utcnow()
        assert timedelta(minutes=14) < left <= timedelta(minutes=15) and prov.window_started_at is not None
        assert {"started", "post_scheduled"} <= await _steps(pg_session, "planifier")
        # Pas encore finalisé : la publication ne part pas, même arrivée à son heure.
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        # Finaliser : adresse, identité, puis Drive (qui finalise tout seul).
        assert (await c.http.post("/api/cm/journeys/finalise")).json() == {"finalised": False, "missing": ["account", "identity", "drive"]}
        assert (await c.http.post("/api/cm/journeys/account", json={"email": "lea@t.dev", "password": "motdepasse1"})).status_code == 200
        r = await c.http.put("/api/cm/mobile/identity", json={"first_name": "Léa", "last_name": "Martin",
                                                             "birth_date": "1995-04-02", "accept_terms": True})
        assert r.status_code == 200, r.text
        start = (await c.http.post("/api/cm/drive/oauth/start", json={})).json()["authorize_url"]
        state = parse_qs(start.split("?", 1)[1])["state"][0]
        r = await c.http.post("/api/cm/drive/oauth/exchange", json={"code": "4/abc", "state": state})
        assert r.status_code == 200, r.text
        # Compte normal avec l'accès bêta, nouvelle session (sans `prov`), ouverte partout.
        await pg_session.refresh(u)
        assert u.cm_access == "beta" and u.cm_signup_journey == "planifier" and u.email == "lea@t.dev"
        assert await pg_session.get(CmProvisional, u.id) is None
        claims = auth_sessions.session_claims(type("R", (), {"cookies": {AUTH_COOKIE_NAME: c.http.cookies[AUTH_COOKIE_NAME]}})())
        assert not claims.get("prov")
        assert (await c.http.get("/api/cm/config")).status_code == 200
        assert (await c.http.get("/api/cm/launch/me")).json()["access"] == "ok"
        assert (await c.http.get("/api/cm/journeys/me")).json() == {"provisional": False, "journey": "planifier"}
        # La vidéo a quitté la zone temporaire, et part dans le Drive (même rangement que les archives).
        post = await pg_session.get(CmPost, pid)
        await pg_session.refresh(post)
        assert not cm_temp_storage.in_area(post.media_path) and Path(post.media_path).exists()
        assert post.archive_state == "pending" and post.ref.endswith(f"/parcours-{pid}")
        await cm_archive.sync_due(pg_session)
        mp4 = [x for x in wdrive.tree() if x.endswith("Clair de lune.mp4")]
        assert len(mp4) == 1 and mp4[0].startswith(f"{settings.GDRIVE_ARCHIVE_ROOT_NAME}/"), wdrive.tree()
        assert wdrive.items[wdrive.find(mp4[0])]["content"] == data
        assert {"account_created", "drive_connected"} <= await _steps(pg_session, "planifier")
        # Finalisé : la publication peut partir.
        t.scheduled_at = utcnow() - timedelta(minutes=1)
        await pg_session.commit()
        await cm_jobs.dispatch_target(pg_session, t.id)
        await pg_session.refresh(t)
        assert t.status == "AWAITING_ROUTINE", (t.status, t.error_message)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_publish_refused_until_finalised_on_every_path(pg_session, parcours, tiktok):
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        await _start(c)
        u = await _prov_user(pg_session)
        pid = await _video(c, data)
        ig = await _ig_routine(pg_session, owner=u)
        await pg_session.commit()
        assert (await c.http.post("/api/cm/journeys/schedule", json={"targets": [{"platform": "instagram", "account_id": ig.id}]})).status_code == 200
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        # « Publier maintenant », « Réessayer » : routes fermées à la session provisoire.
        assert (await c.http.post(f"/api/cm/targets/{t.id}/publish-now")).status_code == 403
        assert (await c.http.post(f"/api/cm/targets/{t.id}/retry")).status_code == 403
    # Heure arrivée (tâche de fond, ou relance) : refusé, rien n'est envoyé.
    t.scheduled_at = utcnow() - timedelta(minutes=1)
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    await pg_session.refresh(t)
    assert t.status == "FAILED" and t.fail_reason == "signup_unfinished"
    # Nouvelle tentative (statut remis à l'heure) : toujours refusé.
    t.status, t.fail_reason, t.scheduled_at = "SCHEDULED", None, utcnow() - timedelta(minutes=1)
    await pg_session.commit()
    await cm_jobs.dispatch_target(pg_session, t.id)
    await pg_session.refresh(t)
    assert t.fail_reason == "signup_unfinished"
    # Envoi des modules TikTok (et YouTube, même règle) : refusé aussi.
    await pg_session.refresh(u)
    acc = await _account(pg_session, owner=u, open_id="oid-prov")
    tp = TikTokPost(owner_user_id=u.id, user_id=u.id, tiktok_account_id=acc.id, mode="direct", status="QUEUED",
                    video_size=len(data), privacy_level="SELF_ONLY", title="x")
    pg_session.add(tp)
    await pg_session.commit()
    await tiktok_jobs.process_post(pg_session, tp)
    await pg_session.refresh(tp)
    assert tp.status == "FAILED" and tp.fail_reason == "signup_unfinished"
    assert not [x for x in tiktok.calls if "/post/publish/" in x.url.path]
    # Parcours « discussion » : la publication de test (une seule) est la seule exception, lue au même endroit.
    prov = await pg_session.get(CmProvisional, u.id)
    assert await cm_provisional.publish_refusal(pg_session, [u.id], pid) is not None
    prov.test_post_id = pid
    await pg_session.commit()
    assert await cm_provisional.publish_refusal(pg_session, [u.id], pid) is None
    assert await cm_provisional.publish_refusal(pg_session, [u.id], pid + 1000) is not None
    t.status, t.fail_reason, t.scheduled_at = "SCHEDULED", None, utcnow() - timedelta(minutes=1)
    await pg_session.commit()
    await cm_jobs.dispatch_target(pg_session, t.id)
    await pg_session.refresh(t)
    assert t.status == "AWAITING_ROUTINE"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_expired_provisional_is_purged_with_tokens_video_and_post(pg_session, parcours, tiktok):
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        await _start(c)
        u = await _prov_user(pg_session)
        pid = await _video(c, data)
        acc = await _account(pg_session, owner=u, open_id="oid-prov")
        await pg_session.commit()
        path = (await pg_session.get(CmPost, pid)).media_path
        assert Path(path).exists()
        # Pas encore expiré : rien.
        assert await cm_provisional.purge_expired(pg_session) == 0
        prov = await pg_session.get(CmProvisional, u.id)
        prov.expires_at = utcnow() - timedelta(seconds=1)
        await pg_session.commit()
        uid, acc_id = u.id, acc.id
        assert await cm_provisional.purge_expired(pg_session) == 1
        pg_session.expunge_all()
        assert await pg_session.get(User, uid) is None
        assert await pg_session.get(CmPost, pid) is None and not Path(path).exists()
        from src.models.tiktok import TikTokAccount
        assert await pg_session.get(TikTokAccount, acc_id) is None
        assert tiktok.last("/v2/oauth/revoke/") is not None          # autorisation retirée chez TikTok
        rows = (await pg_session.execute(select(CmJourneyMilestone).where(CmJourneyMilestone.step == "expired"))).scalars().all()
        assert len(rows) == 1 and rows[0].user_id is None            # chiffres gardés, compte effacé
        # Onglet encore ouvert : la session ne vaut plus.
        assert (await c.http.get("/api/cm/journeys/me")).status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_abandon_and_admin_funnel(pg_session, parcours):
    admin = await _user(pg_session, "root@t.dev", is_superadmin=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        await _start(c)
        await _start(c, "classique")               # provisoire : reste dans son parcours
        assert (await c.http.delete("/api/cm/journeys/me")).status_code == 200
        assert (await pg_session.execute(select(CmProvisional))).scalars().all() == []
    async with Client(pg_session) as c:
        await _start(c, "classique")
        await _start(c, "planifier")
        h = c.as_(admin)
        r = await h.get("/api/cm/journeys/admin")
        assert r.status_code == 200, r.text
        by = {j["journey"]: j for j in r.json()["journeys"]}
        assert [s["step"] for s in by["planifier"]["steps"]][:3] == ["started", "account_connected", "post_scheduled"]
        assert by["planifier"]["steps"][0]["count"] == 2 and by["planifier"]["in_progress"] == 1
        assert by["classique"]["steps"][0]["count"] == 1 and by["discussion"]["steps"][0]["count"] == 0
        assert r.json()["temp"]["pool_bytes"] == 10_000
        u = await _user(pg_session, "plain@t.dev")
        await pg_session.commit()
        assert (await c.as_(u).get("/api/cm/journeys/admin")).status_code == 403


@pytest.mark.asyncio
async def test_no_email_ever_to_placeholder_addresses(monkeypatch):
    sent = []
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(email_service, "_send_sync", lambda to, *a, **k: sent.append(list(to)))
    assert await email_service.send_email(["p-abc@provisoire.invalid"], "s", "b") is False
    assert await email_service.send_email(["p-abc@provisoire.invalid", "ok@t.dev"], "s", "b") is True
    assert sent == [["ok@t.dev"]]


def test_provisional_paths():
    ok = ["/api/cm/journeys/me", "/api/cm/posts/12/parts/0", "/api/tiktok/oauth/start", "/api/cm/mobile/identity",
          "/api/cm/drive/oauth/exchange", "/api/auth/logout", "/api/tiktok/accounts/3/creator-info"]
    ko = ["/api/cm/posts", "/api/cm/posts/12/submit", "/api/cm/mobile/devices", "/api/auth/password", "/api/bots",
          "/api/cm/targets/1/publish-now", "/api/cm/assistant/chat", "/api/cm/posts/12/parts/0/x"]
    assert all(cm_provisional.path_allowed(p) for p in ok)
    assert not any(cm_provisional.path_allowed(p) for p in ko)
    assert create_dashboard_token(1, prov=True) != create_dashboard_token(1)


# ------------------------------------------------------------ relecture ---

def test_provisional_paths_method_and_anchors():
    # Lecture seulement pour le compte et l'état du lancement (ni nom changé, ni formulaire de liste d'attente).
    assert cm_provisional.path_allowed("/api/auth/me", "GET") and cm_provisional.path_allowed("/api/cm/launch/me", "GET")
    assert not cm_provisional.path_allowed("/api/auth/me", "PATCH")
    assert not cm_provisional.path_allowed("/api/cm/launch/me", "PUT")
    assert not cm_provisional.path_allowed("/api/cm/launch/me", "DELETE")
    assert cm_provisional.path_allowed("/api/cm/journeys/video", "POST")
    # Chemin entier : ni « \n » final, ni autre page de /launch, ni barre finale.
    assert not cm_provisional.path_allowed("/api/auth/me\n")
    assert not cm_provisional.path_allowed("/api/cm/posts/1/parts/0\n", "PUT")
    assert not cm_provisional.path_allowed("/api/cm/launch/admin")
    assert not cm_provisional.path_allowed("/api/auth/me/")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_provisional_session_methods_and_maintenance(pg_session, parcours, monkeypatch):
    async with Client(pg_session) as c:
        await _start(c)
        u = await _prov_user(pg_session)
        for method, path in (("PUT", "/api/cm/launch/me"), ("PATCH", "/api/auth/me")):
            r = await c.http.request(method, path, json={"name": "x"})
            assert r.status_code == 403 and r.headers.get("x-cm-access") == "provisional", (path, r.status_code)
        from src.models.cm_launch import CmWaitlist
        assert await pg_session.get(CmWaitlist, u.id) is None
        # Maintenance : le parcours s'arrête aussi (le compte provisoire n'est pas du staff), et aucun départ.
        monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", True)
        r = await c.http.get("/api/cm/journeys/me")
        assert r.status_code == 503 and r.headers.get("x-cm-access") == "maintenance"
    async with Client(pg_session) as c:
        assert (await c.http.post("/api/cm/journeys/planifier/start")).status_code == 503
        assert len((await pg_session.execute(select(CmProvisional))).scalars().all()) == 1


async def _finalisable(c, pg_session, claim=True):
    """Compte provisoire avec identité (et adresse si `claim`) ; rend (user, state de la connexion Drive)."""
    await _start(c)
    u = await _prov_user(pg_session)
    if claim:
        r = await c.http.post("/api/cm/journeys/account", json={"email": "zoe@t.dev", "password": "motdepasse1"})
        assert r.status_code == 200, r.text
    r = await c.http.put("/api/cm/mobile/identity", json={"first_name": "Zoé", "last_name": "Roy",
                                                         "birth_date": "1990-01-01", "accept_terms": True})
    assert r.status_code == 200, r.text
    start = (await c.http.post("/api/cm/drive/oauth/start", json={})).json()["authorize_url"]
    return u, parse_qs(start.split("?", 1)[1])["state"][0]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_expired_cannot_finalise_and_purge_never_deletes_a_finalised_account(pg_session, parcours, wdrive):
    # Temps écoulé : plus rien ne se prépare, et le Drive connecté trop tard ne finalise pas (le ménage passe).
    async with Client(pg_session) as c:
        u, state = await _finalisable(c, pg_session)
        prov = await pg_session.get(CmProvisional, u.id)
        prov.expires_at = utcnow() - timedelta(seconds=1)
        await pg_session.commit()
        r = await c.http.post("/api/cm/journeys/video", json={"video_size": 100, "title": "t"})
        assert r.status_code == 410 and r.json()["detail"]["code"] == "journey_expired"
        assert (await c.http.post("/api/cm/drive/oauth/exchange", json={"code": "4/abc", "state": state})).status_code == 200
        assert await pg_session.get(CmProvisional, u.id) is not None
        assert (await c.http.post("/api/cm/journeys/finalise")).json()["finalised"] is False
        uid = u.id
        assert await cm_provisional.purge_expired(pg_session) == 1
        pg_session.expunge_all()
        assert await pg_session.get(User, uid) is None
    # Finalisé juste avant le passage du ménage (liste lue avant) : le ménage ne le supprime pas.
    async with Client(pg_session) as c:
        u, state = await _finalisable(c, pg_session)
        assert await cm_provisional.delete_user(pg_session, u.id) is False      # pas encore expiré : rien
        assert (await c.http.post("/api/cm/drive/oauth/exchange", json={"code": "4/abc", "state": state})).status_code == 200
        assert await pg_session.get(CmProvisional, u.id) is None
        assert await cm_provisional.delete_user(pg_session, u.id) is False
        assert await pg_session.get(User, u.id) is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_purge_survives_failed_revocations(pg_session, parcours, tiktok, wdrive, monkeypatch):
    async with Client(pg_session) as c:
        u, state = await _finalisable(c, pg_session, claim=False)      # sans adresse : pas de finalisation
        await _account(pg_session, owner=u, open_id="oid-prov2")
        await pg_session.commit()
        assert (await c.http.post("/api/cm/drive/oauth/exchange", json={"code": "4/abc", "state": state})).status_code == 200
        assert await cm_archive.links_of(pg_session, None, u.id)

    async def _boom(*a, **k):
        raise ValueError("clé de chiffrement changée")
    monkeypatch.setattr(cm_archive, "_revoke", _boom)
    from src.services import tiktok_service as tt
    monkeypatch.setattr(tt, "revoke", _boom)
    prov = await pg_session.get(CmProvisional, u.id)
    prov.expires_at = utcnow() - timedelta(seconds=1)
    await pg_session.commit()
    uid = u.id
    assert await cm_provisional.purge_expired(pg_session) == 1
    pg_session.expunge_all()
    assert await pg_session.get(User, uid) is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_proof_takes_back_an_address_only_typed_by_a_provisional(pg_session, parcours, monkeypatch):
    from src.routers import auth as auth_router
    from src.services import google_oauth

    def _google(email, name):
        async def _verify(token):
            return {"email": email, "email_verified": True, "name": name, "sub": f"g-{name}"}
        monkeypatch.setattr(auth_router, "verify_google_id_token", _verify)
        monkeypatch.setattr(google_oauth, "verify_google_id_token", _verify)

    # Quelqu'un tape l'adresse de Vic dans un parcours (sans la prouver) et ne finalise pas.
    async with Client(pg_session) as squatter:
        await _start(squatter)
        r = await squatter.http.post("/api/cm/journeys/account", json={"email": "vic@t.dev", "password": "motdepasse1"})
        assert r.status_code == 200
        sq = await _prov_user(pg_session)
    # Vic se connecte avec Google : son compte est créé (au lieu de « inscription pas terminée »).
    _google("vic@t.dev", "Vic")
    async with Client(pg_session) as vic:
        r = await vic.http.post("/api/auth/google", json={"credential": "x"})
        assert r.status_code == 200, r.text
    await pg_session.refresh(sq)
    assert cm_provisional.is_placeholder(sq.email) and await pg_session.get(CmProvisional, sq.id) is not None
    v = (await pg_session.execute(select(User).where(User.email == "vic@t.dev"))).scalar_one()
    assert v.id != sq.id and not await cm_provisional.is_provisional(pg_session, v.id)
    # Même chose quand la preuve Google arrive dans un autre parcours.
    async with Client(pg_session) as squatter:
        await _start(squatter)
        r = await squatter.http.post("/api/cm/journeys/account", json={"email": "ana@t.dev", "password": "motdepasse1"})
        assert r.status_code == 200
    first = (await pg_session.execute(select(User).where(User.email == "ana@t.dev"))).scalar_one()
    _google("ana@t.dev", "Ana")
    async with Client(pg_session) as ana:
        await _start(ana)
        r = await ana.http.post("/api/cm/journeys/account/google", json={"credential": "x"})
        assert r.status_code == 200 and r.json()["email"] == "ana@t.dev", r.text
    await pg_session.refresh(first)
    assert cm_provisional.is_placeholder(first.email)
    # Une adresse prouvée (Google) n'est jamais reprise par une autre preuve : 409 comme avant.
    async with Client(pg_session) as other:
        await _start(other)
        assert (await other.http.post("/api/cm/journeys/account/google", json={"credential": "x"})).status_code == 409


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_temp_pool_stalled_uploads_and_share_per_ip(pg_session, parcours, monkeypatch):
    from sqlalchemy import update as sa_update
    async with Client(pg_session) as a, Client(pg_session) as b:
        await _start(a)
        pa = (await a.http.post("/api/cm/journeys/video", json={"video_size": 6000, "title": "t"})).json()["post_id"]
        await _start(b)
        assert (await b.http.post("/api/cm/journeys/video", json={"video_size": 6000, "title": "t"})).status_code == 507
        # L'envoi de A s'est arrêté (rien reçu depuis 10 minutes) : sa place est rendue, sa publication annulée.
        await pg_session.execute(sa_update(CmPost).where(CmPost.id == pa).values(updated_at=utcnow() - timedelta(minutes=11)))
        await pg_session.commit()
        path = (await pg_session.get(CmPost, pa)).media_path
        assert await cm_temp_storage.used_bytes(pg_session) == 0
        assert (await b.http.post("/api/cm/journeys/video", json={"video_size": 6000, "title": "t"})).status_code == 200
        post = await pg_session.get(CmPost, pa)
        await pg_session.refresh(post)
        assert post.status == "CANCELLED" and not Path(path).exists()
        # Vidéo entièrement reçue mais pas encore programmée (la personne connecte ses comptes) : garde sa place.
        pb = (await pg_session.execute(select(CmPost).where(CmPost.status == "RECEIVING"))).scalar_one()
        await pg_session.execute(sa_update(CmPost).where(CmPost.id == pb.id).values(
            received_bytes=6000, updated_at=utcnow() - timedelta(hours=1)))
        await pg_session.commit()
        assert await cm_temp_storage.used_bytes(pg_session) == 6000
        await cm_temp_storage.purge_orphans(pg_session)
        await pg_session.refresh(pb)
        assert pb.status == "RECEIVING"
    # Une même adresse IP ne prend pas plus que sa part (ici 7 000 sur 10 000).
    monkeypatch.setattr(cm_temp_storage, "ip_share", lambda: 7000)
    async with Client(pg_session) as c:
        await _start(c)
        r = await c.http.post("/api/cm/journeys/video", json={"video_size": 2000, "title": "t"})
        assert r.status_code == 507 and r.json()["detail"]["code"] == "temp_ip_full"
        assert (await c.http.post("/api/cm/journeys/video", json={"video_size": 1000, "title": "t"})).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_under_minimum_age_sees_why_and_can_restart(pg_session, parcours):
    async with Client(pg_session) as c:
        await _start(c)
        young = (utcnow() - timedelta(days=365 * 10)).date().isoformat()
        r = await c.http.put("/api/cm/mobile/identity", json={"first_name": "Léo", "last_name": "Petit",
                                                             "birth_date": young, "accept_terms": True})
        assert r.status_code == 200, r.text
        r = await c.http.get("/api/cm/journeys/me")
        assert r.status_code == 200 and "age" in r.json()["missing"], r.text
        assert (await c.http.delete("/api/cm/journeys/me")).status_code == 200
        assert (await pg_session.execute(select(CmProvisional))).scalars().all() == []
