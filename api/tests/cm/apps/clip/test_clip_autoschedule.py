"""Proto Cut, programmation automatique des clips (option `auto_schedule`) : placement dans les créneaux de clips libres
(mêmes créneaux que daySlots de shared/cm-core/apps/clip/jobs/clip.ts, seuls les clips comptent, maintenant + 20 min, fuseau du
projet), publication créée par clip (référence, une cible par compte, textes dans les options, miniature Instagram et
TikTok), jamais deux fois, refus gardés sur le clip, clip à revoir jamais programmé. Vraie base jetable, vraie vidéo
(ffmpeg), Claude simulé."""
import asyncio
import json
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import select

from real_db import test_database_url as _test_db_url
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import POST_READY, T_CANCELLED, T_SCHEDULED, CmPost, CmTarget

from helpers.cm import _ig_api, cmenv, meta  # noqa: F401  (fixtures)
from helpers.clip_ai_settings import BASE, KEY, pc  # noqa: F401  (fixture)
from helpers.tiktok import _user, tiktok  # noqa: F401  (fixture)
from helpers.tiktok import _account as _tt_account
from helpers.youtube import _account as _yt_account
from helpers.youtube import google  # noqa: F401  (fixture)

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
PARIS = ZoneInfo("Europe/Paris")
USAGE = SimpleNamespace(input_tokens=500, output_tokens=80, cache_read_input_tokens=0, cache_creation_input_tokens=0)
TEXTS = {"tiktok": {"caption": "Il n'a pas vu venir la fin #foot",
                    "hashtags": ["#but", "football", "#ligue1", "#match", "#sport", "#extra"]},
         "youtube": {"title": "Le but le plus fou de la saison, regardez jusqu'au bout " * 3,
                     "description": "Extrait du match commenté.", "tags": ["football", "but"]},
         "instagram": {"caption": "La fin est folle.", "hashtags": ["foot", "but"]},
         "facebook": {"description": "La fin est folle. #foot"}}
COVER = {"frame": 2, "text": "Il n'a rien vu venir", "position": "middle", "reason": "action lisible"}


class Claude:
    """Claude simulé pour les textes et la miniature ; garde chaque requête."""

    def __init__(self, monkeypatch, texts=TEXTS, cover=COVER, fail=()):
        import anthropic

        from src.cm.apps.clip import publish_kit
        self.calls: list[tuple[str, dict]] = []
        claude = self

        class Messages:
            def create(self, **kw):
                kind = {publish_kit.TEXTS_SYSTEM: "textes", publish_kit.COVER_SYSTEM: "miniature"}[kw["system"]]
                claude.calls.append((kind, kw))
                if kind in fail:
                    raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.test"))
                data = texts if kind == "textes" else cover
                return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(data))],
                                       model=kw["model"], usage=USAGE)

        class Client:
            def __init__(self, **kw):
                self.beta = SimpleNamespace(messages=Messages())
        monkeypatch.setattr(anthropic, "Anthropic", Client)

    def of(self, kind):
        return [kw for k, kw in self.calls if k == kind]


def _paris(day: date, hh: int, mm: int) -> datetime:
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=PARIS)


# --------------------------------------------------------------------------- placement (sans base)

def test_day_slots_are_those_of_clip_ts():
    """Mêmes créneaux que daySlots de clip.ts : 3 par jour de 9 h à 21 h = 11 h 07, 15 h 07, 19 h 07 ; arrondi à 5 min
    comme Math.round (moitié vers le haut)."""
    from src.cm.apps.clip import autoschedule
    assert autoschedule.day_slots(540, 1260, 3) == [667, 907, 1147]
    assert autoschedule.day_slots(420, 1260, 5) == [505, 670, 847, 1010, 1175]
    assert autoschedule.day_slots(0, 25, 1) == [15]


def test_first_slot_is_twenty_minutes_ahead():
    """CA14 : clips prêts à 14 h 55 → rien à 15 h 07 (moins de 20 min) ; premier clip à 19 h 07 le jour même."""
    from src.cm.apps.clip import autoschedule
    today = date(2026, 12, 10)
    now = _paris(today, 14, 55)
    got = autoschedule.plan(2, today=today, start=540, end=1260, per_day=3, existing=[[], []],
                            not_before=now + autoschedule.LEAD, tz=PARIS)
    assert got == [_paris(today, 19, 7), _paris(today + timedelta(days=1), 11, 7)]


def test_slots_are_in_the_project_time_zone():
    """CA15 : plage choisie dans le fuseau de l'appareil (Europe/Paris), serveur en UTC → heure UTC = heure de Paris
    moins une heure en décembre ; un autre fuseau donne les mêmes heures locales, pas les mêmes heures UTC."""
    from src.cm.apps.clip import autoschedule
    today = date(2026, 12, 10)
    for tz, utc_hour in ((PARIS, 10), (ZoneInfo("America/New_York"), 16)):
        now = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)
        got = autoschedule.plan(1, today=today, start=540, end=1260, per_day=3, existing=[[]],
                                not_before=now + autoschedule.LEAD, tz=tz)[0]
        assert (got.astimezone(tz).hour, got.astimezone(tz).minute) == (11, 7)
        assert (got.astimezone(timezone.utc).hour, got.astimezone(timezone.utc).minute) == (utc_hour, 7)


def test_without_option_nothing_is_scheduled(pc):
    """CA23 : projet sans `auto_schedule` (app qui ne connaît pas la case) → aucune programmation, rien de lu."""
    from src.cm.apps.clip import pipeline, store
    jid = store.new_job({"kind": "url", "url": "https://x.test/v", "title": "V"}, {"auto_settings": True})["id"]
    store.update_job(jid, lambda j: j.update(clips=[{"id": "c1", "start": 0, "end": 4, "status": "done",
                                                     "ai_review": {"ok": True}}]))
    pipeline.step_publish(pipeline.Job(jid))
    assert "auto_schedule" not in store.raw_job(jid)["clips"][0]


def test_clips_validated_one_by_one_are_scheduled_one_by_one(pc, monkeypatch):
    """« Je valide les moments avant le rendu » : chaque clip validé est programmé dès qu'il est rendu et relu."""
    from src.cm.apps.clip import autoschedule, pipeline, store
    jid = store.new_job({"kind": "url", "url": "https://x.test/v", "title": "V"},
                        {"auto_settings": True, "auto_schedule": {"accounts": []}})["id"]
    store.update_job(jid, lambda j: j.update(status="review", clips=[
        {"id": "c1", "start": 0, "end": 4, "status": "todo"}, {"id": "c2", "start": 5, "end": 9, "status": "draft"}]))
    seen = []

    def render(job, only=None):
        store.update_job(jid, lambda j: [c.update(status="done") for c in j["clips"] if c["id"] == only])
        seen.append(("rendu", only))
    monkeypatch.setattr(pipeline, "step_render", render)
    monkeypatch.setattr(pipeline, "step_review", lambda job, only=None: seen.append(("relu", only)))
    monkeypatch.setattr(autoschedule, "run", lambda job, only=None: seen.append(("programmé", only)))
    pipeline.run_review(jid)
    assert seen == [("rendu", "c1"), ("relu", "c1"), ("programmé", "c1")]


def test_texts_follow_platform_rules_without_claude():
    """CA18 : sans réponse de Claude, textes tirés de la sélection, toujours dans les règles : TikTok 5 hashtags au plus
    en tout et légende sans hashtag, titre YouTube de 100 caractères au plus, #Shorts dans la description."""
    from src.cm.apps.clip import publish_kit
    clip = {"title": "Un titre très long " * 10, "caption": "La légende #un #deux",
            "hashtags": ["#a", "b", "#c", "#d", "#e", "#f"]}
    out = publish_kit.clean_texts(None, clip)
    assert out["tiktok"] == {"caption": "La légende", "hashtags": ["#a", "#b", "#c", "#d", "#e"]}
    assert len(out["youtube"]["title"]) <= 100 and out["youtube"]["title"].startswith("Un titre très long")
    assert out["youtube"]["description"] == "La légende\n\n#Shorts" and out["youtube"]["tags"] == ["a", "b", "c", "d", "e", "f"]
    assert out["instagram"]["caption"].startswith("La légende\n\n#a #b") and out["facebook"]["description"] == "La légende"
    raw = {"tiktok": {"caption": "#x #y #z texte #w #v #u", "hashtags": ["#t"]}}
    assert publish_kit.clean_texts(raw, clip)["tiktok"] == {"caption": "texte", "hashtags": ["#x", "#y", "#z", "#w", "#v"]}


def test_cover_text_never_covers_a_face():
    """CA19 : le texte de la miniature va là où Claude le demande, sauf s'il recouvre un visage détecté."""
    from src.cm.apps.clip import publish_kit
    face_top = [[0.35, 0.12, 0.3, 0.2]]
    assert publish_kit.safe_band("top", []) == "top"
    assert publish_kit.safe_band("top", face_top) == "bottom"
    assert publish_kit.safe_band("middle", face_top) == "middle"
    everywhere = [[0.1, 0.1, 0.8, 0.2], [0.1, 0.45, 0.8, 0.05], [0.1, 0.6, 0.8, 0.18]]
    assert publish_kit.safe_band("top", everywhere) == "middle"


def test_notification_texts():
    """Notifications « Clips programmés » et « Programmation ratée » : texte donné, envois distincts par texte."""
    from src.cm.apps.clip import notify
    job = {"id": "j1", "source": {"title": "Match"}, "runs": 1}
    assert notify._body(job, "scheduled", "2 clips programmés du 6 déc. à 15:07 au 6 déc. à 19:07") == \
        "« Match » : 2 clips programmés du 6 déc. à 15:07 au 6 déc. à 19:07"
    assert notify._ref(job, "scheduled", "a") != notify._ref(job, "scheduled", "b")
    assert notify._ref(job, "done", "a") == notify._ref(job, "done", "b") == "protocut:j1:done:0:1"
    assert notify.EVENTS["scheduled"] == "Clips programmés" and notify.EVENTS["schedule_failed"] == "Programmation ratée"


# --------------------------------------------------------------------------- placement sur le planning (vraie base)

async def _target(db, owner, ref, platform, account_id, at, status=T_SCHEDULED):
    post = CmPost(owner_user_id=owner.id, user_id=owner.id, title="Vidéo", video_size=10, status=POST_READY, ref=ref,
                  created_at=utcnow() - timedelta(minutes=5))
    db.add(post)
    await db.flush()
    db.add(CmTarget(post_id=post.id, platform=platform, account_id=account_id, status=status, options={},
                    scheduled_at=at.astimezone(timezone.utc).replace(tzinfo=None)))
    await db.flush()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_only_clips_count_when_placing(pg_session):
    """CA13 : comptes A et B, 3 par jour de 9 h à 21 h ; demain sur A un clip à 11 h 07 et une vidéo non clip à 15 h 07,
    sur B rien ; 5 clips → demain 15 h 07 et 19 h 07, puis après-demain 11 h 07, 15 h 07, 19 h 07. Un clip d'un autre
    compte et une cible de clip annulée ne comptent pas."""
    from src.cm.apps.clip import autoschedule
    u = await _user(pg_session, "a@t.dev")
    today = datetime.now(PARIS).date()
    tomorrow, after = today + timedelta(days=1), today + timedelta(days=2)
    await _target(pg_session, u, "proto-cut/autre/c9", "tiktok", 11, _paris(tomorrow, 11, 7))
    await _target(pg_session, u, None, "tiktok", 11, _paris(tomorrow, 15, 7))
    await _target(pg_session, u, "kiwi/video-1", "tiktok", 11, _paris(tomorrow, 19, 7))
    await _target(pg_session, u, "proto-cut/autre/c8", "tiktok", 99, _paris(tomorrow, 15, 7))
    await _target(pg_session, u, "proto-cut/autre/c7", "instagram", 12, _paris(tomorrow, 19, 7), status=T_CANCELLED)
    await pg_session.commit()
    opts = {"accounts": [{"platform": "tiktok", "account_id": 11}, {"platform": "instagram", "account_id": 12}],
            "per_day": 3, "from": "09:00", "to": "21:00", "tz": "Europe/Paris"}
    got = await autoschedule.free_slots(pg_session, opts, 5, _paris(today, 20, 0))
    assert [x.astimezone(PARIS) for x in got] == [
        _paris(tomorrow, 15, 7), _paris(tomorrow, 19, 7), _paris(after, 11, 7), _paris(after, 15, 7), _paris(after, 19, 7)]


# --------------------------------------------------------------------------- création des publications (vraie base)

def _video(path, seconds=4):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size=360x640:rate=30:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(path)], check=True)


def _job(owner_id, accounts, clips, tiktok=None):
    from src.cm.apps.clip import store
    store.save_settings({"anthropic_key": KEY, "model_suggest": "claude-haiku-5-5", "model_review": "claude-sonnet-5-5"})
    labels = [{**a, "label": f"{a['platform']} compte"} for a in accounts]
    opts = {"auto_settings": True, "montage": "ai", "review": False,
            "auto_schedule": {"org_id": None, "accounts": labels, "per_day": 3, "from": "09:00", "to": "21:00",
                              "tz": "Europe/Paris", "tiktok": tiktok or {}}}
    jid = store.new_job({"kind": "url", "url": "https://x.test/v", "title": "Match commenté", "duration": 600}, opts)["id"]
    full = [{"start": 0.0, "end": 4.0, "hook": "Regardez la fin", "caption": "Une fin folle", "hashtags": ["#foot"],
             "status": "done", "ai_review": {"ok": True, "problems": [], "fixed": False, "reviews": 1, "changes": {}},
             **c} for c in clips]
    store.update_job(jid, lambda j: j.update(clips=full, owner_user_id=owner_id, language="fr"))
    for c in full:
        _video(store.job_dir(jid) / "clips" / c["id"] / "clip.mp4")
    shutil.copy(store.job_dir(jid) / "clips" / full[0]["id"] / "clip.mp4", store.job_dir(jid) / "source.mp4")
    return jid


@pytest.fixture
def worker_db(monkeypatch):
    """Le processus de travail ouvre sa propre connexion : celle de la base de test."""
    monkeypatch.setattr(settings, "DATABASE_URL", _test_db_url())


@pytest.fixture
def notes(pc, monkeypatch):
    from src.cm.apps.clip import notify
    sent = []
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: sent.append((event, detail)))
    return sent


async def _three_accounts(db):
    u = await _user(db, "a@t.dev")
    tacc = await _tt_account(db, owner=u)
    iacc = await _ig_api(db, u)
    yacc = await _yt_account(db, owner=u)
    await db.commit()
    return u, [{"platform": "tiktok", "account_id": tacc.id}, {"platform": "instagram", "account_id": iacc.id},
               {"platform": "youtube", "account_id": yacc.id}]


async def _posts(db, jid):
    rows = (await db.execute(select(CmPost).where(CmPost.ref.startswith(f"proto-cut/{jid}/")).order_by(CmPost.id))).scalars()
    out = []
    for p in rows.all():
        await db.refresh(p)
        targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == p.id))).scalars().all()
        out.append((p, {t.platform: t for t in targets}))
    return out


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg absent")
async def test_clips_get_a_post_with_texts_and_cover(pg_session, cmenv, tiktok, meta, google, notes, worker_db,
                                                     monkeypatch):
    """CA16, CA18, CA19, CA20, CA22 : chaque clip relu et bon a sa publication (référence, une cible par compte, heure
    dans un créneau, `scheduled` du clip rempli), meilleure note d'abord ; textes de chaque réseau dans les options de sa
    cible ; miniature construite (couverture Instagram, collée à la fin du fichier pour TikTok, durée + 0,2 s au plus) ;
    clip à revoir jamais programmé et signalé ; appels « textes » et « miniature » relevés sur le projet."""
    from src.cm.apps.clip import autoschedule, costs, pipeline, store
    u, accounts = await _three_accounts(pg_session)
    jid = _job(u.id, accounts, [{"id": "c1", "title": "Le but", "score": 80}, {"id": "c2", "title": "La parade", "score": 90},
                                {"id": "c3", "title": "Le raté", "score": 95,
                                 "ai_review": {"ok": False, "problems": [{"kind": "face_cut", "detail": "Visage coupé."}],
                                               "fixed": True, "reviews": 2, "changes": {}}}],
               tiktok={"privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True})
    claude = Claude(monkeypatch)
    before = datetime.now(timezone.utc)
    await asyncio.to_thread(autoschedule.run, pipeline.Job(jid))

    posts = await _posts(pg_session, jid)
    assert [p.ref for p, _ in posts] == [f"proto-cut/{jid}/c2", f"proto-cut/{jid}/c1"]
    clips = {c["id"]: c for c in store.raw_job(jid)["clips"]}
    slots = set(autoschedule.day_slots(540, 1260, 3))
    times = []
    for post, targets in posts:
        assert set(targets) == {"tiktok", "instagram", "youtube"} and post.status == "READY"
        at = targets["tiktok"].scheduled_at
        assert {t.scheduled_at for t in targets.values()} == {at} and all(t.status == "SCHEDULED" for t in targets.values())
        local = at.replace(tzinfo=timezone.utc).astimezone(PARIS)
        assert local.hour * 60 + local.minute in slots and at.replace(tzinfo=timezone.utc) >= before + timedelta(minutes=19)
        times.append(at)
        tk, ig, yt = targets["tiktok"].options, targets["instagram"].options, targets["youtube"].options
        assert tk["title"].startswith("Il n'a pas vu venir la fin") and tk["title"].count("#") == 5
        assert tk["privacy_level"] == "PUBLIC_TO_EVERYONE" and tk["allow_comment"] is True
        assert post.duration_sec <= 4.0 + 0.2 + 0.001 and post.duration_sec >= 4.15
        assert int(post.duration_sec * 1000) - 200 <= tk["cover_timestamp_ms"] <= int(post.duration_sec * 1000)
        assert len(yt["title"]) <= 100 and yt["description"].endswith("#Shorts") and yt["tags"] == ["football", "but"]
        assert yt["made_for_kids"] is False and yt["default_language"] == "fr"
        assert ig["caption"] == "La fin est folle.\n\n#foot #but"
        with open(post.cover_path, "rb") as f:
            assert f.read(3) == b"\xff\xd8\xff"
        cid = post.ref.rsplit("/", 1)[1]
        assert clips[cid]["auto_schedule"]["state"] == "scheduled"
        assert clips[cid]["auto_schedule"]["post_id"] == post.id
        assert clips[cid]["scheduled"]["post_id"] == post.id and clips[cid]["scheduled"]["by"] == u.id
        assert clips[cid]["scheduled"]["at"] == at.isoformat(timespec="seconds") + "Z"
        assert clips[cid]["texts"]["tiktok"]["hashtags"] == ["#foot", "#but", "#football", "#ligue1", "#match"]
        assert clips[cid]["cover"]["position"] == "middle" and clips[cid]["cover"]["text"] == "Il n'a rien vu venir"
        assert (store.job_dir(jid) / "clips" / cid / "cover.jpg").exists()
        assert not (store.job_dir(jid) / "clips" / cid / "publish.mp4").exists()
    assert times[0] < times[1]
    assert clips["c3"]["auto_schedule"]["state"] == "review" and "Visage coupé" in clips["c3"]["auto_schedule"]["reason"]
    assert "scheduled" not in clips["c3"] and "texts" not in clips["c3"]
    events = dict(notes)
    assert events["scheduled"].startswith("2 clips programmés du ")
    assert events["schedule_failed"].startswith("1 clip non programmé") and "Le raté" in events["schedule_failed"]
    by_tool = costs.of_job(jid)["by_tool"]
    assert by_tool["textes"]["calls"] == 2 and by_tool["miniature"]["calls"] == 2
    assert {kw["model"] for kw in claude.of("textes")} == {"claude-haiku-5-5"}
    assert {kw["model"] for kw in claude.of("miniature")} == {"claude-sonnet-5-5"}
    assert sum(1 for b in claude.of("miniature")[0]["messages"][0]["content"] if b["type"] == "image") == 6


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg absent")
async def test_never_scheduled_twice(pg_session, cmenv, tiktok, notes, worker_db, monkeypatch):
    """CA17 : relance ou reprise (état du clip perdu après la création) → aucune seconde publication ; la publication
    existante est reconnue (409 duplicate_ref) et le clip noté « déjà programmé ». Claude injoignable : textes de la
    sélection et miniature sur l'accroche, publication faite quand même."""
    from src.cm.apps.clip import autoschedule, pipeline, store
    u = await _user(pg_session, "a@t.dev")
    tacc = await _tt_account(pg_session, owner=u)
    await pg_session.commit()
    jid = _job(u.id, [{"platform": "tiktok", "account_id": tacc.id}], [{"id": "c1", "title": "Le but", "score": 80}],
               tiktok={"privacy_level": "SELF_ONLY"})
    Claude(monkeypatch, fail=("textes", "miniature"))
    job = pipeline.Job(jid)
    await asyncio.to_thread(autoschedule.run, job)
    (post, targets), = await _posts(pg_session, jid)
    clip = store.raw_job(jid)["clips"][0]
    assert clip["texts"]["tiktok"] == {"caption": "Une fin folle", "hashtags": ["#foot"]}
    assert targets["tiktok"].options["title"] == "Une fin folle\n\n#foot"
    assert clip["cover"]["text"] == "Regardez la fin" and post.cover_path
    await asyncio.to_thread(autoschedule.run, job)
    store.update_job(jid, lambda j: j["clips"][0].pop("auto_schedule"))
    await asyncio.to_thread(autoschedule.run, job)
    assert [p.id for p, _ in await _posts(pg_session, jid)] == [post.id]
    state = store.raw_job(jid)["clips"][0]["auto_schedule"]
    assert state == {"state": "already", "reason": None, "post_id": post.id, "at": None}

    # Nouvelle sélection : un autre clip c1, plus récent que la publication, n'est pas « déjà programmé ».
    store.update_job(jid, lambda j: j["clips"][0].update(auto_schedule=None, created_at=store.now() + 60))
    await asyncio.to_thread(autoschedule.run, job)
    other = store.raw_job(jid)["clips"][0]["auto_schedule"]
    assert other["state"] == "failed" and "clip précédent" in other["reason"]
    assert [p.id for p, _ in await _posts(pg_session, jid)] == [post.id]
    store.update_job(jid, lambda j: j["clips"][0].pop("created_at"))

    # Reprise coupée entre la vérification et la création : le refus de la création donne le même résultat.
    async def free(*a):
        return None
    monkeypatch.setattr(autoschedule, "_existing_post", free)
    store.update_job(jid, lambda j: j["clips"][0].pop("auto_schedule"))
    await asyncio.to_thread(autoschedule.run, job)
    assert [p.id for p, _ in await _posts(pg_session, jid)] == [post.id]
    assert store.raw_job(jid)["clips"][0]["auto_schedule"] == state


async def _daily_limit(acc, monkeypatch):
    monkeypatch.setattr(settings, "CM_DAILY_POSTS", 0)


async def _reconnect(acc, monkeypatch):
    acc.needs_reconnect = True


async def _refused(acc, monkeypatch):
    from src.services import cm_service
    monkeypatch.setattr(cm_service, "check_video_for", lambda *a: "TikTok : vidéo refusée par la plateforme.")


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg absent")
@pytest.mark.parametrize("setup, fragment", [
    (_daily_limit, "publications créées par 24 h"),
    (_reconnect, "compte à reconnecter"),
    (_refused, "vidéo refusée par la plateforme"),
])
async def test_refusal_is_kept_and_project_finishes(pg_session, cmenv, tiktok, notes, worker_db, monkeypatch,
                                                    setup, fragment):
    """CA21 : limite par 24 h, compte à reconnecter ou vidéo refusée → clip non programmé, raison sur le clip et dans
    la notification ; le projet finit « Terminé »."""
    from src.cm.apps.clip import pipeline, store
    u = await _user(pg_session, "a@t.dev")
    tacc = await _tt_account(pg_session, owner=u)
    await pg_session.commit()
    jid = _job(u.id, [{"platform": "tiktok", "account_id": tacc.id}], [{"id": "c1", "title": "Le but", "score": 80}],
               tiktok={"privacy_level": "PUBLIC_TO_EVERYONE"})
    store.update_job(jid, lambda j: j["steps"].update({s: {"status": "done", "progress": 1.0} for s in j["steps"]}))
    await setup(tacc, monkeypatch)
    await pg_session.commit()
    Claude(monkeypatch)
    for name in ("step_source", "step_download", "step_transcribe", "step_analyze", "step_montage"):
        monkeypatch.setattr(pipeline, name, lambda job: None)
    await asyncio.to_thread(pipeline.run, jid, "full")
    j = store.raw_job(jid)
    assert j["status"] == "done" and j["message"] == "Terminé"
    state = j["clips"][0]["auto_schedule"]
    assert state["state"] == "failed" and fragment in state["reason"] and "scheduled" not in j["clips"][0]
    assert await _posts(pg_session, jid) == []
    events = dict(notes)
    assert fragment in events["schedule_failed"] and "done" in events


# --------------------------------------------------------------------------- contrôle des options (CA11)

@pytest.fixture
def admin_api(pg_session, pc):
    from fastapi import FastAPI

    from src.core.database import get_db
    from src.core.security import get_current_user
    from src.cm.apps.clip import store
    from src.cm.apps.clip.router import router
    store.save_settings({"anthropic_key": KEY})
    app = FastAPI()
    app.include_router(router)

    async def _db():
        yield pg_session
    holder = {}
    app.dependency_overrides[get_current_user] = lambda: holder["user"]
    app.dependency_overrides[get_db] = _db
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    client.holder = holder
    return client


def _schedule(accounts, **kw):
    return {"org_id": None, "accounts": accounts, "per_day": 3, "from": "09:00", "to": "21:00", "tz": "Europe/Paris",
            "tiktok": {"privacy_level": "PUBLIC_TO_EVERYONE"}, **kw}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_auto_schedule_options_are_checked(pg_session, admin_api, tiktok, meta, monkeypatch):
    """CA11 : 422 avec un message lisible pour chaque option refusée ; option acceptée gardée normalisée (libellé de
    chaque compte) ; seulement avec les réglages choisis par l'IA ; même contrôle pour une nouvelle sélection."""
    from src.cm.apps.clip import store
    u = await _user(pg_session, "admin@t.dev", is_platform_owner=True)
    other = await _user(pg_session, "b@t.dev")
    tacc = await _tt_account(pg_session, owner=u)
    iacc = await _ig_api(pg_session, u)
    foreign = await _tt_account(pg_session, owner=other, open_id="oid-2")
    stale = await _tt_account(pg_session, owner=u, open_id="oid-3", needs_reconnect=True)
    await pg_session.commit()
    admin_api.holder["user"] = u
    tk = {"platform": "tiktok", "account_id": tacc.id}
    ig = {"platform": "instagram", "account_id": iacc.id}
    cases = [
        (_schedule([]), "au moins un compte"),
        (_schedule([tk], per_day=0), "de 1 à 24"),
        (_schedule([tk], per_day=25), "de 1 à 24"),
        (_schedule([tk], **{"from": "10:00", "to": "10:20"}), "au moins 30 minutes"),
        (_schedule([tk], **{"from": "21:00", "to": "09:00"}), "au moins 30 minutes"),
        (_schedule([tk], **{"from": "9h", "to": "21:00"}), "HH:MM"),
        (_schedule([tk], tz="Mars/Olympus"), "fuseau horaire inconnu"),
        (_schedule([tk], tiktok={}), "TikTok : choisissez qui peut voir"),
        (_schedule([tk, {"platform": "tiktok", "account_id": foreign.id}]), "même espace"),
        (_schedule([{"platform": "tiktok", "account_id": stale.id}]), "publication impossible"),
        (_schedule([{"platform": "threads", "account_id": 1}]), "seuls les comptes"),
        (_schedule([tk, tk]), "deux fois"),
    ]
    async with admin_api as c:
        for body, fragment in cases:
            r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/v", "auto_settings": True,
                                                   "auto_schedule": body})
            assert r.status_code == 422 and fragment in r.json()["detail"], (body, r.text)
        r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/v", "auto_schedule": _schedule([tk])})
        assert r.status_code == 422 and "Clips + montage" in r.json()["detail"]
        assert store.list_jobs() == []

        r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/v", "auto_settings": True,
                                               "auto_schedule": _schedule([tk, ig], per_day=2)})
        assert r.status_code == 200, r.text
        got = r.json()["options"]["auto_schedule"]
        assert [a["label"].split(" ")[0] for a in got["accounts"]] == ["TikTok", "Instagram"]
        assert [{k: a[k] for k in ("platform", "account_id")} for a in got["accounts"]] == [tk, ig]
        assert {k: got[k] for k in ("org_id", "per_day", "from", "to", "tz")} == \
            {"org_id": None, "per_day": 2, "from": "09:00", "to": "21:00", "tz": "Europe/Paris"}
        assert got["tiktok"] == {"privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": False, "allow_duet": False,
                                 "allow_stitch": False, "is_aigc": False}

        jid = r.json()["id"]
        store.update_job(jid, lambda j: j.update(status="done", steps={**j["steps"], "transcribe": {"status": "done"}}))
        r = await c.post(f"{BASE}/jobs/{jid}/analyze", json={"auto_settings": True,
                                                             "auto_schedule": _schedule([tk], tz="Nowhere/Here")})
        assert r.status_code == 422 and "fuseau" in r.json()["detail"]
        r = await c.post(f"{BASE}/jobs/{jid}/analyze", json={"instructions": "Les buts seulement"})
        assert r.status_code == 200 and r.json()["options"]["auto_schedule"]["per_day"] == 2
        store.update_job(jid, lambda j: j.update(status="done"))
        r = await c.post(f"{BASE}/jobs/{jid}/analyze", json={"auto_settings": True})
        assert r.status_code == 200 and "auto_schedule" not in r.json()["options"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_guest_schedules_only_where_cm_lets_them_publish(pg_session, admin_api, tiktok, monkeypatch):
    """Personne invitée dans Clip Maker (pas admin de CM) : la programmation automatique suit les droits de cm comme
    POST /posts ; le compte d'une autre personne est refusé, aucun projet créé ; le sien est accepté."""
    from src.cm.apps.clip import store
    from src.services import safe_fetch
    from src.cm.core import features as cm_features

    async def public(url):
        return "203.0.113.7"
    monkeypatch.setattr(safe_fetch, "resolve_public_ip", public)
    guest = await _user(pg_session, "guest@t.dev")
    other = await _user(pg_session, "other@t.dev")
    mine = await _tt_account(pg_session, owner=guest)
    theirs = await _tt_account(pg_session, owner=other, open_id="oid-2")
    await pg_session.commit()
    for key in ("app_clip", "clip_relay"):
        await cm_features.set_user(pg_session, guest.id, key, True)
    admin_api.holder["user"] = guest
    async with admin_api as c:
        r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/v", "auto_settings": True,
                                               "auto_schedule": _schedule([{"platform": "tiktok", "account_id": theirs.id}])})
        assert r.status_code == 422 and "même espace" in r.json()["detail"]
        assert store.list_jobs() == []
        r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/v", "auto_settings": True,
                                               "auto_schedule": _schedule([{"platform": "tiktok", "account_id": mine.id}])})
        assert r.status_code == 200, r.text
    assert r.json()["owner_user_id"] == guest.id and r.json()["options"]["auto_schedule"]["accounts"][0]["account_id"] == mine.id
