"""Programmation des clips par une automatisation (services/bricks/_clip_schedule.py) et modèle « clipper »
(clip_templates.py) : de bout en bout depuis le webhook signé (lancer, attendre, pour chaque clip programmer), une
publication par clip au prochain créneau libre, TikTok en brouillon, textes sans Claude, clip déjà programmé jamais
repris, refus du planning, contrôles à l'enregistrement. Vraie base jetable, vraie vidéo (ffmpeg), catalogue réel ;
processus de travail, DNS, Claude et départs simulés."""
import copy
import shutil
import subprocess
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chain_helpers import make_user, runs_of, steps_of
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmPost, CmTarget
from src.models.cm_chain import CmChainProduced, CmChainRun
from src.models.tiktok import TikTokAccount
from src.models.youtube import YouTubeAccount
from src.cm.apps.clip import config, jobs, notify, pipeline, publications, publish_kit, store
from src.services import cm_bricks, cm_events, cm_jobs, safe_fetch
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain.hooks import service as cm_chain_hooks
from src.cm.apps.content.posts import create as cm_post_create
from src.cm.core import push as cm_push
from src.cm.core import tenant as cm_tenant
from src.services import youtube_service as yt
from src.services.bricks import _clip_schedule, _clip_start
from src.services.cm_bricks_check import check_template
from src.cm.apps.chain.vars import iso
from src.services.crypto import encrypt_secret

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio,
              pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")]

URL = "https://www.youtube.com/watch?v=abc123"
TEXTS = {"tiktok": {"caption": "La chute finale", "hashtags": ["#chute"]},
         "youtube": {"title": "La chute la plus drôle", "description": "Extrait.\n\n#Shorts", "tags": ["chute"]},
         "instagram": {"caption": "La chute finale #chute"}, "facebook": {"description": "La chute finale"}}


@pytest.fixture
def env(pg_session, pg_engine, monkeypatch, tmp_path):
    for name, sub in (("ROOT", ""), ("JOBS", "jobs"), ("UPLOADS", "uploads"), ("MODELS", "models"),
                      ("SETTINGS_FILE", "settings.json"), ("HEAVY_LOCK", ".heavy.lock")):
        monkeypatch.setattr(config, name, tmp_path / sub if sub else tmp_path)
    calls = {"launched": [], "targets": []}
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": calls["launched"].append(job_id))
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: None)
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: calls["targets"].append(target_id))

    async def notify_person(db, user_id, kind, **kw):
        return None
    monkeypatch.setattr(cm_push, "notify_person", notify_person)

    async def public_ip(url):
        return "93.184.216.34"
    monkeypatch.setattr(safe_fetch, "resolve_public_ip", public_ip)

    def no_claude(*a, **kw):
        raise AssertionError("aucun appel de Claude pour programmer un clip")
    monkeypatch.setattr(publish_kit, "ask_texts", no_claude)
    sessions = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(_clip_start, "AsyncSessionLocal", sessions)
    monkeypatch.setattr(_clip_schedule, "AsyncSessionLocal", sessions)
    monkeypatch.setattr(settings, "DATABASE_URL", pg_session.bind.url.render_as_string(hide_password=False))
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    for name, value in (("TIKTOK_CLIENT_KEY", "ck"), ("TIKTOK_CLIENT_SECRET", "cs"),
                        ("YOUTUBE_CLIENT_ID", "cid.apps.googleusercontent.com"), ("YOUTUBE_CLIENT_SECRET", "gs")):
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    return calls


class _Space:
    """Admin de CM, son tiroir, un compte TikTok et une chaîne YouTube qui publient."""

    async def make(self, db, email="clip@example.test"):
        self.db = db
        self.user = await make_user(db, email)
        now = utcnow()
        self.tiktok = TikTokAccount(owner_user_id=self.user.id, connected_by_user_id=self.user.id, open_id=f"o-{email}",
                                    display_name="studio", scopes="user.info.basic,video.upload,video.publish",
                                    access_token_enc=encrypt_secret("a"), refresh_token_enc=encrypt_secret("r"),
                                    access_token_expires_at=now + timedelta(hours=10),
                                    refresh_token_expires_at=now + timedelta(days=300))
        self.youtube = YouTubeAccount(owner_user_id=self.user.id, connected_by_user_id=self.user.id,
                                      channel_id=f"UC-{email}", title="Chaîne",
                                      scopes=f"{yt.SCOPE_UPLOAD} {yt.SCOPE_READONLY}",
                                      access_token_enc=encrypt_secret("y"), refresh_token_enc=encrypt_secret("r"),
                                      access_token_expires_at=now + timedelta(minutes=50))
        db.add_all([self.tiktok, self.youtube])
        await db.commit()
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    @property
    def accounts(self):
        return [f"tiktok:{self.tiktok.id}", f"youtube:{self.youtube.id}"]

    def ctx(self, path=(0,), dry=False):
        return cm_bricks.RunContext(db=self.db, tenant=self.tenant, owner=self.user, rule_id=None, run_id=None,
                                    path=path, dry=dry)


def _video(path, seconds=4):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"testsrc=size=360x640:rate=30:duration={seconds}", "-f", "lavfi", "-i",
                    f"sine=frequency=440:duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", "-movflags", "+faststart", str(path)], check=True)


def _cover(path):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:size=360x640", "-frames:v", "1",
                    str(path)], check=True)


def _rendered(job_id, clips=None):
    """Projet terminé avec ses clips rendus (fichier du clip, couverture du premier)."""
    clips = clips or [
        {"id": "c1", "start": 0, "end": 4, "title": "La chute", "caption": "Il tombe", "hashtags": ["#chute"],
         "score": 90, "status": "done", "texts": TEXTS},
        {"id": "c2", "start": 10, "end": 14, "title": "Le fou rire", "caption": "Ils rient", "hashtags": ["#rire"],
         "score": 70, "status": "done"}]
    for c in clips:
        _video(store.job_dir(job_id) / "clips" / c["id"] / "clip.mp4")
    _cover(store.job_dir(job_id) / "clips" / clips[0]["id"] / "cover.jpg")
    store.patch_job(job_id, status="done", heartbeat=store.now(), clips=clips, language="fr")
    return clips


def _manual_job(user_id):
    job = store.new_job({"kind": "url", "url": URL, "title": "Match"}, jobs.defaults(), owner_user_id=user_id)
    _rendered(job["id"])
    return job["id"]


def _item(job_id, clip_id="c1"):
    return {"job_id": job_id, "clip_id": clip_id, "title": "La chute", "score": 90, "duration": 4.0}


def _brick(key):
    return next(b for b in cm_bricks.catalog() if b.key == key)


def _template_definition(accounts):
    t = next(x for x in cm_bricks.templates() if x.key == "clip.clipper")
    definition = copy.deepcopy(t.definition)
    definition["steps"][2]["steps"][0]["params"]["accounts"] = accounts
    return definition


async def _posts(db, job_id):
    rows = (await db.execute(select(CmPost).where(CmPost.ref.startswith(f"proto-cut/{job_id}/"))
                             .order_by(CmPost.ref))).scalars().all()
    return [(p, (await db.execute(select(CmTarget).where(CmTarget.post_id == p.id)
                                  .order_by(CmTarget.platform))).scalars().all()) for p in rows]


async def test_link_from_the_signed_webhook_becomes_scheduled_clips(pg_session, env):
    s = await _Space().make(pg_session)
    rule = await cm_chain.create_rule(pg_session, s.user, s.tenant, title="clipper", enabled=True,
                                      definition=_template_definition(s.accounts))
    await pg_session.commit()
    hook, shown = await cm_chain_hooks.create(pg_session, s.tenant, rule.id, "signed")
    assert hook.mode == "signed" and shown["secret"]
    await cm_events.emit(pg_session, "chain.hook.received", drawer=(None, s.user.id), subject=("chain_hook", hook.id),
                         data={"rule_id": rule.id, "hook_id": hook.id, "vars": {"video_url": URL},
                               "at": iso(utcnow())})
    await pg_session.commit()
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting", run.error
    (job,) = store.list_jobs(s.user.id)
    assert job["options"]["review"] is True

    _rendered(job["id"])
    await pg_session.execute(update(CmChainRun).where(CmChainRun.id == run.id)
                             .values(resume_at=utcnow() - timedelta(seconds=1)))
    await pg_session.commit()
    await cm_chain_engine.tick(pg_session)
    run = (await runs_of(pg_session, rule.id))[-1]
    assert run.status == "succeeded", run.error
    scheduled = [st for st in await steps_of(pg_session, run.id) if st.brick_key == "clip.clip.schedule"]
    assert [st.output["state"] for st in scheduled] == ["scheduled", "scheduled"]

    posts = await _posts(pg_session, job["id"])
    assert [p.ref for p, _ in posts] == [f"proto-cut/{job['id']}/c1", f"proto-cut/{job['id']}/c2"]
    (first, first_targets), (second, second_targets) = posts
    assert [t.platform for t in first_targets] == ["tiktok", "youtube"] == [t.platform for t in second_targets]
    assert all(t.status == "SCHEDULED" for _, ts in posts for t in ts) and env["targets"] == []
    assert first_targets[0].options["mode"] == "draft" and second_targets[0].options["mode"] == "draft"
    assert first_targets[1].options["title"] == "La chute la plus drôle"
    assert second_targets[1].options["title"] == "Le fou rire" and second.caption == "Ils rient\n\n#rire"
    assert first.cover_path and not second.cover_path
    assert first_targets[0].scheduled_at < second_targets[0].scheduled_at
    assert first_targets[0].scheduled_at == first_targets[1].scheduled_at

    produced = {tuple(p) for p in (await pg_session.execute(
        select(CmChainProduced.object_kind, CmChainProduced.object_id).where(CmChainProduced.run_id == run.id))).all()}
    assert {("post", first.id), ("post", second.id)} | {("target", t.id) for _, ts in posts for t in ts} <= produced
    seen = store.read_job(job["id"])
    await publications.attach(pg_session, [seen])
    assert [c["publication"]["state"] for c in seen["clips"]] == ["scheduled", "scheduled"]


async def test_a_clip_already_scheduled_is_never_scheduled_twice(pg_session, env):
    s = await _Space().make(pg_session)
    job_id = _manual_job(s.user.id)
    brick = _brick("clip.clip.schedule")
    params = {"clip": _item(job_id), "accounts": s.accounts}
    first = await brick.run(s.ctx(), params)
    assert first.status == "ok" and first.output["state"] == "scheduled", first
    assert first.produced[0] == ("post", first.output["post.id"]) and len(first.produced) == 3
    again = await brick.run(s.ctx(), params)
    assert (again.status, again.output["state"], again.output["post.id"]) == ("ok", "already", first.output["post.id"])
    assert again.produced == () and len(await _posts(pg_session, job_id)) == 1

    store.update_job(job_id, lambda j: j["clips"][0].update(created_at=store.now() + 3600))
    older = await brick.run(s.ctx(), params)
    assert older.status == "failed" and older.reason == _clip_schedule.OLDER_POST
    assert len(await _posts(pg_session, job_id)) == 1


@pytest.mark.parametrize("error, status, reason", [
    (cm_post_create.DailyLimit(429, "Limite atteinte."), "skipped", "quota"),
    (cm_post_create.StorageFull(409, "Stockage Chapote plein."), "failed", "Stockage Chapote plein."),
    (cm_post_create.AccessRefused(403, "Pas le droit."), "skipped", "access_removed"),
    (cm_post_create.VideoRefused(400, "Vidéo trop longue pour TikTok."), "failed", "Vidéo trop longue pour TikTok."),
])
async def test_planner_refusals(pg_session, env, monkeypatch, error, status, reason):
    s = await _Space().make(pg_session)
    job_id = _manual_job(s.user.id)

    async def refuse(*a, **kw):
        raise error
    monkeypatch.setattr(cm_post_create, "create_video_post", refuse)
    out = await _brick("clip.clip.schedule").run(s.ctx(), {"clip": _item(job_id), "accounts": s.accounts})
    assert (out.status, out.reason, out.output["state"]) == (status, reason, "refused")
    assert out.output["message"] == error.message and out.produced == ()


async def test_clip_of_another_person_unrendered_or_unreadable_and_account_out_of_reach(pg_session, env):
    s = await _Space().make(pg_session)
    other = await _Space().make(pg_session, "autre@example.test")
    theirs = _manual_job(other.user.id)
    mine = _manual_job(s.user.id)
    store.update_job(mine, lambda j: j["clips"][1].update(status="error"))
    brick = _brick("clip.clip.schedule")
    cases = [(_item(theirs), s.accounts, ("skipped", "not_found")),
             (_item(mine, "c2"), s.accounts, ("skipped", "not_found")),
             (_item(mine, "c9"), s.accounts, ("skipped", "not_found")),
             ({"job_id": mine}, s.accounts, ("failed", "invalid")),
             (_item(mine), [f"tiktok:{other.tiktok.id}"], ("skipped", "access_removed"))]
    for clip, accounts, expected in cases:
        out = await brick.run(s.ctx(), {"clip": clip, "accounts": accounts})
        assert (out.status, out.reason) == expected, clip
    assert await _posts(pg_session, mine) == [] and await _posts(pg_session, theirs) == []


async def test_trial_reads_the_next_slot_without_writing(pg_session, env):
    s = await _Space().make(pg_session)
    job_id = _manual_job(s.user.id)
    out = await _brick("clip.clip.schedule").dry_run(s.ctx(dry=True), {"clip": _item(job_id), "accounts": s.accounts,
                                                                        "per_day": 2, "from": "10:00", "to": "20:00"})
    assert out.status == "ok" and out.output["state"] == "scheduled" and out.output["post.id"] is None
    assert out.output["scheduled_at"] and await _posts(pg_session, job_id) == []


async def test_accounts_and_hours_checked_when_saving(pg_session, env):
    s = await _Space().make(pg_session)
    bricks = {b.key: b for b in cm_bricks.catalog() if cm_bricks.usable(b)}
    for accounts, extra, message in (
            (["threads:1"], {}, _clip_schedule.ONLY_CLIP_PLATFORMS),
            ([f"tiktok:{s.tiktok.id}", f"tiktok:{s.tiktok.id}"], {}, _clip_schedule.SAME_ACCOUNT),
            (s.accounts, {"from": "9h"}, _clip_schedule.HHMM_TEXT),
            (s.accounts, {"from": "10:00", "to": "10:15"}, _clip_schedule.RANGE_TEXT)):
        definition = _template_definition(accounts)
        definition["steps"][2]["steps"][0]["params"].update(extra)
        with pytest.raises(HTTPException) as refused:
            cm_chain.check_definition(definition, bricks, activating=True)
        assert refused.value.status_code == 422 and refused.value.detail["message"] == message


async def test_clipper_template_is_for_clippers_and_asks_only_for_the_accounts(pg_session, env):
    t = next(x for x in cm_bricks.templates() if x.key == "clip.clipper")
    assert check_template(t) == [] and t.jobs == ("clipper",)
    assert cm_bricks.template_bricks(t) == ["chain.hook.received", "clip.job.start", "clip.job.wait",
                                            "chain.flow.for_each", "clip.clip.schedule"]
    bricks = {b.key: b for b in cm_bricks.catalog() if cm_bricks.usable(b)}
    cm_chain.check_definition(t.definition, bricks, activating=False)
    with pytest.raises(HTTPException) as refused:
        cm_chain.check_definition(t.definition, bricks, activating=True)
    assert refused.value.detail["path"].endswith("params.accounts")
    assert cm_chain_hooks.publishes(t.definition)
