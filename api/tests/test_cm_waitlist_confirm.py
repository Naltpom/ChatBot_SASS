"""Liste d'attente de cm : seuls les comptes confirmés sont numérotés, comptés et prévenus ; ticket après la
confirmation, rappel de confirmation deux jours avant l'échéance (services/cm_launch.py, routers/cm_launch.py,
services/cm_jobs.waitlist_reminders). Vraie base jetable."""
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select

from app_admins import make_admin
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token, create_verify_email_token
from src.core.time import utcnow
from src.main import app
from src.models.cm_launch import CmWaitlist
from src.models.cm_notifications import CmNotification
from src.models.user import User
from src.routers import cm_launch as launch_router
from src.services import cm_jobs
from src.services import cm_launch as launch_service


class _Client:
    """Client HTTP sur l'app, avec le cookie de session de la personne choisie."""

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
        self.http.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
        return self.http


async def _user(db, email: str, *, verified: bool = False, source: str = "local", admin: bool = False) -> User:
    u = User(email=email, hashed_password="x", is_active=True, name=email.split("@")[0], email_verified=verified,
             auth_source=source, signup_app="cm")
    db.add(u)
    await db.flush()
    if admin:
        await make_admin(db, u)
    return u


async def _confirm(c: _Client, u: User) -> None:
    r = await c.http.post("/api/auth/verify-email/confirm", json={"token": create_verify_email_token(u.id, u.email)})
    assert r.status_code == 200, r.text


@pytest.fixture
def beta(monkeypatch):
    """Bêta privée, compteur public dès 1 inscrit ; e-mails capturés (routeur et service)."""
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", False)
    monkeypatch.setattr(settings, "CM_APP_OPEN_AT", "")
    monkeypatch.setattr(settings, "CM_WAITLIST_START", 478)
    monkeypatch.setattr(settings, "CM_WAITLIST_SHOW_MIN", 1)
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", "")
    sent = []
    capture = lambda to, subject, text, **kw: sent.append({"to": to, "subject": subject, "text": text, **kw})  # noqa: E731
    monkeypatch.setattr(launch_router, "send_account_email", capture)
    monkeypatch.setattr(launch_service, "send_account_email", capture)
    return sent


def _tickets(sent: list) -> list:
    return [m for m in sent if m["error_label"] == "cm waitlist welcome"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unconfirmed_account_has_no_number_and_is_not_counted(pg_session, beta):
    ok = await _user(pg_session, "ok@t.dev", verified=True)
    bot = await _user(pg_session, "bot@t.dev")
    admin = await _user(pg_session, "root@t.dev", verified=True, admin=True)
    await pg_session.commit()
    async with _Client(pg_session) as c:
        me = (await c.as_(bot).get("/api/cm/launch/me")).json()
        assert me["access"] == "waitlist" and me["email_confirmed"] is False
        assert me["position"] is None and me["total"] == 0 and me["entry"] is not None
        # Le questionnaire reste possible, sans ticket.
        r = await c.as_(bot).put("/api/cm/launch/me", json={"role": "cm", "price": "nsp"})
        assert r.status_code == 200 and r.json()["entry"]["filled_at"] is not None and r.json()["position"] is None
        assert _tickets(beta) == []
        me = (await c.as_(ok).get("/api/cm/launch/me")).json()
        assert me["email_confirmed"] is True and me["position"] == 478 and me["total"] == 1
        assert (await c.http.get("/api/cm/launch/status")).json()["waitlist_count"] == 1
        # Administration : les deux lignes, mais les chiffres ne comptent que le compte confirmé.
        data = (await c.as_(admin).get("/api/cm/launch/admin")).json()
        rows = {r["email"]: r for r in data["rows"]}
        assert set(rows) == {"ok@t.dev", "bot@t.dev"}
        assert (rows["bot@t.dev"]["auth_source"], rows["bot@t.dev"]["email_confirmed"]) == ("local", False)
        assert (rows["ok@t.dev"]["auth_source"], rows["ok@t.dev"]["email_confirmed"]) == ("local", True)
        st = data["stats"]
        assert (st["total"], st["unconfirmed"], st["finished"]) == (1, 1, 0)
        assert st["prices"]["nsp"] == 0 and st["steps"] == [1, 0, 0, 0, 0, 0, 0, 0]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_and_apple_accounts_count_as_confirmed(pg_session, beta):
    google = await _user(pg_session, "g@t.dev", source="google")
    apple = await _user(pg_session, "a@t.dev", source="apple")
    await pg_session.commit()
    assert launch_service.email_confirmed(google) and launch_service.email_confirmed(apple)
    async with _Client(pg_session) as c:
        g = (await c.as_(google).get("/api/cm/launch/me")).json()
        a = (await c.as_(apple).get("/api/cm/launch/me")).json()
        assert (g["email_confirmed"], g["position"]) == (True, 478)
        assert (a["email_confirmed"], a["position"], a["total"]) == (True, 479, 2)
        assert (await c.http.get("/api/cm/launch/status")).json()["waitlist_count"] == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_confirmation_gives_number_and_ticket_once_from_scheduled_task(pg_session, beta):
    first = await _user(pg_session, "first@t.dev", verified=True)
    late = await _user(pg_session, "late@t.dev")
    late.name = "Camille"
    await pg_session.commit()
    async with _Client(pg_session) as c:
        await c.as_(first).get("/api/cm/launch/me")
        await c.as_(late).put("/api/cm/launch/me", json={"role": "cm"})
        assert _tickets(beta) == []
        assert (await c.http.get("/api/cm/launch/status")).json()["waitlist_count"] == 1
        await _confirm(c, late)
        me = (await c.as_(late).get("/api/cm/launch/me")).json()
        assert me["email_confirmed"] is True and me["position"] == 479 and me["total"] == 2
        assert (await c.http.get("/api/cm/launch/status")).json()["waitlist_count"] == 2
    # Deux passages de la tâche de chaque minute : un seul ticket, avec le numéro.
    await cm_jobs.waitlist_reminders(pg_session)
    await cm_jobs.waitlist_reminders(pg_session)
    tickets = _tickets(beta)
    assert len(tickets) == 1 and tickets[0]["to"] == ["late@t.dev"] and "n° 479" in tickets[0]["subject"]
    assert (await pg_session.get(CmWaitlist, late.id)).welcomed_at is not None
    assert await launch_router.send_tickets_due(pg_session) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_ticket_task_skips_old_requests_and_granted_people(pg_session, beta):
    """Demande finalisée il y a plus d'une semaine sans ticket, ou accès déjà donné : pas de ticket tardif."""
    old = await _user(pg_session, "old@t.dev", verified=True)
    granted = await _user(pg_session, "granted@t.dev", verified=True)
    granted.cm_access = "beta"
    now = utcnow()
    pg_session.add(CmWaitlist(user_id=old.id, created_at=now - timedelta(days=20), updated_at=now,
                              filled_at=now - timedelta(days=8), step=7))
    pg_session.add(CmWaitlist(user_id=granted.id, created_at=now, updated_at=now, filled_at=now, step=7))
    await pg_session.commit()
    assert await launch_router.send_tickets_due(pg_session) == 0
    assert _tickets(beta) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unconfirmed_gets_no_reminder_opening_email_or_admin_notice_until_confirmed(pg_session, beta, monkeypatch):
    root = await _user(pg_session, "root@t.dev", verified=True, admin=True)
    u = await _user(pg_session, "slow@t.dev")
    await pg_session.commit()
    async with _Client(pg_session) as c:
        await c.as_(u).put("/api/cm/launch/me", json={"role": "cm", "step": 2, "final": False})
    e = await pg_session.get(CmWaitlist, u.id)
    e.created_at = utcnow() - timedelta(days=8)
    await pg_session.commit()
    later = utcnow() + timedelta(minutes=6)
    bells = lambda: pg_session.execute(select(CmNotification).where(CmNotification.user_id == root.id))  # noqa: E731

    assert await launch_router.remind_unfinished(pg_session) == 0
    assert await launch_router.notify_admins_due(pg_session, now=later) == 0
    assert (await bells()).scalars().all() == []
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", True)
    async with _Client(pg_session) as c:
        assert (await c.as_(root).post("/api/cm/launch/admin/notify-open")).json() == {"sent": 0}
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)

    async with _Client(pg_session) as c:
        await _confirm(c, u)
    assert await launch_router.remind_unfinished(pg_session) == 1
    assert await launch_router.notify_admins_due(pg_session, now=later) == 1
    assert await launch_router.notify_admins_due(pg_session, now=later) == 0
    notes = (await bells()).scalars().all()
    assert len(notes) == 1 and notes[0].kind == "beta_signup"
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", True)
    async with _Client(pg_session) as c:
        assert (await c.as_(root).post("/api/cm/launch/admin/notify-open")).json() == {"sent": 1}
    assert [m["to"] for m in beta if m["error_label"] == "cm open notify"] == [["slow@t.dev"]]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_confirmation_reminder_two_days_before_deadline_once(pg_session, beta):
    now = utcnow()

    async def signup(email: str, *, age_days: float, step: int = 1, lang: str = "fr", deadline=None,
                     verified: bool = False, source: str = "local") -> User:
        u = await _user(pg_session, email, verified=verified, source=source)
        u.created_at = now - timedelta(days=age_days)
        pg_session.add(CmWaitlist(user_id=u.id, created_at=u.created_at, updated_at=u.created_at, step=step, lang=lang,
                                  confirm_deadline=deadline))
        return u

    due = await signup("due@t.dev", age_days=5.5)                                       # échéance dans 1,5 jour
    en = await signup("en@t.dev", age_days=1, lang="en", deadline=now + timedelta(days=1))
    await signup("zero@t.dev", age_days=5.5, step=0)                                     # questionnaire pas commencé
    early = await signup("early@t.dev", age_days=4)                                      # échéance dans 3 jours
    await signup("far@t.dev", age_days=6, deadline=now + timedelta(days=5))              # échéance repoussée
    await signup("over@t.dev", age_days=8)                                               # échéance passée
    await signup("ok@t.dev", age_days=5.5, verified=True)
    await signup("google@t.dev", age_days=5.5, source="google")
    await pg_session.commit()

    assert await launch_service.confirm_reminders_due(pg_session, now=now) == 2
    assert await launch_service.confirm_reminders_due(pg_session, now=now) == 0           # une seule fois
    mails = {m["to"][0]: m for m in beta if m["error_label"] == "cm waitlist confirm reminder"}
    assert set(mails) == {"due@t.dev", "en@t.dev"}
    fr, english = mails["due@t.dev"], mails["en@t.dev"]
    assert fr["subject"].startswith("Confirme ton e-mail") and fr["text"].startswith("Salut,") and fr["lang"] == "fr"
    assert english["subject"].startswith("Confirm your email") and english["text"].startswith("Hi,")
    assert english["lang"] == "en" and fr["kind"] == "verify"
    assert (await pg_session.get(CmWaitlist, due.id)).confirm_reminded_at is not None
    assert (await pg_session.get(CmWaitlist, en.id)).confirm_reminded_at is not None
    # Lien de confirmation de cm, valable pour ce compte.
    link = next(line for line in fr["text"].splitlines() if line.startswith("http"))
    assert link.startswith(f"{settings.CM_URL}/confirmer-email?token=")
    async with _Client(pg_session) as c:
        token = parse_qs(urlparse(link).query)["token"][0]
        assert (await c.http.post("/api/auth/verify-email/confirm", json={"token": token})).status_code == 200
    await pg_session.refresh(due)
    assert due.email_verified is True
    # J-2 atteint plus tard pour « early » : son rappel part à ce moment-là.
    assert await launch_service.confirm_reminders_due(pg_session, now=now + timedelta(days=1, hours=1)) == 1
    assert (await pg_session.get(CmWaitlist, early.id)).confirm_reminded_at is not None
