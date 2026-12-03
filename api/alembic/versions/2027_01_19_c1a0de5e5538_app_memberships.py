"""comptes : une adhésion par app (user_apps.status / role), propriétaire de la plateforme, données communes

Revision ID: c1a0de5e5538
Revises: c1a0de5e5537
Create Date: 2027-01-19 10:00:00.000000

Un compte Chapote = une identité commune ; chaque app (chapote, cm, music, emails) a ses membres
(services/memberships.py). Reprise des données, sans rien retirer à personne qui utilise déjà une app :
- nathan.provost78990@gmail.com : propriétaire de la plateforme (admin de chaque app, quoi qu'il arrive) ;
- chapote.fr : membres = comptes créés sur chapote.fr (ou avant les autres apps), membres d'une équipe, et ceux qui
  l'ont déjà utilisée ; les anciens superadmins y sont admins (et seulement là) ;
- cm : actif = accepté dans la bêta, invité par un partage de groupes, ou ancien accès « actif » déjà passé par cm
  (hors anciens superadmins) ; liste d'attente = inscrits au formulaire bêta ou passés par cm sans accès ;
- music : ceux qui l'ont déjà utilisée ou s'y sont inscrits ; les anciens superadmins qui y étaient passés en sont admins ;
- emails (outil interne) : anciens superadmins qui l'utilisaient déjà, en admin ;
- prénom, nom et date de naissance repris de cm_user_identities (données communes à toutes les apps).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5538'
down_revision: Union[str, None] = 'c1a0de5e5537'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OWNER = "nathan.provost78990@gmail.com"


def _ensure(where_users_sql: str, app: str, status: str = "active", role: str = "member") -> None:
    """Crée l'adhésion manquante des comptes choisis (sans toucher aux adhésions existantes)."""
    op.execute(sa.text(
        f"INSERT INTO user_apps (user_id, app, first_seen_at, last_seen_at, status, role, joined_at) "
        f"SELECT u.id, '{app}', u.created_at, u.created_at, '{status}', '{role}', "
        f"{'u.created_at' if status == 'active' else 'NULL'} FROM users u WHERE ({where_users_sql}) "
        f"ON CONFLICT ON CONSTRAINT uq_user_apps_user_app DO NOTHING"))


def upgrade() -> None:
    op.add_column('users', sa.Column('is_platform_owner', sa.Boolean(), nullable=False, server_default=sa.text('false')))
    op.add_column('users', sa.Column('first_name', sa.String(80), nullable=True))
    op.add_column('users', sa.Column('last_name', sa.String(80), nullable=True))
    op.add_column('users', sa.Column('birth_date', sa.Date(), nullable=True))
    op.add_column('user_apps', sa.Column('status', sa.String(20), nullable=False, server_default='active'))
    op.add_column('user_apps', sa.Column('role', sa.String(20), nullable=False, server_default='member'))
    op.add_column('user_apps', sa.Column('joined_at', sa.DateTime(), nullable=True))
    op.create_index('ix_user_apps_app_status', 'user_apps', ['app', 'status'])

    op.execute(sa.text(f"UPDATE users SET is_platform_owner = true WHERE lower(email) = '{OWNER}'"))
    op.execute(sa.text("UPDATE user_apps SET joined_at = first_seen_at"))

    # chapote.fr
    _ensure("u.signup_app IS NULL OR u.signup_app = 'chapote' OR u.is_superadmin "
            "OR EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = u.id)", "chapote")
    op.execute(sa.text("UPDATE user_apps SET role = 'admin' WHERE app = 'chapote' "
                       "AND user_id IN (SELECT id FROM users WHERE is_superadmin)"))

    # cm : on recalcule l'état de chacun (une ligne « cm » ne notait jusqu'ici qu'un passage).
    # Avant : `cm_access` « actif » avait été donné à TOUS les comptes existants le 12/12/2026 (chapote.fr compris),
    # et les superadmins de chapote.fr entraient dans cm comme équipe. Membre de cm désormais : accepté dans la bêta,
    # invité par un partage, ou « actif » ET déjà passé par cm (ligne cm, préférences cm) sans être un ancien
    # superadmin (un admin de chapote.fr n'est pas membre de cm : il rejoint la bêta comme tout le monde).
    cm_active = ("u.cm_access = 'beta' "
                 "OR EXISTS (SELECT 1 FROM cm_group_shares s WHERE s.user_id = u.id AND s.status <> 'declined') "
                 "OR (u.cm_access = 'actif' AND NOT u.is_superadmin AND ("
                 "EXISTS (SELECT 1 FROM user_apps a WHERE a.user_id = u.id AND a.app = 'cm') "
                 "OR EXISTS (SELECT 1 FROM cm_profiles p WHERE p.user_id = u.id)))")
    op.execute(sa.text(f"UPDATE user_apps SET status = 'waitlist', joined_at = NULL WHERE app = 'cm'"))
    op.execute(sa.text(f"UPDATE user_apps SET status = 'active', joined_at = coalesce(joined_at, first_seen_at) "
                       f"WHERE app = 'cm' AND user_id IN (SELECT u.id FROM users u WHERE {cm_active})"))
    _ensure(cm_active, "cm")
    _ensure("EXISTS (SELECT 1 FROM cm_waitlist w WHERE w.user_id = u.id)", "cm", status="waitlist")

    # music : les anciens superadmins qui administraient déjà la boutique (ligne music) en restent admins.
    _ensure("u.signup_app = 'music'", "music")
    op.execute(sa.text("UPDATE user_apps SET role = 'admin' WHERE app = 'music' "
                       "AND user_id IN (SELECT id FROM users WHERE is_superadmin)"))

    # emails (outil interne) : les anciens superadmins qui l'utilisaient déjà en restent admins.
    op.execute(sa.text("UPDATE user_apps SET role = 'admin' WHERE app = 'emails' "
                       "AND user_id IN (SELECT id FROM users WHERE is_superadmin)"))
    op.execute(sa.text("UPDATE user_apps SET status = 'blocked' WHERE app = 'emails' AND role <> 'admin'"))

    # Le propriétaire : membre et admin de chaque app.
    for app in ("chapote", "cm", "music", "emails"):
        _ensure(f"lower(u.email) = '{OWNER}'", app, role="admin")
        op.execute(sa.text(f"UPDATE user_apps SET status = 'active', role = 'admin', joined_at = coalesce(joined_at, first_seen_at) "
                           f"WHERE app = '{app}' AND user_id IN (SELECT id FROM users WHERE lower(email) = '{OWNER}')"))
    op.execute(sa.text(f"UPDATE users SET is_superadmin = true WHERE lower(email) = '{OWNER}'"))

    # Libellé `users.cm_access` aligné sur l'adhésion (liste d'attente de l'administration) : « actif » pour les
    # membres qui n'avaient rien, retiré à ceux qui ne sont pas membres de cm.
    op.execute(sa.text("UPDATE users SET cm_access = 'actif' WHERE (cm_access IS NULL OR cm_access NOT IN ('beta', 'actif')) "
                       "AND id IN (SELECT user_id FROM user_apps WHERE app = 'cm' AND status = 'active')"))
    op.execute(sa.text("UPDATE users SET cm_access = NULL WHERE cm_access IN ('beta', 'actif') "
                       "AND id NOT IN (SELECT user_id FROM user_apps WHERE app = 'cm' AND status = 'active')"))

    # Données communes : prénom, nom, date de naissance (cm_user_identities -> users).
    op.execute(sa.text("UPDATE users u SET first_name = i.first_name, last_name = i.last_name, birth_date = i.birth_date "
                       "FROM cm_user_identities i WHERE i.user_id = u.id"))


def downgrade() -> None:
    op.drop_index('ix_user_apps_app_status', table_name='user_apps')
    op.drop_column('user_apps', 'joined_at')
    op.drop_column('user_apps', 'role')
    op.drop_column('user_apps', 'status')
    op.drop_column('users', 'birth_date')
    op.drop_column('users', 'last_name')
    op.drop_column('users', 'first_name')
    op.drop_column('users', 'is_platform_owner')
