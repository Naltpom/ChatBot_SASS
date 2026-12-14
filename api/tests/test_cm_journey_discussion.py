"""cm.chapote.fr : parcours d'inscription « discussion » — la seule publication de test permise avant la finalisation
(heure décidée par le serveur, un compte, une fois, les 15 minutes lancées à son envoi ; le parcours « planifier »
reste refusé), conversation reprise, aide à la légende (prestataire remplacé ici, orthographe seulement sans jamais
changer un mot, langue, limite par compte), commentaire de démonstration, « Me prévenir », entonnoir. Vraie base."""
import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmComment, CmPost, CmTarget, CmVideo
from src.models.cm_journey import CmJourneyMilestone, CmProvisional
from src.routers import cm_journeys_discussion as discussion_router
from src.services import cm_discussion, cm_jobs, cm_provisional, cm_temp_storage
from src.services import instagram_service as ig
from src.services.rate_limit import RateLimiter

from test_cm import IG_ID, _ig_api, _ig_routine, cmenv  # noqa: F401  (fixture)
from test_cm_journeys import _iso, _prov_user, _start, _steps, _video, parcours  # noqa: F401  (fixture)
from test_tiktok import Client, mp4_bytes, tiktok  # noqa: F401  (fixture)


@pytest.fixture
def disc(monkeypatch, parcours):
    tag = uuid.uuid4().hex[:8]
    monkeypatch.setattr(discussion_router, "caption_limiter", RateLimiter(f"rl:t{tag}c:", 12, 3600))
    monkeypatch.setattr(discussion_router, "comments_limiter", RateLimiter(f"rl:t{tag}d:", 40, 900))
    monkeypatch.setattr(ig, "is_enabled", lambda: True)          # comptes Instagram par l'API (faux jetons)
    return parcours


async def _ready(c, db, account="routine"):
    """Parcours « discussion » lancé, vidéo reçue, un compte Instagram connecté (routine ou API)."""
    await _start(c, "discussion")
    u = await _prov_user(db)
    pid = await _video(c, mp4_bytes(42_000))
    acc = await (_ig_routine(db, owner=u) if account == "routine" else _ig_api(db, u))
    await db.commit()
    return u, pid, acc


def _target(acc):
    return {"targets": [{"platform": "instagram", "account_id": acc.id}]}


# ------------------------------------------------------ publication de test ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_single_test_post_allowed_server_side_and_window_starts_when_sent(pg_session, disc):
    async with Client(pg_session) as c:
        u, pid, acc = await _ready(c, pg_session)
        other = await _ig_routine(pg_session, owner=u, username="deuxieme")
        await pg_session.commit()
        # Heure : décidée par le serveur ; une heure proposée hors de 2 à 5 minutes est refusée.
        r = await c.http.post("/api/cm/journeys/schedule", json={**_target(acc), "scheduled_at": _iso(utcnow() + timedelta(hours=1))})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "test_time"
        r = await c.http.post("/api/cm/journeys/schedule", json={"targets": [
            {"platform": "instagram", "account_id": acc.id}, {"platform": "instagram", "account_id": other.id}]})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "one_account"
        before = utcnow()
        r = await c.http.post("/api/cm/journeys/schedule", json=_target(acc))
        assert r.status_code == 200, r.text
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        assert before + timedelta(minutes=2, seconds=50) <= t.scheduled_at <= utcnow() + timedelta(minutes=3)
        prov = await pg_session.get(CmProvisional, u.id)
        await pg_session.refresh(prov)
        assert prov.test_post_id == pid and prov.window_started_at is None        # pas encore parti
        assert prov.expires_at - utcnow() > timedelta(hours=1)
        # Une seule publication de test : la deuxième est refusée (vidéo déjà programmée, puis test déjà fait).
        assert (await c.http.post("/api/cm/journeys/schedule", json=_target(acc))).status_code == 409
        with pytest.raises(Exception) as e:
            cm_discussion.test_time(prov, 1, None)
        assert e.value.detail["code"] == "test_used"
        # Seule CETTE publication passe publish_refusal.
        assert await cm_provisional.publish_refusal(pg_session, [u.id], pid + 1000) is not None
        assert await cm_provisional.publish_refusal(pg_session, [u.id], None) is not None
        st = (await c.http.get("/api/cm/journeys/discussion/state")).json()
        assert st["test"]["post_id"] == pid and st["test"]["sent"] is False and st["window_started_at"] is None
    # L'heure arrive : elle part (même sans finalisation) et les 15 minutes commencent à l'envoi.
    t.scheduled_at = utcnow() - timedelta(seconds=5)
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    await pg_session.refresh(t)
    assert t.status == "AWAITING_ROUTINE", (t.status, t.error_message)
    await pg_session.refresh(prov)
    assert prov.window_started_at is not None
    assert timedelta(minutes=14) < prov.expires_at - utcnow() <= timedelta(minutes=15)
    assert {"started", "post_scheduled", "test_published"} <= await _steps(pg_session, "discussion")
    # Une autre publication du même compte provisoire (pas celle de test) : refusée.
    other_post = CmPost(owner_user_id=u.id, user_id=u.id, title="x", status="READY", video_size=1)
    pg_session.add(other_post)
    await pg_session.flush()
    other_id = other_post.id
    pg_session.add(CmTarget(post_id=other_id, platform="instagram", account_id=acc.id, status="SCHEDULED",
                            scheduled_at=utcnow() - timedelta(seconds=5), options={}))
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    t2 = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == other_id))).scalar_one()
    assert t2.status == "FAILED" and t2.fail_reason == "signup_unfinished"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_planifier_never_gets_the_exception(pg_session, disc):
    async with Client(pg_session) as c:
        await _start(c, "planifier")
        u = await _prov_user(pg_session)
        pid = await _video(c, mp4_bytes(42_000))
        acc = await _ig_routine(pg_session, owner=u)
        await pg_session.commit()
        r = await c.http.post("/api/cm/journeys/schedule", json=_target(acc))
        assert r.status_code == 200, r.text
        prov = await pg_session.get(CmProvisional, u.id)
        await pg_session.refresh(prov)
        assert prov.test_post_id is None                       # jamais posé hors « discussion »
        # Même marquée à la main : refusée (la règle lit aussi le parcours).
        prov.test_post_id = pid
        await pg_session.commit()
        assert await cm_provisional.publish_refusal(pg_session, [u.id], pid) is not None
        assert (await c.http.get("/api/cm/journeys/discussion/state")).status_code == 409


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failed_send_still_starts_the_window(pg_session, disc):
    async with Client(pg_session) as c:
        u, pid, acc = await _ready(c, pg_session)
        assert (await c.http.post("/api/cm/journeys/schedule", json=_target(acc))).status_code == 200
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        # Envoi tenté puis en échec, avant que le départ des 15 minutes ait été enregistré : l'écran le rattrape.
        t.status, t.error_message = "FAILED", "Instagram a refusé la vidéo."
        await pg_session.commit()
        st = (await c.http.get("/api/cm/journeys/discussion/state")).json()
        assert st["test"]["sent"] and st["test"]["error"] == "Instagram a refusé la vidéo."
        assert st["window_started_at"] is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_test_video_kept_in_temp_area_after_publication(pg_session, disc):
    """Publication de test partie : la vidéo reste dans la zone temporaire (le ménage des vidéos publiées ne la
    supprime pas) pour partir dans le Drive à la finalisation."""
    async with Client(pg_session) as c:
        u, pid, acc = await _ready(c, pg_session)
        assert (await c.http.post("/api/cm/journeys/schedule", json=_target(acc))).status_code == 200
    t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
    t.status, t.published_at, t.updated_at = "PUBLISHED", utcnow() - timedelta(days=2), utcnow() - timedelta(days=2)
    await pg_session.commit()
    await cm_jobs.cleanup(pg_session)
    post = await pg_session.get(CmPost, pid)
    await pg_session.refresh(post)
    assert post.media_path and cm_temp_storage.in_area(post.media_path)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_old_app_sees_a_paused_test_post_as_cancelled(pg_session, disc):
    async with Client(pg_session) as c:
        u, pid, acc = await _ready(c, pg_session)
        assert (await c.http.post("/api/cm/journeys/schedule", json=_target(acc))).status_code == 200
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        t.status, t.fail_reason = "PAUSED", "platform_off"
        await pg_session.commit()
        old = {"X-Chapote-App": "cm-mobile"}
        new = {**old, "X-Chapote-Statuses": "PAUSED"}
        for headers, expected in ((old, "CANCELLED"), (new, "PAUSED"), ({}, "PAUSED")):
            st = (await c.http.get("/api/cm/journeys/discussion/state", headers=headers)).json()
            assert st["test"]["status"] == expected and st["video"]["targets"][0]["status"] == expected
            me = (await c.http.get("/api/cm/journeys/me", headers=headers)).json()
            assert me["video"]["targets"][0]["status"] == expected


# ------------------------------------------------------------ conversation ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_chat_state_survives_and_plan_notify(pg_session, disc):
    admin_steps = None
    async with Client(pg_session) as c:
        await _start(c, "discussion")
        u = await _prov_user(pg_session)
        r = await c.http.put("/api/cm/journeys/discussion/chat", json={"step": "storage", "answers": {
            "who": "own", "count": "1", "platforms": ["tiktok", "instagram"], "drive_gb": "unsure"}})
        assert r.status_code == 200, r.text
        st = (await c.http.get("/api/cm/journeys/discussion/state")).json()
        assert st["chat"]["step"] == "storage" and st["chat"]["answers"]["platforms"] == ["tiktok", "instagram"]
        # Limites des plateformes : reprises des constantes du code.
        lim = st["platform_limits"]
        assert lim["instagram"]["max_bytes"] == ig.MAX_VIDEO_SIZE and lim["instagram"]["max_duration_sec"] == ig.MAX_DURATION_SEC
        assert lim["youtube"]["max_duration_sec"] == 180 and lim["tiktok"]["max_duration_sec"] == 600
        assert st["test_lead_minutes"] == 3 and st["ai"]["available"] is True
        # Trop gros : refusé.
        r = await c.http.put("/api/cm/journeys/discussion/chat", json={"step": "x", "answers": {f"k{i}": "y" * 300 for i in range(30)}})
        assert r.status_code == 413
        # « Me prévenir » : sur le compte, et compté dans l'entonnoir.
        assert (await c.http.put("/api/cm/journeys/discussion/plan-notify", json={"on": True})).status_code == 200
        await pg_session.refresh(u)
        assert u.cm_plan_notify_at is not None
        assert (await c.http.get("/api/cm/journeys/discussion/state")).json()["plan_notify"] is True
        assert (await c.http.put("/api/cm/journeys/discussion/plan-notify", json={"on": False})).status_code == 200
        await pg_session.refresh(u)
        assert u.cm_plan_notify_at is None
        admin_steps = await _steps(pg_session, "discussion")
    assert "plan_notify" in admin_steps


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_provisional_can_set_notification_preferences(pg_session, disc):
    async with Client(pg_session) as c:
        await _start(c, "discussion")
        r = await c.http.get("/api/cm/notifications/settings")
        assert r.status_code == 200, r.text
        info = [x["key"] for x in r.json()["types"] if x["level"] == "info"]
        assert info
        r = await c.http.patch("/api/cm/notifications/settings", json={"prefs": {k: {"phone": False, "web": False} for k in info}})
        assert r.status_code == 200, r.text
        # La cloche elle-même reste fermée (rien d'autre que les réglages).
        assert (await c.http.get("/api/cm/notifications")).status_code == 403


# ------------------------------------------------------- aide à la légende ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_caption_help_modes_language_and_rate_limit(pg_session, disc, monkeypatch):
    calls = []
    replies = {}

    async def fake_llm(db, mode, system, prompt):
        calls.append((mode, system, json.loads(prompt)))
        return replies[mode]
    monkeypatch.setattr(cm_discussion, "_llm", fake_llm)
    async with Client(pg_session) as c:
        await _start(c, "discussion")
        replies["suggest"] = 'Voici : {"title": "Chignon en 30 s", "caption": "Trois gestes, et ça tient.", "hashtags": ["coiffure", "#tuto", "#Tuto"]}'
        r = await c.http.post("/api/cm/journeys/discussion/caption", json={"mode": "suggest", "description": "un chignon facile en trois gestes"})
        assert r.status_code == 200, r.text
        assert r.json() == {"title": "Chignon en 30 s", "caption": "Trois gestes, et ça tient.", "hashtags": ["#coiffure", "#tuto"], "unchanged": False}
        assert calls[-1][2] == {"description": "un chignon facile en trois gestes"} and "français" in calls[-1][1]
        # Langue de la personne : anglais.
        r = await c.http.post("/api/cm/journeys/discussion/caption", headers={"X-Chapote-Lang": "en"},
                              json={"mode": "suggest", "description": "an easy bun"})
        assert r.status_code == 200 and "in English" in calls[-1][1]
        # Orthographe seulement : une correction est gardée...
        replies["spelling"] = json.dumps({"title": "Mon chignon", "caption": "Trois gestes et ça tient toute la journée !"})
        r = await c.http.post("/api/cm/journeys/discussion/caption", json={
            "mode": "spelling", "title": "Mon chignon", "caption": "Trois geste et sa tient toute la journé !", "hashtags": ["#tuto"]})
        assert r.json() == {"title": "Mon chignon", "caption": "Trois gestes et ça tient toute la journée !", "hashtags": ["#tuto"], "unchanged": False}
        # ... mais un mot changé (reformulation) : le texte de la personne est rendu tel quel.
        replies["spelling"] = json.dumps({"title": "Mon superbe chignon", "caption": "Trois mouvements et ça tient !"})
        r = await c.http.post("/api/cm/journeys/discussion/caption", json={
            "mode": "spelling", "title": "Mon chignon", "caption": "Trois gestes et ça tient !"})
        assert r.json() == {"title": "Mon chignon", "caption": "Trois gestes et ça tient !", "hashtags": [], "unchanged": True}
        # Reformuler, seulement sur demande : hashtags de la personne gardés.
        replies["reword"] = json.dumps({"title": "Le chignon qui tient", "caption": "Trois gestes, zéro souci.", "hashtags": ["#coiffure", "#a", "#b", "#c"]})
        r = await c.http.post("/api/cm/journeys/discussion/caption", json={
            "mode": "reword", "title": "Mon chignon", "caption": "Trois gestes", "hashtags": ["#tuto"]})
        assert r.json()["hashtags"] == ["#tuto", "#coiffure", "#a"] and r.json()["caption"] == "Trois gestes, zéro souci."
        # Limite par compte provisoire.
        monkeypatch.setattr(discussion_router, "caption_limiter", RateLimiter(f"rl:t{uuid.uuid4().hex[:6]}e:", 1, 3600))
        assert (await c.http.post("/api/cm/journeys/discussion/caption", json={"mode": "suggest", "description": "abc"})).status_code == 200
        r = await c.http.post("/api/cm/journeys/discussion/caption", json={"mode": "suggest", "description": "abc"})
        assert r.status_code == 429 and r.json()["detail"]["code"] == "ai_limit"
    # Pas de compte provisoire : rien.
    async with Client(pg_session) as c:
        assert (await c.http.post("/api/cm/journeys/discussion/caption", json={"mode": "suggest", "description": "abc"})).status_code == 401


def test_keeps_wording():
    ok = cm_discussion.keeps_wording
    assert ok("Trois geste et sa tient toute la journé !", "Trois gestes et ça tient toute la journée !")
    assert ok("a coté de la mer", "à côté de la mer")
    assert ok("Bonjour", "Bonjour,")
    assert ok("C'est top", "C’est top !")                     # ponctuation seule ajoutée : libre
    assert not ok("Trois gestes et ça tient", "Trois mouvements et ça tient")
    assert not ok("Mon chignon", "Mon superbe chignon")
    assert not ok("Mon superbe chignon", "Mon chignon")
    assert not ok("une vidéo sympa", "un clip sympa")


# ------------------------------------------------ commentaire de démonstration ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_comment_demo_reads_the_test_post_comments(pg_session, disc, monkeypatch):
    fetched = []

    async def comments(token, media_id, limit=50):
        fetched.append(media_id)
        return [{"id": "c1", "text": "Trop bien !", "username": "ghosthands.music", "from": {"id": IG_ID, "username": "ghosthands.music"},
                 "timestamp": utcnow().isoformat() + "Z"},
                {"id": "c2", "text": "Bravo", "username": "lea", "from": {"id": "77", "username": "lea"},
                 "timestamp": utcnow().isoformat() + "Z"}]
    monkeypatch.setattr(ig, "media_comments", comments)
    async with Client(pg_session) as c:
        u, pid, acc = await _ready(c, pg_session, account="api")
        acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS])
        await pg_session.commit()
        assert (await c.http.get("/api/cm/journeys/discussion/comments")).json()["state"] == "none"
        r = await c.http.post("/api/cm/journeys/schedule", json=_target(acc))
        assert r.status_code == 200, r.text
        assert (await c.http.get("/api/cm/journeys/discussion/comments")).json()["state"] == "waiting"
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        t.status, t.external_id, t.url, t.published_at = "PUBLISHED", "m9", "https://instagram.com/reel/x", utcnow()
        pg_session.add(CmVideo(platform="instagram", account_id=acc.id, external_id="m9", title="Clair de lune", published_at=utcnow()))
        await pg_session.commit()
        r = (await c.http.get("/api/cm/journeys/discussion/comments")).json()
        assert r["state"] == "ready" and r["url"] == "https://instagram.com/reel/x" and fetched == ["m9"]
        assert [(x["author"], x["mine"]) for x in r["comments"]] == [("ghosthands.music", True), ("lea", False)]
        assert "comment_seen" in await _steps(pg_session, "discussion")
        # Rangés comme tous les commentaires (boîte de réception après la finalisation).
        rows = (await pg_session.execute(select(CmComment).where(CmComment.owner_user_id == u.id))).scalars().all()
        assert {x.external_id for x in rows} == {"c1", "c2"}
        # Relecture limitée : au-delà, la base seule (pas d'appel à la plateforme).
        monkeypatch.setattr(discussion_router, "comments_limiter", RateLimiter(f"rl:t{uuid.uuid4().hex[:6]}f:", 0, 900))
        assert len((await c.http.get("/api/cm/journeys/discussion/comments")).json()["comments"]) == 2 and fetched == ["m9"]
        # Après 10 minutes : plus de relecture.
        monkeypatch.setattr(discussion_router, "comments_limiter", RateLimiter(f"rl:t{uuid.uuid4().hex[:6]}g:", 40, 900))
        t.published_at = utcnow() - timedelta(minutes=11)
        await pg_session.commit()
        assert (await c.http.get("/api/cm/journeys/discussion/comments")).json()["watching"] is False and fetched == ["m9"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_comment_demo_unsupported_platform_is_skipped(pg_session, disc):
    async with Client(pg_session) as c:
        u, pid, acc = await _ready(c, pg_session, account="api")       # Instagram sans la permission « commentaires »
        assert (await c.http.post("/api/cm/journeys/schedule", json=_target(acc))).status_code == 200
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        t.status, t.external_id, t.published_at = "PUBLISHED", "m9", utcnow()
        await pg_session.commit()
        r = (await c.http.get("/api/cm/journeys/discussion/comments")).json()
        assert r["state"] == "unsupported" and r["comments"] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_discussion_funnel_order(pg_session, disc):
    from test_tiktok import _user
    admin = await _user(pg_session, "root@t.dev", is_superadmin=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        await _start(c, "discussion")
        r = await c.as_(admin).get("/api/cm/journeys/admin")
        by = {j["journey"]: j for j in r.json()["journeys"]}
        assert [s["step"] for s in by["discussion"]["steps"]] == [
            "started", "account_connected", "post_scheduled", "test_published", "comment_seen", "account_created", "drive_connected"]
        assert by["discussion"]["steps"][0]["count"] == 1 and by["discussion"]["plan_notify"] == 0
    rows = (await pg_session.execute(select(CmJourneyMilestone).where(CmJourneyMilestone.journey == "discussion"))).scalars().all()
    assert [r.step for r in rows] == ["started"]


def test_notification_settings_allowed_only_to_read_and_change():
    ok = cm_provisional.path_allowed
    assert ok("/api/cm/notifications/settings", "GET") and ok("/api/cm/notifications/settings", "PATCH")
    assert not ok("/api/cm/notifications/settings", "POST") and not ok("/api/cm/notifications/settings", "DELETE")
    assert not ok("/api/cm/notifications/settings/x", "GET") and not ok("/api/cm/notifications/settings\n", "GET")
    assert not ok("/api/cm/notifications", "GET") and not ok("/api/cm/web-push", "PUT")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_expired_discussion_is_closed_and_its_test_post_refused(pg_session, disc):
    async with Client(pg_session) as c:
        u, pid, acc = await _ready(c, pg_session)
        assert (await c.http.post("/api/cm/journeys/schedule", json=_target(acc))).status_code == 200
        prov = await pg_session.get(CmProvisional, u.id)
        await pg_session.refresh(prov)
        prov.expires_at = utcnow() - timedelta(seconds=1)
        await pg_session.commit()
        for method, path, body in (("GET", "/api/cm/journeys/discussion/state", None),
                                   ("PUT", "/api/cm/journeys/discussion/chat", {"step": "x", "answers": {}}),
                                   ("POST", "/api/cm/journeys/discussion/caption", {"mode": "suggest", "description": "abc"}),
                                   ("GET", "/api/cm/journeys/discussion/comments", None)):
            r = await c.http.request(method, path, json=body)
            assert r.status_code == 410 and r.json()["detail"]["code"] == "journey_expired", (path, r.status_code)
    # Le ménage n'est pas encore passé : la publication de test ne part pas pour autant.
    assert await cm_provisional.publish_refusal(pg_session, [u.id], pid) is not None
    await pg_session.refresh(prov)
    assert prov.window_started_at is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refused_format_leaves_the_test_to_do(pg_session, disc, monkeypatch):
    from fastapi import HTTPException

    from src.routers import cm_posts as cm_posts_router

    async def refuse(post_id, db, user):
        raise HTTPException(400, "Instagram : un Reel dure de 3 s à 15 min.")
    monkeypatch.setattr(cm_posts_router, "submit_post", refuse)
    async with Client(pg_session) as c:
        u, pid, acc = await _ready(c, pg_session)
        assert (await c.http.post("/api/cm/journeys/schedule", json=_target(acc))).status_code == 400
        prov = await pg_session.get(CmProvisional, u.id)
        await pg_session.refresh(prov)
        assert prov.test_post_id is None
