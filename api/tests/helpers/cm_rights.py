from helpers.cm import _send, _tt_target, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _org, _state, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)


async def _shared(c, owner, guest, group_id, role):
    """Le propriétaire partage le groupe, l'invité accepte : rend l'org du groupe."""
    r = await c.as_(owner).post(f"/api/cm/groups/{group_id}/shares", json={"email": guest.email, "role": role})
    assert r.status_code == 200, r.text
    inv = next(i for i in (await c.as_(guest).get("/api/cm/invitations")).json() if i["group_id"] == group_id)
    r = await c.as_(guest).post(f"/api/cm/invitations/{inv['id']}/accept")
    assert r.status_code == 200, r.text
    return r.json()["org_id"]
