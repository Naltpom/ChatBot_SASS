from helpers.cm import _send, _tt_target, cmenv, meta  # noqa: F401  (fixtures)
from helpers.cm_meta import PAGE_A, metaenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _org, _state, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)
from helpers.youtube import google  # noqa: F401  (fixture)


async def _group(c, owner, name, *accounts, **extra):
    r = await c.as_(owner).post("/api/cm/groups", json={"name": name, "accounts": [
        {"platform": "tiktok", "account_id": a.id} for a in accounts], **extra})
    assert r.status_code == 200, r.text
    return r.json()


async def _share(c, owner, guest, group_id, role):
    """Partage accepté ; rend l'identifiant du tiroir du propriétaire vu par l'invité (-N)."""
    r = await c.as_(owner).post(f"/api/cm/groups/{group_id}/shares", json={"email": guest.email, "role": role})
    assert r.status_code == 200, r.text
    inv = next(i for i in (await c.as_(guest).get("/api/cm/invitations")).json() if i["group_id"] == group_id)
    r = await c.as_(guest).post(f"/api/cm/invitations/{inv['id']}/accept")
    assert r.status_code == 200, r.text
    return r.json()["org_id"]
