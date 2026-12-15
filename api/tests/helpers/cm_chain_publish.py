import pytest
from chain_helpers import make_user
from src.core.config import settings
from src.core.database import get_db
from src.main import app
from src.models.cm import CmAsset, CmSource, InstagramAccount, ThreadsAccount
from src.models.tiktok import TikTokAccount
from src.models.youtube import YouTubeAccount
from src.services import cm_bricks, cm_jobs, facebook_service, threads_service, tiktok_service, youtube_service
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.core import tenant as cm_tenant


KEY = "content.post.publish"


ADMIN = "admin@example.test"


SERVICE = "jeton-de-service-chain-publish"


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", ADMIN)
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    monkeypatch.setattr(tiktok_service, "is_enabled", lambda: True)
    monkeypatch.setattr(youtube_service, "is_enabled", lambda: True)
    for service in (threads_service, facebook_service):
        monkeypatch.setattr(service, "is_enabled", lambda: True)
        monkeypatch.setattr(service, "can_publish", lambda acc: True)
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


class _Space:
    """Personne admin de CM, son tiroir, ses comptes et une vidéo de sa bibliothèque."""

    async def make(self, db, email=ADMIN):
        self.db = db
        self.user = await make_user(db, email)
        u = self.user.id
        self.ig = InstagramAccount(owner_user_id=u, mode="routine", username="ig.a")
        self.tt = TikTokAccount(owner_user_id=u, open_id=f"oid-{u}", display_name="tt.a",
                                scopes="video.publish,video.upload")
        self.yt = YouTubeAccount(owner_user_id=u, channel_id=f"UC{u}", title="Ghost",
                                 scopes=youtube_service.SCOPE_UPLOAD)
        self.thr = ThreadsAccount(owner_user_id=u, threads_user_id=f"th-{u}", username="ghost",
                                  scopes=threads_service.SCOPES)
        source = CmSource(owner_user_id=u, folder_id=f"f-{u}", provider="gdrive")
        db.add_all([self.ig, self.tt, self.yt, self.thr, source])
        await db.flush()
        self.asset = CmAsset(source_id=source.id, file_id=f"v-{u}", name="clip.mp4", size=10, mime_type="video/mp4",
                             duration_sec=10)
        db.add(self.asset)
        await db.commit()
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    def ctx(self, dry=False, rule_id=None, run_id=None, path=(), **trigger):
        return cm_bricks.RunContext(db=self.db, tenant=self.tenant, owner=self.user, rule_id=rule_id, run_id=run_id,
                                    vars={"trigger": trigger, "steps": []}, dry=dry, path=path)

    def video(self, **kw):
        return {"platform": "instagram", "kind": "video", "account": f"instagram:{self.ig.id}", "source": "asset",
                "asset": self.asset.id, "title": "Clair de lune", "caption": "Debussy", "when": "next_slot",
                "instagram_share_to_feed": True, **kw}

    def text(self, **kw):
        return {"platform": "threads", "kind": "text", "account": f"threads:{self.thr.id}", "source": "text",
                "title": "Annonce", "caption": "Nouveau morceau demain", "when": "delay", "delay_minutes": 60,
                "threads_reply_control": "everyone", **kw}


def _brick(key=KEY) -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == key)


async def _run(space, params, **ctx):
    return await _brick().run(space.ctx(**ctx), params)
