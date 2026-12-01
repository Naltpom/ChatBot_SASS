"""Comportements discutables gardés tels quels pendant la refacto « registre des plateformes », corrigés ensuite.

Un test (au moins) par point ; chacun échouait avant son correctif :
1. stats-500 : GET /stats avec un compte Threads ou une Page Facebook (KeyError -> 500).
2. ig-dm-409 : message privé Instagram avec un jeton expiré (ReconnectRequired -> 500 au lieu de 409).
3. discussion-threads-fb : _own_ids / options de brouillon de l'assistant pour Threads et Facebook.
4. ig-routine-commit : la ligne d'attente d'un compte Instagram « routine » n'était pas commitée.
5. ig-meta-callbacks : rappels Meta d'Instagram (403 sur signature invalide, publications à venir annulées).
6. i18n-private-reply : traductions anglaises des refus de réponse privée.
"""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.cm import CmAccountStat, CmVideo
from src.services import platforms

from test_cm import cmenv  # noqa: F401  (fixture)
from test_cm_meta import _page, _threads_acc, metaenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user
from test_tiktok import _account as _tt_account

KNOWN_METRICS = {"followers", "views", "likes", "comments", "shares", "saves"}


# --------------------------------------------------------------------------
# 1. stats-500
# --------------------------------------------------------------------------

def test_every_platform_declares_stats_metrics():
    """Chaque plateforme déclare ses métriques : la prochaine ne refera pas le 500 de GET /stats."""
    for a in platforms.ALL:
        assert a.stats_metrics, a.name
        assert set(a.stats_metrics) <= KNOWN_METRICS, a.name
        assert a.stats_metrics[:2] == ("followers", "views"), a.name


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_stats_with_threads_and_facebook_accounts(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    tt = await _tt_account(pg_session, owner=u)
    th = await _threads_acc(pg_session, u)
    page = await _page(pg_session, u)
    now = utcnow()
    pg_session.add(CmVideo(platform="tiktok", account_id=tt.id, external_id="t1", published_at=now - timedelta(days=1),
                           views=100, likes=10, comments=1, shares=1))
    pg_session.add(CmVideo(platform="threads", account_id=th.id, external_id="th1",
                           published_at=now - timedelta(days=2), views=50, likes=5, comments=2, shares=3))
    pg_session.add(CmVideo(platform="facebook", account_id=page.id, external_id="fb1",
                           published_at=now - timedelta(days=3), views=70, likes=7, comments=1))
    for p, aid, followers in (("tiktok", tt.id, 1000), ("threads", th.id, 200), ("facebook", page.id, 300)):
        pg_session.add(CmAccountStat(platform=p, account_id=aid, day=now.date(), followers=followers))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.get("/api/cm/stats?days=30")
        assert r.status_code == 200, r.text
        st = r.json()
        assert [p["platform"] for p in st["platforms"]] == ["tiktok", "threads", "facebook"]
        by = {p["platform"]: p for p in st["platforms"]}
        assert by["threads"]["metrics"] == ["followers", "views", "likes", "comments", "shares"]
        assert by["facebook"]["metrics"] == ["followers", "views", "likes", "comments"]
        assert "saves" not in by["threads"]["metrics"] and "saves" not in by["facebook"]["metrics"]
        assert "shares" not in by["facebook"]["metrics"]
        assert set(st["metrics"]) == {"tiktok", "youtube", "instagram", "threads", "facebook"}
        assert by["threads"]["views"] == 50 and by["facebook"]["views"] == 70
        assert st["totals"]["views"] == 220 and st["totals"]["followers"] == 1500
        fb_row = next(r for r in st["accounts"] if r["platform"] == "facebook")
        assert fb_row["followers"] == 300

        g = (await h.post("/api/cm/groups", json={"name": "FB", "accounts": [
            {"platform": "facebook", "account_id": page.id}]})).json()
        r = await h.get(f"/api/cm/stats?days=30&group_id={g['id']}")
        assert r.status_code == 200, r.text
        assert [p["platform"] for p in r.json()["platforms"]] == ["facebook"]
