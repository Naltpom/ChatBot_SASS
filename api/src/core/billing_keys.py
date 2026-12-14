from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.bot import Bot
from src.models.user import Organization, User


def _bot_limiter_key(bot: Bot) -> str:
    """Cle de rate-limit IA (treegen/insights) ET de scope billing : par
    organisation pour un bot d'equipe, par utilisateur proprietaire pour un bot
    perso. Format : ``org:{id}`` | ``user:{owner_user_id}``."""
    return f"org:{bot.organization_id}" if bot.organization_id else f"user:{bot.owner_user_id}"


async def billing_owner_user_id(scope_key: str, db: AsyncSession) -> int | None:
    kind, _, raw = scope_key.partition(":")
    if not raw or not raw.isdigit():
        return None
    ident = int(raw)
    if kind == "user":
        return ident
    if kind == "org":
        return await db.scalar(
            select(Organization.owner_user_id).where(Organization.id == ident)
        )
    return None


async def billing_customer_for_bot(db: AsyncSession, bot: Bot) -> str | None:
    scope = _bot_limiter_key(bot)
    uid = await billing_owner_user_id(scope, db)
    if uid is None:
        return None
    return await db.scalar(
        select(User.stripe_customer_id).where(User.id == uid)
    )
