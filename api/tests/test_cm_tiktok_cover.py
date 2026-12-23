"""Couverture TikTok importée : l'image de la publication est ajoutée en dernière image de la vidéo au moment de
l'envoi, TikTok reçoit l'instant de cette image ; la fiche télécharge la même vidéo."""
import asyncio
import json
import os
import shutil
import subprocess
from fractions import Fraction
from urllib.parse import urlparse

import httpx
import pytest

from src.cm.platforms.tiktok_cover import hold_frames
from src.models.cm import CmTarget
from src.models.tiktok import TikTokPost
from src.services import cm_jobs
from src.services import tiktok_jobs
from helpers.tiktok import Client, _user, tiktok  # noqa: F401  (fixture)
from helpers.tiktok import _account as _tt_account
from helpers.cm import _publish, _tt_target, cmenv  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")


def _files(tmp_path):
    video, image = tmp_path / "v.mp4", tmp_path / "c.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=blue:size=64x112:rate=10", "-t", "2",
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", str(video)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:size=100x100", "-frames:v", "1",
                    str(image)], check=True)
    return video.read_bytes(), image.read_bytes()


def _frame_count(data: bytes, tmp_path) -> int:
    path = tmp_path / f"probe-{len(data)}.mp4"
    path.write_bytes(data)
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
                          "stream=nb_read_frames", "-of", "csv=p=0", str(path)], check=True, capture_output=True,
                         text=True).stdout
    return int(out.strip().split(",")[0])


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_cover_image_added_at_send_time_and_downloadable(pg_session, cmenv, tiktok, tmp_path):
    u = await _user(pg_session, "a@t.dev")
    acc = await _tt_account(pg_session, owner=u)
    await pg_session.commit()
    video, image = _files(tmp_path)
    async with Client(pg_session) as c:
        h = c.as_(u)
        target = _tt_target(acc.id)
        target["options"].update(cover_image=True, cover_timestamp_ms=500)
        post_id, r = await _publish(h, [target], video)
        assert r.status_code == 200, r.text
        t_id = r.json()["targets"][0]["id"]
        assert r.json()["targets"][0]["options"]["cover_image"] is True
        assert (await h.put(f"/api/cm/posts/{post_id}/cover", content=image)).status_code == 200

        assert (await h.post(f"/api/cm/posts/{post_id}/tiktok-video")).json() == {"ready": False}
        assert (await h.post(f"/api/cm/posts/{post_id}/tiktok-video")).json() == {"ready": False}   # une seule fusion
        for _ in range(100):
            out = (await h.post(f"/api/cm/posts/{post_id}/tiktok-video")).json()
            if out["ready"]:
                break
            await asyncio.sleep(0.1)
        anon = httpx.AsyncClient(transport=c.http._transport, base_url="http://test")
        r = await anon.get(urlparse(out["url"]).path)
        await anon.aclose()
        assert r.status_code == 200 and "tiktok" in r.headers["content-disposition"]
        assert _frame_count(r.content, tmp_path) == _frame_count(video, tmp_path) + hold_frames(Fraction(10))

    await cm_jobs.dispatch_target(pg_session, t_id)
    tp = await pg_session.get(TikTokPost, (await pg_session.get(CmTarget, t_id)).tiktok_post_id)
    assert tp.cover_timestamp_ms == 500
    await tiktok_jobs.process_post(pg_session, tp)
    init = json.loads(tiktok.last("/v2/post/publish/video/init/").content)
    assert init["post_info"]["video_cover_timestamp_ms"] == 2850   # dernière image des 0,9 s ajoutées après 2 s
    sent = b"".join(p.content for p in tiktok.calls if p.url.host == "upload.tiktok.test")
    assert init["source_info"]["video_size"] == len(sent) == tp.video_size
    assert _frame_count(sent, tmp_path) == _frame_count(video, tmp_path) + hold_frames(Fraction(10))
    assert tp.tmp_path is None and not [f for f in os.listdir(tiktok_jobs.tmp_dir()) if f.startswith("cover-")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_without_image_the_video_leaves_untouched(pg_session, cmenv, tiktok, tmp_path):
    u = await _user(pg_session, "a@t.dev")
    acc = await _tt_account(pg_session, owner=u)
    await pg_session.commit()
    video, _ = _files(tmp_path)
    async with Client(pg_session) as c:
        h = c.as_(u)
        target = _tt_target(acc.id)
        target["options"].update(cover_image=True, cover_timestamp_ms=500)
        post_id, r = await _publish(h, [target], video)
        t_id = r.json()["targets"][0]["id"]
        assert (await h.post(f"/api/cm/posts/{post_id}/tiktok-video")).status_code == 404
    await cm_jobs.dispatch_target(pg_session, t_id)
    tp = await pg_session.get(TikTokPost, (await pg_session.get(CmTarget, t_id)).tiktok_post_id)
    await tiktok_jobs.process_post(pg_session, tp)
    init = json.loads(tiktok.last("/v2/post/publish/video/init/").content)
    assert init["post_info"]["video_cover_timestamp_ms"] == 500
    assert b"".join(p.content for p in tiktok.calls if p.url.host == "upload.tiktok.test") == video
