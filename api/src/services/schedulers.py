"""Boucles de fond : publications programmées et suivi (cm_jobs), notifications (cm_push), modules TikTok et
YouTube, morceau du jour de Ghost Hands. Lancées par l'API (`settings.SCHEDULERS_IN_API`, développement et tests) ou
par le worker (src/worker.py, production) ; chacune ne fait un passage que sur un seul process à la fois (jetons Redis, verrou Postgres)."""
from src.services import cm_jobs, tiktok_jobs, youtube_jobs
from src.cm.core import push as cm_push
from src.ghosthands import registry as ghosthands


def start() -> None:
    tiktok_jobs.start_scheduler()
    youtube_jobs.start_scheduler()
    cm_jobs.start_scheduler()
    cm_push.start_scheduler()
    ghosthands.start_jobs()


async def stop() -> None:
    await tiktok_jobs.stop_scheduler()
    await youtube_jobs.stop_scheduler()
    await cm_jobs.stop_scheduler()
    await cm_push.stop_scheduler()
    await ghosthands.stop_jobs()
