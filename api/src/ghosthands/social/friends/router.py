from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import require_app_user
from src.ghosthands.notify import service as notify
from src.ghosthands.social.friends import service as friends
from src.ghosthands.social.profiles import service as profiles
from src.models.user import User

router = APIRouter(prefix="/api/music/app/friends", tags=["ghosthands-social"])


@router.get("")
async def list_friends(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    return await friends.listing(db, user.id)


@router.put("/{handle}")
async def add_friend(handle: str, background: BackgroundTasks, user: User = Depends(require_app_user),
                     db: AsyncSession = Depends(get_db)):
    """Demande d'ami, ou acceptation si l'autre compte l'a déjà demandée."""
    me = await profiles.require(db, user)
    other = await friends.other_of(db, handle)
    before = await friends.status(db, user.id, other.user_id)
    out = await friends.request_or_accept(db, user.id, other.user_id)
    await db.commit()
    event = {("none", "outgoing"): "friend_request", ("incoming", "friends"): "friend_accept"}.get((before, out))
    if event:
        await notify.notify(db, background, other.user_id, event, {"handle": me.handle}, f"/u/{me.handle}",
                            sender_id=user.id)
    return {"status": out}


@router.delete("/{handle}")
async def remove_friend(handle: str, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """Retire un ami, refuse une demande reçue ou annule une demande envoyée."""
    other = await friends.other_of(db, handle)
    await friends.remove(db, user.id, other.user_id)
    await db.commit()
    return {"status": "none"}
