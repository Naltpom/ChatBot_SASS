"""Événements des projets de Proto Cut (clip/notify.py) : `clip.job.review`, `clip.job.done` et `clip.job.blocked`
écrits dans cm_events une fois par passage, avec la clé d'unicité de la notification ; sujet `clip_job` (empreinte de
l'id), tiroir d'une personne (celle du projet, N pour un tiroir partagé -N, le propriétaire d'une équipe) ; rien pour
un projet lancé, repris ou programmé ; écrits même si la notification échoue. Vraie base jetable, notification
remplacée par une fonction qui note l'appel."""
import pytest
from sqlalchemy import select

from src.core.config import settings
from src.models.cm_events import CmEvent
from src.models.user import Organization, User
from src.cm.apps.clip import jobs, notify
from src.cm.core import push as cm_push

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

JOB_ID = "20261207-101500-a1b2c3"
OWNER = 41


@pytest.fixture
def sent(monkeypatch, pg_session):
    monkeypatch.setattr(settings, "DATABASE_URL", pg_session.bind.url.render_as_string(hide_password=False))
    calls = []

    async def notify_person(db, user_id, kind, **kw):
        calls.append((user_id, kw["data"]["event"], kw["ref"]))
    monkeypatch.setattr(cm_push, "notify_person", notify_person)
    return calls


def _job(**extra):
    clips = [{"id": "c1", "start": 10, "end": 40.25, "title": "Un", "score": 82, "status": "done"},
             {"id": "c2", "start": 50, "end": 80, "title": "Deux", "score": 60, "status": "error"}]
    return {"id": JOB_ID, "owner_user_id": OWNER, "runs": 1, "resumes": 0, "clips": clips, "options": {},
            "source": {"title": "Ma vidéo", "url": "https://www.youtube.com/watch?v=abc"}, **extra}


async def _rows(db):
    return (await db.execute(select(CmEvent).order_by(CmEvent.id))).scalars().all()


async def test_done_written_once_per_pass(sent, pg_session):
    job = _job()
    await notify._send(OWNER, job, "done", "")
    await notify._send(OWNER, job, "done", "")
    rows = await _rows(pg_session)
    assert len(rows) == 1
    e = rows[0]
    assert (e.key, e.subject_kind, e.subject_id) == ("clip.job.done", "clip_job", jobs.subject_id(JOB_ID))
    assert (e.organization_id, e.owner_user_id) == (None, OWNER)
    assert e.dedup == f"protocut:{JOB_ID}:done:0:1" == sent[0][2]
    assert e.data["job_id"] == JOB_ID and e.data["title"] == "Ma vidéo" and e.data["count"] == 1
    assert e.data["link"] == f"/clip-maker/{JOB_ID}"
    assert e.data["clips"] == [{"job_id": JOB_ID, "clip_id": "c1", "title": "Un", "score": 82, "duration": 30.2}]
    assert len(sent) == 2

    await notify._send(OWNER, {**job, "runs": 2}, "done", "")
    assert [r.dedup for r in await _rows(pg_session)] == [f"protocut:{JOB_ID}:done:0:1", f"protocut:{JOB_ID}:done:0:2"]


async def test_review_and_blocked_in_the_drawer_of_a_person(sent, pg_session):
    chain = {"rule_id": 7, "run_id": 42, "org_id": -3, "ref": "chain/7/42/0"}
    await notify._send(OWNER, _job(chain=chain), "review", "")
    await notify._send(OWNER, _job(options={"auto_schedule": {"org_id": -9}}, error="Relais du PC injoignable"),
                       "blocked", "")
    review, blocked = await _rows(pg_session)
    assert (review.key, review.organization_id, review.owner_user_id) == ("clip.job.review", None, 3)
    assert review.data["count"] == 2 and "clips" not in review.data and "source_url" not in review.data
    assert (blocked.key, blocked.organization_id, blocked.owner_user_id) == ("clip.job.blocked", None, 9)
    assert blocked.data["error"] == "Relais du PC injoignable" and blocked.data["count"] == 1
    assert {r.subject_id for r in (review, blocked)} == {jobs.subject_id(JOB_ID)}


async def test_team_id_is_the_drawer_of_its_owner(sent, pg_session):
    boss = User(email="boss@example.test", hashed_password="x", name="Boss", is_active=True)
    pg_session.add(boss)
    await pg_session.flush()
    team = Organization(name="Équipe", owner_user_id=boss.id)
    pg_session.add(team)
    await pg_session.commit()
    await notify._send(OWNER, _job(options={"auto_schedule": {"org_id": team.id}}), "done", "")
    await notify._send(OWNER, _job(runs=2, options={"auto_schedule": {"org_id": 999_999}}), "done", "")
    known, unknown = await _rows(pg_session)
    assert (known.organization_id, known.owner_user_id) == (None, boss.id)
    assert (unknown.organization_id, unknown.owner_user_id) == (None, OWNER)


async def test_no_event_for_started_resumed_scheduled(sent, pg_session):
    for event in ("started", "resumed", "scheduled", "schedule_failed"):
        await notify._send(OWNER, _job(), event, "2 clips")
    assert await _rows(pg_session) == []
    assert [s[1] for s in sent] == ["started", "resumed", "scheduled", "schedule_failed"]


async def test_event_kept_when_the_notification_fails(sent, pg_session, monkeypatch):
    async def broken(db, user_id, kind, **kw):
        raise RuntimeError("notification en panne")
    monkeypatch.setattr(cm_push, "notify_person", broken)
    with pytest.raises(RuntimeError):
        await notify._send(OWNER, _job(), "done", "")
    assert [r.key for r in await _rows(pg_session)] == ["clip.job.done"]


async def test_send_from_another_thread(sent, pg_session):
    notify.send(_job(), "blocked", "Lien refusé", wait=True)
    rows = await _rows(pg_session)
    assert [(r.key, r.data["error"]) for r in rows] == [("clip.job.blocked", "Lien refusé")]
    assert sent == [(OWNER, "blocked", f"protocut:{JOB_ID}:blocked:0:1")]
