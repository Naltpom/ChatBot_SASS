"""cm.chapote.fr : série jour par jour de la page Stats (GET /api/cm/overview) : gains du jour par plateforme.

Vraie base jetable.
"""
from datetime import timedelta

import pytest

from src.core.time import utcnow
from src.models.cm import STATS_EXPORT, CmAccountStat

from helpers.cm import _ig_routine, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_series_gains_per_day_and_platform(pg_session, cmenv, tiktok):
    me = await _user(pg_session, "serie@t.dev")
    tt = await _account(pg_session, owner=me, open_id="se1")
    ig = await _ig_routine(pg_session, owner=me, username="serie.ig")
    today = utcnow().date()
    # TikTok : 4 jours, un jour sans relevé (report), une vidéo supprimée (vues en baisse), un désabonnement.
    for d, views, followers in ((3, 100, 10), (2, 150, 12), (0, 140, 11)):
        pg_session.add(CmAccountStat(platform="tiktok", account_id=tt.id, day=today - timedelta(days=d),
                                     views=views, followers=followers))
    # Instagram : ajouté hier avec tout son historique (1 M de vues), puis +500.
    for d, views in ((1, 1_000_000), (0, 1_000_500)):
        pg_session.add(CmAccountStat(platform="instagram", account_id=ig.id, day=today - timedelta(days=d),
                                     views=views, followers=300))
    # TikTok sans statistiques de l'API : chiffres d'un export, puis repris tels quels par le relevé en échec du jour.
    ex = await _account(pg_session, owner=me, open_id="se2")
    pg_session.add(CmAccountStat(platform="tiktok", account_id=ex.id, day=today - timedelta(days=2), views=700,
                                 source=STATS_EXPORT))
    pg_session.add(CmAccountStat(platform="tiktok", account_id=ex.id, day=today - timedelta(days=1), views=1000,
                                 source=STATS_EXPORT))
    pg_session.add(CmAccountStat(platform="tiktok", account_id=ex.id, day=today, views=1000, source=STATS_EXPORT,
                                 error="Statistiques TikTok pas encore autorisées"))
    await pg_session.commit()
    async with Client(pg_session) as c:
        ov = (await c.as_(me).get("/api/cm/overview?days=7")).json()
    by_day = {pt["day"]: pt for pt in ov["series"]}
    day = lambda n: by_day[(today - timedelta(days=n)).isoformat()]  # noqa: E731

    assert day(3)["views_gained"] is None                       # 1er relevé : pas de veille
    assert day(2)["by_platform"]["tiktok"]["views_gained"] == 50                # le compte exporté apparaît : non compté
    assert day(2)["by_platform"]["tiktok"]["followers_gained"] == 2
    # Jour sans relevé (1er compte) : inconnu, pas zéro ; le compte exporté gagne 300.
    assert day(1)["by_platform"]["tiktok"]["views_gained"] == 300
    # Instagram apparaît : son million de vues n'est pas un gain du jour.
    assert day(1)["by_platform"]["instagram"]["views_gained"] is None
    assert day(1)["views_gained"] == 300
    today_pt = day(0)
    # 1er compte : 150 → 140 sur 2 jours, jamais négatif ; compte exporté : chiffres repris, pas un relevé.
    assert today_pt["by_platform"]["tiktok"]["views_gained"] == 0
    assert today_pt["by_platform"]["tiktok"]["followers_gained"] == -1     # désabonnement : négatif
    assert today_pt["by_platform"]["instagram"]["views_gained"] == 500
    assert today_pt["views_gained"] == 500 and today_pt["views"] == 1_001_640   # cumul inchangé
    # Total de la période : somme des gains du jour (et non dernier total moins premier).
    assert ov["totals"]["views_gained"] == 850 and ov["totals"]["followers_gained"] == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_series_export_days_fill_failed_and_carried_readings(pg_session, cmenv, tiktok):
    """Relevés de l'API en échec (J-3, J-2) remplis ensuite par un export TikTok Studio : les vues du jour de
    l'export, pas un trou suivi d'un pic. Jour après l'export (J0) : chiffre de l'export repris par le relevé,
    inconnu (pas zéro). Jours d'avant la création du compte (tout à zéro dans l'export) : rien."""
    from src.models.cm import CmExportDay
    me = await _user(pg_session, "serie-export@t.dev")
    tt = await _account(pg_session, owner=me, open_id="se3")
    today = utcnow().date()
    daily = {6: 0, 5: 100, 4: 200, 3: 1500, 2: 1700, 1: 600}         # vues DU JOUR de l'export (J-6 : avant le compte)
    cumul = 0
    for n in sorted(daily, reverse=True):
        d = today - timedelta(days=n)
        pg_session.add(CmExportDay(platform="tiktok", account_id=tt.id, day=d, views=daily[n],
                                   followers_gained=1 if daily[n] else 0, followers=(10 - n) if daily[n] else None))
        if daily[n]:
            cumul += daily[n]
            # J-3 et J-2 : relevé de l'API en échec, chiffres de l'export posés ensuite (erreur restée).
            pg_session.add(CmAccountStat(platform="tiktok", account_id=tt.id, day=d, views=cumul, followers=10 - n,
                                         source=STATS_EXPORT, error="échec" if n in (3, 2) else None))
    # Aujourd'hui : le relevé n'a que les abonnés (+2), les vues de l'export sont reprises telles quelles.
    pg_session.add(CmAccountStat(platform="tiktok", account_id=tt.id, day=today, views=cumul, followers=11,
                                 source=STATS_EXPORT))
    await pg_session.commit()
    async with Client(pg_session) as c:
        ov = (await c.as_(me).get("/api/cm/overview?days=7")).json()
    by_day = {pt["day"]: pt for pt in ov["series"]}
    tk = lambda n: by_day[(today - timedelta(days=n)).isoformat()]["by_platform"].get("tiktok")  # noqa: E731

    assert tk(6) is None                                           # avant le compte : pas de zéro inventé
    assert [tk(n)["views_gained"] for n in (5, 4, 3, 2, 1)] == [100, 200, 1500, 1700, 600]
    assert tk(3)["views"] == 1800 and tk(2)["views"] == 3500       # cumul suivi même les jours en échec
    assert tk(0)["views_gained"] is None                           # vues reprises : inconnu, pas 0
    assert tk(0)["followers_gained"] == 2                          # abonnés relevés par l'API


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_series_and_funnel_with_unfinished_export_days(pg_session, cmenv, tiktok):
    """Export TikTok Studio dont l'écart d'abonnés est daté de la veille, à zéro le dernier jour rempli (J-2), puis
    une ligne sans vues ni abonnés (J-1) : les gains viennent des totaux relevés."""
    from src.models.cm import CmExportDay
    me = await _user(pg_session, "serie-incomplet@t.dev")
    tt = await _account(pg_session, owner=me, open_id="se5")
    today = utcnow().date()
    totals = {8: 80, 7: 90, 6: 100, 5: 110, 4: 130, 3: 160, 2: 200, 1: 250, 0: 270}
    for n, followers in totals.items():
        d = today - timedelta(days=n)
        pg_session.add(CmAccountStat(platform="tiktok", account_id=tt.id, day=d, followers=followers,
                                     views=10_000 - 1000 * n))
        if n >= 2:
            pg_session.add(CmExportDay(platform="tiktok", account_id=tt.id, day=d, views=500, profile_views=5,
                                       followers=followers, followers_gained=totals[n - 1] - followers if n > 2 else 0))
    pg_session.add(CmExportDay(platform="tiktok", account_id=tt.id, day=today - timedelta(days=1), new_viewers=0,
                               returning_viewers=0))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(me)
        ov = (await h.get("/api/cm/overview?days=7")).json()
        f = (await h.get("/api/cm/stats/funnel?days=7")).json()
    by_day = {pt["day"]: pt for pt in ov["series"]}
    day = lambda n: by_day[(today - timedelta(days=n)).isoformat()]  # noqa: E731

    assert [day(n)["followers_gained"] for n in (6, 5, 4, 3, 2, 1, 0)] == [10, 10, 20, 30, 40, 50, 20]
    assert [day(n)["views_gained"] for n in (3, 2, 1, 0)] == [500, 500, 1000, 1000]
    assert ov["totals"]["followers_gained"] == 180
    assert [pt["followers_gained"] for pt in f["series"]] == [10, 10, 20, 30, 40]     # J-6 à J-2
    assert f["totals"]["followers_gained"] == 110


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_series_export_gains_stay_unknown_without_a_previous_total(pg_session, cmenv, tiktok):
    """Premier jour d'un export : gain inconnu, pas compté deux fois. Relevé en échec (total repris) un jour d'export
    sans abonnés : inconnu, pas zéro. Premières vues de l'API après celles de l'export : pas la même base."""
    from src.models.cm import CmExportDay
    me = await _user(pg_session, "serie-debut@t.dev")
    tt = await _account(pg_session, owner=me, open_id="se6")
    today = utcnow().date()
    at = lambda n: today - timedelta(days=n)  # noqa: E731
    for n, followers, gained, views in ((4, 100, 10, 1000), (3, 110, 20, 2000), (2, 130, 0, 3000)):
        pg_session.add(CmExportDay(platform="tiktok", account_id=tt.id, day=at(n), views=1000, followers=followers,
                                   followers_gained=gained))
        pg_session.add(CmAccountStat(platform="tiktok", account_id=tt.id, day=at(n), views=views, followers=followers,
                                     source=STATS_EXPORT))
    for n in (1, 0):
        pg_session.add(CmExportDay(platform="tiktok", account_id=tt.id, day=at(n), new_viewers=0))
    pg_session.add(CmAccountStat(platform="tiktok", account_id=tt.id, day=at(1), views=3000, followers=130,
                                 source=STATS_EXPORT, error="échec"))
    pg_session.add(CmAccountStat(platform="tiktok", account_id=tt.id, day=today, views=900_000, followers=130,
                                 source=STATS_EXPORT))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(me)
        ov = (await h.get("/api/cm/overview?days=7")).json()
        f = (await h.get("/api/cm/stats/funnel?days=7")).json()
    by_day = {pt["day"]: pt for pt in ov["series"]}
    assert [by_day[at(n).isoformat()]["followers_gained"] for n in (4, 3, 2, 1)] == [None, 10, 20, None]
    assert ov["totals"]["followers_gained"] == 30 and f["totals"]["followers_gained"] == 30
    assert by_day[today.isoformat()]["views_gained"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_series_published_videos_per_day(pg_session, cmenv, tiktok):
    """Vidéos publiées : par jour et par plateforme (zéro les jours sans vidéo), cumul depuis le début de la série ;
    une vidéo d'avant la période ne compte pas, une plateforme sans vidéo n'a pas de ligne."""
    from datetime import datetime, time
    from src.models.cm import CmVideo
    me = await _user(pg_session, "serie-videos@t.dev")
    tt = await _account(pg_session, owner=me, open_id="se4")
    await _ig_routine(pg_session, owner=me, username="serie.videos")
    today = utcnow().date()
    at = lambda n, h=12: datetime.combine(today - timedelta(days=n), time(h))  # noqa: E731
    for k, when in enumerate((at(30), at(3), at(3, 20), at(1), at(0, 1))):
        pg_session.add(CmVideo(platform="tiktok", account_id=tt.id, external_id=f"v{k}", published_at=when))
    await pg_session.commit()
    async with Client(pg_session) as c:
        ov = (await c.as_(me).get("/api/cm/overview?days=7")).json()
    by_day = {pt["day"]: pt for pt in ov["series"]}
    tk = lambda n: by_day[(today - timedelta(days=n)).isoformat()]["by_platform"]["tiktok"]  # noqa: E731

    assert [tk(n)["posts_gained"] for n in (4, 3, 2, 1, 0)] == [0, 2, 0, 1, 1]
    assert [tk(n)["posts"] for n in (4, 3, 2, 1, 0)] == [0, 2, 2, 3, 4]
    assert by_day[today.isoformat()]["posts_gained"] == 1
    assert "posts_gained" not in by_day[today.isoformat()]["by_platform"].get("instagram", {})
