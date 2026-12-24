"""cm.chapote.fr : données des widgets de l'app (GET /api/cm/widgets) : comptes choisis, prochaines publications,
commentaires à traiter, dernière vidéo comparée aux précédentes au même âge. Vraie base jetable."""
from datetime import timedelta

import pytest

from src.core.time import utcnow
from src.models.cm import CmAccountStat, CmComment, CmPost, CmTarget, CmVideo, CmVideoSnapshot
from src.cm.apps.content.widgets import service

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)


def test_parse_keys_keeps_valid_pairs_only():
    assert service.parse_keys("tiktok:3, instagram:9,bad,youtube:x,:4") == {("tiktok", 3), ("instagram", 9)}
    assert service.parse_keys("") is None and service.parse_keys(None) is None


def test_usual_value_and_verdict():
    assert service.usual_value([100, 200]) is None
    assert service.usual_value([100, 300, 200, 10_000]) == 250
    assert [service.verdict(r) for r in (2.0, 1.2, 1.0, 0.8, 0.5, None)] == ["better", "better", "usual", "worse", "worse", None]


async def _video(db, acc, ext, published, views, likes=None, snapshots=()):
    v = CmVideo(platform="tiktok", account_id=acc.id, external_id=ext, title=ext, published_at=published,
                views=views, likes=likes, stats_updated_at=utcnow())
    db.add(v)
    await db.flush()
    for hours, n in snapshots:
        db.add(CmVideoSnapshot(video_id=v.id, at=published + timedelta(hours=hours), views=n, likes=n // 10))
    return v


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_widgets_data(pg_session, cmenv, tiktok):
    db = pg_session
    me = await _user(db, "widgets@t.dev")
    acc = await _account(db, owner=me, open_id="wg1")
    other = await _account(db, owner=me, open_id="wg2")
    now = utcnow()
    today = now.date()
    db.add_all([CmAccountStat(platform="tiktok", account_id=acc.id, day=today - timedelta(days=1), followers=90, views=1000, likes=50),
                CmAccountStat(platform="tiktok", account_id=acc.id, day=today, followers=100, views=1500, likes=60),
                CmAccountStat(platform="tiktok", account_id=other.id, day=today, followers=5)])
    for i, views_24h in enumerate((100, 200, 300, 10_000)):
        await _video(db, acc, f"old{i}", now - timedelta(days=10 + i), views_24h * 3,
                     snapshots=((12, views_24h // 2), (24, views_24h), (48, views_24h * 2)))
    await _video(db, acc, "last", now - timedelta(hours=24, minutes=20), 500, likes=40)

    post = CmPost(owner_user_id=me.id, title="Demain", video_size=1, status="READY")
    db.add(post)
    await db.flush()
    db.add_all([CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, scheduled_at=now + timedelta(hours=3),
                         options={}, status="SCHEDULED"),
                CmTarget(post_id=post.id, platform="tiktok", account_id=other.id, scheduled_at=now + timedelta(hours=2),
                         options={}, status="SCHEDULED"),
                CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, scheduled_at=now - timedelta(days=1),
                         options={}, status="PUBLISHED")])
    db.add_all([CmComment(owner_user_id=me.id, platform="tiktok", account_id=acc.id, external_id=f"c{i}", author="ana",
                          text="Super" * (i + 1), status=status, published_at=now - timedelta(minutes=i))
                for i, status in enumerate(("new", "new", "replied"))])
    await db.commit()

    async with Client(db) as c:
        mine = (await c.as_(me).get(f"/api/cm/widgets?accounts=tiktok:{acc.id},tiktok:999999")).json()
        everything = (await c.as_(me).get("/api/cm/widgets")).json()
        stranger = await _user(db, "widgets-other@t.dev")
        await db.commit()
        nothing = (await c.as_(stranger).get(f"/api/cm/widgets?accounts=tiktok:{acc.id}")).json()

    assert [a["key"] for a in mine["accounts"]] == [f"tiktok:{acc.id}"]
    assert mine["totals"]["followers"] == 100 and mine["totals"]["followers_delta"] == 10
    assert mine["totals"]["views_delta"] == 500
    assert mine["totals"]["likes"] == 60 and mine["totals"]["likes_delta"] == 10
    assert [u["account_id"] for u in mine["upcoming"]] == [acc.id] and mine["upcoming_count"] == 1
    assert mine["upcoming"][0]["title"] == "Demain"
    assert mine["comments"]["unread"] == 2 and mine["comments"]["latest"][0]["text"] == "Super"
    last = mine["last_video"]
    assert last["title"] == "last"
    # À 24 h : 100, 200, 300 et 10 000 vues, médiane 250 ; la dernière en a 500, deux fois plus que d'habitude.
    assert last["compare"]["hours"] == 24 and last["compare"]["views_usual"] == 250
    assert last["compare"]["views_ratio"] == 2 and last["compare"]["views_verdict"] == "better"
    assert last["compare"]["sample"] == 4

    assert everything["totals"]["followers"] == 105 and everything["upcoming_count"] == 2
    assert everything["upcoming"][0]["account_id"] == other.id
    assert nothing["accounts"] == [] and nothing["last_video"] is None and nothing["comments"]["unread"] == 0
