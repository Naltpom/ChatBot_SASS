"""Déroulé d'un projet, étape par étape, dans un processus à part (`worker.py`, priorité basse).

Chaque étape écrit son résultat dans le dossier du projet et se saute si ce résultat existe déjà : « Relancer »
reprend là où le projet s'était arrêté. Modes :
- « full »        : toutes les étapes qui restent ;
- « analyze »     : nouvelle sélection (autre consigne, autre nombre de clips…) puis rendu ;
- « render:<id> » : nouveau rendu d'un seul clip (bornes, accroche, style ou cadrage changés), sans relecture.
Dérush (option `derush` du lancement) : chaque moment trouvé reçoit ses coupes après la sélection et le montage
(`step_derush`).
Réglages choisis par l'IA (option `auto_settings`) : réglages décidés à la sélection, puis chaque clip rendu est relu
(`step_review`). Programmation automatique (option `auto_schedule`) : clips relus et bons programmés à la fin du rendu
du projet, ou un par un après leur validation dans l'éditeur (`step_publish`).
Un verrou de fichier fait passer les projets un par un (Whisper et ffmpeg prennent tout le processeur).
"""
from __future__ import annotations

import asyncio
import fcntl
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from src.core.config import settings
from src.models.user import User
from src.services import cm_features, memberships

from . import (analyze, config, costs, cuts, derush, framing, notify, render, source as src_mod, store, transcribe,
               twitch)


def launch(job_id: str, mode: str = "full", message: str = "Démarrage…") -> None:
    """Démarre le travail dans un processus détaché (survit à la requête, n'occupe pas un worker de l'API)."""
    d = store.job_dir(job_id)
    store.update_job(job_id, lambda j: j.update(status="queued", error=None, error_code=None,
                                                heartbeat=store.now(), message=message, mode=mode,
                                                runs=j.get("runs", 0) + 1))
    api_root = Path(__file__).resolve().parents[2]
    log = open(d / "log.txt", "a")
    subprocess.Popen(["nice", "-n", "10", sys.executable, "-m", "src.protocut.worker", job_id, mode],
                     cwd=api_root, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                     start_new_session=True, env={**os.environ, "PYTHONUNBUFFERED": "1"})
    log.close()


def launch_review(job_id: str) -> None:
    """Rendu des clips validés dans l'éditeur, sans quitter l'éditeur : le projet reste « à valider »."""
    d = store.job_dir(job_id)
    log_fh = open(d / "log.txt", "a")
    api_root = Path(__file__).resolve().parents[2]
    subprocess.Popen(["nice", "-n", "10", sys.executable, "-m", "src.protocut.worker", job_id, "review-render"],
                     cwd=api_root, stdout=log_fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                     start_new_session=True, env={**os.environ, "PYTHONUNBUFFERED": "1"})
    log_fh.close()


def run_review(job_id: str) -> None:
    """Crée un à un les clips validés (statut « todo ») tant qu'il y en a ; le projet passe « terminé » quand plus aucun
    moment n'attend de validation. Les clips validés pendant le rendu sont pris à la suite."""
    job = Job(job_id)
    stop = threading.Event()
    threading.Thread(target=_heartbeat, args=(job, stop), daemon=True).start()
    config.ensure_dirs()
    made = 0
    try:
        with open(config.HEAVY_LOCK, "a+") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                job.update(lambda j: j.update(message="Clips validés : en attente, un autre projet est en cours"))
                fcntl.flock(lock, fcntl.LOCK_EX)
            while True:
                pick: dict = {}

                def choose(j: dict) -> None:
                    todo = [c for c in j["clips"] if c.get("status") == "todo"]
                    j["heartbeat"] = store.now()
                    if not todo:
                        j["render_active"] = False
                        if j.get("status") == "review" and j["clips"] and all(c.get("status") in ("done", "error") for c in j["clips"]):
                            j.update(status="done", message="Terminé", finished_at=store.now())
                            pick["finished"] = True
                        return
                    j["render_active"] = True
                    pick["cid"] = todo[0]["id"]
                job.update(choose)
                if "cid" not in pick:
                    break
                try:
                    step_render(job, only=pick["cid"])
                    step_review(job, only=pick["cid"])
                    step_publish(job, only=pick["cid"])
                    made += 1
                except Exception as e:  # noqa: BLE001  un clip raté n'arrête pas les autres
                    traceback.print_exc()

                    def fail(j: dict, cid: str = pick["cid"], msg: str = str(e)[:300]) -> None:
                        for c in j["clips"]:
                            if c["id"] == cid and c.get("status") != "done":
                                c.update(status="error", error=msg)
                    job.update(fail)
        if pick.get("finished"):
            notify.send(job.get(), "done", wait=True)
    finally:
        stop.set()


# --------------------------------------------------------------------------- reprise après un redémarrage

MAX_RESUMES = 3
log = logging.getLogger(__name__)


def resume_stale() -> list[str]:
    """Relance les projets « en cours » dont le processus est mort (déploiement, redémarrage du serveur) : chacun reprend
    à l'étape où il s'était arrêté (les étapes finies sont gardées). Deux workers de l'API peuvent scanner en même temps :
    le verrou du job.json fait qu'un seul le relance. Au-delà de MAX_RESUMES reprises : erreur (boucle de plantages)."""
    if not config.JOBS.exists():
        return []
    resumed = []
    for d in config.JOBS.iterdir():
        raw = store.raw_job(d.name) if (d / "job.json").exists() else None
        if raw and raw.get("status") == "review" and raw.get("render_active") \
                and store.now() - raw.get("heartbeat", 0) > store.STALE_AFTER:
            # Rendu clip par clip coupé (déploiement) : les clips validés reprennent, le projet reste dans l'éditeur.
            again = {}

            def reclaim(j: dict) -> None:
                if not j.get("render_active") or store.now() - j.get("heartbeat", 0) <= store.STALE_AFTER:
                    return
                j["heartbeat"] = store.now()
                for c in j.get("clips") or []:
                    if c.get("status") == "running":
                        c["status"] = "todo"
                again["yes"] = True
            store.update_job(d.name, reclaim)
            if again:
                launch_review(d.name)
                resumed.append(d.name)
            continue
        if not raw or raw.get("status") not in ("running", "queued") or store.now() - raw.get("heartbeat", 0) <= store.STALE_AFTER:
            continue
        decision = {}
        relay_lost = _needs_internet(raw) and not owner_has_relay(raw["owner_user_id"])

        def claim(j: dict) -> None:
            if j.get("status") not in ("running", "queued") or store.now() - j.get("heartbeat", 0) <= store.STALE_AFTER:
                return   # un autre worker l'a déjà repris
            if j.get("resumes", 0) >= MAX_RESUMES:
                j.update(status="error", error="Le projet s'est arrêté plusieurs fois de suite : relancez-le à la main.",
                         message="Arrêté plusieurs fois de suite.")
                return
            if relay_lost:
                j.update(status="error", error=RELAY_LOST, message=RELAY_LOST)
                decision["blocked"] = True
                return
            j["resumes"] = j.get("resumes", 0) + 1
            j["heartbeat"] = store.now()
            for c in j.get("clips") or []:
                if c.get("status") == "running":
                    c["status"] = "todo"
            decision["mode"] = j.get("mode") or "full"
        store.update_job(d.name, claim)
        if decision.get("blocked"):
            notify.send(store.raw_job(d.name) or {}, "blocked", RELAY_LOST)
        elif decision:
            launch(d.name, decision["mode"], "Reprise automatique après un redémarrage du serveur")
            notify.send(store.raw_job(d.name) or {}, "resumed")
            resumed.append(d.name)
            log.info("Proto Cut : projet %s repris (%s)", d.name, decision["mode"])
    return resumed


RELAY_LOST = ("La recherche et les liens ne sont plus ouverts pour votre compte : le téléchargement du lien ne peut "
              "pas reprendre. Importez le fichier vidéo.")


def _needs_internet(raw: dict) -> bool:
    """Projet limité dont la reprise lirait encore le lien sur internet (fiche ou téléchargement pas finis)."""
    s, steps = raw.get("source") or {}, raw.get("steps") or {}
    if not (raw.get("limited") and raw.get("owner_user_id") and s.get("kind") == "url"):
        return False
    probe = (steps.get("source") or {}).get("status") != "done" and not s.get("probed")
    fetch = (steps.get("download") or {}).get("status") != "done" and not s.get("upload_id")
    return probe or fetch


def owner_has_relay(user_id: int) -> bool:
    """La personne a-t-elle encore « recherche et liens » (ou est-elle admin de CM) ? Lu en base depuis le fil de
    reprise, avec sa propre connexion comme notify.py. Base injoignable : oui (la reprise se fait comme avant)."""
    async def read() -> bool:
        engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
        try:
            async with async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)() as db:
                user = await db.get(User, user_id)
                if user is None:
                    return False
                return await memberships.is_admin_db(db, user, "cm") or await cm_features.has(db, user, "clip_relay")
        finally:
            await engine.dispose()
    try:
        return asyncio.run(read())
    except Exception:
        log.exception("Proto Cut : droits de la personne %s", user_id)
        return True


_resumer_started = False


def start_resumer() -> None:
    """Toutes les minutes (après 30 s), dans chaque worker de l'API : reprise des projets interrompus."""
    global _resumer_started
    if _resumer_started or os.environ.get("PROTO_CUT_RESUME", "1") == "0" or "pytest" in sys.modules:
        return
    _resumer_started = True

    def loop() -> None:
        time.sleep(30)
        while True:
            try:
                resume_stale()
            except Exception:
                log.exception("Proto Cut : reprise des projets")
            time.sleep(60)
    threading.Thread(target=loop, daemon=True, name="protocut-resume").start()


class Job:
    def __init__(self, job_id: str):
        self.id = job_id
        self.dir = store.job_dir(job_id)
        self._last = 0.0

    def get(self) -> dict:
        return store.read_job(self.id) or {}

    def update(self, fn) -> dict:
        return store.update_job(self.id, fn)

    def step(self, name: str, status: str, progress: float | None = None, detail: str | None = None, force: bool = True) -> None:
        now = time.time()
        if not force and now - self._last < 1.0:
            return
        self._last = now

        def fn(j: dict) -> None:
            st = j["steps"][name]
            if status == "running" and st["status"] != "running":
                st["started_at"] = store.now()
            if status in ("done", "error"):
                st["ended_at"] = store.now()
            st["status"] = status
            if progress is not None:
                st["progress"] = round(progress, 3)
            if detail is not None:
                st["detail"] = detail
            j["step"] = name
            j["heartbeat"] = store.now()
            if detail:
                j["message"] = detail
        self.update(fn)

    def progress(self, name: str):
        return lambda p, detail=None: self.step(name, "running", p, detail, force=False)


def _heartbeat(job: Job, stop: threading.Event) -> None:
    while not stop.wait(20):
        try:
            job.update(lambda j: j.update(heartbeat=store.now()))
        except Exception:
            pass


def run(job_id: str, mode: str = "full") -> None:
    job = Job(job_id)
    stop = threading.Event()
    threading.Thread(target=_heartbeat, args=(job, stop), daemon=True).start()
    config.ensure_dirs()
    try:
        with open(config.HEAVY_LOCK, "a+") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                job.update(lambda j: j.update(status="queued", message="En attente : un autre projet est en cours"))
                fcntl.flock(lock, fcntl.LOCK_EX)
            job.update(lambda j: j.update(status="running", message="En cours"))
            review = False
            if mode.startswith("render:"):
                step_render(job, only=mode.split(":", 1)[1])
            elif mode == "finalize":   # moments validés dans l'éditeur : rendu de tous les clips
                job.update(lambda j: j.update(mode="finalize"))
                step_render(job)
                step_review(job)
                step_publish(job)
            else:
                if mode == "analyze":
                    job.update(lambda j: j.update(clips=[], analysis=None))
                    shutil.rmtree(job.dir / "clips", ignore_errors=True)
                    # Remise à zéro faite : une reprise après redémarrage continue simplement (« full »), sans tout refaire.
                    job.update(lambda j: j.update(mode="full"))
                    for s in ("analyze", "render"):
                        job.update(lambda j, s=s: j["steps"][s].update(status="todo", progress=0.0, detail=None))
                step_source(job)
                step_download(job)
                step_transcribe(job)
                step_analyze(job)
                step_montage(job)
                step_derush(job)
                from . import kpis
                job.update(lambda j: kpis.attach(j, j.get("baselines")))   # notes, réseaux, vues estimées
                review = bool(job.get()["options"].get("review"))
                if not review:
                    step_render(job)
                    step_review(job)
                    step_publish(job)
        if review:
            # Mode « Je valide avant » : on s'arrête sur l'éditeur (frise, cadrage, sous-titres), rien n'est rendu.
            def to_review(j: dict) -> None:
                j.update(status="review", message="Moments à valider", mode="finalize")
                for c in j["clips"]:
                    if c.get("status") != "done":
                        c["status"] = "draft"
            notify.send(job.update(to_review), "review", wait=True)
            return
        done = job.update(lambda j: j.update(status="done", message="Terminé", finished_at=store.now()))
        if not mode.startswith("render:"):
            notify.send(done, "done", wait=True)
    except Exception as e:  # erreur lisible sur la page, détail dans log.txt
        traceback.print_exc()
        known = (src_mod.SourceError, analyze.AnalyzeError, render.RenderError)
        msg = str(e) if isinstance(e, known) else f"Erreur inattendue : {e}"[:400]
        code = e.code if isinstance(e, twitch.TwitchSourceError) else None

        def fail(j: dict) -> None:
            j.update(status="error", error=msg, message=msg, error_code=code)
            st = j["steps"].get(j.get("step") or "source")
            if st and st["status"] == "running":
                st["status"] = "error"
        notify.send(job.update(fail), "blocked", msg, wait=True)
    finally:
        stop.set()


# --------------------------------------------------------------------------- étapes

def step_source(job: Job) -> None:
    j = job.get()
    if j["steps"]["source"]["status"] == "done":
        return
    job.step("source", "running", 0.1, "Lecture de la fiche de la vidéo")
    s = j["source"]
    max_min = int(store.raw_settings().get("max_source_min") or config.MAX_SOURCE_MIN_DEFAULT)
    if s.get("kind") == "url" and not s.get("probed"):
        info = src_mod.probe(s["url"], limited=bool(j.get("limited")))
        info["probed"] = True
        job.update(lambda jj: jj["source"].update(info))
        s = {**s, **info}
    if s.get("duration") and s["duration"] > max_min * 60:
        raise src_mod.SourceError(f"Vidéo trop longue ({s['duration'] // 60:.0f} min) : la limite est {max_min} min "
                                  "(réglages de Proto Cut).")
    if s.get("duration"):
        _check_guest_minutes(job, s["duration"])
    job.step("source", "done", 1.0, s.get("title") or "Vidéo")


def _check_guest_minutes(job: Job, seconds: float) -> None:
    """Limites de minutes d'une personne qui n'est pas admin de CM (store.check_minutes) : projet bloqué avec la raison,
    avant toute transcription."""
    try:
        store.check_minutes(job.id, seconds)
    except store.QuotaError as e:
        raise src_mod.SourceError(e.message) from None


def source_file(d: Path) -> Path | None:
    for p in d.glob("source.*"):
        if p.suffix in (".mp4", ".mkv", ".webm", ".mov", ".m4v") and not p.name.endswith(".part"):
            return p
    return None


def step_download(job: Job) -> None:
    j = job.get()
    if j["steps"]["download"]["status"] == "done" and source_file(job.dir):
        return
    s = j["source"]
    job.step("download", "running", 0.0, "Téléchargement")
    if s.get("upload_id"):   # fichier importé (seul, ou avec le lien YouTube dont on garde la fiche)
        up = config.UPLOADS / s["upload_id"]
        data = up / "data"
        if not data.exists():
            raise src_mod.SourceError("Fichier importé introuvable : importez-le à nouveau.")
        dest = job.dir / f"source{Path(s.get('file_name') or 'v.mp4').suffix.lower() or '.mp4'}"
        shutil.move(str(data), dest)
        shutil.rmtree(up, ignore_errors=True)
    elif s.get("kind") == "twitch_clip":
        job.step("download", "running", 0.1, "Téléchargement du clip Twitch")
        dest = twitch.fetch_clip(j, job.dir / "source.mp4")
    elif s.get("kind") == "twitch_vod":
        dest = twitch.fetch_vod(j, job.dir / "source.mp4", job.progress("download"))
    else:
        cap = int(store.raw_settings().get("max_source_min") or config.MAX_SOURCE_MIN_DEFAULT) * 60
        guest = store.download_cap(job.id)
        dest = src_mod.download(s["url"], job.dir / "source.mp4", job.progress("download"),
                                cap if guest is None else min(cap, guest), limited=bool(j.get("limited")))
    media = render.probe_media(dest)
    _check_guest_minutes(job, media["duration"])   # durée réelle du fichier, quelle que soit celle de la fiche
    job.step("download", "running", 0.99, "Préparation de l'aperçu")
    render.make_proxy(dest, job.dir / "proxy.mp4", media)
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-ss", f"{media['duration'] * 0.1:.1f}", "-i", str(dest),
                    "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "5", str(job.dir / "thumb.jpg")], check=False)
    max_min = int(store.raw_settings().get("max_source_min") or config.MAX_SOURCE_MIN_DEFAULT)
    if media["duration"] > max_min * 60:
        raise src_mod.SourceError(f"Vidéo trop longue ({media['duration'] / 60:.0f} min) : la limite est {max_min} min.")

    def fn(jj: dict) -> None:
        jj["media"] = media
        if not jj["source"].get("duration"):
            jj["source"]["duration"] = round(media["duration"], 2)
    job.update(fn)
    job.step("download", "done", 1.0, f"{media['width']}×{media['height']}, {media['duration'] / 60:.1f} min")


def step_transcribe(job: Job) -> None:
    j = job.get()
    if j["steps"]["transcribe"]["status"] == "done" and (job.dir / "transcript.json").exists():
        return
    src = source_file(job.dir)
    if not src:
        raise render.RenderError("Vidéo source absente : relancez le projet.")
    if not j.get("media", {}).get("has_audio", True):
        raise render.RenderError("Cette vidéo n'a pas de son : rien à transcrire.")
    opts = j["options"]
    job.step("transcribe", "running", 0.0, "Transcription (Whisper)")
    tr = transcribe.transcribe(src, opts.get("whisper_model") or "base", opts.get("language") or "auto",
                               job.progress("transcribe"))
    store.write_json(job.id, "transcript.json", tr)
    job.update(lambda jj: jj.update(language=tr["language"], words=len(tr["words"])))
    job.step("transcribe", "done", 1.0, f"{len(tr['words'])} mots ({tr['language']})")


def step_analyze(job: Job) -> None:
    j = job.get()
    if j["steps"]["analyze"]["status"] == "done" and j.get("clips"):
        return
    if _whole_twitch_clip(job, j):
        return
    tr = store.read_json(job.id, "transcript.json", {})
    if not tr.get("words"):
        raise analyze.AnalyzeError("Aucune parole détectée dans la vidéo.")
    settings = store.raw_settings()
    key = store.secret("anthropic_key")
    duration = j["source"].get("duration") or tr.get("duration") or 0
    opts = analyze.with_count(j["options"], duration)   # « Auto » : nombre de clips selon la durée
    if key:
        model = opts.get("model") or settings.get("model") or "claude-opus-5-5"
        job.step("analyze", "running", 0.2, f"Claude ({model}) cherche les meilleurs moments")
        raw, usage = analyze.with_claude(key, model, settings.get("effort") or "medium", j["source"], tr["segments"], opts)
        by = "claude"
        costs.record("selection", usage, job.id)
    else:
        job.step("analyze", "running", 0.5, "Sans clé Anthropic : choix par les pics d'audience")
        raw, usage, by = analyze.heuristic(j["source"], tr["segments"], opts), None, "auto"
    store.write_json(job.id, "analysis.json", raw)
    clips = analyze.finalize(raw, tr["segments"], opts, duration)
    if not clips:
        raise analyze.AnalyzeError("Aucun clip retenu : essayez d'autres durées ou une autre consigne.")
    created = store.now()
    for c in clips:
        c["style"] = opts.get("style") or "karaoke"
        c["layout"] = opts.get("layout") or "auto"
        c["created_at"] = created
    analysis = {"by": by, "summary": raw.get("summary"), "model": (usage or {}).get("model"), "auto": opts["auto"],
                "max_clips": opts["clips"]}
    if opts.get("auto_settings") and by == "claude":
        screen = _decide_settings(job, j, key, settings, clips, tr["segments"])
        if screen:
            analysis["screen"] = screen
    job.update(lambda jj: jj.update(clips=clips, usage=usage, analysis=analysis))
    job.step("analyze", "done", 1.0, f"{len(clips)} clips choisis")


def _whole_twitch_clip(job: Job, j: dict) -> bool:
    """Clip Twitch plus court que la durée minimale des clips : un seul moment, le clip entier, sans sélection."""
    s, opts = j["source"], j["options"]
    duration = (j.get("media") or {}).get("duration") or s.get("duration") or 0
    if s.get("kind") != "twitch_clip" or not duration or duration >= opts["min_sec"]:
        return False
    clip = {"id": "c1", "start": 0.0, "end": round(duration, 2), "title": (s.get("title") or "")[:80], "hook": "",
            "reason": "Clip Twitch entier : plus court que la durée minimale des clips.", "score": 0, "caption": "",
            "hashtags": [], "status": "todo", "style": opts.get("style") or "karaoke",
            "layout": opts.get("layout") or "auto", "created_at": store.now()}
    job.update(lambda jj: jj.update(clips=[clip], usage=None, analysis={
        "by": "whole", "summary": None, "model": None, "auto": False, "max_clips": 1}))
    job.step("analyze", "done", 1.0, "Clip Twitch entier")
    return True


def _decide_settings(job: Job, j: dict, key: str, settings: dict, clips: list[dict], segments: list[dict]) -> str | None:
    """Réglages choisis par l'IA posés sur chaque clip (analyze.decide_settings, trois images de la source par clip),
    avec le signal facecam et le garde-fou du cadrage (framing.checked, visages de ces mêmes images) ; rend ce que
    Claude a vu d'affiché dans la vidéo. Un échec garde les réglages par défaut : le projet continue."""
    from . import montage
    video = job.dir / "proxy.mp4" if (job.dir / "proxy.mp4").exists() else source_file(job.dir)
    model = settings.get("model_review") or "claude-sonnet-5-5"
    job.step("analyze", "running", 0.5, f"Claude ({model}) choisit les réglages de chaque clip")
    images = {c["id"]: montage.frames(video, c["start"], c["end"], 3) for c in clips} if video else {}
    media = j.get("media") or {}
    ratio = media.get("width", 16) / max(media.get("height", 9), 1)
    try:
        decided, usage = analyze.decide_settings(key, model, "medium", j["source"], clips, segments, images, ratio,
                                                 j["options"].get("instructions") or "",
                                                 j["options"].get("montage_instructions") or "")
    except Exception as e:  # noqa: BLE001
        print(f"[réglages] {e}", flush=True)
        return None
    costs.record("reglages", usage, job.id)
    for c in clips:
        try:
            face_list = montage.faces(images.get(c["id"]) or [])
        except Exception as e:  # noqa: BLE001
            print(f"[réglages] visages de {c['id']} : {e}", flush=True)
            face_list = []
        analyze.apply_settings(c, framing.checked(decided["clips"].get(c["id"]) or {}, face_list))
    return decided["screen"] or None


def step_render(job: Job, only: str | None = None) -> None:
    j = job.get()
    src = source_file(job.dir)
    if not src:
        raise render.RenderError("Vidéo source absente : relancez le projet.")
    tr = store.read_json(job.id, "transcript.json", {})
    media = j.get("media") or render.probe_media(src)
    todo = [c for c in j["clips"] if (c["id"] == only if only else c.get("status") != "done")]   # « draft » compris
    total = max(len(todo), 1)
    job.step("render", "running", 0.0, "Rendu des clips")
    for n, clip in enumerate(todo):
        def mark(status: str, extra: dict | None = None, cid: str = clip["id"]) -> None:
            def fn(jj: dict) -> None:
                for c in jj["clips"]:
                    if c["id"] == cid:
                        c["status"] = status
                        if status == "running" and not (c.get("ai_review") or {}).get("pending"):
                            c.pop("ai_review", None)   # nouveau rendu : la relecture du précédent ne vaut plus
                        if status == "running":
                            c.pop("cover", None)       # miniature tirée de l'image du rendu précédent
                            c.pop("speaker_plan", None)
                            c.pop("frame_plan", None)
                        c.update(extra or {})
            job.update(fn)
        mark("running")
        cb = job.progress("render")
        try:
            res = render.render_clip(src, job.dir / "clips" / clip["id"], clip, tr.get("words") or [], media, j["source"],
                                     clip.get("style") or "karaoke", clip.get("layout") or "auto",
                                     lambda p, d, n=n: cb((n + p) / total, f"Clip {n + 1}/{len(todo)} : {d}"))
        except render.RenderError as e:
            mark("error", {"error": str(e)})
            continue
        mark("done", {**res, "rendered_at": store.now(), "error": None})
    errors = [c for c in job.get()["clips"] if c.get("status") == "error"]
    if errors and len(errors) == len(job.get()["clips"]):
        raise render.RenderError(errors[0].get("error") or "Rendu impossible.")
    job.step("render", "done", 1.0, "Clips prêts" if not errors else f"{len(errors)} clip(s) en erreur")


def step_montage(job: Job) -> None:
    """Montage par calques proposé par l'IA pour chaque moment (réglage « montage_auto », avec une clé Anthropic). Un
    moment dont le montage rate garde son cadrage simple : le projet continue. Réglages choisis par l'IA : seulement
    les moments dont le cadrage décidé est « compose » (ceux sans décision aussi) ; un montage raté y pose le cadrage
    sûr (framing.safe_framing) et le note dans `montage_fallback`."""
    from . import montage
    key = store.secret("anthropic_key")
    settings = store.raw_settings()
    j = job.get()
    # Choix du lancement (« Clips + montage par l'IA » / « Clips seulement »), sinon le réglage par défaut.
    wanted = j["options"].get("montage")
    auto = wanted == "ai" if wanted in ("ai", "simple") else bool(settings.get("montage_auto"))
    if not key or not auto or not j.get("clips") or all(c.get("composition") for c in j["clips"]):
        return
    video = job.dir / "proxy.mp4" if (job.dir / "proxy.mp4").exists() else source_file(job.dir)
    if not video:
        return
    words = (store.read_json(job.id, "transcript.json", {}) or {}).get("words") or []
    model = settings.get("model_montage") or "claude-sonnet-5-5"
    clips = [c for c in j["clips"] if not c.get("composition")]
    ratio = (j.get("media") or {}).get("width", 16) / max((j.get("media") or {}).get("height", 9), 1)
    if j["options"].get("auto_settings"):
        clips = [c for c in clips if ((c.get("ai_settings") or {}).get("framing") or {}).get("value", "compose") == "compose"]
        if not clips:
            return
    for n, clip in enumerate(clips):
        job.step("analyze", "running", 0.6 + 0.4 * n / len(clips), f"Montage IA : moment {n + 1}/{len(clips)}")
        try:
            comp, usage = montage.for_clip(key, model, "medium", j, clip, video, words, montage.template_list(),
                                           j["options"].get("montage_instructions") or "")
        except Exception as e:  # noqa: BLE001
            print(f"[montage] {clip['id']} : {e}", flush=True)
            if j["options"].get("auto_settings"):
                def fall_back(jj: dict, cid: str = clip["id"], patch: dict = framing.fallback(clip, ratio, str(e))) -> None:
                    for c in jj["clips"]:
                        if c["id"] == cid:
                            c.update(patch)
                job.update(fall_back)
            continue
        costs.record("montage", usage, job.id)

        sub_bottom = comp.pop("sub_bottom", None)

        def put(jj: dict, cid: str = clip["id"], comp: dict = comp, sub_bottom=sub_bottom) -> None:
            for c in jj["clips"]:
                if c["id"] == cid:
                    c["composition"] = comp
                    c["layout"] = "compose"
                    c.pop("montage_fallback", None)
                    if sub_bottom is not None:
                        c["sub_bottom"] = sub_bottom
        job.update(put)
    job.step("analyze", "done", 1.0, f"{len(j['clips'])} moments montés")


def step_derush(job: Job) -> None:
    """Dérush des moments trouvés au rythme choisi au lancement (option `derush`). Un moment qui a déjà ses coupes
    n'est pas repris ; la réponse de Claude gardée pour sa plage sert à une reprise après une coupure. Coupes qui
    laisseraient moins de cuts.MIN_FINAL : gardées inactives."""
    j = job.get()
    rhythm = j["options"].get("derush") or "none"
    todo = [c for c in j.get("clips") or [] if "derush" not in c]
    if rhythm not in cuts.RHYTHMS or not todo:
        return
    src = source_file(job.dir) or (job.dir / "proxy.mp4" if (job.dir / "proxy.mp4").exists() else None)
    words = (store.read_json(job.id, "transcript.json", {}) or {}).get("words") or []
    for n, clip in enumerate(todo):
        job.step("analyze", "running", None, f"Dérush : moment {n + 1}/{len(todo)}")
        context = {k: clip.get(k) for k in ("title", "hook", "reason")}
        try:
            res = derush.compute(job.id, j, words, src, clip["start"], clip["end"], {"rhythm": rhythm}, None, context)
        except Exception as e:  # noqa: BLE001  un moment sans dérush garde ses bornes : le projet continue
            print(f"[dérush] {clip['id']} : {e}", flush=True)
            continue
        if res["usage"]:
            costs.record("derush", res["usage"], job.id)
        found = res["cuts"]
        if res["duration"] < cuts.MIN_FINAL:
            found = [{**c, "active": False} for c in found]

        def put(jj: dict, cid: str = clip["id"], s: dict = res["derush"], found: list = found) -> None:
            for c in jj["clips"]:
                if c["id"] == cid:
                    c.update(derush=s, cuts=found)
        job.update(put)
    job.step("analyze", "done", 1.0, f"{len(j['clips'])} moments dérushés")


def step_review(job: Job, only: str | None = None) -> None:
    """Relecture par l'IA de chaque clip rendu (réglages choisis par l'IA, avec une clé Anthropic) : une correction au
    plus (réglages changés, nouveau rendu de ce clip), puis une seconde relecture. Reprise après une coupure : un clip
    dont la correction est en cours (`ai_review.pending`) n'a plus que sa seconde relecture, jamais un autre rendu."""
    j = job.get()
    key = store.secret("anthropic_key")
    if not j["options"].get("auto_settings") or not key:
        return
    todo = [c["id"] for c in j["clips"] if (only is None or c["id"] == only) and c.get("status") == "done"
            and (not c.get("ai_review") or c["ai_review"].get("pending"))]
    if not todo:
        return
    detail = j["steps"]["render"].get("detail")
    model = store.raw_settings().get("model_review") or "claude-sonnet-5-5"
    for n, cid in enumerate(todo):
        job.step("render", "running", None, f"Relecture du clip {n + 1}/{len(todo)}")
        try:
            _review_clip(job, cid, key, model)
        except Exception as e:  # noqa: BLE001  relecture impossible : le clip reste à revoir, les autres continuent
            traceback.print_exc()
            msg = str(e)[:300]

            def fail(jj: dict, cid: str = cid, msg: str = msg) -> None:
                for c in jj["clips"]:
                    if c["id"] == cid:
                        prev = c.get("ai_review") or {}
                        c["ai_review"] = {"ok": False, "problems": [*(prev.get("problems") or []),
                                                                    {"kind": "other", "detail": f"Relecture impossible : {msg}"}],
                                          "fixed": bool(prev.get("fixed")), "reviews": prev.get("reviews", 0),
                                          "changes": prev.get("changes") or {}, "error": msg}
            job.update(fail)
    job.step("render", "done", 1.0, detail)


def _clip_images(job: Job, clip: dict) -> list[tuple[float, bytes]]:
    from . import montage
    images = montage.frames(job.dir / "clips" / clip["id"] / "clip.mp4", 0.0, cuts.final_duration(clip), 4)
    if not images:
        raise analyze.AnalyzeError("Images du clip illisibles.")
    return images


def _put_review(job: Job, cid: str, result: dict, patch: dict | None = None) -> None:
    def fn(jj: dict) -> None:
        for c in jj["clips"]:
            if c["id"] == cid:
                c.update(patch or {})
                c["ai_review"] = result
        if patch:
            from . import kpis
            kpis.attach(jj, jj.get("baselines"))   # note du montage à jour après la correction
    job.update(fn)


def _review_clip(job: Job, cid: str, key: str, model: str) -> None:
    from . import review
    j = job.get()
    clip = next(c for c in j["clips"] if c["id"] == cid)
    words = (store.read_json(job.id, "transcript.json", {}) or {}).get("words") or []
    prev = clip.get("ai_review") or {}
    if not prev.get("pending"):
        first, usage = review.ask(key, model, clip, j, _clip_images(job, clip), words)
        costs.record("relecture", usage, job.id)
        if first["ok"]:
            _put_review(job, cid, {"ok": True, "problems": [], "fixed": False, "reviews": 1, "changes": {}})
            return
        ratio = (j.get("media") or {}).get("width", 16) / max((j.get("media") or {}).get("height", 9), 1)
        safe = framing.safe_framing((clip.get("ai_settings") or {}).get("facecam"), ratio)
        patch = framing.topic_fix(clip, review.fix_patch(clip, first["fix"], first["problems"], safe),
                                  first["problems"], safe)
        if not patch:
            _put_review(job, cid, {"ok": False, "problems": first["problems"], "fixed": False, "reviews": 1, "changes": {}})
            return
        # Correction notée avant le rendu : une reprise après une coupure ne corrige pas une seconde fois.
        prev = {"ok": False, "problems": first["problems"], "fixed": True, "reviews": 1, "pending": True,
                "changes": review.changes(clip, patch)}
        _put_review(job, cid, prev, patch)
        step_render(job, only=cid)
    j = job.get()
    clip = next(c for c in j["clips"] if c["id"] == cid)
    done = {k: v for k, v in prev.items() if k != "pending"}
    if clip.get("status") != "done":
        _put_review(job, cid, {**done, "error": clip.get("error") or "Nouveau rendu raté."})
        return
    second, usage = review.ask(key, model, clip, j, _clip_images(job, clip), words)
    costs.record("relecture", usage, job.id)
    _put_review(job, cid, {**done, "ok": second["ok"], "problems": second["problems"], "reviews": 2})


def step_publish(job: Job, only: str | None = None) -> None:
    """Programmation automatique (option `auto_schedule`) des clips rendus, relus et bons : textes, miniature, créneau,
    publication (autoschedule.run). Rien de ce qui rate ici n'arrête le projet : la raison reste sur le clip."""
    j = job.get()
    if not j["options"].get("auto_schedule") or not j["options"].get("auto_settings"):
        return
    from . import autoschedule
    try:
        autoschedule.run(job, only)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
