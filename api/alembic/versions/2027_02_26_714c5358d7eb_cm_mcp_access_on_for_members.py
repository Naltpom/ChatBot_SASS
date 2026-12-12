"""cm : « MCP disponible » allumé pour les comptes qui ont déjà accès à cm

Revision ID: 714c5358d7eb
Revises: 872c7fbc5cab
Create Date: 2027-02-26 10:00:00.000000

Une ligne allumée pour chaque compte actif et non fermé qui a accès à cm (adhésion `user_apps` active, ou
`users.cm_access` « beta » ou « actif ») et aucune ligne `cm_mcp_access` : un interrupteur déjà réglé par un admin,
allumé ou éteint, n'est pas touché. L'activation d'un compte fait la même chose pour les comptes suivants
(services/cm_features.enable_mcp_on_activation).

Les personnes qui entrent dans cm sans ligne `user_apps` active ni `cm_access` (invitées par un groupe partagé, équipe
CM_ACCESS_EMAILS, compte de la routine) ne sont pas prises ici : leur adhésion devient active à leur prochaine
connexion (services/memberships.touch), qui allume alors l'interrupteur.

Repère des lignes écrites ici, pour le retour arrière : sans auteur, allumées, et leur horodatage (l'heure de la
migration, à la seconde) finit par MARK_US microsecondes. Un admin qui règle ensuite l'interrupteur y met son nom et
l'heure : sa ligne n'est plus supprimée. Une ligne écrite par l'app à l'activation d'un compte sans admin tombe sur le
même repère une fois sur un million.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '714c5358d7eb'
down_revision: Union[str, None] = '872c7fbc5cab'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MARK_US = 424242


def upgrade() -> None:
    op.get_bind().execute(sa.text(
        "INSERT INTO cm_mcp_access (user_id, enabled, set_by_id, updated_at) "
        f"SELECT u.id, true, NULL, date_trunc('second', timezone('utc', now())) + interval '{MARK_US} microseconds' "
        "FROM users u "
        "WHERE (EXISTS (SELECT 1 FROM user_apps a WHERE a.user_id = u.id AND a.app = 'cm' AND a.status = 'active') "
        "       OR u.cm_access IN ('beta', 'actif')) "
        "  AND u.deletion_requested_at IS NULL AND u.is_active "
        "  AND NOT EXISTS (SELECT 1 FROM cm_mcp_access m WHERE m.user_id = u.id) "
        "ON CONFLICT (user_id) DO NOTHING"
    ))


def downgrade() -> None:
    op.get_bind().execute(sa.text(
        "DELETE FROM cm_mcp_access "
        "WHERE set_by_id IS NULL AND enabled "
        f"  AND mod(extract(microseconds FROM updated_at)::bigint, 1000000) = {MARK_US}"
    ))
