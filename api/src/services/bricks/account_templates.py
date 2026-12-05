"""Modèles d'automatisation des comptes et du stockage : palier d'abonnés, compte à reconnecter, Drive presque plein.
Les textes des notifications sont en français : la personne les modifie dans l'éditeur."""
from __future__ import annotations

from src.services import cm_bricks as b

_RECONNECT_TEXT = "{{trigger.account.name}} ({{trigger.account.platform}}) est à reconnecter."

b.template(
    "account.milestone", provider="account", jobs=("video_creator", "agency"),
    title="Palier d'abonnés", title_en="Follower milestone",
    description="Quand un compte franchit le palier d'abonnés choisi, me prévenir.",
    description_en="When an account passes the chosen follower milestone, notify me.",
    gain="Célébrer sans y penser.",
    gain_en="Celebrate without thinking about it.",
    definition={
        "trigger": {"key": "account.followers.threshold", "version": 1, "params": {"value": b.to_fill()}},
        "steps": [{"key": "chain.notify.me", "version": 1, "params": {
            "text": "{{trigger.account.name}} a passé {{trigger.account.followers}} abonnés."}}],
    },
)

b.template(
    "account.reconnect_me", provider="account", jobs=("video_creator",),
    title="Compte à reconnecter", title_en="Account to reconnect",
    description="Quand un compte doit être reconnecté, me prévenir.",
    description_en="When an account needs reconnecting, notify me.",
    gain="Rien ne part dans le vide.",
    gain_en="Nothing gets lost.",
    definition={
        "trigger": {"key": "account.reconnect.needed", "version": 1, "params": {}},
        "steps": [{"key": "chain.notify.me", "version": 1, "params": {"text": _RECONNECT_TEXT}}],
    },
)

b.template(
    "account.reconnect_member", provider="account", jobs=("agency",),
    title="Compte à reconnecter : prévenir le chargé de compte", title_en="Account to reconnect: notify the manager",
    description="Quand un compte doit être reconnecté, prévenir le membre de l'équipe choisi.",
    description_en="When an account needs reconnecting, notify the chosen team member.",
    gain="Personne ne découvre une semaine de publications manquées.",
    gain_en="Nobody finds out about a week of missed posts.",
    definition={
        "trigger": {"key": "account.reconnect.needed", "version": 1, "params": {}},
        "steps": [{"key": "chain.notify.member", "version": 1, "params": {
            "member": b.to_fill(), "text": _RECONNECT_TEXT}}],
    },
)

b.template(
    "account.storage_full", provider="account", jobs=("agency",),
    title="Drive presque plein", title_en="Drive almost full",
    description="Quand un Drive relié est presque plein, me prévenir.",
    description_en="When a linked Drive is almost full, notify me.",
    gain="Les vidéos continuent d'être rangées.",
    gain_en="Videos keep being filed.",
    definition={
        "trigger": {"key": "storage.drive.almost_full", "version": 1, "params": {}},
        "steps": [{"key": "chain.notify.me", "version": 1, "params": {
            "text": "Le Drive {{trigger.drive.name}} est presque plein."}}],
    },
)
