"""cm_feedback : d'où vient l'avis (plateforme, système, version du site ou de l'app, build, mise à jour, API)

Revision ID: c1a0de5e5508
Revises: c1a0de5e5507
Create Date: 2026-12-21 10:00:00.000000

Chaque avis envoyé depuis Réglages → Aide et avis (site et app) porte la version qui l'a envoyé, pour retrouver
un bogue : platform (web, android, ios), os (« Chrome · Windows », « Android 14 · Pixel 7 »), app_version (tag du
déploiement pour le site, 1.0.0 pour l'app), app_build (versionCode Android), bundle (mise à jour EAS en cours)
et api_version (version du serveur au moment de l'envoi). Colonnes nullables : les avis existants restent à NULL.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5508'
down_revision: Union[str, None] = 'c1a0de5e5507'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = (
    ('platform', 20),
    ('os', 120),
    ('app_version', 40),
    ('app_build', 40),
    ('bundle', 80),
    ('api_version', 40),
)


def upgrade() -> None:
    for name, length in COLUMNS:
        op.add_column('cm_feedback', sa.Column(name, sa.String(length=length), nullable=True))


def downgrade() -> None:
    for name, _ in reversed(COLUMNS):
        op.drop_column('cm_feedback', name)
