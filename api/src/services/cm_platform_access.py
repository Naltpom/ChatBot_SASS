"""Accès d'une personne à chaque réseau : fonctionnalités `platform_<réseau>` de services/cm_features.py (réglage
global et exception par personne, comme les autres fonctionnalités).

- Connexion (départ OAuth, formulaire d'une émission, départ Twitch) : réseau fermé pour la personne, 403
  `platform_off`. Les connexions de l'Espace client chapote.fr (équipes) n'y sont pas soumises.
- Création de cibles (POST /posts, ajout de cibles, programmation d'un brouillon, Chain, Clip Maker) et action sur
  une cible (modifier, publier maintenant, relancer) : réseau fermé pour la personne qui agit (une routine agit sous
  la personne de son jeton), 403 `platform_off`.
- Cibles programmées d'un compte dont le propriétaire perd le réseau : annulées (motif `platform_off`) dès le réglage
  (`on_feature_changed`, appelée par les routes de l'administration), et au plus tard au moment de partir
  (cm_jobs.dispatch_target) ; reprises si le réseau est rouvert avant leur heure, ou mises en attente de la
  reconnexion si le compte est déconnecté. Un compte d'équipe (sans propriétaire personne) n'est jamais coupé.
- Comptes déjà connectés : toujours listés, statistiques lisibles ; GET /accounts leur donne `can_post` faux et
  `blocked_reason: "platform_off"`.

Une plateforme sans fonctionnalité (plateforme factice des tests) est ouverte.
"""
from __future__ import annotations

from typing import Mapping, Optional

from fastapi import HTTPException, status
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import T_CANCELLED, T_SCHEDULED, CmTarget
from src.models.user import User
from src.services import cm_account_data, cm_features, platforms

PLATFORM_OFF = "platform_off"
NO_PUBLISHING = "no_publishing"
MESSAGE = "Ce réseau n'est pas ouvert pour votre compte."
OWNER_MESSAGE = "Ce réseau n'est plus ouvert pour le propriétaire du compte : la publication est annulée."


def feature_key(platform: str) -> Optional[str]:
    return cm_features.PLATFORM_FEATURES.get(platform)


def names() -> tuple[str, ...]:
    """Réseaux réglables, dans l'ordre du registre puis Twitch."""
    return tuple(cm_features.PLATFORM_FEATURES)


def refused(platform: str) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, {"code": PLATFORM_OFF, "platform": platform, "message": MESSAGE})


async def allowed(db: AsyncSession, user, platform: str, cache: Optional[dict] = None) -> bool:
    key = feature_key(platform)
    if key is None:
        return True
    return await cm_features.has(db, user, key, cache)


async def require(db: AsyncSession, user, platform: str, cache: Optional[dict] = None) -> None:
    if not await allowed(db, user, platform, cache):
        raise refused(platform)


async def owner_allowed(db: AsyncSession, owner_id: Optional[int], platform: str,
                        cache: Optional[dict] = None) -> bool:
    """Le propriétaire `owner_id` d'un compte a-t-il le réseau ? Compte d'équipe ou propriétaire disparu : oui."""
    if owner_id is None or feature_key(platform) is None:
        return True
    owner = await db.get(User, owner_id)
    return owner is None or await allowed(db, owner, platform, cache)


async def access_map(db: AsyncSession, user, cache: Optional[dict] = None) -> dict[str, bool]:
    """{réseau: ouvert ?} pour la personne, Twitch compris."""
    return {name: await allowed(db, user, name, cache) for name in names()}


def access_from_states(states: Mapping[str, dict]) -> dict[str, bool]:
    """Même chose à partir des états d'une personne (`cm_features.states_for`)."""
    return {name: bool(states[key]["on"]) for name, key in cm_features.PLATFORM_FEATURES.items()}


async def sync_targets(db: AsyncSession, platform: str, user_ids: Optional[list[int]] = None) -> int:
    """Cibles à venir des comptes de `platform` (de ces propriétaires, ou de tous) : programmées et propriétaire sans le
    réseau, annulées (motif `platform_off`) ; annulées pour ce motif et réseau rouvert, reprogrammées, ou mises en
    attente de la reconnexion (motif `account_disconnected`) si le compte est déconnecté. Commit fait ; rend le nombre
    de cibles changées."""
    adapter = platforms.find(platform)
    if adapter is None:
        return 0
    model = adapter.model
    stmt = (select(CmTarget, model.owner_user_id, model.revoked_at).join(model, model.id == CmTarget.account_id)
            .where(CmTarget.platform == platform, CmTarget.scheduled_at > utcnow(),
                   or_(CmTarget.status == T_SCHEDULED,
                       and_(CmTarget.status == T_CANCELLED, CmTarget.fail_reason == PLATFORM_OFF)))
            .with_for_update(of=CmTarget))
    if user_ids is not None:
        stmt = stmt.where(model.owner_user_id.in_(user_ids))
    cache: dict = {}
    changed = 0
    for t, owner_id, revoked_at in (await db.execute(stmt)).all():
        ok = await owner_allowed(db, owner_id, platform, cache)
        if t.status == T_SCHEDULED and not ok:
            t.status, t.fail_reason, t.error_message = T_CANCELLED, PLATFORM_OFF, OWNER_MESSAGE
            changed += 1
        elif t.status == T_CANCELLED and ok and revoked_at is not None:
            t.fail_reason, t.error_message = cm_account_data.DISCONNECTED, None
            changed += 1
        elif t.status == T_CANCELLED and ok:
            t.status, t.fail_reason, t.error_message = T_SCHEDULED, None, None
            changed += 1
    await db.commit()
    return changed


async def on_feature_changed(db: AsyncSession, key: str, user_ids: Optional[list[int]] = None) -> int:
    """Après le réglage de la fonctionnalité `key` (de ces personnes, ou globale) : `sync_targets` pour un réseau."""
    if not key.startswith(cm_features.PLATFORM_PREFIX):
        return 0
    return await sync_targets(db, key[len(cm_features.PLATFORM_PREFIX):], user_ids)


def cancel_at_departure(t: CmTarget) -> None:
    """Cible arrivée à son heure alors que le propriétaire du compte n'a plus le réseau ; la tentative comptée au
    départ est rendue, rien n'ayant été envoyé."""
    t.status, t.fail_reason, t.error_message = T_CANCELLED, PLATFORM_OFF, OWNER_MESSAGE
    t.attempts = max(0, (t.attempts or 1) - 1)
