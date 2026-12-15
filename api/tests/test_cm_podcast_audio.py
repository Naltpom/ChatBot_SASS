"""Publication de nature « audio » : MP3 ou M4A gardé tel quel dans le flux du podcast, son trop court refusé, refusée
par les autres plateformes. Vraie base jetable, vrai ffmpeg."""
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from sqlalchemy import select

from src.i18n import tr
from src.models.cm import CmPost, CmTarget, InstagramAccount
from src.models.cm_podcast import CmPodcastEpisode
from src.services import cm_jobs
from src.services import cm_podcast as pod
from src.services import cm_service as cm
from src.services.platforms import podcast as podcast_adapter
from helpers.cm_podcast_episodes import (  # noqa: F401  (env : fixture)
    SERVICE,
    SHOW,
    _client,
    _episodes,
    _media,
    _publish,
    _user,
    env,
    needs_ffmpeg,
)

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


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
