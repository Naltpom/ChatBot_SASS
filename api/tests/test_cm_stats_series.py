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
