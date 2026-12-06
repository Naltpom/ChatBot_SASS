"""cm.chapote.fr — Page Facebook : post à plusieurs photos et story (photo ou vidéo).

Meta est simulé (httpx.MockTransport sur services/meta_graph, faux Meta de test_cm_meta complété) : AUCUN appel
réel. Vraie base jetable (`real_db`).

Couvre : plusieurs photos (envoyées published=false puis un post /feed avec attached_media), aussi programmées
par le jeton de service puis parties par dispatch_due ; vidéo refusée dans un
post à plusieurs photos ; story photo (photo non publiée puis /photo_stories) ; story vidéo (video_stories start →
rupload → finish, suivie jusqu'à « publié ») ; story vidéo de plus de 60 s refusée ; Page ajoutée après coup
(POST /posts/{id}/targets) à un carrousel avec une vidéo ou à une photo WebP : refusée.
"""
import json
from datetime import timedelta

import httpx
import pytest
from urllib.parse import parse_qs

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmTarget, CmVideo
from src.services import cm_jobs
from src.services import meta_graph
from sqlalchemy import select

from test_cm import _ig_api, _service, cmenv  # noqa: F401  (fixture)
from test_cm_instagram_media import JPEG, PNG, WEBP, _upload, _upload_items, igenv  # noqa: F401  (fixture)
from test_cm_meta import PAGE_A, FakeMeta, _follow_until_done, _page
from test_tiktok import Client, _user, mp4_bytes


class FakeMetaStories(FakeMeta):
    """Faux Meta de test_cm_meta + photos non publiées, posts à plusieurs photos et stories de Page."""

    def __init__(self):
        super().__init__()
        self.photos: list[dict] = []
        self.stories: list[dict] = []

    def _facebook(self, req, host, path, form, q):
        v = f"/{settings.FACEBOOK_API_VERSION}"
        auth = req.headers.get("authorization") or ""
        if host == "graph.facebook.com" and auth == "Bearer PAGEtokA":
            one = {k: x[0] for k, x in form.items()}
            if path == f"{v}/{PAGE_A}/photos" and one.get("published") == "false":
                self.photos.append(one)
                return httpx.Response(200, json={"id": f"ph{len(self.photos)}"})
            if path == f"{v}/{PAGE_A}/photo_stories":
                self.stories.append({"kind": "photo", **one})
                return httpx.Response(200, json={"success": True, "post_id": "st1"})
            if path == f"{v}/{PAGE_A}/video_stories":
                self.stories.append({"kind": "video", **one})
                if one["upload_phase"] == "start":
                    return httpx.Response(200, json={"video_id": "vid1",
                                                     "upload_url": "https://rupload.facebook.com/video-upload/vid1"})
                return httpx.Response(200, json={"success": True, "post_id": "st2"})
        return super()._facebook(req, host, path, form, q)


@pytest.fixture
def fbenv(monkeypatch):
    monkeypatch.setattr(settings, "META_APP_ID", "1074761238923506")
    monkeypatch.setattr(settings, "META_APP_SECRET", "meta-test-secret")
    monkeypatch.setattr(settings, "FB_LOGIN_CONFIG_ID", "1648334733462996")
    fake = FakeMetaStories()
    monkeypatch.setattr(meta_graph, "_transport", httpx.MockTransport(fake.handler))
    return fake


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_facebook_several_photos(pg_session, cmenv, fbenv):
    u = await _user(pg_session, "a@t.dev")
    page = await _page(pg_session, u)
    await pg_session.commit()
    target = {"platform": "facebook", "account_id": page.id}
    async with Client(pg_session) as c:
        h = c.as_(u)
        # Une vidéo dans un post à plusieurs photos : refusée à la réception.
        _, r = await _upload_items(h, {"title": "x", "kind": "carousel", "targets": [target]}, [JPEG, mp4_bytes(5000)])
        assert r.status_code == 400 and r.json()["detail"] == "Facebook : photos seulement dans un carrousel (pas de vidéo)."
        # 11 photos : au-delà de la limite (10).
        _, r = await _upload_items(h, {"title": "x", "kind": "carousel", "targets": [target]}, [JPEG] * 11)
        assert r.status_code == 400 and r.json()["detail"] == "Facebook : un carrousel compte de 2 à 10 images ou vidéos."

        pid, r = await _upload_items(h, {"title": "Album", "caption": "Le concert en photos", "kind": "carousel",
                                         "targets": [target]}, [PNG, JPEG, JPEG])
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        t = await pg_session.get(CmTarget, tid)
        await pg_session.refresh(t)
        assert t.status == "PUBLISHED" and t.external_id == f"{PAGE_A}_555", t.error_message
        assert [p["published"] for p in fbenv.photos] == ["false"] * 3
        assert ["/i0/" in fbenv.photos[0]["url"], "/i2/" in fbenv.photos[2]["url"]] == [True, True]
        feed = fbenv.fb_posts[-1]
        assert feed["kind"] == "feed" and feed["message"] == "Le concert en photos"
        assert [json.loads(feed[f"attached_media[{i}]"]) for i in range(3)] == [
            {"media_fbid": "ph1"}, {"media_fbid": "ph2"}, {"media_fbid": "ph3"}]
        assert (await pg_session.execute(select(CmVideo).where(CmVideo.target_id == tid))).first() is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_token_schedules_facebook_photos_then_publishes_at_time(pg_session, cmenv, fbenv):
    u = await _user(pg_session, "a@t.dev")
    page = await _page(pg_session, u)
    await pg_session.commit()
    when = (utcnow() + timedelta(days=1)).replace(microsecond=0)
    target = {"platform": "facebook", "account_id": page.id, "scheduled_at": when.isoformat() + "Z"}
    async with Client(pg_session) as c:
        h = _service(c.http)
        pid, r = await _upload_items(h, {"title": "Album", "caption": "Le concert en photos", "kind": "carousel",
                                         "ref": "kiwi/album-1", "targets": [target]}, [JPEG, PNG, JPEG])
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
    t = await pg_session.get(CmTarget, tid)
    await pg_session.refresh(t)
    assert t.status == "SCHEDULED" and t.scheduled_at == when
    await cm_jobs.dispatch_due(pg_session)
    await pg_session.refresh(t)
    assert t.status == "SCHEDULED" and fbenv.photos == []
    t.scheduled_at = utcnow() - timedelta(seconds=1)
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    await pg_session.refresh(t)
    assert t.status == "PUBLISHED" and t.external_id == f"{PAGE_A}_555" and t.url, t.error_message
    assert [p["published"] for p in fbenv.photos] == ["false"] * 3
    feed = fbenv.fb_posts[-1]
    assert feed["kind"] == "feed" and feed["message"] == "Le concert en photos"
    assert [json.loads(feed[f"attached_media[{i}]"]) for i in range(3)] == [
        {"media_fbid": "ph1"}, {"media_fbid": "ph2"}, {"media_fbid": "ph3"}]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_facebook_story_photo_and_video(pg_session, cmenv, fbenv):
    u = await _user(pg_session, "a@t.dev")
    page = await _page(pg_session, u)
    await pg_session.commit()
    target = {"platform": "facebook", "account_id": page.id}
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid, r = await _upload(h, {"title": "Ce soir", "kind": "story", "targets": [target]}, JPEG)
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        t = await pg_session.get(CmTarget, tid)
        await pg_session.refresh(t)
        assert t.status == "PUBLISHED" and t.external_id == "st1", t.error_message
        assert fbenv.photos[0]["published"] == "false" and fbenv.stories[0] == {"kind": "photo", "photo_id": "ph1"}
        assert (await pg_session.execute(select(CmVideo).where(CmVideo.target_id == tid))).first() is None

        pid, r = await _upload(h, {"title": "Backstage", "kind": "story", "targets": [target]}, mp4_bytes(30_000))
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        assert [s["upload_phase"] for s in fbenv.stories if s["kind"] == "video"] == ["start", "finish"]
        assert fbenv.stories[-1]["video_id"] == "vid1"
        assert fbenv.reel_uploads[-1]["file_url"].startswith("https://cm.chapote.test/api/cm/media/")
        t = await _follow_until_done(pg_session, tid)
        assert t.status == "PUBLISHED" and t.options["published_as"] == "story"

        _, r = await _upload(h, {"title": "Trop long", "kind": "story", "targets": [target]}, mp4_bytes(70_000))
        assert r.status_code == 400 and r.json()["detail"] == "Facebook : une story vidéo dure de 3 à 60 s."


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_facebook_added_later_checks_the_received_files(pg_session, cmenv, fbenv, igenv):
    u = await _user(pg_session, "a@t.dev")
    page = await _page(pg_session, u)
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    later = (utcnow() + timedelta(days=30)).isoformat() + "Z"           # pas encore parti : cible ajoutable
    ig_target = {"platform": "instagram", "account_id": acc.id, "scheduled_at": later}
    fb_target = {"platform": "facebook", "account_id": page.id}
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid, r = await _upload_items(h, {"title": "Mix", "kind": "carousel", "targets": [ig_target]},
                                     [JPEG, mp4_bytes(5000)])
        assert r.status_code == 200, r.text
        r = await h.post(f"/api/cm/posts/{pid}/targets", json={"targets": [fb_target]})
        assert r.status_code == 400 and r.json()["detail"] == "Facebook : photos seulement dans un carrousel (pas de vidéo)."
        pid, r = await _upload(h, {"title": "Photo", "kind": "image", "targets": [ig_target]}, WEBP)
        assert r.status_code == 200, r.text
        r = await h.post(f"/api/cm/posts/{pid}/targets", json={"targets": [fb_target]})
        assert r.status_code == 400 and r.json()["detail"] == "Facebook : image au format JPEG ou PNG seulement."
        pid, r = await _upload(h, {"title": "Photo 2", "kind": "image", "targets": [ig_target]}, JPEG)
        r = await h.post(f"/api/cm/posts/{pid}/targets", json={"targets": [fb_target]})
        assert r.status_code == 200 and len(r.json()["added"]) == 1, r.text
