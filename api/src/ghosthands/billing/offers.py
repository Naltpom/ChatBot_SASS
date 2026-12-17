"""Remises personnelles de l'app Ghost Hands : une offre de 48 h quand un abonné baisse de niveau (Créateur → Joueur,
ou fin d'abonnement), et une montée Joueur → Créateur après 30 jours de Joueur. Une seule offre à la fois, 90 jours
entre la fin d'une offre (ou de sa remise) et la suivante, une offre de reconquête au plus par an : l'échéance
affichée est réelle et l'offre ne revient pas aussitôt après."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.music import OFFER_KINDS, MusicAppOffer, MusicAppPurchase

WINDOW = timedelta(hours=48)
COOLDOWN = timedelta(days=90)
RETENTION_EVERY = timedelta(days=365)
UPGRADE_AFTER = timedelta(days=30)
DISCOUNT = {False: timedelta(days=92), True: timedelta(days=365)}  # remise de 3 mois sur le mensuel, d'un an sur l'annuel
LEVEL = {None: 0, "player": 1, "creator": 2}
PAID_STATES = ("SUBSCRIPTION_STATE_ACTIVE", "SUBSCRIPTION_STATE_IN_GRACE_PERIOD", "SUBSCRIPTION_STATE_CANCELED")


def _free_from(o: MusicAppOffer) -> datetime:
    return (o.discount_ends_at or o.ends_at) + COOLDOWN


def may_offer(history: list[MusicAppOffer], kind: str, now: datetime) -> bool:
    for o in history:
        if _free_from(o) > now:
            return False
        if kind != "upgrade" and o.kind != "upgrade" and o.created_at + RETENTION_EVERY > now:
            return False
    return True


def is_active(o: MusicAppOffer, now: datetime) -> bool:
    return o.accepted_at is None and o.ends_at > now


async def _history(db: AsyncSession, user_id: int) -> list[MusicAppOffer]:
    return list((await db.execute(select(MusicAppOffer).where(MusicAppOffer.user_id == user_id)
                                  .order_by(MusicAppOffer.created_at.desc()))).scalars())


async def current(db: AsyncSession, user_id: int) -> Optional[MusicAppOffer]:
    now = utcnow()
    return next((o for o in await _history(db, user_id) if is_active(o, now)), None)


async def create(db: AsyncSession, user_id: int, kind: str, tier: str) -> Optional[MusicAppOffer]:
    now = utcnow()
    if not may_offer(await _history(db, user_id), kind, now):
        return None
    offer = MusicAppOffer(user_id=user_id, kind=kind, tier=tier, created_at=now, ends_at=now + WINDOW)
    db.add(offer)
    await db.flush()
    return offer


def out(o: Optional[MusicAppOffer]) -> Optional[dict]:
    if o is None:
        return None
    return {"kind": o.kind, "tier": o.tier, "ends_at": o.ends_at.isoformat() + "Z", "dismissed": o.dismissed_at is not None}


def level_of(product_id: Optional[str], player: bool) -> Optional[str]:
    return None if not product_id else "player" if player else "creator"


def drop(before: Optional[str], after: Optional[str]) -> Optional[tuple[str, str]]:
    """(kind, tier) de l'offre qu'appelle une baisse de niveau, ou None."""
    if LEVEL[after] >= LEVEL[before]:
        return None
    return ("downgrade", "creator") if before == "creator" and after == "player" else ("winback", before)


async def accept(db: AsyncSession, user_id: int, offer_id: Optional[str], yearly: bool) -> None:
    """Achat fait avec l'offre de la boutique qui porte le nom de l'offre en cours : la remise court à partir de là."""
    if offer_id not in OFFER_KINDS:
        return
    o = await current(db, user_id)
    if o is not None and o.kind == offer_id:
        o.accepted_at = utcnow()
        o.discount_ends_at = o.accepted_at + DISCOUNT[yearly]


async def maybe_upgrade(db: AsyncSession, user_id: int, plan: Optional[str], source: Optional[str]) -> None:
    if plan != "player" or source not in ("google", "apple"):
        return
    first = await db.scalar(select(MusicAppPurchase.created_at).where(MusicAppPurchase.user_id == user_id)
                            .order_by(MusicAppPurchase.created_at).limit(1))
    if first is not None and first + UPGRADE_AFTER <= utcnow():
        await create(db, user_id, "upgrade", "creator")
