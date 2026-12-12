"""Âge minimum de Chapote CM (CM_MIN_AGE) : date à laquelle un compte trop jeune s'ouvre.

Une personne sous l'âge minimum termine son inscription (routers/cm_mobile.py, /identity), puis tout le reste de
l'API cm lui répond 403 `age_blocked` jusqu'à son anniversaire (services/cm_deps.get_cm_user) : le site et l'app (même
une ancienne version) appliquent ainsi la même règle. Sans identité enregistrée (comptes d'avant, étape pas encore
faite) : rien n'est bloqué ici, les clients renvoient vers l'étape d'identité.
"""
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
