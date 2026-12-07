"""Notifications de Proto Cut (cloche, téléphone, navigateur de la personne qui a lancé le projet) : projet lancé, bloqué,
repris après un redémarrage, terminé, clips programmés automatiquement, programmation ratée. Seulement au propriétaire
du projet (`owner_user_id`). Type « protocut » du catalogue (services/cm_notif_catalog.py), proposé à qui a l'app Clip,
réglable dans Réglages → Notifications ; lien `/clip-maker/<id>` (l'app l'ouvre sur `/clip/<id>`).

Appelé depuis l'API (requête, fil de reprise) et depuis le processus de travail : chaque envoi ouvre sa propre connexion
à la base (moteur jetable), dans sa propre boucle asyncio. Ne lève jamais : une notification ratée ne bloque pas un projet.

Projet à valider, terminé ou bloqué : événement `clip.job.review|done|blocked` (cm_events) écrit dans la même session et
validé avant la notification, avec la clé d'unicité de la notification (une ligne par passage). Sujet `clip_job` =
`subject_id(id)`, id texte dans `data.job_id` ; tiroir = `drawer(db, job, personne)`, toujours celui d'une personne.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import threading
import zlib
from typing import Optional

from src.services import cm_access, cm_events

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


EVENT_KEYS = {"review": "clip.job.review", "done": "clip.job.done", "blocked": "clip.job.blocked"}
SUBJECT = "clip_job"


def subject_id(job_id: str) -> int:
    """Entier stable et positif tiré de l'id texte du projet : les sujets d'événements et les objets produits de
    Chain Maker sont des entiers ; 53 bits pour rester exact une fois lu en JavaScript (`job.id` des variables)."""
    return int.from_bytes(hashlib.blake2b(job_id.encode(), digest_size=8).digest(), "big") >> 11


def org_id(job: dict) -> Optional[int]:
    """Tiroir du projet tel que l'API l'émet (null = celui de la personne du projet, -N = celui de la personne N,
    > 0 = une équipe) : celui de l'automatisation qui l'a lancé, sinon celui de sa programmation automatique."""
    chain = job.get("chain") or {}
    if chain.get("org_id") is not None:
        return chain["org_id"]
    return ((job.get("options") or {}).get("auto_schedule") or {}).get("org_id")


async def drawer(db, job: dict, user_id: int) -> tuple[None, int]:
    """Tiroir de l'événement, rangé comme les règles et les autres événements de cm : celui d'une personne (la
    personne N pour -N, le propriétaire du tiroir d'une équipe, sinon la personne du projet)."""
    org = org_id(job)
    if org is None:
        return None, user_id
    if org < 0:
        return None, -org
    owner = await cm_access.org_drawer_owner(db, org)
    return None, owner if owner is not None else user_id


def _title(job: dict) -> str:
    return (job.get("source") or {}).get("title") or (job.get("source") or {}).get("url") or "Vidéo"


def _body(job: dict, event: str, detail: str = "") -> str:
    title = _title(job)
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


def _event_data(job: dict, event: str, detail: str) -> dict:
    clips = job.get("clips") or []
    done = [c for c in clips if c.get("status") == "done"]
    data = {"job_id": job["id"], "title": _title(job)[:200], "link": f"/clip-maker/{job['id']}",
            "count": len(clips) if event == "review" else len(done)}
    if event == "done":
        data["clips"] = [{"job_id": job["id"], "clip_id": c.get("id"), "title": c.get("title"), "score": c.get("score"),
                          "duration": round(float(c.get("end") or 0) - float(c.get("start") or 0), 1)} for c in done]
    if event == "blocked":
        data["error"] = (detail or job.get("error") or "erreur")[:500]
    return data


async def _emit(db, user_id: int, job: dict, event: str, detail: str) -> None:
    """Événement du passage validé seul, avant la notification : une notification ratée ne le perd pas."""
    try:
        await cm_events.emit(db, EVENT_KEYS[event], drawer=await drawer(db, job, user_id),
                             subject=(SUBJECT, subject_id(job["id"])), data=_event_data(job, event, detail),
                             dedup=_ref(job, event, detail))
        await db.commit()
    except Exception:
        log.exception("Proto Cut : événement %s du projet %s", event, job.get("id"))
        with contextlib.suppress(Exception):
            await db.rollback()


async def _send(user_id: int, job: dict, event: str, detail: str) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    from src.core.config import settings
    from src.services import cm_push
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)() as db:
            if event in EVENT_KEYS:
                await _emit(db, user_id, job, event, detail)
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
