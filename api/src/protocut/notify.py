"""Notifications de Proto Cut (cloche, téléphone, navigateur de la personne qui a lancé le projet) : projet lancé, bloqué,
repris après un redémarrage, terminé, clips programmés automatiquement, programmation ratée. Seulement au propriétaire
du projet (`owner_user_id`). Type « protocut » du catalogue (services/cm_notif_catalog.py), proposé à qui a l'app Clip,
réglable dans Réglages → Notifications ; lien `/clip-maker/<id>` (l'app l'ouvre sur `/clip/<id>`).

Appelé depuis l'API (requête, fil de reprise) et depuis le processus de travail : chaque envoi ouvre sa propre connexion
à la base (moteur jetable), dans sa propre boucle asyncio. Ne lève jamais : une notification ratée ne bloque pas un projet.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import zlib

log = logging.getLogger(__name__)

EVENTS = {
    "started": "Projet lancé",
    "blocked": "Projet bloqué",
    "resumed": "Projet repris",
    "review": "Moments à valider",
    "done": "Clips prêts",
    "scheduled": "Clips programmés",
    "schedule_failed": "Programmation ratée",
}


def _body(job: dict, event: str, detail: str = "") -> str:
    title = (job.get("source") or {}).get("title") or (job.get("source") or {}).get("url") or "Vidéo"
    title = title if len(title) <= 70 else title[:67] + "…"
    if event == "done":
        n = sum(1 for c in job.get("clips") or [] if c.get("status") == "done")
        return f"« {title} » : {n} clip{'s' if n > 1 else ''} prêt{'s' if n > 1 else ''}"
    if event == "blocked":
        return f"« {title} » : {detail or job.get('error') or 'erreur'}"[:180]
    if event in ("scheduled", "schedule_failed"):
        return f"« {title} » : {detail}"[:180]
    if event == "review":
        n = len(job.get("clips") or [])
        return f"« {title} » : {n} moment{'s' if n > 1 else ''} proposé{'s' if n > 1 else ''}, à ajuster puis valider"
    if event == "resumed":
        return f"« {title} » reprend après un redémarrage du serveur"
    return f"« {title} » : téléchargement, transcription, sélection, rendu"


def _ref(job: dict, event: str, detail: str) -> str:
    """Identifiant de l'envoi (jamais envoyé deux fois). Les clips validés un à un sont programmés pendant une même
    exécution : le texte de l'avis distingue leurs envois."""
    ref = f"protocut:{job['id']}:{event}:{job.get('resumes', 0)}:{job.get('runs', 0)}"
    if event in ("scheduled", "schedule_failed"):
        ref += f":{zlib.crc32(detail.encode()):08x}"
    return ref


async def _send(user_id: int, job: dict, event: str, detail: str) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    from src.core.config import settings
    from src.services import cm_push
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)() as db:
            await cm_push.notify_person(
                db, user_id, "protocut", title=EVENTS[event], body=_body(job, event, detail),
                data={"job_id": job["id"], "event": event}, link=f"/clip-maker/{job['id']}",
                ref=_ref(job, event, detail), email=False)
    finally:
        await engine.dispose()


def send(job: dict, event: str, detail: str = "", wait: bool = False) -> None:
    """Envoie dans un fil à part : jamais d'exception. `wait` (processus de travail qui va s'arrêter) : attend l'envoi,
    30 s au plus ; sinon (API) l'appelant n'attend pas."""
    user_id = job.get("owner_user_id")
    if not user_id or event not in EVENTS:
        return

    def run() -> None:
        try:
            asyncio.run(_send(int(user_id), job, event, detail))
        except Exception:
            log.exception("Proto Cut : notification %s du projet %s", event, job.get("id"))
    t = threading.Thread(target=run, daemon=not wait, name="protocut-notify")
    t.start()
    if wait:
        t.join(timeout=30)
