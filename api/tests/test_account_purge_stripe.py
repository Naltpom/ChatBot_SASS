"""Abonnements Stripe d'un compte purgé (services/account_purge.py) : un abonnement à résiliation programmée vit chez
Stripe jusqu'à la fin de sa période, après la purge. Ses événements ne recréent aucune ligne vers le compte disparu et
ne font pas réessayer Stripe. DB réelle."""
import pytest
from sqlalchemy import delete, func, select

from src.core.time import utcnow
from src.models.billing import BillingSubscription, BillingWebhookEvent
from src.models.music import MusicSubscription
from src.models.user import User
from src.routers import music as music_router
from src.services import stripe_webhook_service as wh


async def _purged_user_id(db) -> int:
    user = User(email="parti@test.dev", hashed_password="x", name="Parti")
    db.add(user)
    await db.flush()
    db.add(BillingSubscription(user_id=user.id, stripe_subscription_id="sub_gone", grouping="total",
                               scope_kind="user_all", status="active", cancel_at_period_end=True))
    await db.commit()
    user_id = user.id
    await db.execute(delete(BillingSubscription).where(BillingSubscription.user_id == user_id))
    await db.execute(delete(User).where(User.id == user_id))
    await db.commit()
    return user_id


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("etype,status", [("customer.subscription.updated", "active"),
                                          ("customer.subscription.deleted", "canceled")])
async def test_stripe_events_of_a_purged_account_are_ignored(pg_session, etype, status):
    db = pg_session
    user_id = await _purged_user_id(db)
    ev = {"id": "evt_gone", "type": etype, "created": 2000, "data": {"object": {
        "id": "sub_gone", "status": status, "cancel_at_period_end": True, "metadata": {"user_id": str(user_id)},
        "items": {"data": []}}}}
    assert await wh.process_webhook_event(db, ev) == {"received": True, "ignored": "account_deleted"}
    assert (await db.scalar(select(func.count()).select_from(BillingSubscription))) == 0
    assert (await db.scalar(select(func.count()).select_from(BillingWebhookEvent))) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_music_subscription_detached_from_a_purged_account_follows_stripe(pg_session, monkeypatch):
    db = pg_session
    monkeypatch.setattr(music_router.settings, "MOCK_BILLING", True)
    sub = MusicSubscription(user_id=None, email="parti@test.dev", stripe_subscription_id="sub_music_gone",
                            status="active", cancel_at_period_end=True, weekly_cents=199, consent_at=utcnow())
    db.add(sub)
    await db.commit()
    await music_router._sync_subscription(db, {"id": "sub_music_gone", "status": "canceled",
                                               "metadata": {"music_sub": str(sub.id)}})
    rows = (await db.execute(select(MusicSubscription).execution_options(populate_existing=True))).scalars().all()
    assert [(r.id, r.user_id, r.status) for r in rows] == [(sub.id, None, "canceled")]
