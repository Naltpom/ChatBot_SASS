"""Relance des comptes inactifs : à `HOUR` h, heure du téléphone, après `STEPS` jours sans ouvrir l'app puis tous les
`REPEAT` jours, avec un message différent à chaque fois. Une app qui n'est plus à jour reçoit l'invitation à la mettre
à jour. Un palier manqué ne se rattrape pas : un compte n'a jamais qu'une relance par passage."""
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.core.auth import blocked_users
from src.ghosthands.notify import service as notify, texts
from src.ghosthands.notify.models import GhComeback, GhPushToken
from src.ghosthands.release.models import GhRelease
from src.ghosthands.telemetry.service import KEEP, last_versions
from src.models.music import MusicAppDevice

HOUR = 12
STEPS = (3, 7, 14, 30)
REPEAT = 30
MIN_GAP = timedelta(days=STEPS[0]) - timedelta(hours=1)
# Première version qui propose elle-même la mise à jour à l'ouverture.
WINDOW_SINCE = (0, 2, 0)


def step(idle: timedelta) -> int:
    """Nombre de paliers franchis après ce temps sans ouvrir l'app."""
    days = idle.days
    return sum(days >= s for s in STEPS) + max(0, days - STEPS[-1]) // REPEAT


def is_due(now: datetime, seen: datetime, sent: Optional[datetime]) -> bool:
    reached = step(now - seen)
    if sent is None or not reached:
        return reached > 0
    return now - sent >= MIN_GAP and (sent < seen or reached > step(sent - seen))


def how_to_update(platform: Optional[str], version: Optional[str], latest: dict[str, int]) -> Optional[str]:
    """Clé de `texts.HOW` si l'app installée (« 0.2.0+31 ») est ancienne, None si elle est à jour. Sans version connue,
    l'app est trop vieille pour l'envoyer."""
    if platform not in ("android", "ios"):
        return None
    name, _, build = (version or "0").partition("+")
    if tuple(int(p) if p.isdigit() else 0 for p in name.split(".")) < WINDOW_SINCE:
        return platform
    return "window" if build.isdigit() and int(build) < latest.get(platform, 0) else None


async def _idle(db: AsyncSession, at: datetime) -> dict[int, list]:
    """Téléphones à prévenir de chaque compte qui aura franchi le premier palier à `at`."""
    last = func.max(func.coalesce(MusicAppDevice.last_used_at, MusicAppDevice.created_at))
    seen = (select(MusicAppDevice.user_id, last.label("at")).group_by(MusicAppDevice.user_id)
            .having(last <= at - timedelta(days=STEPS[0])).subquery())
    rows = (await db.execute(
        select(GhPushToken.user_id, GhPushToken.token, GhPushToken.lang, GhPushToken.utc_offset, MusicAppDevice.platform,
               seen.c.at, GhComeback.sent_at, GhComeback.total)
        .join(MusicAppDevice, MusicAppDevice.id == GhPushToken.device_id)
        .join(seen, seen.c.user_id == GhPushToken.user_id)
        .outerjoin(GhComeback, GhComeback.user_id == GhPushToken.user_id)
        .where(MusicAppDevice.revoked_at.is_(None), GhPushToken.user_id.not_in(notify.muted("comeback")),
               GhPushToken.user_id.not_in(blocked_users())))).all()
    out = defaultdict(list)
    for r in rows:
        out[r.user_id].append(r)
    return out


def _wait(now: datetime, phones: list) -> timedelta:
    """Temps avant l'heure de la relance sur le téléphone ; nul pendant toute cette heure."""
    local = notify.local_time(now, max((p.utc_offset for p in phones if p.utc_offset is not None), default=None))
    if local.hour == HOUR:
        return timedelta()
    return (local.replace(hour=HOUR, minute=0, second=0, microsecond=0) - local) % timedelta(days=1)


async def reserved(db: AsyncSession, now: Optional[datetime] = None) -> set[int]:
    """Comptes relancés il y a peu ou qui vont l'être : une annonce générale leur ferait deux notifications de suite."""
    now = now or utcnow()
    out = await notify.relaunched(db, now)
    for user_id, phones in (await _idle(db, now + notify.QUIET)).items():
        wait = _wait(now, phones)
        if wait < notify.QUIET and is_due(now + wait, phones[0].at, phones[0].sent_at):
            out.add(user_id)
    return out


async def tick(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Relance les comptes dont c'est l'heure et le jour, sauf ceux qu'un événement vient de prévenir ; renvoie leur
    nombre."""
    now = now or utcnow()
    due = {u: phones for u, phones in (await _idle(db, now)).items()
           if not _wait(now, phones) and is_due(now, phones[0].at, phones[0].sent_at) and not await notify.told_recently(u)}
    if not due:
        return 0
    versions = await last_versions(db, list(due))
    latest = dict((await db.execute(select(GhRelease.platform, GhRelease.build))).all())
    out = []
    for user_id, phones in due.items():
        for p in phones:
            version = versions.get(user_id, {}).get(p.platform)
            # Les événements qui portent la version sont purgés après `KEEP` : son absence ne dit alors plus rien.
            forgotten = version is None and now - p.at >= KEEP
            how = None if forgotten else how_to_update(p.platform, version, latest)
            out.append(notify.message(p.token, *texts.comeback(p.total or 0, p.lang, how), "/"))
    # Noté avant l'envoi : une panne fait perdre une relance plutôt que d'en envoyer deux.
    stmt = insert(GhComeback).values([{"user_id": u, "sent_at": now, "total": 1} for u in due])
    await db.execute(stmt.on_conflict_do_update(index_elements=["user_id"],
                                                set_={"sent_at": now, "total": GhComeback.total + 1}))
    await db.commit()
    await notify.send(out)
    return len(due)
