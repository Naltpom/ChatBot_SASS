"""Lancement de cm.chapote.fr : bêta privée (liste d'attente) et maintenance, pour le site et l'app mobile.

Réglages du .env, relus à chaque requête (aucun rebuild, aucune nouvelle version de l'app) :
- `CM_APP_AVAILABLE` faux = bêta privée (faux par défaut en production : docker-compose.prod.yml) ; ouverture
  programmée possible avec `CM_APP_OPEN_AT` (heure de Paris) ; L'inscription et la connexion marchent toujours, mais une
  personne sans accès voit la liste d'attente (formulaire bêta) au lieu de l'app ;
- `CM_APP_MAINTENANCE` vrai = page de maintenance pour tous, sauf le staff ;
- `CM_APP_MAINTENANCE_FIN` : fin prévue, affichée (heure de Paris si sans fuseau).

Qui a l'accès pendant la bêta privée (`access_for`) :
- le staff : superadmins, adresses de `CM_ACCESS_EMAILS`, compte de la routine (`CM_SERVICE_USER_EMAIL`) ;
- `users.cm_access` = « actif » (comptes inscrits avant la liste d'attente) ou « beta » (accepté) ;
- les personnes invitées par quelqu'un : membre d'une équipe, groupe partagé avec elles, rôle cm.

La garde (`gate`) est posée sur les routeurs /api/cm/… : elle ne regarde que la session (cookie). Sans
session, elle laisse passer (la route répond elle-même 401, ou elle est publique : liens signés des
vidéos, webhooks Meta). Un jeton Bearer (routine, plugin) n'est jamais bloqué. Refus : 403 (liste
d'attente) ou 503 (maintenance), avec l'en-tête `X-Cm-Access` que le site et l'app lisent pour
afficher la bonne page. Session d'un compte provisoire (parcours d'inscription, jeton `prov`) : seulement les
routes du parcours (services/cm_provisional.path_allowed), sinon 403 `X-Cm-Access: provisional`.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db

logger = logging.getLogger(__name__)

PARIS = ZoneInfo("Europe/Paris")
OK, WAITLIST, MAINTENANCE = "ok", "waitlist", "maintenance"
GRANTED = ("beta", "actif")
HEADER = "X-Cm-Access"

# Routes /api/cm/… qui restent ouvertes à une session sans accès : l'état du lancement et le formulaire,
# l'apparence et la langue du compte (/profile), la connexion de l'app mobile (appareils, refresh, identité
# demandée à l'inscription, avis), le lien d'invitation à un groupe (on y entre par invitation) et la
# partie publique de l'assistant.
OPEN_PREFIXES = (
    "/api/cm/launch/",
    "/api/cm/profile",
    "/api/cm/public-config",
    "/api/cm/health",
    "/api/cm/mobile/",
    "/api/cm/invite-links/",
    "/api/cm/join",
    "/api/cm/assistant/public",
)


def _emails(raw: Optional[str]) -> set[str]:
    return {e.strip().lower() for e in (raw or "").split(",") if e.strip()}


def maintenance_end() -> Optional[datetime]:
    """Fin prévue de la maintenance (UTC, avec fuseau), ou None (vide ou illisible)."""
    return _paris_iso(settings.CM_APP_MAINTENANCE_FIN, "CM_APP_MAINTENANCE_FIN")


def _paris_iso(raw: str, name: str) -> Optional[datetime]:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        d = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        logger.warning("%s illisible : %r (attendu 2026-12-05T18:00)", name, raw)
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=PARIS)
    return d.astimezone(timezone.utc)


def opens_at() -> Optional[datetime]:
    """Ouverture programmée (CM_APP_OPEN_AT, UTC), ou None."""
    return _paris_iso(settings.CM_APP_OPEN_AT, "CM_APP_OPEN_AT")


def available() -> bool:
    """cm ouvert au public : CM_APP_AVAILABLE, ou l'heure d'ouverture programmée est passée."""
    if settings.CM_APP_AVAILABLE:
        return True
    at = opens_at()
    return at is not None and datetime.now(timezone.utc) >= at


def _z(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat().replace("+00:00", "Z") if d else None


def public_state() -> dict:
    """Ce que tout le monde peut savoir (page d'accueil, écran de connexion de l'app)."""
    end = maintenance_end()
    is_open = available()
    return {
        "available": is_open,
        "opens_at": None if is_open else _z(opens_at()),
        "maintenance": bool(settings.CM_APP_MAINTENANCE),
        "maintenance_end": _z(end),
    }


def is_staff(user) -> bool:
    email = (user.email or "").strip().lower()
    service = (settings.CM_SERVICE_USER_EMAIL or "").strip().lower()
    return bool(user.is_superadmin) or email in _emails(settings.CM_ACCESS_EMAILS) or (bool(service) and email == service)


async def invited(db: AsyncSession, user) -> bool:
    """Invitée par quelqu'un : un groupe partagé avec elle (pas refusé). cm ne lit plus les équipes de chapote.fr
    (docs/CM_FUSION_SPEC.md) : être membre d'une équipe de chatbots n'ouvre pas cm. Pendant la transition seulement,
    une équipe qui a encore des données cm (pas encore migrée) laisse entrer ses membres et les adresses qui y ont un
    rôle cm (invitation en attente)."""
    from src.models.cm import CmGroupShare, CmMemberRole
    from src.models.user import Membership
    from src.services.cm_access import team_has_cm_data_clause

    email = (user.email or "").strip().lower()
    q = select(
        or_(
            exists().where(or_(CmGroupShare.user_id == user.id, func.lower(CmGroupShare.email) == email),
                           CmGroupShare.status != "declined"),
            exists().where(Membership.user_id == user.id, team_has_cm_data_clause(Membership.organization_id)),
            exists().where(func.lower(CmMemberRole.email) == email,
                           team_has_cm_data_clause(CmMemberRole.organization_id)),
        )
    )
    return bool((await db.execute(q)).scalar())


async def access_for(db: AsyncSession, user) -> str:
    """OK, WAITLIST ou MAINTENANCE pour cette personne, d'après le .env et son compte."""
    if is_staff(user):
        return OK
    if settings.CM_APP_MAINTENANCE:
        return MAINTENANCE
    if available() or user.cm_access in GRANTED:
        return OK
    return OK if await invited(db, user) else WAITLIST


async def _session_user(request: Request, db: AsyncSession):
    """La personne de la session (cookie), ou None : jamais d'erreur ici, la route s'en charge."""
    from src.core.security import get_optional_user
    return await get_optional_user(request, db)


async def gate(request: Request, db: AsyncSession = Depends(get_db)) -> None:
    """Garde des routeurs /api/cm/… (voir l'en-tête du module)."""
    path = request.url.path
    from src.services import auth_sessions, cm_provisional
    if (auth_sessions.session_claims(request) or {}).get("prov"):
        # Compte provisoire d'un parcours d'inscription : seulement les routes du parcours (sans lecture en base),
        # et jamais pendant une maintenance (pas de staff parmi eux).
        if not cm_provisional.path_allowed(path, request.method):
            raise cm_provisional.refused_response()
        if settings.CM_APP_MAINTENANCE:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                "Chapote CM est en maintenance. Revenez un peu plus tard.",
                                headers={HEADER: MAINTENANCE})
        return
    if path.startswith(OPEN_PREFIXES):
        return
    if (request.headers.get("authorization") or "")[:7].lower() == "bearer ":
        return
    if not settings.CM_APP_MAINTENANCE and available():
        return                                   # ouvert à tous : pas de lecture en base
    user = await _session_user(request, db)
    if user is None:
        return
    access = await access_for(db, user)
    if access == MAINTENANCE:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Chapote CM est en maintenance. Revenez un peu plus tard.",
                            headers={HEADER: MAINTENANCE})
    if access == WAITLIST:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Chapote CM est en bêta privée : vous êtes sur la liste d'attente.",
                            headers={HEADER: WAITLIST})


async def gate_cm_app(request: Request, db: AsyncSession = Depends(get_db)) -> None:
    """Même garde pour /api/tiktok/… et /api/youtube/…, que chapote.fr utilise aussi : seulement
    pour les appels du site et de l'app cm (en-tête X-Chapote-App : cm ou cm-mobile)."""
    if (request.headers.get("x-chapote-app") or "").strip().lower() in ("cm", "cm-mobile"):
        await gate(request, db)
