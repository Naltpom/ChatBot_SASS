"""Accès d'une personne à chaque réseau : fonctionnalités `platform_<réseau>` de services/cm_features.py (réglage
global et exception par personne, comme les autres fonctionnalités).

- Connexion (départ OAuth, formulaire d'une émission, départ Twitch) : réseau fermé pour la personne, 403
  `platform_off`. Les connexions de l'Espace client chapote.fr (équipes) n'y sont pas soumises.
- Création de cibles (POST /posts, ajout de cibles, programmation d'un brouillon, Chain, Clip Maker) et action sur
  une cible (modifier, publier maintenant, relancer) : réseau fermé pour la personne qui agit (une routine agit sous
  la personne de son jeton), 403 `platform_off`.
- Cibles programmées d'un compte dont le propriétaire perd le réseau ou la nature de la publication (`kind_<nature>`) :
  en pause (`PAUSED`, motif `platform_off` ou `kind_off`), jamais envoyées, dès le réglage (`on_feature_changed`,
  appelée par les routes de l'administration, une notification par personne) et au plus tard au moment de partir
  (`pause_at_departure`). Droit revenu : reprises à leur heure si elle est encore devant, sinon en brouillon à
  reprogrammer (motif `pause_expired`), jamais publiées en retard ; compte déconnecté entre-temps : en attente de sa
  reconnexion. Un compte d'équipe (sans propriétaire personne) n'est jamais mis en pause.
- Comptes déjà connectés : toujours listés, statistiques lisibles ; GET /accounts leur donne `can_post` faux et
  `blocked_reason: "platform_off"`.

Une plateforme sans fonctionnalité (plateforme factice des tests) est ouverte.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.i18n import tr, trf
from src.models.cm import POST_KIND_VIDEO, T_CANCELLED, T_DRAFT, T_PAUSED, T_SCHEDULED, CmPost, CmTarget
from src.models.user import User
from src.services import cm_account_data, cm_features, cm_push, platforms

PLATFORM_OFF = "platform_off"
KIND_OFF = "kind_off"
PAUSE_EXPIRED = "pause_expired"
NO_PUBLISHING = "no_publishing"
NOTIF_TYPE = "paused"
MESSAGE = "Ce réseau n'est pas ouvert pour votre compte."
PLATFORM_PAUSE_MESSAGE = "Ce réseau n'est plus ouvert pour le propriétaire du compte : la publication est en pause."
KIND_PAUSE_MESSAGE = ("Cette nature de publication n'est plus ouverte pour le propriétaire du compte : la publication "
                      "est en pause.")
EXPIRED_NOTICE = "L'heure est passée pendant la pause : reprogrammez cette publication."


def feature_key(platform: str) -> Optional[str]:
    return cm_features.PLATFORM_FEATURES.get(platform)


def names() -> tuple[str, ...]:
    """Réseaux réglables, dans l'ordre du registre puis Twitch."""
    return tuple(cm_features.PLATFORM_FEATURES)


def refused(platform: str) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, {"code": PLATFORM_OFF, "platform": platform, "message": MESSAGE})


async def allowed(db: AsyncSession, user, platform: str, cache: Optional[dict] = None,
                  channel: Optional[cm_features.Channel] = None) -> bool:
    key = feature_key(platform)
    if key is None:
        return True
    return await cm_features.has(db, user, key, cache, channel=channel)


async def require(db: AsyncSession, user, platform: str, cache: Optional[dict] = None) -> None:
    if not await allowed(db, user, platform, cache):
        raise refused(platform)


async def owner_allowed(db: AsyncSession, owner_id: Optional[int], platform: str,
                        cache: Optional[dict] = None) -> bool:
    """Le propriétaire `owner_id` d'un compte a-t-il le réseau ? Compte d'équipe ou propriétaire disparu : oui.
    Toujours lu au canal app : un appel du MCP suit la personne qui appelle, pas les réglages MCP du propriétaire."""
    if owner_id is None or feature_key(platform) is None:
        return True
    owner = await db.get(User, owner_id)
    return owner is None or await allowed(db, owner, platform, cache, channel=cm_features.APP)


async def access_map(db: AsyncSession, user, cache: Optional[dict] = None) -> dict[str, bool]:
    """{réseau: ouvert ?} pour la personne, Twitch compris."""
    return {name: await allowed(db, user, name, cache) for name in names()}


def access_from_states(states: Mapping[str, dict]) -> dict[str, bool]:
    """Même chose à partir des états d'une personne (`cm_features.states_for`)."""
    return {name: bool(states[key]["on"]) for name, key in cm_features.PLATFORM_FEATURES.items()}


async def owner_refusal(db: AsyncSession, owner_id: Optional[int], platform: str, kind: Optional[str],
                        cache: Optional[dict] = None) -> Optional[str]:
    """Droit qui manque au propriétaire `owner_id` d'un compte pour publier `kind` sur `platform` : `platform_off`,
    `kind_off`, ou None. Compte d'équipe ou propriétaire disparu : None. Canal app, comme `owner_allowed`."""
    if owner_id is None:
        return None
    owner = await db.get(User, owner_id)
    if owner is None:
        return None
    if not await allowed(db, owner, platform, cache, channel=cm_features.APP):
        return PLATFORM_OFF
    key = cm_features.POST_KIND_FEATURES.get(kind or POST_KIND_VIDEO)
    if key is not None and not await cm_features.has(db, owner, key, cache, channel=cm_features.APP):
        return KIND_OFF
    return None


def _pause(t: CmTarget, reason: str) -> None:
    t.status, t.fail_reason, t.notice = T_PAUSED, reason, None
    t.error_message = PLATFORM_PAUSE_MESSAGE if reason == PLATFORM_OFF else KIND_PAUSE_MESSAGE


def _resume(t: CmTarget, post: CmPost, revoked: bool, now) -> None:
    """Droit revenu : à son heure si elle est encore devant, sinon en brouillon à reprogrammer (jamais en retard) ;
    compte déconnecté entre-temps : attend sa reconnexion."""
    t.error_message = None
    if revoked:
        t.status, t.fail_reason = T_CANCELLED, cm_account_data.DISCONNECTED
    elif t.scheduled_at > now:
        t.status, t.fail_reason, t.notice = T_SCHEDULED, None, None
    else:
        t.status, t.fail_reason, t.notice = T_DRAFT, PAUSE_EXPIRED, EXPIRED_NOTICE
        post.draft_at = post.draft_at or now


async def sync_targets(db: AsyncSession, *, platform: Optional[str] = None, kinds: Optional[Iterable[str]] = None,
                       user_ids: Optional[list[int]] = None) -> dict[int, int]:
    """Cibles des comptes (de ces propriétaires, ou de tous ; de ce réseau ; de ces natures) dont le propriétaire a
    perdu ou retrouvé un droit : programmées à venir et droit perdu, en pause (`PAUSED`, motif `platform_off` ou
    `kind_off`) ; en pause et droit revenu, reprises (`_resume`). Commit fait ; rend {propriétaire: cibles mises en
    pause}."""
    now = utcnow()
    cache: dict = {}
    paused: dict[int, int] = {}
    for adapter in platforms.ALL:
        if platform is not None and adapter.name != platform:
            continue
        model = adapter.model
        stmt = (select(CmTarget, CmPost, model.owner_user_id, model.revoked_at)
                .join(model, model.id == CmTarget.account_id).join(CmPost, CmPost.id == CmTarget.post_id)
                .where(CmTarget.platform == adapter.name, model.owner_user_id.is_not(None),
                       or_(and_(CmTarget.status == T_SCHEDULED, CmTarget.scheduled_at > now),
                           CmTarget.status == T_PAUSED))
                .with_for_update(of=CmTarget))
        if user_ids is not None:
            stmt = stmt.where(model.owner_user_id.in_(user_ids))
        if kinds is not None:
            wanted = list(kinds)
            stmt = stmt.where(func.coalesce(CmPost.kind, POST_KIND_VIDEO).in_(wanted))
        for t, post, owner_id, revoked_at in (await db.execute(stmt)).all():
            reason = await owner_refusal(db, owner_id, adapter.name, post.kind, cache)
            if t.status == T_SCHEDULED and reason:
                _pause(t, reason)
                paused[owner_id] = paused.get(owner_id, 0) + 1
            elif t.status == T_PAUSED and reason and reason != t.fail_reason:
                _pause(t, reason)
            elif t.status == T_PAUSED and not reason:
                _resume(t, post, revoked_at is not None, now)
    await db.commit()
    return paused


async def notify_paused(db: AsyncSession, paused: Mapping[int, int]) -> None:
    """Une notification par personne : combien de ses publications viennent d'être mises en pause."""
    for owner_id, n in paused.items():
        if n:
            await cm_push.notify_person(
                db, owner_id, NOTIF_TYPE, link="/planning", email=False, data={"count": n},
                title=lambda lg: tr("Publications en pause", lg or "fr"),
                body=lambda lg, n=n: trf("{} publication(s) programmée(s) en pause : un droit de votre compte a été "
                                         "retiré. Elles reprendront s'il revient.", lg, n))


async def on_feature_changed(db: AsyncSession, key: str, user_ids: Optional[list[int]] = None) -> dict[int, int]:
    """Après le réglage de la fonctionnalité `key` (de ces personnes, ou globale) : `sync_targets` pour un réseau ou
    une nature, puis la notification des personnes concernées."""
    if key.startswith(cm_features.PLATFORM_PREFIX):
        paused = await sync_targets(db, platform=key[len(cm_features.PLATFORM_PREFIX):], user_ids=user_ids)
    elif key in cm_features.POST_KIND_FEATURES.values():
        kinds = [k for k, v in cm_features.POST_KIND_FEATURES.items() if v == key]
        paused = await sync_targets(db, kinds=kinds, user_ids=user_ids)
    else:
        return {}
    await notify_paused(db, paused)
    return paused


async def departure_refusal(db: AsyncSession, t: CmTarget, post: CmPost) -> Optional[str]:
    """Droit qui manque au propriétaire du compte d'une cible arrivée à son heure (None : elle part)."""
    adapter = platforms.find(t.platform)
    acc = None if adapter is None else await db.get(adapter.model, t.account_id)
    return None if acc is None else await owner_refusal(db, acc.owner_user_id, t.platform, post.kind)


async def pause_at_departure(db: AsyncSession, t: CmTarget, reason: str) -> None:
    """Cible arrivée à son heure sans le droit : en pause plutôt qu'envoyée ; la tentative comptée au départ est
    rendue, rien n'ayant été envoyé. Commit fait, propriétaire prévenu."""
    _pause(t, reason)
    t.attempts = max(0, (t.attempts or 1) - 1)
    await db.commit()
    adapter = platforms.find(t.platform)
    acc = None if adapter is None else await db.get(adapter.model, t.account_id)
    if acc is not None and acc.owner_user_id is not None:
        await notify_paused(db, {acc.owner_user_id: 1})
