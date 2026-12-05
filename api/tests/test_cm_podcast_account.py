"""Émission de podcast comme compte : déconnexion (cibles à venir annulées, flux et fichiers toujours servis aux mêmes
adresses), reconnexion par son propriétaire, « Supprimer les données » et DELETE /podcasts/{id} (flux, épisodes,
fichiers et écoutes effacés), fichiers temporaires de la préparation du son. Vraie base jetable, vrai ffmpeg."""
import shutil
import subprocess
import xml.etree.ElementTree as ET
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmAccountStat, CmErasedData, CmGroupAccount, CmTarget, CmVideo
from src.models.cm_podcast import CmPodcastDownload, CmPodcastEpisode, CmPodcastShow
from src.models.user import User, UserApp
from src.services import cm_account_data, cm_jobs
from src.services import cm_podcast as pod
from src.services import cm_service as cm

SERVICE = "svc-podcast-account-token"
APPLE_UA = "AppleCoreMedia/1.0.0.21E236 (iPhone; U; CPU OS 17_4 like Mac OS X; fr_fr)"
SHOW = {"title": "Contes d'automne", "description": "Les contes de Grimm, lus en entier.", "author": "Chapote",
        "owner_email": "podcast@chapote.test", "categories": [["Kids & Family", "Stories for Kids"]]}
SLUG = "podcast:@contes-d-automne"
FEED = "/podcast/contes-d-automne.xml"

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
    monkeypatch.setattr(settings, "CM_STORAGE_REQUIRED", False)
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


def _image() -> bytes:
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (1400, 1400), (200, 120, 40)).save(buf, "JPEG")
    return buf.getvalue()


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


async def _published_and_planned(db, started, tmp_path) -> tuple[CmPodcastEpisode, CmTarget, CmTarget]:
    """Un épisode publié (et écouté une fois), et une cible de demain."""
    svc = _client(token=SERVICE)
    out = await _post(svc, _video(tmp_path, "v.mp4"), [_podcast()])
    done = await _target(db, out["id"])
    ep = await _publish(db, started, done)
    assert done.status == "PUBLISHED"
    assert (await _client(ua=APPLE_UA).get(f"/podcast/contes-d-automne/{ep.guid}.mp3")).status_code == 200
    later = (utcnow() + timedelta(days=1)).replace(microsecond=0).isoformat() + "Z"
    planned = await _target(db, (await _post(svc, _video(tmp_path, "w.mp4"), [_podcast(scheduled_at=later)]))["id"])
    return ep, done, planned


def _feed_urls(xml: bytes) -> list[str]:
    ch = ET.fromstring(xml).find("channel")
    return [ch.find("{http://www.w3.org/2005/Atom}link").get("href")] + [i.find("enclosure").get("url")
                                                                          for i in ch.findall("item")]


async def _status(client: httpx.AsyncClient, show_id: int) -> str:
    rows = (await client.get("/api/cm/accounts?disconnected=1")).json()
    return next(a["status"] for a in rows if a["platform"] == "podcast" and a["id"] == show_id)


async def test_disconnect_show_cancels_future_targets_and_keeps_feed(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    ep, done, planned = await _published_and_planned(db, started, tmp_path)
    assert (await _client(await _user(db, "other@t.dev")).delete(
        f"/api/cm/podcast/accounts/{show['id']}")).status_code == 404
    r = await _client(owner).delete(f"/api/cm/podcast/accounts/{show['id']}")
    assert r.status_code == 200 and r.json() == {"ok": True, "warning": None}
    assert await _status(_client(owner), show["id"]) == "disconnected"
    await db.refresh(planned)
    await db.refresh(done)
    assert (planned.status, planned.fail_reason) == ("CANCELLED", "account_disconnected") and done.status == "PUBLISHED"
    pub = _client(ua="Podcast Feed Validator")
    r = await pub.get(FEED)
    assert r.status_code == 200 and [i.findtext("guid") for i in ET.fromstring(r.content).iter("item")] == [ep.guid]
    assert (await pub.get(f"/podcast/contes-d-automne/{ep.guid}.mp3")).status_code == 200


async def test_reconnect_show(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    _ep, _done, planned = await _published_and_planned(db, started, tmp_path)
    site = _client(owner)
    assert (await site.delete(f"/api/cm/podcast/accounts/{show['id']}")).status_code == 200
    other = _client(await _user(db, "other@t.dev"))
    assert (await other.post(f"/api/cm/podcast/accounts/{show['id']}/reconnect")).status_code == 404
    r = await site.post(f"/api/cm/podcast/accounts/{show['id']}/reconnect")
    assert r.status_code == 200 and r.json()["status"] == "connected" and r.json()["slug"] == SLUG
    assert await _status(site, show["id"]) == "connected"
    await db.refresh(planned)
    assert (planned.status, planned.fail_reason) == ("SCHEDULED", None)
    assert (await site.post(f"/api/cm/podcast/accounts/{show['id']}/reconnect")).json()["status"] == "connected"


async def test_feed_and_file_urls_unchanged_after_disconnect(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    ep, _done, _planned = await _published_and_planned(db, started, tmp_path)
    pub = _client(ua="Podcast Feed Validator")
    before = _feed_urls((await pub.get(FEED)).content)
    assert before == ["https://cm.chapote.test/podcast/contes-d-automne.xml",
                      f"https://cm.chapote.test/podcast/contes-d-automne/{ep.guid}.mp3"]
    site = _client(owner)
    await site.delete(f"/api/cm/podcast/accounts/{show['id']}")
    assert _feed_urls((await pub.get(FEED)).content) == before
    await site.post(f"/api/cm/podcast/accounts/{show['id']}/reconnect")
    assert _feed_urls((await pub.get(FEED)).content) == before


async def test_erase_show_data_removes_feed_and_files(env, tmp_path, monkeypatch):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    ep, _done, _planned = await _published_and_planned(db, started, tmp_path)
    site = _client(owner)
    assert (await site.put(f"/api/cm/podcasts/{show['id']}/image", content=_image())).status_code == 200
    acc = await db.get(CmPodcastShow, show["id"])
    await cm.sync_account(db, "podcast", acc)
    folder = pod.show_dir(show["id"])
    assert Path(ep.audio_path).exists() and len(list(folder.iterdir())) == 2
    r = await site.post(f"/api/cm/accounts/podcast/{show['id']}/erase", json={"posts": "all"})
    assert r.status_code == 409                                    # déconnecter d'abord
    assert (await site.delete(f"/api/cm/podcast/accounts/{show['id']}")).status_code == 200

    async def accept(*_args):
        return None
    monkeypatch.setattr(cm_account_data, "check_code", accept)
    r = await site.post(f"/api/cm/accounts/podcast/{show['id']}/erase", json={"posts": "all"})
    assert r.status_code == 200 and r.json()["account"] == "Contes d'automne"
    assert (await _client(ua="Podcast Feed Validator").get(FEED)).status_code == 404
    assert not Path(ep.audio_path).exists() and not folder.exists()
    for model in (CmPodcastShow, CmPodcastEpisode, CmPodcastDownload, CmTarget):
        assert (await db.execute(select(model))).scalars().all() == [], model
    assert (await db.execute(select(CmVideo).where(CmVideo.platform == "podcast"))).scalars().all() == []


async def test_delete_show_disconnects_then_erases_everything(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    ep, done, planned = await _published_and_planned(db, started, tmp_path)
    site = _client(owner)
    assert (await site.put(f"/api/cm/podcasts/{show['id']}/image", content=_image())).status_code == 200
    r = await site.post("/api/cm/groups", json={"name": "Contes", "accounts": [{"platform": "podcast",
                                                                                "account_id": show["id"]}]})
    assert r.status_code == 200, r.text
    await cm.sync_account(db, "podcast", await db.get(CmPodcastShow, show["id"]))
    folder = pod.show_dir(show["id"])
    (folder / f".{ep.guid}.orphelin.mp3").write_bytes(b"x")
    planned_id = planned.id
    assert (await _client(await _user(db, "other@t.dev")).delete(f"/api/cm/podcasts/{show['id']}")).status_code == 404

    r = await site.delete(f"/api/cm/podcasts/{show['id']}")
    assert r.status_code == 200 and r.json() == {"ok": True}
    erased = (await db.execute(select(CmErasedData).where(CmErasedData.platform == "podcast"))).scalar_one()
    assert [(t["id"], t["status"]) for t in erased.payload["targets"]] == [(planned_id, "CANCELLED")]
    left = (await db.execute(select(CmTarget.id, CmTarget.status).where(CmTarget.platform == "podcast"))).all()
    assert [tuple(x) for x in left] == [(done.id, "PUBLISHED")]
    for model in (CmVideo, CmAccountStat, CmGroupAccount):
        assert (await db.execute(select(model).where(model.platform == "podcast"))).scalars().all() == [], model
    for model in (CmPodcastShow, CmPodcastEpisode, CmPodcastDownload):
        assert (await db.execute(select(model))).scalars().all() == [], model
    assert not Path(ep.audio_path).exists() and not folder.exists()
    assert (await _client(ua="Podcast Feed Validator").get(FEED)).status_code == 404


async def test_erase_preview_counts_episodes_and_files(env, tmp_path):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    await _published_and_planned(db, started, tmp_path)
    site = _client(owner)
    assert (await site.put(f"/api/cm/podcasts/{show['id']}/image", content=_image())).status_code == 200
    assert (await site.delete(f"/api/cm/podcast/accounts/{show['id']}")).status_code == 200
    r = await site.get(f"/api/cm/accounts/podcast/{show['id']}/erase?posts=all")
    assert r.status_code == 200 and r.json()["hosted"] == {"episodes": 1, "files": 2}


async def test_remove_files_takes_the_whole_folder_and_nothing_outside(env, tmp_path):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    folder = pod.show_dir(show["id"])
    kept = folder / "son.mp3"
    kept.write_bytes(b"son")
    orphan = folder / ".0000.tmp.mp3"
    orphan.write_bytes(b"temporaire")
    outside = tmp_path / "ailleurs.mp3"
    outside.write_bytes(b"pas a nous")
    pod.remove_files(show["id"], [str(kept), str(outside)])
    assert not folder.exists() and outside.exists()


async def test_failed_preparation_leaves_no_temporary_file(env, tmp_path, monkeypatch):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    t = await _target(db, (await _post(_client(token=SERVICE), _video(tmp_path, "v.mp4"), [_podcast()]))["id"])

    async def broken_ffmpeg(src, dest, show_, ep_):
        Path(dest).write_bytes(b"debut d'encodage")
        raise pod.PodcastError("ffmpeg : encodage impossible.")

    monkeypatch.setattr(pod, "encode_mp3", broken_ffmpeg)
    await cm_jobs.dispatch_target(db, t.id)
    ep = (await _episodes(db))[-1]
    await pod.prepare_audio(db, ep.id)
    await db.refresh(ep)
    assert (ep.audio_state, ep.audio_error, ep.audio_path) == ("error", "ffmpeg : encodage impossible.", None)
    assert list(pod.show_dir(show["id"]).iterdir()) == []


async def test_preparation_finished_after_withdrawal_writes_nothing(env, tmp_path, monkeypatch):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    t = await _target(db, (await _post(_client(token=SERVICE), _video(tmp_path, "v.mp4"), [_podcast()]))["id"])
    await cm_jobs.dispatch_target(db, t.id)
    ep = (await _episodes(db))[-1]
    encode = pod.encode_mp3

    async def withdrawn_meanwhile(src, dest, show_, ep_):
        await encode(src, dest, show_, ep_)
        r = await _client(owner).delete(f"/api/cm/podcasts/episodes/{ep_.id}")
        assert r.status_code == 200, r.text

    monkeypatch.setattr(pod, "encode_mp3", withdrawn_meanwhile)
    await pod.prepare_audio(db, ep.id)
    await db.refresh(ep)
    assert ep.deleted_at is not None and (ep.audio_path, ep.audio_state) == (None, "processing")
    assert list(pod.show_dir(show["id"]).iterdir()) == []


async def _erase_elsewhere(pg_engine, show_id: int) -> None:
    """Suppression de l'émission par une autre requête (autre connexion) : lignes et dossier effacés."""
    async with AsyncSession(pg_engine) as other:
        await other.execute(text("DELETE FROM cm_podcast_shows WHERE id = :id"), {"id": show_id})
        await other.commit()
    pod.remove_files(show_id, [])


async def test_show_erased_before_encoding_recreates_no_folder(env, pg_engine, tmp_path, monkeypatch):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    t = await _target(db, (await _post(_client(token=SERVICE), _video(tmp_path, "v.mp4"), [_podcast()]))["id"])
    await cm_jobs.dispatch_target(db, t.id)
    ep = (await _episodes(db))[-1]
    probe = pod.probe_audio
    erased: list[bool] = []

    async def erased_meanwhile(path):
        info = await probe(path)
        if not erased:
            erased.append(True)
            await _erase_elsewhere(pg_engine, show["id"])
        return info

    monkeypatch.setattr(pod, "probe_audio", erased_meanwhile)
    await pod.prepare_audio(db, ep.id)
    assert not pod._show_path(show["id"]).exists()
    assert (await db.execute(select(CmPodcastEpisode.id).where(CmPodcastEpisode.id == ep.id))).first() is None


async def test_show_erased_during_failed_encoding_commits_nothing(env, pg_engine, tmp_path, monkeypatch):
    db, started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    t = await _target(db, (await _post(_client(token=SERVICE), _video(tmp_path, "v.mp4"), [_podcast()]))["id"])
    await cm_jobs.dispatch_target(db, t.id)
    ep = (await _episodes(db))[-1]

    async def erased_then_broken(src, dest, show_, ep_):
        await _erase_elsewhere(pg_engine, show_.id)
        raise pod.PodcastError("ffmpeg : encodage impossible.")

    monkeypatch.setattr(pod, "encode_mp3", erased_then_broken)
    out = await pod.prepare_audio(db, ep.id)
    assert out.audio_state == "processing"
    assert (await db.execute(select(CmPodcastEpisode.id).where(CmPodcastEpisode.id == ep.id))).first() is None
