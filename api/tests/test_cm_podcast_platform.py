"""Plateforme « podcast » du registre : l'émission est un compte (GET /accounts, slug podcast:@<slug>), une cible
podcast d'une publication vidéo devient un épisode du flux à son heure (PUBLISHING puis PUBLISHED, external_id = guid),
relance sur le même épisode, options validées en français, natures refusées, toujours programmée (Diffusion) ; GET
/config, planning, vidéos et statistiques par les chemins communs. Vraie base jetable, vrai ffmpeg."""
import shutil
import subprocess
import xml.etree.ElementTree as ET
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmAccountStat, CmPost, CmTarget, CmVideo, InstagramAccount
from src.models.cm_admin import CmPlatformSetting
from src.models.cm_podcast import CmPodcastDownload, CmPodcastEpisode
from src.models.user import User, UserApp
from src.services import cm_jobs
from src.cm.apps.admin.changelog import diffusion as cm_diffusion
from src.services import cm_podcast as pod
from src.services import cm_service as cm
from src.cm import platforms

SERVICE = "svc-podcast-platform-token"
APPLE_UA = "AppleCoreMedia/1.0.0.21E236 (iPhone; U; CPU OS 17_4 like Mac OS X; fr_fr)"
SHOW = {"title": "Contes d'automne", "description": "Les contes de Grimm, lus en entier.", "author": "Chapote",
        "owner_email": "podcast@chapote.test", "categories": [["Kids & Family", "Stories for Kids"]]}
SLUG = "podcast:@contes-d-automne"

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio,
              pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")]


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "owner@t.dev")
    monkeypatch.setattr(cm, "PART_SIZE", 256 * 1024)
    started: list[int] = []
    launched: list[int] = []
    monkeypatch.setattr(pod, "start_processing", lambda eid: started.append(eid))
    monkeypatch.setattr(cm_jobs, "launch", lambda tid: launched.append(tid))
    yield pg_session, started, launched
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email) -> int:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_active=True)
    db.add(u)
    await db.flush()
    uid = u.id
    db.add(UserApp(user_id=uid, app="cm"))
    await db.commit()
    return uid


def _client(user: int | None = None, *, token: str | None = None, ua: str | None = None) -> httpx.AsyncClient:
    headers = {"X-Chapote-App": "cm"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if ua:
        headers["User-Agent"] = ua
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user))
    return c


def _video(tmp: Path, name: str, *, sound=True, seconds=3) -> bytes:
    out = tmp / name
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=black:s=320x240:d={seconds}"]
    if sound:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac"]
    subprocess.run(cmd + ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-shortest", "-movflags", "+faststart", str(out)],
                   check=True)
    return out.read_bytes()


async def _show(owner: int) -> dict:
    r = await _client(owner).post("/api/cm/podcasts", json=SHOW)
    assert r.status_code == 201, r.text
    return r.json()


def _podcast(**kw) -> dict:
    return {"platform": "podcast", "account": SLUG, **kw}


async def _post(c: httpx.AsyncClient, data: bytes, targets: list, **fields) -> dict:
    r = await c.post("/api/cm/posts", json={"title": "Le roi grenouille", "caption": "Un conte de Grimm.",
                                            "file_name": "v.mp4", "video_size": len(data), "targets": targets, **fields})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    for i in range(r.json()["part_count"]):
        part = data[i * cm.PART_SIZE:(i + 1) * cm.PART_SIZE]
        assert (await c.put(f"/api/cm/posts/{pid}/parts/{i}", content=part)).status_code == 200
    r = await c.post(f"/api/cm/posts/{pid}/submit")
    assert r.status_code == 200, r.text
    return r.json()


async def _target(db, post_id: int, platform: str = "podcast") -> CmTarget:
    t = (await db.execute(select(CmTarget).where(CmTarget.post_id == post_id, CmTarget.platform == platform))
         ).scalar_one()
    await db.refresh(t)
    return t


async def _episodes(db) -> list[CmPodcastEpisode]:
    rows = (await db.execute(select(CmPodcastEpisode).order_by(CmPodcastEpisode.id))).scalars().all()
    for ep in rows:
        await db.refresh(ep)
    return list(rows)


async def _publish(db, started: list, t: CmTarget) -> CmPodcastEpisode:
    """À l'heure : envoi (épisode créé, son en préparation), préparation, puis suivi."""
    await cm_jobs.dispatch_target(db, t.id)
    await db.refresh(t)
    assert t.status == "PUBLISHING", (t.status, t.error_message)
    ep = (await _episodes(db))[-1]
    assert started[-1] == ep.id
    await pod.prepare_audio(db, ep.id)
    await cm_jobs.follow_target(db, t)
    await db.refresh(t)
    await db.refresh(ep)
    return ep


async def test_show_is_an_account(env):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    accounts = (await _client(token=SERVICE).get("/api/cm/accounts")).json()
    acc = next(a for a in accounts if a["platform"] == "podcast")
    assert acc["id"] == show["id"] and acc["slug"] == SLUG and acc["name"] == "Contes d'automne"
    assert acc["status"] == "connected" and acc["can_publish"] is True and acc["needs_reconnect"] is False
    assert acc["feed_url"] == "https://cm.chapote.test/podcast/contes-d-automne.xml" and acc["mine"] is True
    assert [a["slug"] for a in (await _client(owner).get("/api/cm/accounts")).json()] == [SLUG]


async def test_post_with_podcast_target_scheduled(env, tmp_path):
    db, _started, launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    svc = _client(token=SERVICE)
    data = _video(tmp_path, "v.mp4")
    later = (utcnow() + timedelta(days=1)).replace(microsecond=0)
    by_slug = await _post(svc, data, [_podcast(scheduled_at=later.isoformat() + "Z", options={"episode_number": 3})])
    target = by_slug["targets"][0]
    assert target["platform"] == "podcast" and target["account_id"] == show["id"] and target["status"] == "SCHEDULED"
    assert target["options"] == {"title": "Le roi grenouille", "description": "Un conte de Grimm.", "episode_number": 3,
                                 "season_number": None, "episode_type": "full", "explicit": None}
    by_id = await _post(svc, data, [{"platform": "podcast", "account_id": show["id"],
                                     "scheduled_at": later.isoformat() + "Z"}])
    assert by_id["targets"][0]["status"] == "SCHEDULED" and launched == []
    assert await _episodes(db) == []


async def test_podcast_bad_option_400_french(env, tmp_path):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    await _show(owner)
    svc = _client(token=SERVICE)
    body = {"title": "Conte", "file_name": "v.mp4", "video_size": 1000}
    cases = [({"episode_number": 0}, "Podcast : le numéro d'épisode est un nombre entier de 1 à 100 000."),
             ({"season_number": "deux"}, "Podcast : le numéro de saison est un nombre entier de 1 à 100 000."),
             ({"episode_type": "teaser"}, "Podcast : type d'épisode inconnu (full, trailer ou bonus)."),
             ({"title": "x" * 300}, "Podcast : titre de l'épisode trop long (255 caractères au plus)."),
             ({"title": 12}, "Podcast : le titre de l'épisode est un texte."),
             ({"description": ["a"]}, "Podcast : la description de l'épisode est un texte."),
             ({"explicit": "oui"}, "Podcast : « explicit » vaut true, false ou null.")]
    for options, message in cases:
        r = await svc.post("/api/cm/posts", json={**body, "targets": [_podcast(options=options)]})
        assert r.status_code == 400 and r.json()["detail"] == message, r.text
    r = await svc.post("/api/cm/posts", json={**body, "targets": [_podcast(options={"episode_number": 0})]},
                       headers={"X-Chapote-Lang": "en"})
    assert r.json()["detail"] == "Podcast: the episode number is a whole number from 1 to 100,000."


async def test_podcast_refuses_image_text_carousel_story(env):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    await _show(owner)
    svc = _client(token=SERVICE)
    bodies = {"image": {"video_size": 1000}, "text": {}, "story": {"video_size": 1000},
              "carousel": {"items": [{"file_name": "a.jpg", "size": 10}, {"file_name": "b.jpg", "size": 10}]}}
    for kind, extra in bodies.items():
        r = await svc.post("/api/cm/posts", json={"title": "x", "kind": kind, "targets": [_podcast()], **extra})
        assert r.status_code == 400 and r.json()["detail"].startswith("Podcast : impossible de publier"), (kind, r.text)


async def test_dispatch_then_follow_publishes_episode(env, tmp_path):
    db, started, launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    svc = _client(token=SERVICE)
    out = await _post(svc, _video(tmp_path, "v.mp4"), [_podcast(options={"title": "Épisode 1", "episode_number": 1})])
    t = await _target(db, out["id"])
    assert launched == [t.id]
    ep = await _publish(db, started, t)
    assert ep.audio_state == "ready" and ep.target_id == t.id and ep.show_id == show["id"]
    assert ep.title == "Épisode 1" and ep.description == "Un conte de Grimm." and ep.episode_number == 1
    assert t.status == "PUBLISHED" and t.external_id == ep.guid and t.published_at is not None
    assert t.url == "https://cm.chapote.test/podcast/contes-d-automne.xml"
    video = (await db.execute(select(CmVideo).where(CmVideo.platform == "podcast"))).scalar_one()
    assert (video.account_id, video.external_id, video.target_id) == (show["id"], ep.guid, t.id)

    pub = _client(ua="Podcast Feed Validator")
    ch = ET.fromstring((await pub.get("/podcast/contes-d-automne.xml")).content).find("channel")
    items = ch.findall("item")
    assert [i.findtext("guid") for i in items] == [ep.guid]
    enc = items[0].find("enclosure")
    assert enc.get("type") == "audio/mpeg" and enc.get("url").endswith(f"/podcast/contes-d-automne/{ep.guid}.mp3")
    assert int(enc.get("length")) == ep.audio_size == Path(ep.audio_path).stat().st_size
    assert (await pub.head(f"/podcast/contes-d-automne/{ep.guid}.mp3")).status_code == 200

    got = (await svc.get(f"/api/cm/posts/{out['id']}")).json()["targets"][0]
    assert got["status"] == "PUBLISHED" and got["external_id"] == ep.guid and got["url"] == t.url


async def test_video_without_audio_fails_with_message(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    await _show(owner)
    svc = _client(token=SERVICE)
    out = await _post(svc, _video(tmp_path, "muet.mp4", sound=False), [_podcast()])
    t = await _target(db, out["id"])
    ep = await _publish(db, started, t)
    assert ep.audio_state == "error"
    assert t.status == "FAILED" and t.fail_reason == "audio_error" and t.error_message == "Ce fichier n'a pas de son."
    got = (await svc.get(f"/api/cm/posts/{out['id']}")).json()["targets"][0]
    assert got["status"] == "FAILED" and got["error_message"] == "Ce fichier n'a pas de son." and got["can_retry"]


async def test_retry_keeps_same_episode(env, tmp_path):
    db, started, launched = env
    owner = await _user(db, "owner@t.dev")
    await _show(owner)
    svc = _client(token=SERVICE)
    out = await _post(svc, _video(tmp_path, "muet.mp4", sound=False), [_podcast()])
    t = await _target(db, out["id"])
    first = await _publish(db, started, t)
    assert t.status == "FAILED"
    r = await svc.post(f"/api/cm/targets/{t.id}/retry")
    assert r.status_code == 200 and r.json()["status"] == "SCHEDULED" and launched[-1] == t.id
    await cm_jobs.dispatch_target(db, t.id)
    await db.refresh(t)
    eps = await _episodes(db)
    assert t.status == "PUBLISHING" and len(eps) == 1
    assert eps[0].id == first.id and eps[0].guid == first.guid and eps[0].audio_state == "processing"
    assert started == [first.id, first.id]


async def test_dispatch_twice_creates_one_episode(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    await _show(owner)
    out = await _post(_client(token=SERVICE), _video(tmp_path, "v.mp4"), [_podcast()])
    t = await _target(db, out["id"])
    await cm_jobs.dispatch_target(db, t.id)
    await cm_jobs.dispatch_target(db, t.id)          # déjà partie : pas reprise
    # Envoi rejoué par l'adaptateur (cible remise à l'heure par erreur) : toujours le même épisode.
    await platforms.get("podcast").dispatch(db, t, await db.get(CmPost, t.post_id))
    eps = await _episodes(db)
    assert len(eps) == 1 and eps[0].target_id == t.id and started == [eps[0].id]


async def test_add_podcast_target_replayed_is_skipped(env, tmp_path):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    ig = InstagramAccount(owner_user_id=owner, connected_by_user_id=owner, mode="routine", username="kiwi.signal")
    db.add(ig)
    await db.commit()
    svc = _client(token=SERVICE)
    later = (utcnow() + timedelta(days=1)).replace(microsecond=0).isoformat() + "Z"
    out = await _post(svc, _video(tmp_path, "v.mp4"), [{"platform": "instagram", "account_id": ig.id,
                                                       "scheduled_at": later}])
    add = {"targets": [_podcast(scheduled_at=later, options={"episode_number": 7})]}
    r = await svc.post(f"/api/cm/posts/{out['id']}/targets", json=add)
    assert r.status_code == 200, r.text
    added = r.json()["added"]
    assert [(a["platform"], a["account_id"], a["status"]) for a in added] == [("podcast", show["id"], "SCHEDULED")]
    assert added[0]["options"]["episode_number"] == 7 and r.json()["skipped"] == []
    r = await svc.post(f"/api/cm/posts/{out['id']}/targets", json=add)
    assert r.status_code == 200 and r.json()["added"] == []
    assert r.json()["skipped"] == [{"platform": "podcast", "target_id": added[0]["id"], "status": "SCHEDULED"}]


async def test_patch_target_before_time_changes_title(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    await _show(owner)
    svc = _client(token=SERVICE)
    later = (utcnow() + timedelta(hours=2)).replace(microsecond=0).isoformat() + "Z"
    out = await _post(svc, _video(tmp_path, "v.mp4"), [_podcast(scheduled_at=later)])
    t = await _target(db, out["id"])
    r = await svc.patch(f"/api/cm/targets/{t.id}", json={"options": {"title": "Le roi grenouille, partie 1",
                                                                      "description": "Première partie."}})
    assert r.status_code == 200, r.text
    assert r.json()["options"]["title"] == "Le roi grenouille, partie 1"
    r = await svc.patch(f"/api/cm/targets/{t.id}", json={"options": {"episode_type": "teaser"}})
    assert r.status_code == 400 and r.json()["detail"] == "Podcast : type d'épisode inconnu (full, trailer ou bonus)."
    t.scheduled_at = utcnow() - timedelta(minutes=1)
    await db.commit()
    await cm_jobs.dispatch_target(db, t.id)
    ep = (await _episodes(db))[0]
    assert (ep.title, ep.description) == ("Le roi grenouille, partie 1", "Première partie.") and started == [ep.id]


async def test_cancel_before_time_creates_no_episode(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    await _show(owner)
    svc = _client(token=SERVICE)
    later = (utcnow() + timedelta(hours=2)).replace(microsecond=0).isoformat() + "Z"
    out = await _post(svc, _video(tmp_path, "v.mp4"), [_podcast(scheduled_at=later)])
    t = await _target(db, out["id"])
    r = await svc.post(f"/api/cm/targets/{t.id}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    t.scheduled_at = utcnow() - timedelta(minutes=1)
    await db.commit()
    await cm_jobs.dispatch_due(db)
    await cm_jobs.dispatch_target(db, t.id)
    await db.refresh(t)
    assert t.status == "CANCELLED" and await _episodes(db) == [] and started == []


async def test_target_url_does_not_count_a_listen(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    out = await _post(_client(token=SERVICE), _video(tmp_path, "v.mp4"), [_podcast()])
    t = await _target(db, out["id"])
    ep = await _publish(db, started, t)
    apple = _client(ua=APPLE_UA)
    path = t.url.removeprefix("https://cm.chapote.test")
    assert (await apple.get(path)).status_code == 200
    assert (await db.execute(select(CmPodcastDownload))).scalars().all() == []
    # Le fichier audio, lui, compte une écoute : elle devient le chiffre « vues » de l'épisode au relevé.
    assert (await apple.get(f"/podcast/contes-d-automne/{ep.guid}.mp3")).status_code == 200
    assert len((await db.execute(select(CmPodcastDownload))).scalars().all()) == 1
    acc = await db.get(platforms.get("podcast").model, show["id"])
    row = await cm.sync_account(db, "podcast", acc)
    assert (row.views, row.videos, row.followers, row.error) == (1, 1, None, None)
    video = (await db.execute(select(CmVideo).where(CmVideo.platform == "podcast"))).scalar_one()
    await db.refresh(video)
    assert video.views == 1 and video.target_id == t.id and video.duration_sec == ep.duration_sec
    assert (await db.execute(select(CmAccountStat).where(CmAccountStat.platform == "podcast"))).scalar_one().views == 1


async def test_podcast_always_scheduled(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    await _show(owner)
    with pytest.raises(cm_diffusion.UnknownPlatform):
        await cm_diffusion.set_scheduled(db, "podcast", False, None)
    assert "podcast" not in [r["platform"] for r in await cm_diffusion.overview(db)]
    # Même une ligne en base ne coupe pas la publication du podcast.
    db.add(CmPlatformSetting(platform="podcast", scheduled=False, updated_at=utcnow()))
    await db.commit()
    assert await cm_diffusion.is_scheduled(db, "podcast") and "podcast" not in await cm_diffusion.manual_platforms(db)
    out = await _post(_client(token=SERVICE), _video(tmp_path, "v.mp4"), [_podcast()])
    t = await _target(db, out["id"])
    await cm_jobs.dispatch_target(db, t.id)
    await db.refresh(t)
    assert t.status == "PUBLISHING" and len(started) == 1
    assert "podcast" not in (await _client(owner).get("/api/cm/config")).json()["manual_platforms"]


async def test_podcast_target_is_never_marked_by_hand(env, tmp_path):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    await _show(owner)
    later = (utcnow() + timedelta(days=1)).replace(microsecond=0)
    out = await _post(_client(token=SERVICE), _video(tmp_path, "v.mp4"), [_podcast(scheduled_at=later.isoformat() + "Z")])
    t = await _target(db, out["id"])
    by_hand = await _client(owner).post(f"/api/cm/targets/{t.id}/published-by-hand", json={})
    assert by_hand.status_code == 400
    assert by_hand.json()["detail"] == "Podcast : l'épisode est publié par cm, il ne se marque pas à la main."
    await db.refresh(t)
    assert t.status == "SCHEDULED" and await _episodes(db) == []
    t.status = "PUBLISHED"
    await db.commit()
    link = await _client(owner).put(f"/api/cm/targets/{t.id}/link", json={"url": "https://exemple.test/episode"})
    assert link.status_code == 400
    await db.refresh(t)
    assert t.url is None


async def test_config_announces_podcast(env):
    db, _started, _launched = env
    cfg = (await _client(await _user(db, "owner@t.dev")).get("/api/cm/config")).json()
    assert cfg["podcast"] is True and "podcast" in cfg["post_kinds"]["video"] and cfg["post_kinds"]["audio"] == ["podcast"]
    assert "podcast" not in cfg["post_kinds"] and "podcasts" not in cfg["features"]
    assert cfg["stats_metrics"]["podcast"] == ["views"]


async def test_calendar_has_target_then_episode_items(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    ig = InstagramAccount(owner_user_id=owner, connected_by_user_id=owner, mode="routine", username="kiwi.signal")
    db.add(ig)
    await db.commit()
    site = _client(owner)
    gid = (await site.post("/api/cm/groups", json={"name": "Contes", "accounts": [
        {"platform": "podcast", "account_id": show["id"]}]})).json()["id"]
    later = (utcnow() + timedelta(hours=2)).replace(microsecond=0).isoformat() + "Z"
    out = await _post(_client(token=SERVICE), _video(tmp_path, "v.mp4"), [_podcast(scheduled_at=later)])
    t = await _target(db, out["id"])

    async def items(query: str = "") -> list[dict]:
        cal = (await site.get(f"/api/cm/calendar{query}")).json()
        assert "extras" not in cal
        return [i for i in cal["items"] if i["platform"] == "podcast"]
    for query in ("", f"?group_id={gid}", f"?account=podcast:{show['id']}"):
        assert [(i["kind"], i["id"], i["status"]) for i in await items(query)] == [("target", t.id, "SCHEDULED")]
    assert await items(f"?account=instagram:{ig.id}") == []
    t.scheduled_at = utcnow() - timedelta(minutes=1)
    await db.commit()
    ep = await _publish(db, started, t)
    for query in ("", f"?group_id={gid}", f"?account=podcast:{show['id']}"):
        got = await items(query)
        assert [(i["kind"], i["external_id"], i["account_id"]) for i in got] == [("video", ep.guid, show["id"])]


async def test_videos_and_stats_list_episode_as_podcast_row(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    site = _client(owner)
    out = await _post(_client(token=SERVICE), _video(tmp_path, "v.mp4"), [_podcast()])
    ep = await _publish(db, started, await _target(db, out["id"]))
    for ua in (APPLE_UA, "Spotify/8.9.10 iOS/17.4 (iPhone15,2)", "Googlebot/2.1"):
        await _client(ua=ua).get(f"/podcast/contes-d-automne/{ep.guid}.mp3")
    acc = await db.get(platforms.get("podcast").model, show["id"])
    await cm.sync_account(db, "podcast", acc)
    videos = (await site.get("/api/cm/videos?platform=podcast")).json()
    assert [(v["external_id"], v["views"], v["via_chapote"]) for v in videos] == [(ep.guid, 2, True)]
    stats = (await site.get("/api/cm/stats")).json()
    assert [(p["platform"], p["views"], p["posts"], p["metrics"]) for p in stats["platforms"]] == [
        ("podcast", 2, 1, ["views"])]
    assert stats["metrics"]["podcast"] == ["views"]
    # Retiré du flux : plus de ligne, et le total de l'émission ne compte plus ses écoutes.
    assert (await site.delete(f"/api/cm/podcasts/episodes/{ep.id}")).status_code == 200
    assert (await site.get("/api/cm/videos?platform=podcast")).json() == []
    row = await cm.sync_account(db, "podcast", await db.get(platforms.get("podcast").model, show["id"]))
    assert (row.views, row.videos) == (0, 0) and (await site.get("/api/cm/videos")).json() == []
    assert [i for i in (await site.get("/api/cm/calendar")).json()["items"] if i["platform"] == "podcast"] == []


async def test_unpublished_episode_keeps_its_row_out_of_the_total(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    site = _client(owner)
    out = await _post(_client(token=SERVICE), _video(tmp_path, "v.mp4"), [_podcast()])
    ep = await _publish(db, started, await _target(db, out["id"]))
    await _client(ua=APPLE_UA).get(f"/podcast/contes-d-automne/{ep.guid}.mp3")
    acc = await db.get(platforms.get("podcast").model, show["id"])
    row = await cm.sync_account(db, "podcast", acc)
    assert (row.views, row.videos) == (1, 1)
    r = await site.patch(f"/api/cm/podcasts/episodes/{ep.id}", json={"publish_at": None})
    assert r.status_code == 200 and r.json()["in_feed"] is False
    row = await cm.sync_account(db, "podcast", acc)
    assert (row.views, row.videos) == (0, 0)
    kept = (await db.execute(select(CmVideo).where(CmVideo.platform == "podcast"))).scalars().all()
    assert [(v.external_id, v.views) for v in kept] == [(ep.guid, 1)]


async def test_drive_archive_extension_follows_the_media_type():
    from src.cm.apps.content.archive import service as cm_archive
    assert [cm_archive.media_ext(m) for m in ("audio/mpeg", "audio/x-m4a", "video/quicktime", "video/mp4", None)] == [
        "mp3", "m4a", "mov", "mp4", "mp4"]
