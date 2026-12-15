from helpers.cm import _ig_routine, _tt_target, _send, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _org, _shared_group, _state, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)


async def _plan(h, targets, **kw):
    data = mp4_bytes(8_000)
    body = {"title": "x", "file_name": "c.mp4", "video_size": len(data), "targets": targets, **kw}
    r = await h.post("/api/cm/posts", json=body)
    assert r.status_code == 200, r.text
    await _send(h, r.json()["post_id"], data)
    r = await h.post(f"/api/cm/posts/{r.json()['post_id']}/submit")
    assert r.status_code == 200, r.text
    return r.json()
