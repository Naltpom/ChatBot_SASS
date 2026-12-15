import secrets
from src.models.cm_mobile import CmMobileDevice
from helpers.cm import _ig_routine, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _shared_group, _user  # noqa: F401


async def _device(db, user, token):
    d = CmMobileDevice(user_id=user.id, token_hash=secrets.token_hex(32), push_token=token)
    db.add(d)
    await db.flush()
    return d
