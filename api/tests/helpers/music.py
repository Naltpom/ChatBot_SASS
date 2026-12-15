import httpx
import pytest
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.music import MusicSheet
from src.models.user import User
from src.services import music_service as ms


TOKEN = "ingest-token-de-test"


MUSIC_SECRET = "whsec_music_test"


@pytest.fixture
def music(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "MUSIC_DIR", str(tmp_path / "music"))
    monkeypatch.setattr(settings, "MUSIC_INGEST_TOKEN", TOKEN)
    monkeypatch.setattr(settings, "STRIPE_MUSIC_WEBHOOK_SECRET", MUSIC_SECRET)
    monkeypatch.setattr(settings, "MUSIC_URL", "https://music.test")
    # limiteurs par IP (mémoire partagée entre tests) : neutres ici, testés à part
    from src.services import rate_limit

    async def _always(key):
        return True
    monkeypatch.setattr(rate_limit.music_limiter, "check", _always)
    monkeypatch.setattr(rate_limit.track_limiter, "check", _always)
    sent = []

    async def fake_send(to, subject, body, **kw):
        sent.append({"to": to, "subject": subject, "body": body, "html": kw.get("html")})
        return True
    monkeypatch.setattr(ms, "send_email", fake_send)
    return sent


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

    def as_(self, user):
        self.http.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
        return self.http


async def _user(db, email, **kw):
    u = User(email=email, hashed_password="x", name=email.split("@")[0], is_active=True, **kw)
    db.add(u)
    await db.flush()
    if kw.get("is_superadmin"):                 # ancien superadmin = admin de chaque app (tests/app_admins.py)
        from app_admins import make_admin
        await make_admin(db, u)
    return u


async def _sheet(db, ref, *, piece="Swan Lake", instrument="violon", published=True, price=None):
    s = MusicSheet(source_ref=ref, piece_slug=ms.slugify(piece), piece_title=piece, composer="Tchaikovsky",
                   instrument=instrument, instrument_label=ms.instrument_label(instrument), title=piece,
                   rights="domaine public", public_domain=True, published=published, pages=3,
                   has_cover=False, price_cents=price, released_at=utcnow())
    db.add(s)
    await db.flush()
    return s
