"""Forfait Créateur offert sans date de fin, retirable dans l'admin."""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.models.music import MusicAppDevice, MusicProGift
from src.models.user import User


async def offer_creator(db: AsyncSession, user_id: int) -> None:
    free = {"plan": "creator", "ends_at": None}
    await db.execute(insert(MusicProGift).values(user_id=user_id, **free)
                     .on_conflict_do_update(index_elements=[MusicProGift.user_id], set_=free))


async def welcome_to_app(db: AsyncSession, user: User) -> None:
    """À appeler avant d'enregistrer l'appareil : offert à la première connexion seulement, pour qu'un forfait retiré par
    un admin ne revienne pas à la suivante."""
    if not settings.GH_CREATOR_FOR_ALL or (user.email or "").lower() in settings.GH_CREATOR_EXCEPT:
        return
    if await db.scalar(select(MusicAppDevice.id).where(MusicAppDevice.user_id == user.id).limit(1)) is None:
        await offer_creator(db, user.id)
