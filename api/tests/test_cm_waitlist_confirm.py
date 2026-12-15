"""Liste d'attente de cm : seuls les comptes confirmés sont numérotés, comptés et prévenus ; ticket après la
confirmation, rappel de confirmation deux jours avant l'échéance aux seuls comptes que la purge supprimera
(cm/core/launch.py, routers/cm_launch.py, services/cm_waitlist_purge.py, services/cm_jobs.waitlist_reminders).
Vraie base jetable."""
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
from src.models.bot import Bot
from src.models.cm_launch import CmWaitlist
from src.models.cm_notifications import CmNotification
from src.models.user import User, UserApp
from src.routers import cm_launch as launch_router
from src.cm.core import launch_reminders
from src.services import cm_jobs, cm_waitlist_purge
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


async def _waiting(db, email: str, *, now, age_days: float, step: int = 1, lang: str = "fr", deadline=None,
                   verified: bool = False, source: str = "local", **fields) -> User:
    """Compte inscrit depuis cm il y a `age_days` jours, adhésion cm en liste d'attente, ligne sur la liste."""
    u = await _user(db, email, verified=verified, source=source)
    u.created_at = now - timedelta(days=age_days)
    for k, v in fields.items():
        setattr(u, k, v)
    db.add(UserApp(user_id=u.id, app="cm", status="waitlist", role="member"))
    db.add(CmWaitlist(user_id=u.id, created_at=u.created_at, updated_at=u.created_at, step=step, lang=lang,
                      confirm_deadline=deadline))
    return u


async def _confirm(c: _Client, u: User) -> None:
    r = await c.http.post("/api/auth/verify-email/confirm", json={"token": create_verify_email_token(u.id, u.email)})
    assert r.status_code == 200, r.text


@pytest.fixture
def beta(monkeypatch):
    """Bêta privée, compteur public dès 1 inscrit ; e-mails capturés (routeur et services)."""
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", False)
    monkeypatch.setattr(settings, "CM_APP_OPEN_AT", "")
    monkeypatch.setattr(settings, "CM_WAITLIST_START", 478)
    monkeypatch.setattr(settings, "CM_WAITLIST_SHOW_MIN", 1)
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", "")
    sent = []
    capture = lambda to, subject, text, **kw: sent.append({"to": to, "subject": subject, "text": text, **kw})  # noqa: E731
    monkeypatch.setattr(launch_router, "send_account_email", capture)
    monkeypatch.setattr(launch_reminders, "send_account_email", capture)
    monkeypatch.setattr(launch_service, "send_account_email", capture)
    monkeypatch.setattr(cm_waitlist_purge, "send_account_email", capture)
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
    assert await launch_service.send_tickets_due(pg_session) == 0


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
    assert await launch_service.send_tickets_due(pg_session) == 0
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

    assert await launch_reminders.remind_unfinished(pg_session) == 0
    assert await launch_reminders.notify_admins_due(pg_session, now=later) == 0
    assert (await bells()).scalars().all() == []
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", True)
    async with _Client(pg_session) as c:
        assert (await c.as_(root).post("/api/cm/launch/admin/notify-open")).json() == {"sent": 0}
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)

    async with _Client(pg_session) as c:
        await _confirm(c, u)
    assert await launch_reminders.remind_unfinished(pg_session) == 1
    assert await launch_reminders.notify_admins_due(pg_session, now=later) == 1
    assert await launch_reminders.notify_admins_due(pg_session, now=later) == 0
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
        return await _waiting(pg_session, email, now=now, age_days=age_days, step=step, lang=lang, deadline=deadline,
                              verified=verified, source=source)

    due = await signup("due@t.dev", age_days=5.5)                                       # échéance dans 1,5 jour
    en = await signup("en@t.dev", age_days=1, lang="en", deadline=now + timedelta(days=1))
    await signup("zero@t.dev", age_days=5.5, step=0)                                     # questionnaire pas commencé
    early = await signup("early@t.dev", age_days=4)                                      # échéance dans 3 jours
    await signup("far@t.dev", age_days=6, deadline=now + timedelta(days=5))              # échéance repoussée
    over = await signup("over@t.dev", age_days=8)                                        # échéance passée sans rappel
    await signup("ok@t.dev", age_days=5.5, verified=True)
    await signup("google@t.dev", age_days=5.5, source="google")
    await pg_session.commit()

    assert await cm_waitlist_purge.confirm_reminders_due(pg_session, now=now) == 3
    assert await cm_waitlist_purge.confirm_reminders_due(pg_session, now=now) == 0           # une seule fois
    mails = {m["to"][0]: m for m in beta if m["error_label"] == "cm waitlist confirm reminder"}
    assert set(mails) == {"due@t.dev", "en@t.dev", "over@t.dev"}
    assert (await pg_session.get(CmWaitlist, over.id)).confirm_reminded_at is not None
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
    assert await cm_waitlist_purge.confirm_reminders_due(pg_session, now=now + timedelta(days=1, hours=1)) == 1
    assert (await pg_session.get(CmWaitlist, early.id)).confirm_reminded_at is not None


def _reminders(sent: list) -> list:
    return [m["to"][0] for m in sent if m["error_label"] == "cm waitlist confirm reminder"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_confirmation_reminder_only_for_accounts_the_purge_will_delete(pg_session, beta, monkeypatch):
    """« Ton compte et ta place seront supprimés » : seulement pour un compte que services/cm_waitlist_purge.py
    supprimera à l'échéance."""
    now = utcnow()
    due = await _waiting(pg_session, "due@t.dev", now=now, age_days=5.5)
    await _waiting(pg_session, "chapote@t.dev", now=now, age_days=5.5, signup_app="chapote")
    with_bot = await _waiting(pg_session, "bot-owner@t.dev", now=now, age_days=5.5)
    inactive = await _waiting(pg_session, "inactive@t.dev", now=now, age_days=5.5, is_active=False)
    await _waiting(pg_session, "beta@t.dev", now=now, age_days=5.5, cm_access="beta")
    await _waiting(pg_session, "actif@t.dev", now=now, age_days=5.5, cm_access="actif")
    await _waiting(pg_session, "team@t.dev", now=now, age_days=5.5)
    withdrawn = await _waiting(pg_session, "retire@t.dev", now=now, age_days=5.5)
    member = await _user(pg_session, "member@t.dev")
    member.created_at = now - timedelta(days=5.5)
    pg_session.add(UserApp(user_id=member.id, app="cm", status="active", role="member"))
    pg_session.add(CmWaitlist(user_id=member.id, created_at=member.created_at, updated_at=now, step=1))
    await pg_session.flush()
    (await pg_session.get(CmWaitlist, withdrawn.id)).invited_at = now - timedelta(days=1)   # accès donné puis retiré
    pg_session.add(Bot(owner_user_id=with_bot.id, name="Bot"))
    await pg_session.commit()
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", "team@t.dev")

    for setting, value in (("CM_APP_AVAILABLE", True), ("CM_APP_MAINTENANCE", True)):
        monkeypatch.setattr(settings, setting, value)
        assert await cm_waitlist_purge.confirm_reminders_due(pg_session, now=now) == 0
        monkeypatch.setattr(settings, setting, False)
    assert _reminders(beta) == []

    assert await cm_waitlist_purge.confirm_reminders_due(pg_session, now=now) == 1
    assert await cm_waitlist_purge.confirm_reminders_due(pg_session, now=now) == 0
    assert _reminders(beta) == ["due@t.dev"]
    assert (await pg_session.get(CmWaitlist, due.id)).confirm_reminded_at is not None
    # Deux jours après le rappel, les règles de la purge (SQL puis Python) retiennent le compte prévenu, et lui seul :
    # le compte désactivé n'est ni prévenu ni supprimé.
    ids = await cm_waitlist_purge._candidates(pg_session, now + timedelta(days=2), 0)
    kept = [i for i in ids if await cm_waitlist_purge.still_waiting(pg_session, await pg_session.get(User, i))]
    assert kept == [due.id] and inactive.id not in ids


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_number_follows_signup_order_among_confirmed_accounts(pg_session, beta):
    """Numéro pas figé : un compte inscrit plus tôt qui confirme plus tard passe devant et décale de 1 l'autre."""
    early = await _user(pg_session, "early@t.dev")
    late = await _user(pg_session, "late@t.dev", verified=True)
    await pg_session.commit()
    async with _Client(pg_session) as c:
        assert (await c.as_(early).get("/api/cm/launch/me")).json()["position"] is None
        assert (await c.as_(late).get("/api/cm/launch/me")).json()["position"] == 478
        await _confirm(c, early)
        assert (await c.as_(early).get("/api/cm/launch/me")).json()["position"] == 478
        late_me = (await c.as_(late).get("/api/cm/launch/me")).json()
        assert (late_me["position"], late_me["total"]) == (479, 2)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unconfirmed_chrono_is_left_out_of_speed(pg_session, beta):
    """Un non confirmé avec un chrono n'entre ni dans `speed.count` ni dans `faster_than` d'un confirmé."""
    now = utcnow()
    users = [await _user(pg_session, f"c{i}@t.dev", verified=True) for i in range(5)]
    slow_bot = await _user(pg_session, "slow-bot@t.dev")
    for i, u in enumerate(users):
        pg_session.add(CmWaitlist(user_id=u.id, created_at=now, updated_at=now, filled_at=now, step=7,
                                  active_ms=10_000 * (i + 1), welcomed_at=now))
    pg_session.add(CmWaitlist(user_id=slow_bot.id, created_at=now, updated_at=now, filled_at=now, step=7,
                              active_ms=999_000))
    await pg_session.commit()
    async with _Client(pg_session) as c:
        fastest = (await c.as_(users[0]).get("/api/cm/launch/me")).json()["speed"]
        assert fastest == {"faster_than": 100, "count": 5}
        assert (await c.as_(users[4]).get("/api/cm/launch/me")).json()["speed"] == {"faster_than": 0, "count": 5}
        assert (await c.as_(slow_bot).get("/api/cm/launch/me")).json()["speed"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_ticket_task_does_nothing_when_cm_is_open_and_skips_active_members(pg_session, beta, monkeypatch):
    now = utcnow()
    waiting = await _user(pg_session, "waiting@t.dev", verified=True)
    member = await _user(pg_session, "member@t.dev", verified=True)
    pg_session.add(UserApp(user_id=member.id, app="cm", status="active", role="member"))
    for u in (waiting, member):
        pg_session.add(CmWaitlist(user_id=u.id, created_at=now, updated_at=now, filled_at=now, step=7))
    await pg_session.commit()
    # Membre actif de cm : hors de la sélection SQL, il n'occupe pas la limite du lot.
    assert [u.email for _, u in await launch_service.tickets_due(pg_session)] == ["waiting@t.dev"]
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", True)
    assert await launch_service.send_tickets_due(pg_session) == 0
    assert _tickets(beta) == []
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)
    assert await launch_service.send_tickets_due(pg_session) == 1
    assert [m["to"] for m in _tickets(beta)] == [["waiting@t.dev"]]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_request_finished_during_maintenance_gets_its_ticket_after_maintenance(pg_session, beta, monkeypatch):
    """Pendant la maintenance, la demande se finalise (route ouverte) sans ticket ; la tâche de chaque minute
    l'envoie une fois la maintenance finie."""
    u = await _user(pg_session, "pendant@t.dev", verified=True)
    await pg_session.commit()
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", True)
    async with _Client(pg_session) as c:
        r = await c.as_(u).put("/api/cm/launch/me", json={"role": "cm"})
        assert r.status_code == 200 and r.json()["entry"]["filled_at"] is not None
    assert await launch_service.send_tickets_due(pg_session) == 0
    assert _tickets(beta) == []
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", False)
    assert await launch_service.send_tickets_due(pg_session) == 1
    assert [m["to"] for m in _tickets(beta)] == [["pendant@t.dev"]]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_failing_waitlist_step_does_not_stop_the_next_ones(pg_session, beta, monkeypatch):
    calls = []

    async def boom(db):
        raise RuntimeError("panne")

    async def record(db, *a, **kw):
        calls.append("ok")
        return 0
    monkeypatch.setattr(launch_reminders, "remind_due", boom)
    monkeypatch.setattr(launch_service, "send_tickets_due", boom)
    monkeypatch.setattr(cm_waitlist_purge, "confirm_reminders_due", record)
    monkeypatch.setattr(launch_reminders, "notify_admins_due", record)
    await cm_jobs.waitlist_reminders(pg_session)
    assert calls == ["ok", "ok"]
