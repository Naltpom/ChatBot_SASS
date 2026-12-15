from helpers.cm import _ig_routine, _send, _tt_target, cmenv  # noqa: F401  (fixture)
from helpers.cm_archive import _linked, _post, wdrive  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _shared_group, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)
from helpers.youtube import google  # noqa: F401  (fixture)


async def _ready(h, targets, **kw):
    data = mp4_bytes(8_000)
    r = await h.post("/api/cm/posts", json={"title": "x", "file_name": "c.mp4", "video_size": len(data), "targets": targets, **kw})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    await _send(h, pid, data)
    assert (await h.post(f"/api/cm/posts/{pid}/submit")).status_code == 200
    return pid
