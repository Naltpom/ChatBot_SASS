"""cm.chapote.fr : série jour par jour de la page Stats (GET /api/cm/overview) : gains du jour par plateforme.

Vraie base jetable.
"""
from datetime import timedelta

import pytest

from src.core.time import utcnow
from src.models.cm import STATS_EXPORT, CmAccountStat

from test_cm import _ig_routine, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)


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
