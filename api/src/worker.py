"""Worker des tâches de fond (`python -m src.worker`, service `worker` de docker-compose.prod.yml) : les boucles de
services/schedulers.py hors des process de l'API, pour qu'une vague d'envois ne ralentisse pas le site. Les envois
à l'heure y ont leur propre réserve de CM_WORKER_DB_POOL connexions (CM_WORKER_DISPATCH_CONCURRENCY envois
simultanés : aucun ne tient de connexion pendant un appel à une plateforme).

Santé : le fichier HEARTBEAT est touché toutes les HEARTBEAT_SECONDS tant que la boucle d'événements répond."""
import asyncio
import logging
import signal
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import src.main  # noqa: F401 — modèles, routeurs et registres que les tâches de fond utilisent
from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.services import cm_bricks, cm_jobs, schedulers

logger = logging.getLogger("src.worker")

HEARTBEAT = Path("/tmp/worker-heartbeat")
HEARTBEAT_SECONDS = 15
POOL_TIMEOUT_SECONDS = 300


async def _heartbeat() -> None:
    while True:
        try:
            HEARTBEAT.touch()
        except OSError:
            logger.exception("worker : battement impossible à écrire")
        await asyncio.sleep(HEARTBEAT_SECONDS)


async def run() -> None:
    n = max(1, settings.CM_WORKER_DISPATCH_CONCURRENCY)
    # Réserve des envois : CM_WORKER_DB_POOL + la connexion du verrou de passage + celle qui choisit les cibles. Attente
    # longue : un envoi qui vient de publier doit pouvoir écrire son résultat même au plus fort d'une vague.
    engine = create_async_engine(settings.DATABASE_URL, pool_size=max(1, settings.CM_WORKER_DB_POOL) + 2,
                                 max_overflow=0, pool_timeout=POOL_TIMEOUT_SECONDS)
    cm_jobs.configure_dispatch(n, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False))
    # Pool commun : ticks, notifications et envois TikTok / YouTube en tâche de fond (tiktok_jobs.launch,
    # youtube_jobs.launch).
    shared = create_async_engine(settings.DATABASE_URL, pool_size=15, max_overflow=20,
                                 pool_timeout=POOL_TIMEOUT_SECONDS)
    AsyncSessionLocal.configure(bind=shared)
    cm_bricks.discover()
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stopping.set)
    schedulers.start()
    beat = asyncio.create_task(_heartbeat())
    logger.info("worker prêt : %s envois simultanés", n)
    await stopping.wait()
    beat.cancel()
    await schedulers.stop()
    await engine.dispose()
    await shared.dispose()
    logger.info("worker arrêté")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    asyncio.run(run())
