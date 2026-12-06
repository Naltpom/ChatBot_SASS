"""cm.chapote.fr : comparaison des versions d'essai d'un Reel Instagram (GET /api/cm/posts/{id}/variants/stats).
Lignes écrites directement en base ; vraie base jetable."""
from datetime import timedelta

import httpx
import pytest

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmPost, CmTarget, CmVideo, InstagramAccount
from src.models.tiktok import TikTokAccount
from src.models.user import User

SERVICE = "svc-cm-token"
NOW = utcnow().replace(microsecond=0)
STATS = ("views", "reach", "avg_watch_ms", "likes", "shares", "saves", "comments")
VERSION_KEYS = {"n", "post_id", "target_id", "is_main", "account_id", "account_name", "status", "scheduled_at",
                "published_at", "url", "external_id", "video_id", "thumbnail_url", "stats_updated_at", "stats"}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "a@t.dev")


class Client:
    def __init__(self, session):
        self._session = session

    async def __aenter__(self):
        async def _get_db():
            yield self._session
        app.dependency_overrides[get_db] = _get_db
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        return self

    async def __aexit__(self, *exc):
        await self.http.aclose()
        app.dependency_overrides.pop(get_db, None)

    def as_(self, user: User) -> httpx.AsyncClient:
        self.http.headers.pop("Authorization", None)
        self.http.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
        return self.http

    def service(self) -> httpx.AsyncClient:
        self.http.cookies.clear()
        self.http.headers["Authorization"] = f"Bearer {SERVICE}"
        return self.http


async def _user(db, email) -> User:
    u = User(email=email, hashed_password="x", is_active=True, email_verified=True, name=email.split("@")[0])
    db.add(u)
    await db.flush()
    return u


async def _ig(db, owner, username) -> InstagramAccount:
    acc = InstagramAccount(owner_user_id=owner.id, mode="api", ig_user_id=f"1784{username}", username=username)
    db.add(acc)
    await db.flush()
    return acc


async def _post(db, owner, *, variant_of=None, status="READY") -> CmPost:
    p = CmPost(owner_user_id=owner.id, user_id=owner.id, title="Clair de lune", video_size=1000, status=status,
               variant_of=variant_of)
    db.add(p)
    await db.flush()
    return p


async def _target(db, post, acc, *, platform="instagram", status="PUBLISHED", trial="auto", ext=None) -> CmTarget:
    published = status == "PUBLISHED"
    t = CmTarget(post_id=post.id, platform=platform, account_id=acc.id, scheduled_at=NOW - timedelta(hours=3),
                 options={"trial": trial} if trial else {}, status=status, external_id=ext,
                 url=f"https://www.instagram.com/reel/{ext}/" if ext else None,
                 published_at=NOW - timedelta(hours=3) if published else None)
    db.add(t)
    await db.flush()
    return t


async def _video(db, acc, ext, target=None, **stats) -> CmVideo:
    v = CmVideo(platform="instagram", account_id=acc.id, external_id=ext, target_id=target.id if target else None,
                thumbnail_url=f"https://cdn.test/{ext}.jpg", published_at=NOW - timedelta(hours=3),
                stats_updated_at=NOW - timedelta(hours=1), **stats)
    db.add(v)
    await db.flush()
    return v


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_versions_sorted_with_stats_from_main_or_version(pg_session, env):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig(pg_session, u, "ghosthands.music")
    tt = TikTokAccount(owner_user_id=u.id, open_id="oid-1", display_name="studio.demo")
    pg_session.add(tt)
    await pg_session.flush()
    main = await _post(pg_session, u)
    t_main = await _target(pg_session, main, ig, ext="m1")
    await _target(pg_session, main, tt, platform="tiktok", trial=None, ext="tt1")
    gone_post = await _post(pg_session, u, variant_of=main.id, status="CANCELLED")
    await _target(pg_session, gone_post, ig, ext="x1")
    v2 = await _post(pg_session, u, variant_of=main.id)
    t2 = await _target(pg_session, v2, ig, ext="v2")
    v3 = await _post(pg_session, u, variant_of=main.id)
    t3 = await _target(pg_session, v3, ig, status="SCHEDULED")
    gone_target = await _post(pg_session, u, variant_of=main.id)
    await _target(pg_session, gone_target, ig, status="CANCELLED")
    v4 = await _post(pg_session, u, variant_of=main.id)
    t4 = await _target(pg_session, v4, ig, ext="v4")
    # Carte de la principale retrouvée par (plateforme, compte, id Instagram), sans target_id.
    card_main = await _video(pg_session, ig, "m1", views=1200, reach=900, avg_watch_ms=4300, likes=40, shares=3,
                             saves=5, comments=2)
    card_v2 = await _video(pg_session, ig, "v2", target=t2, views=0, reach=None, avg_watch_ms=None, likes=0,
                           shares=None, saves=0, comments=None)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.service()
        r = await h.get(f"/api/cm/posts/{main.id}/variants/stats")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["main_id"] == main.id
        vs = body["versions"]
        assert [(v["n"], v["post_id"], v["target_id"], v["is_main"]) for v in vs] == [
            (1, main.id, t_main.id, True), (2, v2.id, t2.id, False), (3, v3.id, t3.id, False),
            (4, v4.id, t4.id, False)]
        assert all(set(v) == VERSION_KEYS for v in vs)
        first = vs[0]
        assert (first["account_id"], first["account_name"], first["status"], first["external_id"]) == \
            (ig.id, "@ghosthands.music", "PUBLISHED", "m1")
        assert (first["video_id"], first["thumbnail_url"], first["url"]) == \
            (card_main.id, "https://cdn.test/m1.jpg", "https://www.instagram.com/reel/m1/")
        assert first["scheduled_at"] and first["published_at"] and first["stats_updated_at"]
        assert first["stats"] == {"views": 1200, "reach": 900, "avg_watch_ms": 4300, "likes": 40, "shares": 3,
                                  "saves": 5, "comments": 2}
        # 0 reste 0, null reste null.
        assert vs[1]["video_id"] == card_v2.id
        assert vs[1]["stats"] == {"views": 0, "reach": None, "avg_watch_ms": None, "likes": 0, "shares": None,
                                  "saves": 0, "comments": None}
        # Programmée, pas encore partie ; publiée sans carte : pas de chiffres.
        assert (vs[2]["status"], vs[2]["stats"], vs[2]["published_at"], vs[2]["video_id"]) == \
            ("SCHEDULED", None, None, None)
        assert (vs[3]["status"], vs[3]["stats"], vs[3]["video_id"], vs[3]["stats_updated_at"]) == \
            ("PUBLISHED", None, None, None)
        # Même réponse depuis une version.
        r2 = await h.get(f"/api/cm/posts/{v3.id}/variants/stats")
        assert r2.status_code == 200 and r2.json() == body


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_card_without_reading_has_no_stats(pg_session, env):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig(pg_session, u, "ghosthands.music")
    main = await _post(pg_session, u)
    t = await _target(pg_session, main, ig, ext="m1")
    card = await _video(pg_session, ig, "m1", target=t)
    card.stats_updated_at = None
    await pg_session.commit()
    async with Client(pg_session) as c:
        vs = (await c.as_(u).get(f"/api/cm/posts/{main.id}/variants/stats")).json()["versions"]
        assert (vs[0]["video_id"], vs[0]["thumbnail_url"], vs[0]["stats"]) == (card.id, "https://cdn.test/m1.jpg", None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_trial_gives_nothing_to_compare(pg_session, env):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig(pg_session, u, "ghosthands.music")
    plain = await _post(pg_session, u)
    await _target(pg_session, plain, ig, trial=None, ext="p1")
    alone = await _post(pg_session, u)
    t = await _target(pg_session, alone, ig, ext="a1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.get(f"/api/cm/posts/{plain.id}/variants/stats")
        assert r.status_code == 200 and r.json() == {"main_id": plain.id, "versions": []}
        r = await h.get(f"/api/cm/posts/{alone.id}/variants/stats")
        assert r.status_code == 200 and [v["target_id"] for v in r.json()["versions"]] == [t.id]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_access_other_drawer_unknown_and_shared_read_only(pg_session, env):
    owner = await _user(pg_session, "owner@t.dev")
    reader = await _user(pg_session, "reader@t.dev")
    stranger = await _user(pg_session, "stranger@t.dev")
    shared_acc = await _ig(pg_session, owner, "ghosthands.music")
    private_acc = await _ig(pg_session, owner, "ghosthands.live")
    main = await _post(pg_session, owner)
    t_main = await _target(pg_session, main, shared_acc, ext="m1")
    await _target(pg_session, main, private_acc, ext="m2")
    v_shared = await _post(pg_session, owner, variant_of=main.id)
    t_shared = await _target(pg_session, v_shared, shared_acc, ext="v1")
    v_private = await _post(pg_session, owner, variant_of=main.id)
    await _target(pg_session, v_private, private_acc, ext="v2")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(owner)
        r = await h.get(f"/api/cm/posts/{main.id}/variants/stats")
        assert r.status_code == 200 and len(r.json()["versions"]) == 4
        assert {v["account_name"] for v in r.json()["versions"]} == {"@ghosthands.music", "@ghosthands.live"}
        r = await h.post("/api/cm/groups", json={"name": "Partagé",
                                                 "accounts": [{"platform": "instagram", "account_id": shared_acc.id}]})
        assert r.status_code == 200, r.text
        group_id = r.json()["id"]
        r = await h.post(f"/api/cm/groups/{group_id}/shares", json={"email": reader.email, "role": "viewer"})
        assert r.status_code == 200, r.text
        h = c.as_(reader)
        inv = next(i for i in (await h.get("/api/cm/invitations")).json() if i["group_id"] == group_id)
        assert (await h.post(f"/api/cm/invitations/{inv['id']}/accept")).status_code == 200

        # Lecture seule : 200, seulement les versions des comptes partagés.
        r = await h.get(f"/api/cm/posts/{v_shared.id}/variants/stats")
        assert r.status_code == 200, r.text
        assert r.json()["main_id"] == main.id
        assert [v["target_id"] for v in r.json()["versions"]] == [t_main.id, t_shared.id]
        # Version sur un compte non partagé : introuvable.
        assert (await h.get(f"/api/cm/posts/{v_private.id}/variants/stats")).status_code == 404
        # Autre tiroir, publication inconnue : introuvable.
        h = c.as_(stranger)
        assert (await h.get(f"/api/cm/posts/{main.id}/variants/stats")).status_code == 404
        assert (await h.get("/api/cm/posts/999999/variants/stats")).status_code == 404
