"""Écoutes des podcasts, comptées par cm (Spotify, Apple et les autres n'ont pas d'API de statistiques).

Une écoute = un téléchargement du fichier audio d'un épisode (GET /podcast/<slug>/<guid>.mp3), compté une fois :
- par personne et par épisode sur 24 h glissantes : personne = empreinte de l'IP + navigateur (user-agent) ; plusieurs
  requêtes Range d'une même lecture (et la relecture dans la journée) ne comptent qu'une fois ;
- seulement une vraie lecture : requête GET (jamais HEAD), qui demande le fichier jusqu'au bout (« bytes=N- » ou sans
  Range) ou au moins ~1 minute de son (MIN_BYTES) ; la sonde « bytes=0-1 » des applis n'est pas une écoute ;
- robots exclus (robots des moteurs, validateurs de flux, outils en ligne de commande, user-agent vide).

L'IP n'est jamais gardée en clair : empreinte SHA-256 avec un sel aléatoire du jour (CmPodcastSalt), comparée avec
celle de la veille pour couvrir 24 h ; les sels ont 2 jours au plus, et l'empreinte est effacée de chaque écoute au
bout de 48 h (seuls restent l'épisode, la date et l'appli).
"""
from __future__ import annotations

import hashlib
import re
import secrets
import time
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm_podcast import CmPodcastDownload, CmPodcastEpisode, CmPodcastSalt

WINDOW = timedelta(hours=24)
KEEP_VISITOR = timedelta(hours=48)
MIN_BYTES = 960_000              # ~1 minute à 128 kb/s
PURGE_EVERY_SEC = 600

ROBOT_RE = re.compile(
    r"bot\b|bot/|crawl|spider|slurp|curl/|wget/|python-requests|python-urllib|httpx|go-http-client|"
    r"libwww|headlesschrome|lighthouse|validator|podbase|castfeed|feedburner|podcastindex|podnews|"
    r"facebookexternalhit|embedly|preview|monitor|uptime|pingdom|semrush|ahrefs", re.I)

# Appli reconnue d'après le user-agent (ordre : du plus précis au plus général).
CLIENTS: list[tuple[str, re.Pattern]] = [
    ("spotify", re.compile(r"spotify", re.I)),
    ("apple", re.compile(r"applecoremedia|podcasts/|itunes|apple ?podcasts|watchos", re.I)),
    ("deezer", re.compile(r"deezer", re.I)),
    ("amazon", re.compile(r"amazon ?music|alexa|echo/", re.I)),
    ("youtube", re.compile(r"youtube|google-podcast|googlepodcasts", re.I)),
    ("pocketcasts", re.compile(r"pocket ?casts", re.I)),
    ("overcast", re.compile(r"overcast", re.I)),
    ("castbox", re.compile(r"castbox", re.I)),
    ("podcastaddict", re.compile(r"podcast ?addict", re.I)),
    ("browser", re.compile(r"mozilla/", re.I)),
]

_last_purge = 0.0


def is_robot(ua: Optional[str]) -> bool:
    ua = (ua or "").strip()
    return not ua or bool(ROBOT_RE.search(ua))


def client_of(ua: Optional[str]) -> str:
    for name, rx in CLIENTS:
        if rx.search(ua or ""):
            return name
    return "other"


def counts_as_listen(method: str, range_start: Optional[int], range_end: Optional[int], size: int) -> bool:
    """Requête qui compte comme une écoute (voir l'en-tête). `range_end` : dernier octet demandé (inclus), None =
    jusqu'au bout."""
    if method != "GET":
        return False
    if range_start is None or range_end is None or range_end >= size - 1:
        return True
    return range_end - range_start + 1 >= min(MIN_BYTES, size)


async def _salts(db: AsyncSession, today: date) -> tuple[str, Optional[str]]:
    """(sel du jour, sel de la veille ou None) ; le sel du jour est créé au premier besoin."""
    await db.execute(pg_insert(CmPodcastSalt).values(day=today, salt=secrets.token_hex(32))
                     .on_conflict_do_nothing(index_elements=["day"]))
    rows = dict((await db.execute(select(CmPodcastSalt.day, CmPodcastSalt.salt)
                                  .where(CmPodcastSalt.day.in_([today, today - timedelta(days=1)])))).all())
    return rows[today], rows.get(today - timedelta(days=1))


def fingerprint(salt: str, ip: str, ua: str) -> str:
    return hashlib.sha256(f"{salt}\x00{ip}\x00{ua}".encode()).hexdigest()


async def purge(db: AsyncSession, now: Optional[datetime] = None) -> None:
    """Efface les sels de plus de 2 jours et les empreintes de plus de 48 h (pas de commit)."""
    now = now or utcnow()
    await db.execute(delete(CmPodcastSalt).where(CmPodcastSalt.day < (now - timedelta(days=1)).date()))
    await db.execute(update(CmPodcastDownload).where(CmPodcastDownload.at < now - KEEP_VISITOR,
                                                     CmPodcastDownload.visitor.is_not(None)).values(visitor=None))


async def record(db: AsyncSession, ep: CmPodcastEpisode, ip: str, ua: str, now: Optional[datetime] = None) -> bool:
    """Compte une écoute si elle est nouvelle (personne, épisode, 24 h) ; True si comptée. Commit."""
    global _last_purge
    if is_robot(ua):
        return False
    now = now or utcnow()
    if time.monotonic() - _last_purge > PURGE_EVERY_SEC:
        _last_purge = time.monotonic()
        await purge(db, now)
    today_salt, prev_salt = await _salts(db, now.date())
    mine = fingerprint(today_salt, ip, ua)
    keys = [mine] + ([fingerprint(prev_salt, ip, ua)] if prev_salt else [])
    seen = (await db.execute(select(CmPodcastDownload.id).where(
        CmPodcastDownload.episode_id == ep.id, CmPodcastDownload.visitor.in_(keys),
        CmPodcastDownload.at > now - WINDOW).limit(1))).scalar_one_or_none()
    if seen is not None:
        await db.commit()
        return False
    db.add(CmPodcastDownload(episode_id=ep.id, show_id=ep.show_id, at=now, day=now.date(), visitor=mine,
                             client=client_of(ua)))
    await db.commit()
    return True


async def listens_by_episode(db: AsyncSession, show_id: int) -> dict[int, int]:
    """Écoutes comptées depuis toujours, par épisode de l'émission ({id de l'épisode: écoutes}) : le chiffre « vues »
    d'un épisode publié (relevé de la plateforme « podcast »). Épisode sans écoute : absent."""
    return dict((await db.execute(
        select(CmPodcastDownload.episode_id, func.count()).where(CmPodcastDownload.show_id == show_id)
        .group_by(CmPodcastDownload.episode_id))).all())


async def summary(db: AsyncSession, show_id: int, days: int, now: Optional[datetime] = None) -> dict:
    """Écoutes de l'émission : par jour (sur `days` jours, jours sans écoute compris), par épisode (total, 7 derniers
    jours, période) et par appli (période)."""
    now = now or utcnow()
    first = now.date() - timedelta(days=days - 1)
    per_day = dict((await db.execute(
        select(CmPodcastDownload.day, func.count()).where(CmPodcastDownload.show_id == show_id,
                                                          CmPodcastDownload.day >= first)
        .group_by(CmPodcastDownload.day))).all())
    series = [{"day": (first + timedelta(days=i)).isoformat(), "downloads": per_day.get(first + timedelta(days=i), 0)}
              for i in range(days)]
    week = now.date() - timedelta(days=6)
    rows = (await db.execute(
        select(CmPodcastDownload.episode_id, func.count(),
               func.count().filter(CmPodcastDownload.day >= week),
               func.count().filter(CmPodcastDownload.day >= first))
        .where(CmPodcastDownload.show_id == show_id).group_by(CmPodcastDownload.episode_id))).all()
    episodes = {eid: {"total": total, "last_7d": w, "period": p} for eid, total, w, p in rows}
    clients: dict[str, int] = {}
    for name, n in (await db.execute(
            select(CmPodcastDownload.client, func.count())
            .where(CmPodcastDownload.show_id == show_id, CmPodcastDownload.day >= first)
            .group_by(CmPodcastDownload.client))).all():
        clients[name or "other"] = clients.get(name or "other", 0) + n
    return {"days": series, "episodes": episodes, "clients": clients,
            "total": sum(e["total"] for e in episodes.values()), "period": sum(per_day.values())}


async def episode_days(db: AsyncSession, episode_id: int, days: int, now: Optional[datetime] = None) -> list[dict]:
    now = now or utcnow()
    first = now.date() - timedelta(days=days - 1)
    per_day = dict((await db.execute(
        select(CmPodcastDownload.day, func.count()).where(CmPodcastDownload.episode_id == episode_id,
                                                          CmPodcastDownload.day >= first)
        .group_by(CmPodcastDownload.day))).all())
    return [{"day": (first + timedelta(days=i)).isoformat(), "downloads": per_day.get(first + timedelta(days=i), 0)}
            for i in range(days)]
