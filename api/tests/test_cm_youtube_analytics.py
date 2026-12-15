"""cm.chapote.fr : analytics YouTube d'une vidéo de nos chaînes (GET /api/cm/videos/{id}/analytics).

Permission yt-analytics.readonly absente → « disabled » (cm ne la demande pas encore) ou « scope » (à reconnecter) ;
donnée → chiffres et rétention (gardés 30 min) ; vidéo d'un autre espace → 404. Vraie base jetable ; Google simulé.
"""
import pytest

from src.core.config import settings
from src.models.cm import CmVideo
from src.cm.apps.content.calendar import router as cm_stats_router
from src.services import youtube_service as yt

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user, tiktok  # noqa: F401  (fixture)
from helpers.youtube import _account


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_youtube_video_analytics(pg_session, cmenv, tiktok, monkeypatch):
    calls = []

    async def fake(token, video_id, start, end):
        calls.append((token, video_id, start))
        return {"totals": {"views": 1200, "averageViewPercentage": 71.5}, "retention": [[0.01, 1.1, 0.6], [1.0, 0.4, 0.5]],
                "traffic": [{"source": "SHORTS", "views": 1100}]}
    monkeypatch.setattr(yt, "video_analytics", fake)
    monkeypatch.setattr(settings, "YOUTUBE_EXTRA_SCOPES", "")
    cm_stats_router._YT_ANALYTICS_CACHE.clear()

    me = await _user(pg_session, "analytics@t.dev")
    other = await _user(pg_session, "autre-analytics@t.dev")
    plain = await _account(pg_session, owner=me, channel_id="UCplain")
    full = await _account(pg_session, owner=me, channel_id="UCfull", scopes=f"{yt.SCOPES} {yt.SCOPE_ANALYTICS}")
    v1 = CmVideo(platform="youtube", account_id=plain.id, external_id="ytA", title="A")
    v2 = CmVideo(platform="youtube", account_id=full.id, external_id="ytB", title="B")
    pg_session.add_all([v1, v2])
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(me)
        assert (await h.get(f"/api/cm/videos/{v1.id}/analytics")).json() == {"available": False, "reason": "disabled"}
        monkeypatch.setattr(settings, "YOUTUBE_EXTRA_SCOPES", yt.SCOPE_ANALYTICS)
        assert (await h.get(f"/api/cm/videos/{v1.id}/analytics")).json()["reason"] == "scope"
        d = (await h.get(f"/api/cm/videos/{v2.id}/analytics")).json()
        assert d["available"] and d["video_id"] == "ytB" and d["totals"]["views"] == 1200 and len(d["retention"]) == 2
        assert calls[0][:2] == ("ya29.1", "ytB")
        await h.get(f"/api/cm/videos/{v2.id}/analytics")
        assert len(calls) == 1                                                    # gardé en mémoire
        await h.get(f"/api/cm/videos/{v2.id}/analytics?refresh=true")
        assert len(calls) == 2
        assert (await c.as_(other).get(f"/api/cm/videos/{v2.id}/analytics")).status_code == 404
