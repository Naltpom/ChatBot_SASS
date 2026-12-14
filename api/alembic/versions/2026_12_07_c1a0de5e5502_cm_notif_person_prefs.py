"""cm : réglages de notifications par personne (cm_profiles), « Recevoir ici » et langue par appareil

Revision ID: c1a0de5e5502
Revises: c1a0de5e5501
Create Date: 2026-12-20 10:00:00.000000

Les réglages étaient rangés par appareil (cm_mobile_devices.push_prefs, cm_web_push_subscriptions.prefs) : un
téléphone et deux navigateurs = trois réglages différents. Ils passent sur la personne (cm_profiles.notif_prefs,
notif_accounts). Reprise : ce qu'au moins un appareil avait coupé reste coupé, sur ce canal (téléphone ou
navigateur) ; un compte coupé sur un appareil (« instagram:9:comments ») devient une exception de ce compte.
« Échec » coupé ne coupe plus « compte à reconnecter » (type à part, jamais repris d'« Échec »). Les anciennes
colonnes restent (retour arrière), elles ne sont plus lues.
"""
import json
import re
from typing import Iterable, Optional, Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5502'
down_revision: Union[str, None] = 'c1a0de5e5501'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Ancienne clé → type du catalogue (services/cm_notif_catalog.py), figé ici pour que la migration ne bouge plus.
LEGACY = {"published": "published", "failed": "failed", "draft": "tiktok_inbox", "comments": "comments",
          "storage": "storage", "messages": "messages"}
ACCOUNT_RE = re.compile(r"^(instagram|tiktok|youtube):(\d{1,10}):(comments|messages)$")
ACCOUNT_TYPES = {"comments": ("youtube", "instagram"), "messages": ("instagram",)}


def person_prefs(phone: Iterable[Optional[dict]], web: Iterable[Optional[dict]]) -> tuple[Optional[dict], Optional[dict]]:
    """Réglages par appareil d'une personne → (notif_prefs, notif_accounts). Seul ce qui est coupé est gardé
    (le défaut des canaux téléphone et navigateur est « activé » pour tous les types)."""
    prefs: dict[str, dict[str, bool]] = {}
    off: dict[str, set] = {}
    for channel, rows in (("phone", phone), ("web", web)):
        for raw in rows:
            if isinstance(raw, str):            # JSON lu par une requête texte : pas encore décodé
                raw = json.loads(raw)
            for k, v in (raw or {}).items():
                if v is not False:
                    continue
                if k in LEGACY:
                    prefs.setdefault(LEGACY[k], {})[channel] = False
                    continue
                m = ACCOUNT_RE.match(str(k))
                if m and m.group(1) in ACCOUNT_TYPES[m.group(3)]:
                    off.setdefault(f"{m.group(1)}:{m.group(2)}", set()).add(m.group(3))
    accounts = {acc: {"mode": "custom", "off": sorted(types)} for acc, types in off.items()}
    return prefs or None, accounts or None


def _add(table: str, column: sa.Column) -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}
    if column.name not in cols:
        op.add_column(table, column)


def _drop(table: str, name: str) -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}
    if name in cols:
        op.drop_column(table, name)


def upgrade() -> None:
    _add('cm_profiles', sa.Column('notif_prefs', sa.JSON(), nullable=True))
    _add('cm_profiles', sa.Column('notif_accounts', sa.JSON(), nullable=True))
    _add('cm_profiles', sa.Column('locale', sa.String(10), nullable=True))
    _add('cm_profiles', sa.Column('web_seen_at', sa.DateTime(), nullable=True))
    for table in ('cm_mobile_devices', 'cm_web_push_subscriptions'):
        _add(table, sa.Column('enabled', sa.Boolean(), nullable=False, server_default=sa.true()))
        _add(table, sa.Column('locale', sa.String(10), nullable=True))

    bind = op.get_bind()
    phone: dict[int, list] = {}
    web: dict[int, list] = {}
    for uid, raw in bind.execute(sa.text(
            "SELECT user_id, push_prefs FROM cm_mobile_devices WHERE revoked_at IS NULL AND push_prefs IS NOT NULL")):
        phone.setdefault(uid, []).append(raw)
    for uid, raw in bind.execute(sa.text("SELECT user_id, prefs FROM cm_web_push_subscriptions WHERE prefs IS NOT NULL")):
        web.setdefault(uid, []).append(raw)
    profiles = sa.table('cm_profiles', sa.column('user_id', sa.Integer),
                        sa.column('notif_prefs', sa.JSON(none_as_null=True)),
                        sa.column('notif_accounts', sa.JSON(none_as_null=True)),
                        sa.column('prefs_rev', sa.Integer), sa.column('updated_at', sa.DateTime))
    for uid in sorted(set(phone) | set(web)):
        prefs, accounts = person_prefs(phone.get(uid, []), web.get(uid, []))
        if prefs is None and accounts is None:
            continue
        # Idempotent : une personne déjà reprise (réglages présents) n'est pas touchée.
        found = bind.execute(sa.text("SELECT notif_prefs IS NOT NULL OR notif_accounts IS NOT NULL FROM cm_profiles "
                                     "WHERE user_id = :u"), {"u": uid}).first()
        if found is None:
            bind.execute(profiles.insert().values(user_id=uid, notif_prefs=prefs, notif_accounts=accounts, prefs_rev=0,
                                                  updated_at=sa.func.now()))
        elif not found[0]:
            bind.execute(profiles.update().where(profiles.c.user_id == uid).values(notif_prefs=prefs, notif_accounts=accounts))


def downgrade() -> None:
    # Les réglages par appareil (jamais effacés) reprennent la main ; ce qui a été réglé depuis est perdu.
    for table in ('cm_web_push_subscriptions', 'cm_mobile_devices'):
        _drop(table, 'locale')
        _drop(table, 'enabled')
    for name in ('web_seen_at', 'locale', 'notif_accounts', 'notif_prefs'):
        _drop('cm_profiles', name)
