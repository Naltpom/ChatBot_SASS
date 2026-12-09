"""Journal des médias de cm gardé 24 mois en détail (cm_media_quota.compact_journal) : les lignes antérieures au jour
de Paris d'il y a 24 mois deviennent des totaux par jour (`cm_media_daily`, ajouts et retraits à part, jamais un jour
coupé en deux) puis sont supprimées, par lots ; somme de chaque tiroir conservée ; une fois par jour, et un passage
de plus ne change rien ; courbes et moyennes de l'administration identiques avant et après. Vraie base jetable."""
from datetime import datetime, time, timedelta, timezone

import pytest
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.cm_media import CmMediaDaily, CmMediaEvent, CmMediaSettings
from src.services import cm_media_admin as adm
from src.services import cm_media_quota as quota

from test_cm_admin import _client, _user, db_app  # noqa: F401  (fixture)
from test_tiktok import _org

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


def _at(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), adm.PARIS).astimezone(timezone.utc).replace(tzinfo=None)


def _event(at, size, *, owner=None, org=None, kind=None, media="video", by=None):
    return CmMediaEvent(owner_user_id=owner.id if owner else None, organization_id=org.id if org else None,
                        user_id=by.id if by else None, kind=kind or ("upload" if size > 0 else "delete"), bytes=size,
                        media_type=media, created_at=at)


async def _sums(db) -> dict:
    """Somme du journal et des totaux par tiroir."""
    out: dict = {}
    for model in (CmMediaEvent, CmMediaDaily):
        for org, owner, size in (await db.execute(select(model.organization_id, model.owner_user_id,
                                                         func.sum(model.bytes))
                                                  .group_by(model.organization_id, model.owner_user_id))).all():
            out[(org, owner)] = out.get((org, owner), 0) + int(size)
    return out


async def _daily(db) -> list[tuple]:
    rows = (await db.execute(select(CmMediaDaily))).scalars().all()
    return sorted([(r.day, r.organization_id, r.owner_user_id, r.user_id, r.media_type, r.kind, r.bytes,
                    r.events_count) for r in rows], key=_order)


def _order(r: tuple) -> tuple:
    return tuple(str(x) for x in r)


def test_cutoff_is_a_paris_midnight_24_months_back():
    first, cutoff = quota.journal_cutoff(datetime(2029, 3, 31, 22, 30))          # 1er avril à Paris
    assert first.isoformat() == "2027-04-01" and cutoff == datetime(2027, 3, 31, 22, 0)
    first, _ = quota.journal_cutoff(datetime(2028, 2, 29, 12, 0))
    assert first.isoformat() == "2026-02-28"
    first, _ = quota.journal_cutoff(datetime(2029, 5, 31, 12, 0))
    assert first.isoformat() == "2027-05-31"
    first, cutoff = quota.journal_cutoff(datetime(2029, 1, 15, 12, 0))
    assert first.isoformat() == "2027-01-15" and cutoff == datetime(2027, 1, 14, 23, 0)


async def test_old_journal_becomes_daily_totals_and_admin_curves_stay_the_same(db_app, monkeypatch):
    db = db_app
    monkeypatch.setattr(quota, "JOURNAL_BATCH", 2)                  # plusieurs lots : un jour fusionné, pas doublé
    boss = await _user(db, "boss@t.dev", superadmin=True)
    lea = await _user(db, "lea@t.dev")
    max_ = await _user(db, "max@t.dev")
    team = await _org(db, lea)
    now = utcnow()
    first, _ = quota.journal_cutoff(now)
    old, older = first - timedelta(days=3), first - timedelta(days=40)
    db.add_all([
        _event(_at(older, 12), 1000, owner=lea, by=lea),
        _event(_at(old, 10), 100, owner=lea, by=lea),
        _event(_at(old, 15), 50, owner=lea, by=lea),
        _event(_at(old, 16), -30, owner=lea),
        _event(_at(old, 17), 7, owner=lea, by=lea, media="image"),
        _event(_at(old, 18), 5, owner=lea, kind="move"),
        _event(_at(old, 19), -5, owner=lea, kind="move"),
        _event(_at(old, 20), 300, org=team, by=max_),
        _event(_at(first - timedelta(days=1), 23, 50), 11, owner=max_, by=max_),   # veille du 1er jour gardé
        _event(_at(first, 0, 10), 13, owner=max_, by=max_),                         # 1er jour gardé : détaillé
        _event(now - timedelta(hours=1), 17, owner=max_, by=max_),
    ])
    await db.commit()
    window = f"start={old - timedelta(days=1)}&end={first + timedelta(days=1)}"
    async with _client(boss) as c:
        before = [(await c.get(f"/api/cm/admin/storage/series?{window}{who}")).json()
                  for who in ("", f"&user_id={lea.id}", f"&user_id={max_.id}")]
        before += [(await c.get("/api/cm/admin/storage/series")).json(),
                   (await c.get(f"/api/cm/admin/storage/monthly?months={adm.MONTHLY_MAX}")).json()]
    sums = await _sums(db)

    assert await quota.compact_journal(db, now) == 9
    assert await _sums(db) == sums
    left = sorted((await db.execute(select(CmMediaEvent.bytes))).scalars())
    assert left == [13, 17]
    d1 = first - timedelta(days=1)
    assert await _daily(db) == sorted([
        (older, None, lea.id, lea.id, "video", "upload", 1000, 1),
        (old, None, lea.id, None, "video", "delete", -30, 1),
        (old, None, lea.id, None, "video", "move", -5, 1),
        (old, None, lea.id, None, "video", "move", 5, 1),
        (old, None, lea.id, lea.id, "image", "upload", 7, 1),
        (old, None, lea.id, lea.id, "video", "upload", 150, 2),
        (old, team.id, None, max_.id, "video", "upload", 300, 1),
        (d1, None, max_.id, max_.id, "video", "upload", 11, 1),
    ], key=_order)
    assert (await db.get(CmMediaSettings, 1, populate_existing=True)).journal_compacted_at == now

    # Une fois par jour ; le lendemain, seul le jour sorti des 24 mois est résumé ; ensuite, plus rien ne bouge.
    assert await quota.compact_journal(db, now + timedelta(hours=3)) == 0
    assert await quota.compact_journal(db, now + timedelta(days=1, minutes=1)) == 1
    assert (first, None, max_.id, max_.id, "video", "upload", 13, 1) in await _daily(db)
    snapshot = await _daily(db)
    assert await quota.compact_journal(db, now + timedelta(days=2, minutes=2)) == 0
    assert await _daily(db) == snapshot and await _sums(db) == sums

    async with _client(boss) as c:
        after = [(await c.get(f"/api/cm/admin/storage/series?{window}{who}")).json()
                 for who in ("", f"&user_id={lea.id}", f"&user_id={max_.id}")]
        after += [(await c.get("/api/cm/admin/storage/series")).json(),
                  (await c.get(f"/api/cm/admin/storage/monthly?months={adm.MONTHLY_MAX}")).json()]
    assert after == before
    lea_days = {x["day"]: x for x in after[1]["days"]}
    assert (lea_days[old.isoformat()]["added_bytes"], lea_days[old.isoformat()]["removed_bytes"]) == (462, 35)
    assert after[1]["start_total_bytes"] == 1000


async def test_new_old_lines_merge_into_existing_daily_totals(db_app):
    db = db_app
    lea = await _user(db, "lea@t.dev")
    now = utcnow()
    first, _ = quota.journal_cutoff(now)
    old = first - timedelta(days=2)
    db.add(_event(_at(old, 9), 40, owner=lea, by=lea))
    await db.commit()
    assert await quota.compact_journal(db, now) == 1
    # Ligne ancienne arrivée après coup (journal remis d'une sauvegarde, par exemple) : ajoutée au même total.
    db.add_all([_event(_at(old, 21), 2, owner=lea, by=lea), _event(_at(old, 22), -8, owner=lea)])
    await db.commit()
    assert await quota.compact_journal(db, now + timedelta(days=1, minutes=1)) == 2
    assert sorted((r[5], r[6], r[7]) for r in await _daily(db)) == [("delete", -8, 1), ("upload", 42, 2)]
    assert await _sums(db) == {(None, lea.id): 34}
