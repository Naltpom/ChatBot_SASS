from datetime import date
from typing import Optional

from src.core.config import settings


def birthday(born: date, years: int) -> date:
    try:
        return born.replace(year=born.year + years)
    except ValueError:  # 29 février
        return date(born.year + years, 3, 1)


def blocked_until(row) -> Optional[date]:
    """Date d'ouverture si la personne n'a pas encore l'âge minimum, sinon None."""
    if row is None or row.birth_date is None:
        return None
    until = birthday(row.birth_date, settings.CM_MIN_AGE)
    return until if until > date.today() else None
