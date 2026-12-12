"""cm : « Notre vision », Podcasts et LinkedIn passés à l'état « fait »

Revision ID: c7231fbb51bd
Revises: 714c5358d7eb
Create Date: 2027-02-27 10:00:00.000000

Seul l'état change (et la date de mise à jour de la ligne, lue par la page publique) : les textes ont pu être modifiés
depuis l'administration et restent tels quels. Une ligne écartée ou déjà faite n'est pas touchée, ce qui rend la
migration rejouable. La version publique de la feuille de route après cette migration est le contenu de repli de la
page (shared/cm-core/vision.ts → VISION_DEPART ; tests/test_cm_vision.py vérifie qu'ils sont identiques).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c7231fbb51bd'
down_revision: Union[str, None] = '714c5358d7eb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Réseau → état rendu par le retour arrière (celui des données de départ).
DONE = {"Podcasts": "planned", "LinkedIn": "idea"}
OPEN_STATUSES = ("idea", "planned", "in_progress")


def upgrade() -> None:
    bind = op.get_bind()
    query = sa.text(
        "UPDATE cm_vision_entries SET status = 'done', updated_at = now() AT TIME ZONE 'utc' "
        "WHERE network = :network AND status IN :open"
    ).bindparams(sa.bindparam("open", expanding=True))
    for network in DONE:
        bind.execute(query, {"network": network, "open": list(OPEN_STATUSES)})


def downgrade() -> None:
    bind = op.get_bind()
    query = sa.text(
        "UPDATE cm_vision_entries SET status = :before, updated_at = now() AT TIME ZONE 'utc' "
        "WHERE network = :network AND status = 'done'"
    )
    for network, before in DONE.items():
        bind.execute(query, {"network": network, "before": before})
