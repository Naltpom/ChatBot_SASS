"""Code de parrainage = @pseudo du parrain. L'invité le saisit dans les `NEW_ACCOUNT_DAYS` jours qui suivent la
création de son compte ; la récompense part à sa première journée de pratique comptée pour la série."""
from datetime import timedelta
from typing import Optional

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.notify import service as notify
from src.ghosthands.referral.models import GhReferral
from src.ghosthands.social.profiles import service as profiles
from src.ghosthands.social.common import blocked_ids
from src.ghosthands.social.models import GhProfile
from src.models.music import MusicProGift
from src.models.user import User

REWARD = timedelta(days=30)
NEW_ACCOUNT_DAYS = 30
MAX_REWARDS_PER_YEAR = 12


async def gift_month(db: AsyncSession, user_id: int) -> None:
    """Ajoute un mois de Joueur offert : prolonge un cadeau en cours (Créateur reste Créateur), sans toucher à un
    cadeau sans fin."""
    now = utcnow()
    gift = await db.get(MusicProGift, user_id)
    if gift is None:
        db.add(MusicProGift(user_id=user_id, plan="player", ends_at=now + REWARD))
    elif gift.ends_at is not None:
        if gift.ends_at <= now:
            gift.plan = "player"
        gift.ends_at = max(gift.ends_at, now) + REWARD


async def state(db: AsyncSession, user: User) -> dict:
    me = await profiles.get(db, user.id)
    mine = await db.get(GhReferral, user.id)
    by = await profiles.get(db, mine.referrer_id) if mine else None
    invited, rewarded = (await db.execute(select(func.count(), func.count(GhReferral.rewarded_at))
                                          .where(GhReferral.referrer_id == user.id))).one()
    can = mine is None and user.created_at >= utcnow() - timedelta(days=NEW_ACCOUNT_DAYS)
    return {"code": me.handle if me else None, "invited": int(invited), "rewarded": int(rewarded),
            "referred_by": by.handle if by else None, "can_redeem": can, "reward_days": REWARD.days}


async def redeem(db: AsyncSession, user: User, code: str) -> None:
    if await db.get(GhReferral, user.id) is not None:
        raise HTTPException(409, "already_referred")
    if user.created_at < utcnow() - timedelta(days=NEW_ACCOUNT_DAYS):
        raise HTTPException(403, "account_too_old")
    referrer: Optional[GhProfile] = (await db.execute(select(GhProfile).where(
        GhProfile.handle == profiles.clean_handle(code), GhProfile.hidden_at.is_(None)))).scalar_one_or_none()
    if referrer is None or referrer.user_id in await blocked_ids(db, user.id):
        raise HTTPException(404, "unknown_code")
    if referrer.user_id == user.id:
        raise HTTPException(400, "own_code")
    db.add(GhReferral(invitee_id=user.id, referrer_id=referrer.user_id))
    await db.commit()


async def after_practice(db: AsyncSession, background: Optional[BackgroundTasks], invitee_id: int) -> None:
    """Appelé quand une journée de l'invité atteint le seuil de la série. Le parrain n'est récompensé que dans la
    limite de MAX_REWARDS_PER_YEAR ; l'invité l'est toujours."""
    ref = (await db.execute(select(GhReferral).where(GhReferral.invitee_id == invitee_id, GhReferral.rewarded_at.is_(None))
                            .with_for_update())).scalar_one_or_none()
    if ref is None:
        return
    now = utcnow()
    ref.rewarded_at = now
    await gift_month(db, invitee_id)
    year = await db.scalar(select(func.count()).where(GhReferral.referrer_id == ref.referrer_id,
                                                      GhReferral.rewarded_at > now - timedelta(days=365),
                                                      GhReferral.invitee_id != invitee_id))
    paid = (year or 0) < MAX_REWARDS_PER_YEAR
    if paid:
        await gift_month(db, ref.referrer_id)
    await db.commit()
    invitee = await profiles.get(db, invitee_id)
    if paid:
        await notify.notify(db, background, ref.referrer_id, "referral", {"handle": invitee.handle if invitee else ""}, "/me")
    await notify.notify(db, background, invitee_id, "referral_welcome", {}, "/me")
