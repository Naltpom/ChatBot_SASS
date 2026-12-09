"""Heure de la prochaine copie et rattrapage au démarrage."""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

CATCH_UP_AFTER = timedelta(hours=24)


def parse_time(value: str) -> time:
    hh, _, mm = value.strip().partition(":")
    return time(int(hh), int(mm or 0))


def next_run(now: datetime, at: str, tz: str) -> datetime:
    """Prochain passage strictement après `now` (aware), à l'heure locale `at` du fuseau `tz`, rendu en UTC.

    L'heure se calcule chaque jour dans le fuseau : elle suit les changements d'heure. Une heure locale qui
    n'existe pas (saut de printemps) tombe juste après le saut.
    """
    zone = ZoneInfo(tz)
    t = parse_time(at)
    day = now.astimezone(zone).date()
    for offset in range(3):
        local = datetime.combine(day + timedelta(days=offset), t, tzinfo=zone)
        utc = local.astimezone(timezone.utc)
        if utc > now:
            return utc
    raise AssertionError("aucun passage dans les trois jours")


def needs_catch_up(last_ok: Optional[datetime], now: datetime) -> bool:
    """Au démarrage : copie tout de suite si aucune copie réussie depuis CATCH_UP_AFTER (service arrêté, nouveau
    serveur, nuit manquée)."""
    return last_ok is None or now - last_ok >= CATCH_UP_AFTER
