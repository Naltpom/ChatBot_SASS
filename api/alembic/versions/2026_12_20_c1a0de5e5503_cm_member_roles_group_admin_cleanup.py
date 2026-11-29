"""cm : rôles d'équipe gonflés par l'ancien partage de groupe (admin d'un groupe ⇒ admin de tout l'espace)

Avant le correctif, accepter un groupe partagé avec le niveau Admin, pour un membre de l'équipe qui n'avait pas
encore de rôle cm, créait sa ligne cm_member_roles SANS limite avec role = 'admin' : il devenait administrateur de
tous les comptes. Les lignes limitées à des groupes sont plafonnées à la lecture (cm_access.enrich) ; il reste ces
lignes sans limite. On les reconnaît sans ambiguïté : ligne sans limite, rôle admin, la personne n'est pas
administrateur de l'équipe, et la ligne a été créée au moment même (± 2 min) où elle a accepté un partage Admin
d'un groupe de cette équipe. Elles reviennent à 'editor', le rôle qu'elle avait avant (membre sans ligne = editor).
Idempotent ; le downgrade ne rétablit rien (on ne recrée pas une faille).

Revision ID: c1a0de5e5503
Revises: f1b3d5e7a9c2
Create Date: 2026-12-20 10:00:00.000000
"""
from typing import Sequence, Union

from alembic import op


revision: str = 'c1a0de5e5503'
down_revision: Union[str, None] = 'f1b3d5e7a9c2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SQL = """
        UPDATE cm_member_roles r SET role = 'editor'
        WHERE r.role = 'admin'
          AND COALESCE(CAST(r.group_ids AS TEXT), 'null') = 'null' AND COALESCE(CAST(r.account_keys AS TEXT), 'null') = 'null'
          AND NOT EXISTS (
              SELECT 1 FROM memberships m JOIN users u ON u.id = m.user_id
              WHERE m.organization_id = r.organization_id AND lower(u.email) = r.email AND m.role = 'admin')
          AND EXISTS (
              SELECT 1 FROM cm_group_shares s JOIN cm_groups g ON g.id = s.group_id
              WHERE g.organization_id = r.organization_id AND s.email = r.email AND s.status = 'accepted'
                AND s.role = 'admin' AND s.responded_at IS NOT NULL
                AND r.created_at BETWEEN s.responded_at - INTERVAL '2 minutes' AND s.responded_at + INTERVAL '2 minutes')
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    pass
