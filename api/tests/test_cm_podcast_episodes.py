"""Épisode d'une cible « podcast » : un seul par cible (relance, redémarrage, envoi rejoué), textes repris des options
ou du post, préparation interrompue re-préparée, émission déconnectée ou épisode retiré pendant la préparation, émission
d'un autre tiroir ; nature « audio » (MP3 ou M4A gardé tel quel, son trop court refusé, refusée par les autres
plateformes) ; épisodes hors publication : création refusée, existants modifiables et retirables. Vraie base jetable,
vrai ffmpeg."""
import asyncio
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select, update

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.i18n import tr
from src.main import app
from src.models.cm import CmPost, CmTarget, InstagramAccount
from src.models.cm_podcast import CmPodcastEpisode, CmPodcastShow
from src.models.user import User, UserApp
from src.services import cm_jobs
from src.services import cm_podcast as pod
from src.services import cm_podcast_stats as stats
from src.services import cm_service as cm
from src.services.platforms import podcast as podcast_adapter

SERVICE = "svc-podcast-episodes-token"
APPLE_UA = "AppleCoreMedia/1.0.0.21E236 (iPhone; U; CPU OS 17_4 like Mac OS X; fr_fr)"
SPOTIFY_UA = "Spotify/8.9.10 iOS/17.4 (iPhone15,2)"
SHOW = {"title": "Contes d'automne", "description": "Les contes de Grimm, lus en entier.", "author": "Chapote",
        "owner_email": "podcast@chapote.test", "categories": [["Kids & Family", "Stories for Kids"]]}
SLUG = "podcast:@contes-d-automne"
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "owner@t.dev")
    monkeypatch.setattr(settings, "CM_STORAGE_REQUIRED", False)
    monkeypatch.setattr(cm, "PART_SIZE", 256 * 1024)
    started: list[int] = []
    monkeypatch.setattr(pod, "start_processing", lambda eid: started.append(eid))
    monkeypatch.setattr(cm_jobs, "launch", lambda tid: None)
    yield pg_session, started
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


def _media(tmp: Path, name: str, *, seconds=3, video=False) -> bytes:
    """Son de test : sinusoïde (et image noire pour une vidéo), généré par ffmpeg ; AAC pour un nom en .m4a."""
    out = tmp / name
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    if video:
        cmd += ["-f", "lavfi", "-i", f"color=c=black:s=320x240:d={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest"]
    elif name.endswith(".m4a"):
        cmd += ["-c:a", "aac", "-b:a", "128k"]
    else:
        cmd += ["-c:a", "libmp3lame", "-b:a", "128k"]
    subprocess.run(cmd + [str(out)], check=True)
    return out.read_bytes()


async def _submitted(c: httpx.AsyncClient, data: bytes, name: str, targets: list, *, kind="audio") -> dict:
    """Publication envoyée par morceaux puis validée (comme le site) ; rend la publication."""
    r = await c.post("/api/cm/posts", json={"title": "Le roi grenouille", "caption": "Un conte.", "kind": kind,
                                            "file_name": name, "video_size": len(data), "targets": targets})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    for i in range(r.json()["part_count"]):
        assert (await c.put(f"/api/cm/posts/{pid}/parts/{i}",
                            content=data[i * cm.PART_SIZE:(i + 1) * cm.PART_SIZE])).status_code == 200
    r = await c.post(f"/api/cm/posts/{pid}/submit")
    assert r.status_code == 200, r.text
    return r.json()


async def _publish(db, c: httpx.AsyncClient, data: bytes, name: str) -> dict:
    """Publication d'un son avec l'émission pour seule cible, envoyée à son heure : rend l'épisode (son en préparation)."""
    out = await _submitted(c, data, name, [{"platform": "podcast", "account": SLUG}])
    tid = out["targets"][0]["id"]
    await cm_jobs.dispatch_target(db, tid)
    eid = (await db.execute(select(CmPodcastEpisode.id).where(CmPodcastEpisode.target_id == tid))).scalar_one()
    return (await c.get(f"/api/cm/podcasts/episodes/{eid}")).json()


async def _target(db, post_id: int) -> CmTarget:
    t = (await db.execute(select(CmTarget).where(CmTarget.post_id == post_id))).scalar_one()
    await db.refresh(t)
    return t


async def _episodes(db) -> list[CmPodcastEpisode]:
    rows = list((await db.execute(select(CmPodcastEpisode).order_by(CmPodcastEpisode.id))).scalars().all())
    for ep in rows:
        await db.refresh(ep)
    return rows


async def _age(db, ep: CmPodcastEpisode, minutes: int) -> None:
    """Préparation sans nouvelles depuis `minutes` (serveur redémarré pendant la préparation)."""
    await db.execute(update(CmPodcastEpisode).where(CmPodcastEpisode.id == ep.id)
                     .values(updated_at=utcnow() - timedelta(minutes=minutes)))
    await db.commit()
    await db.refresh(ep)


async def _show_and_target(db, owner: int, *, caption="La légende du post.", options=None):
    show = CmPodcastShow(owner_user_id=owner, user_id=owner, slug="contes", guid=pod.guid_for("contes"), title="Contes",
                         description="Des contes", author="Chapote", owner_email="podcast@chapote.test", language="fr",
                         categories=[["Fiction", None]], explicit=False, show_type="episodic", locked=True, listings={})
    db.add(show)
    await db.flush()
    post = CmPost(owner_user_id=owner, user_id=owner, title="Le roi grenouille", caption=caption, video_size=10,
                  status="READY", media_path="/x/v.mp4", mime_type="video/mp4")
    db.add(post)
    await db.flush()
    target = CmTarget(post_id=post.id, platform="podcast", account_id=show.id, scheduled_at=utcnow(),
                      options=options or {}, status="DISPATCHING")
    db.add(target)
    await db.commit()
    return show, post, target


async def test_episode_for_target_is_created_once(env):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    show, post, target = await _show_and_target(db, owner, options={"title": "Épisode 1", "episode_number": 1})
    ep, start = await pod.episode_for_target(db, target, post, show)
    await db.commit()
    assert start and ep.target_id == target.id and ep.audio_state == "processing"
    assert ep.source == {"kind": "post", "id": post.id, "file_name": "Le roi grenouille"}
    assert ep.title == "Épisode 1" and ep.episode_number == 1 and ep.publish_at is not None
    again, start = await pod.episode_for_target(db, target, post, show)
    await db.commit()
    assert again.id == ep.id and again.guid == ep.guid and not start           # préparation déjà en cours
    assert pod.target_state(again) == ("PUBLISHING", None, None)
    # Préparation en échec : la relance re-prépare le même épisode.
    ep.audio_state, ep.audio_error = "error", "Ce fichier n'a pas de son."
    await db.commit()
    assert pod.target_state(ep) == ("FAILED", "audio_error", "Ce fichier n'a pas de son.")
    retried, start = await pod.episode_for_target(db, target, post, show)
    await db.commit()
    assert start and retried.id == ep.id and retried.guid == ep.guid and retried.audio_error is None
    rows = (await db.execute(select(CmPodcastEpisode).where(CmPodcastEpisode.target_id == target.id))).scalars().all()
    assert len(rows) == 1
    # Son prêt : rien ne change, la cible est publiée.
    retried.audio_state = "ready"
    await db.commit()
    assert (await pod.episode_for_target(db, target, post, show))[1] is False
    assert pod.target_state(retried) == ("PUBLISHED", None, None)
    # Retiré du flux par la personne : une relance ne le fait pas revenir.
    retried.deleted_at = utcnow()
    await db.commit()
    gone, start = await pod.episode_for_target(db, target, post, show)
    assert not start and gone.deleted_at is not None and gone.audio_state == "ready"
    assert pod.target_state(gone)[:2] == ("FAILED", "episode_removed")


async def test_episode_for_target_falls_back_to_post_title_and_caption(env):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    show, post, target = await _show_and_target(db, owner)
    ep, _start = await pod.episode_for_target(db, target, post, show)
    assert (ep.title, ep.description, ep.episode_type, ep.explicit) == (
        "Le roi grenouille", "La légende du post.", "full", None)
    assert pod.episode_fields({}, "Titre", None)["description"] == "Titre"
    clipped = pod.episode_fields({"title": "  ", "description": None}, "Titre", "x" * 5000)
    assert clipped["title"] == "Titre" and clipped["description"] == "x" * pod.DESCRIPTION_MAX
    given = pod.episode_fields({"title": "Mon titre", "description": "Ma description", "season_number": 2,
                                "episode_type": "bonus", "explicit": True}, "Titre", "Légende")
    assert given == {"title": "Mon titre", "description": "Ma description", "episode_number": None, "season_number": 2,
                     "episode_type": "bonus", "explicit": True}


async def test_listens_by_episode_uses_counting_rules(env):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    sid = (await _client(owner).post("/api/cm/podcasts", json=SHOW)).json()["id"]
    eps = []
    for i in range(2):
        ep = CmPodcastEpisode(show_id=sid, guid=str(uuid.uuid4()), title=f"É{i}", description="a", episode_type="full",
                              audio_state="ready", publish_at=utcnow())
        db.add(ep)
        eps.append(ep)
    await db.commit()
    now = utcnow()
    assert await stats.record(db, eps[0], "203.0.113.9", APPLE_UA, now=now)
    assert not await stats.record(db, eps[0], "203.0.113.9", APPLE_UA, now=now + timedelta(hours=2))   # même personne
    assert not await stats.record(db, eps[0], "203.0.113.9", "Googlebot/2.1", now=now)                # robot
    assert await stats.record(db, eps[0], "203.0.113.9", SPOTIFY_UA, now=now)
    assert await stats.record(db, eps[0], "203.0.113.9", APPLE_UA, now=now + timedelta(hours=25))     # 24 h passées
    assert await stats.record(db, eps[1], "198.51.100.7", APPLE_UA, now=now)
    assert await stats.listens_by_episode(db, sid) == {eps[0].id: 3, eps[1].id: 1}
    assert await stats.listens_by_episode(db, sid + 1000) == {}


@needs_ffmpeg
async def test_episode_creation_outside_post_refused(env, tmp_path):
    db, started = env
    owner = await _user(db, "owner@t.dev")
    svc = _client(token=SERVICE)
    sid = (await _client(owner).post("/api/cm/podcasts", json=SHOW)).json()["id"]
    # Applis installées : la création d'un épisode hors publication répond en français, sans rien créer.
    r = await svc.post(f"/api/cm/podcasts/{sid}/episodes", json={"title": "a", "description": "a", "source": {
        "kind": "upload", "file_name": "a.mp3", "size": 10}})
    assert r.status_code == 410 and r.json()["detail"]["code"] == "episode_from_post"
    assert r.json()["detail"]["message"].startswith("Un épisode se crée depuis Nouvelle publication")
    assert (await svc.put("/api/cm/podcasts/episodes/1/parts/0", content=b"x")).status_code in (404, 405)
    assert (await db.execute(select(CmPodcastEpisode))).scalars().all() == []
    # Publication audio : un son illisible, ou une vidéo, est refusé à la réception (rien ne part).
    body = {"title": "Épisode", "kind": "audio", "targets": [{"platform": "podcast", "account_id": sid}]}
    for data, name, message in ((b"pas du son" * 100, "x.mp3", "Fichier illisible : envoyez un MP3, un M4A ou une vidéo."),
                                (_media(tmp_path, "v.mp4", seconds=3, video=True), "v.mp4", "Son refusé : MP3 ou M4A attendu.")):
        r = await svc.post("/api/cm/posts", json={**body, "file_name": name, "video_size": len(data)})
        pid = r.json()["post_id"]
        for i in range(r.json()["part_count"]):
            await svc.put(f"/api/cm/posts/{pid}/parts/{i}", content=data[i * cm.PART_SIZE:(i + 1) * cm.PART_SIZE])
        r = await svc.post(f"/api/cm/posts/{pid}/submit")
        assert r.status_code == 400 and r.json()["detail"] == message, r.text
    assert started == [] and (await db.execute(select(CmPodcastEpisode))).scalars().all() == []


@needs_ffmpeg
async def test_existing_episode_still_editable_and_removable(env, tmp_path):
    db, started = env
    owner = await _user(db, "owner@t.dev")
    site = _client(owner)
    sid = (await site.post("/api/cm/podcasts", json=SHOW)).json()["id"]
    # Épisode envoyé directement à l'émission (fichier gardé sur le serveur), son en échec.
    upload = pod.show_dir(sid) / ".upload-ancien"
    upload.write_bytes(_media(tmp_path, "a.mp3", seconds=5))
    old = CmPodcastEpisode(show_id=sid, guid=str(uuid.uuid4()), title="Ancien", description="a", episode_type="full",
                           audio_state="error", audio_error="Préparation du son impossible. Relancez-la.",
                           source={"kind": "upload", "file_name": "a.mp3"}, upload_path=str(upload),
                           publish_at=utcnow() - timedelta(days=1))
    db.add(old)
    await db.commit()
    r = await site.patch(f"/api/cm/podcasts/episodes/{old.id}", json={"title": "Ancien, revu", "episode_number": 4})
    assert r.status_code == 200 and r.json()["title"] == "Ancien, revu" and r.json()["episode_number"] == 4
    r = await site.post(f"/api/cm/podcasts/episodes/{old.id}/retry-audio")
    assert r.status_code == 200 and r.json()["state"] == "processing" and started == [old.id]
    await pod.prepare_audio(db, old.id)
    await db.refresh(old)
    assert old.audio_state == "ready" and old.upload_path is None and not upload.exists()
    pub = _client(ua="Podcast Feed Validator")
    guids = [i.findtext("guid") for i in ET.fromstring((await pub.get("/podcast/contes-d-automne.xml")).content)
             .find("channel").findall("item")]
    assert guids == [old.guid]
    # Épisode d'une publication : il se relance depuis sa cible (Relancer), pas ici.
    ep = await _publish(db, _client(token=SERVICE), _media(tmp_path, "b.mp3", seconds=3), "b.mp3")
    r = await site.post(f"/api/cm/podcasts/episodes/{ep['id']}/retry-audio")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "retry_target"
    assert (await site.delete(f"/api/cm/podcasts/episodes/{old.id}")).status_code == 200
    ch = ET.fromstring((await pub.get("/podcast/contes-d-automne.xml")).content).find("channel")
    assert ch.findall("item") == [] and (await pub.get(f"/podcast/contes-d-automne/{old.guid}.mp3")).status_code == 404


@needs_ffmpeg
async def test_interrupted_preparation_is_prepared_again(env, tmp_path):
    db, started = env
    owner = await _user(db, "owner@t.dev")
    await _client(owner).post("/api/cm/podcasts", json=SHOW)
    out = await _submitted(_client(token=SERVICE), _media(tmp_path, "a.mp3"), "a.mp3", [{"platform": "podcast",
                                                                                        "account": SLUG}])
    t = await _target(db, out["id"])
    await cm_jobs.dispatch_target(db, t.id)
    [ep] = await _episodes(db)
    guid = ep.guid
    for attempt in (1, 2):
        await _age(db, ep, pod.STALE_PROCESSING_MIN + 5)
        await cm_jobs.follow_target(db, t)
        await db.refresh(t)
        assert t.status == "SCHEDULED" and t.attempts == attempt
        await cm_jobs.dispatch_due(db)
        await db.refresh(t)
        eps = await _episodes(db)
        assert t.status == "PUBLISHING" and len(eps) == 1 and eps[0].guid == guid and not pod.stale(eps[0], utcnow())
    assert started == [ep.id, ep.id, ep.id]
    # Essais épuisés : la cible échoue avec son message, toujours sans deuxième épisode.
    await _age(db, ep, pod.STALE_PROCESSING_MIN + 5)
    await cm_jobs.follow_target(db, t)
    await db.refresh(t)
    assert (t.status, t.fail_reason) == ("FAILED", "audio_interrupted") and len(await _episodes(db)) == 1


async def test_waiting_for_a_slot_is_not_an_interruption(env, monkeypatch):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    show, post, target = await _show_and_target(db, owner)
    ep, _start = await pod.episode_for_target(db, target, post, show)
    await db.commit()
    await _age(db, ep, pod.STALE_PROCESSING_MIN + 5)
    monkeypatch.setattr(pod, "SLOT_WAIT_TOUCH", 0.05)
    await pod._SLOTS.acquire()
    await pod._SLOTS.acquire()
    held = 2
    try:
        waiting = asyncio.create_task(pod._take_slot(db, ep))
        await asyncio.sleep(0.3)
        assert not waiting.done() and not pod.stale(ep, utcnow())
        pod._SLOTS.release()
        held -= 1
        await asyncio.wait_for(waiting, 2)
        held += 1
    finally:
        for _ in range(held):
            pod._SLOTS.release()
    await db.refresh(ep)
    assert pod.target_state(ep) == ("PUBLISHING", None, None)


@needs_ffmpeg
async def test_dispatching_target_resumed_by_follow_pending_keeps_one_episode(env, tmp_path):
    db, started = env
    owner = await _user(db, "owner@t.dev")
    await _client(owner).post("/api/cm/podcasts", json=SHOW)
    out = await _submitted(_client(token=SERVICE), _media(tmp_path, "a.mp3"), "a.mp3", [{"platform": "podcast",
                                                                                        "account": SLUG}])
    t = await _target(db, out["id"])
    await cm_jobs.dispatch_target(db, t.id)
    # Envoi resté « en cours » au-delà du délai (redémarrage) : repris par le suivi, puis renvoyé.
    await db.execute(update(CmTarget).where(CmTarget.id == t.id).values(
        status="DISPATCHING", updated_at=utcnow() - cm_jobs.DISPATCHING_TIMEOUT - timedelta(minutes=1)))
    await db.commit()
    await cm_jobs.follow_pending(db)
    await db.refresh(t)
    assert t.status == "SCHEDULED"
    await cm_jobs.dispatch_due(db)
    await db.refresh(t)
    eps = await _episodes(db)
    assert t.status == "PUBLISHING" and len(eps) == 1 and eps[0].target_id == t.id and started == [eps[0].id]


@needs_ffmpeg
async def test_dispatch_to_disconnected_show_fails_without_episode(env, tmp_path):
    db, started = env
    owner = await _user(db, "owner@t.dev")
    sid = (await _client(owner).post("/api/cm/podcasts", json=SHOW)).json()["id"]
    later = (utcnow() + timedelta(hours=1)).replace(microsecond=0).isoformat() + "Z"
    out = await _submitted(_client(token=SERVICE), _media(tmp_path, "a.mp3"), "a.mp3",
                           [{"platform": "podcast", "account": SLUG, "scheduled_at": later}])
    t = await _target(db, out["id"])
    show = await db.get(CmPodcastShow, sid)
    show.revoked_at = utcnow()
    t.scheduled_at = utcnow() - timedelta(minutes=1)
    await db.commit()
    await cm_jobs.dispatch_target(db, t.id)
    await db.refresh(t)
    assert (t.status, t.fail_reason, t.error_message) == ("FAILED", "account_removed", "Cette émission a été déconnectée.")
    assert await _episodes(db) == [] and started == []


@needs_ffmpeg
async def test_episode_removed_while_publishing_fails_the_target(env, tmp_path):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    await _client(owner).post("/api/cm/podcasts", json=SHOW)
    ep = await _publish(db, _client(token=SERVICE), _media(tmp_path, "a.mp3"), "a.mp3")
    t = await db.get(CmTarget, ep["target_id"])
    assert (await _client(owner).delete(f"/api/cm/podcasts/episodes/{ep['id']}")).status_code == 200
    await cm_jobs.follow_target(db, t)
    await db.refresh(t)
    assert (t.status, t.fail_reason, t.error_message) == ("FAILED", "episode_removed", "L'épisode a été retiré du flux.")
    assert t.removed_at is None


@needs_ffmpeg
async def test_post_to_show_of_another_drawer_is_404(env, tmp_path):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    other = await _user(db, "other@t.dev")
    theirs = (await _client(other).post("/api/cm/podcasts", json={**SHOW, "slug": "autre-emission"})).json()
    data = _media(tmp_path, "a.mp3")
    body = {"title": "Conte", "kind": "audio", "file_name": "a.mp3", "video_size": len(data)}
    svc = _client(token=SERVICE)
    for target in ({"platform": "podcast", "account_id": theirs["id"]},
                   {"platform": "podcast", "account": "podcast:@autre-emission"}):
        r = await svc.post("/api/cm/posts", json={**body, "targets": [target]})
        assert r.status_code == 404, r.text
    r = await _client(owner).post("/api/cm/posts", json={**body, "targets": [{"platform": "podcast",
                                                                                "account_id": theirs["id"]}]})
    assert r.status_code == 404
    assert (await db.execute(select(CmTarget))).scalars().all() == []


def _audio_md5(path: str) -> str:
    return subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-map", "0:a", "-c", "copy", "-f", "md5",
                           "-"], capture_output=True, text=True, check=True).stdout.strip()


@needs_ffmpeg
async def test_audio_post_publishes_mp3_episode_unchanged(env, tmp_path):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    await _client(owner).post("/api/cm/podcasts", json=SHOW)
    data = _media(tmp_path, "a.mp3", seconds=4)
    ep = await _publish(db, _client(token=SERVICE), data, "a.mp3")
    await pod.prepare_audio(db, ep["id"])
    t = await db.get(CmTarget, ep["target_id"])
    await cm_jobs.follow_target(db, t)
    await db.refresh(t)
    [row] = await _episodes(db)
    assert t.status == "PUBLISHED" and t.external_id == row.guid and row.audio_mime == "audio/mpeg"
    # Son gardé tel quel (pas de réencodage) : mêmes trames MP3, seuls les tags ID3 sont posés.
    assert _audio_md5(row.audio_path) == _audio_md5(str(tmp_path / "a.mp3"))
    ch = ET.fromstring((await _client(ua="Podcast Feed Validator").get("/podcast/contes-d-automne.xml")).content)
    enc = ch.find("channel/item/enclosure")
    assert enc.get("type") == "audio/mpeg" and int(enc.get("length")) == Path(row.audio_path).stat().st_size


@needs_ffmpeg
async def test_audio_post_publishes_m4a_episode_unchanged(env, tmp_path):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    await _client(owner).post("/api/cm/podcasts", json=SHOW)
    data = _media(tmp_path, "a.m4a", seconds=4)
    ep = await _publish(db, _client(token=SERVICE), data, "a.m4a")
    await pod.prepare_audio(db, ep["id"])
    t = await db.get(CmTarget, ep["target_id"])
    await cm_jobs.follow_target(db, t)
    await db.refresh(t)
    [row] = await _episodes(db)
    post = await db.get(CmPost, t.post_id)
    await db.refresh(post)
    assert post.media_path.endswith(".m4a") and post.mime_type == "audio/x-m4a"
    assert t.status == "PUBLISHED" and row.audio_mime == "audio/x-m4a" and row.audio_path.endswith(".m4a")
    assert _audio_md5(row.audio_path) == _audio_md5(str(tmp_path / "a.m4a"))
    ch = ET.fromstring((await _client(ua="Podcast Feed Validator").get("/podcast/contes-d-automne.xml")).content)
    enc = ch.find("channel/item/enclosure")
    assert enc.get("type") == "audio/x-m4a" and enc.get("url").endswith(f"/podcast/contes-d-automne/{row.guid}.m4a")
    assert int(enc.get("length")) == Path(row.audio_path).stat().st_size == row.audio_size


@needs_ffmpeg
async def test_audio_post_shorter_than_an_episode_refused(env, tmp_path, monkeypatch):
    db, started = env
    owner = await _user(db, "owner@t.dev")
    sid = (await _client(owner).post("/api/cm/podcasts", json=SHOW)).json()["id"]
    monkeypatch.setattr(podcast_adapter, "MIN_DURATION_SEC", 5)
    svc = _client(token=SERVICE)
    data = _media(tmp_path, "a.mp3", seconds=3)
    r = await svc.post("/api/cm/posts", json={"title": "Épisode", "kind": "audio", "file_name": "a.mp3",
                                              "video_size": len(data),
                                              "targets": [{"platform": "podcast", "account_id": sid}]})
    pid = r.json()["post_id"]
    for i in range(r.json()["part_count"]):
        await svc.put(f"/api/cm/posts/{pid}/parts/{i}", content=data[i * cm.PART_SIZE:(i + 1) * cm.PART_SIZE])
    r = await svc.post(f"/api/cm/posts/{pid}/submit")
    assert r.status_code == 400 and r.json()["detail"] == "Podcast : son trop court pour un épisode.", r.text
    assert tr("Podcast : son trop court pour un épisode.", "en") == "Podcast: audio too short for an episode."
    assert started == [] and (await db.execute(select(CmPodcastEpisode))).scalars().all() == []


@needs_ffmpeg
async def test_audio_refused_by_other_platforms(env, tmp_path):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    sid = (await _client(owner).post("/api/cm/podcasts", json=SHOW)).json()["id"]
    ig = InstagramAccount(owner_user_id=owner, connected_by_user_id=owner, mode="routine", username="kiwi.signal")
    db.add(ig)
    await db.commit()
    body = {"title": "Conte", "kind": "audio", "file_name": "a.mp3", "video_size": 1000}
    for targets in ([{"platform": "instagram", "account_id": ig.id}],
                    [{"platform": "podcast", "account_id": sid}, {"platform": "instagram", "account_id": ig.id}]):
        r = await _client(token=SERVICE).post("/api/cm/posts", json={**body, "targets": targets})
        assert r.status_code == 400 and r.json()["detail"] == "Instagram : impossible de publier un son seul.", r.text
    assert (await db.execute(select(CmPost))).scalars().all() == []
