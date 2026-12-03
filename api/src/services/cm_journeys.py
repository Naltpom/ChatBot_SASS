"""Parcours d'inscription cachés de cm.chapote.fr : accès bêta direct, parcours de chaque compte, étapes mesurées.

Trois parcours, ouverts par des adresses que le product owner envoie lui-même (jamais liées, `noindex` ; les
adresses du site sont dans cm/src/parcours.ts) :
- `classique`  : l'inscription habituelle (/inscription puis /bienvenue) ;
- `planifier`  : on programme d'abord, on s'inscrit après (compte provisoire : services/cm_provisional.py) ;
- `discussion` : conversation guidée (même compte provisoire ; services/cm_discussion.py).

Accès bêta (`grant_beta`) : décidé ici, côté serveur, jamais sur la seule parole du site.
- Parcours « classique » : POST /api/cm/journeys/classique/start pose un marqueur SIGNÉ (cookie httpOnly
  `chapote_journey`, JWT de 24 h, limité à /api/auth sur cet hôte). À la création du compte (POST /api/auth/register,
  ou Google pour un nouveau compte), `apply_signup_marker` le vérifie : accès bêta, parcours noté sur le compte,
  étape « compte créé ». Un marqueur absent, expiré ou falsifié ne donne rien.
- Comptes provisoires : l'accès est donné à la finalisation (cm_provisional.finalise).

Étapes (`milestone`) : une ligne par visiteur et par étape dans cm_journey_milestones (STEPS). Le visiteur est tiré
au départ (jti du marqueur, ou du compte provisoire) ; les étapes suivantes d'un compte retrouvent son visiteur.
Aucune étape ne fait jamais échouer l'action mesurée (erreur journalisée, rien de plus). `funnel` : les chiffres
par parcours pour « Bêta et lancement » (/admin/beta).
"""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Optional

from fastapi import Request, Response
from jose import JWTError, jwt
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm_journey import CmJourneyMilestone

logger = logging.getLogger(__name__)

CLASSIQUE, PLANIFIER, DISCUSSION = "classique", "planifier", "discussion"
JOURNEYS = (CLASSIQUE, PLANIFIER, DISCUSSION)
# Parcours qui commencent par un compte provisoire (sans e-mail).
PROVISIONAL_JOURNEYS = (PLANIFIER, DISCUSSION)

STARTED, ACCOUNT_CREATED, ACCOUNT_CONNECTED = "started", "account_created", "account_connected"
POST_SCHEDULED, DRIVE_CONNECTED, FIRST_PUBLISHED = "post_scheduled", "drive_connected", "first_published"
EXPIRED = "expired"            # compte provisoire supprimé faute de finalisation (hors entonnoir)
# Parcours « discussion » (services/cm_discussion.py) : publication de test envoyée, commentaire vu dans la
# conversation, et « Me prévenir » de la future offre de stockage au Go (compté à part, hors entonnoir).
TEST_PUBLISHED, COMMENT_SEEN, PLAN_NOTIFY = "test_published", "comment_seen", "plan_notify"
STEPS = (STARTED, ACCOUNT_CREATED, ACCOUNT_CONNECTED, POST_SCHEDULED, DRIVE_CONNECTED, FIRST_PUBLISHED, EXPIRED,
         TEST_PUBLISHED, COMMENT_SEEN, PLAN_NOTIFY)
# Ordre naturel de chaque parcours (entonnoir de /admin/beta).
ORDER = {
    CLASSIQUE: (STARTED, ACCOUNT_CREATED, ACCOUNT_CONNECTED, DRIVE_CONNECTED, POST_SCHEDULED, FIRST_PUBLISHED),
    PLANIFIER: (STARTED, ACCOUNT_CONNECTED, POST_SCHEDULED, ACCOUNT_CREATED, DRIVE_CONNECTED, FIRST_PUBLISHED),
    DISCUSSION: (STARTED, ACCOUNT_CONNECTED, POST_SCHEDULED, TEST_PUBLISHED, COMMENT_SEEN, ACCOUNT_CREATED,
                 DRIVE_CONNECTED),
}

MARKER_COOKIE = "chapote_journey"
MARKER_PATH = "/api/auth"
MARKER_SCOPE = "cm_journey"
MARKER_TTL = timedelta(hours=24)


def new_visitor() -> str:
    return uuid.uuid4().hex


# ---------------------------------------------------------------- marqueur ---

def set_marker(response: Response, journey: str, visitor: str) -> None:
    """Marqueur signé du parcours « classique », lu à la création du compte (jamais lisible par le site)."""
    from src.core.security import _encode

    token = _encode({"scope": MARKER_SCOPE, "j": journey, "v": visitor}, MARKER_TTL)
    response.set_cookie(key=MARKER_COOKIE, value=token, max_age=int(MARKER_TTL.total_seconds()), httponly=True,
                        samesite="lax", secure=settings.is_production, path=MARKER_PATH)


def read_marker(request: Optional[Request]) -> Optional[tuple[str, str]]:
    """(parcours, visiteur) d'un marqueur valide (signature, durée, parcours connu), sinon None."""
    raw = request.cookies.get(MARKER_COOKIE) if request is not None else None
    if not raw:
        return None
    try:
        claims = jwt.decode(raw, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None
    journey, visitor = claims.get("j"), str(claims.get("v") or "")
    if claims.get("scope") != MARKER_SCOPE or journey not in JOURNEYS or not visitor or len(visitor) > 32:
        return None
    return journey, visitor


def clear_marker(response: Response) -> None:
    response.delete_cookie(key=MARKER_COOKIE, path=MARKER_PATH, samesite="lax", secure=settings.is_production)


# ---------------------------------------------------------------- accès bêta ---

async def grant_beta(db: AsyncSession, user, journey: str) -> None:
    """Accès bêta donné par un parcours (sans e-mail « vous faites partie de la bêta » : la personne est déjà
    dedans) : membre de cm. Un accès plus large (« actif ») n'est jamais réduit. Pas de commit."""
    from src.services import cm_launch

    await cm_launch.grant(db, user, user.cm_access if user.cm_access in cm_launch.GRANTED else "beta")
    if not user.cm_signup_journey:
        user.cm_signup_journey = journey


async def apply_signup_marker(db: AsyncSession, user, request: Optional[Request], response: Optional[Response]) -> bool:
    """À la création d'un compte (inscription, nouveau compte Google) : marqueur valide -> accès bêta, parcours noté,
    étape « compte créé ». Le marqueur est effacé. Rend True s'il a servi. Committe."""
    marker = read_marker(request)
    if marker is None:
        return False
    journey, visitor = marker
    await grant_beta(db, user, journey)
    await db.commit()
    await milestone(db, user, ACCOUNT_CREATED, visitor=visitor)
    if response is not None:
        clear_marker(response)
    return True


# ---------------------------------------------------------------- étapes ---

async def _visitor_of(db: AsyncSession, user_id: int, journey: str) -> Optional[str]:
    return (await db.execute(select(CmJourneyMilestone.visitor).where(
        CmJourneyMilestone.user_id == user_id, CmJourneyMilestone.journey == journey)
        .order_by(CmJourneyMilestone.id).limit(1))).scalar_one_or_none()


async def milestone(db: AsyncSession, user, step: str, *, visitor: Optional[str] = None,
                    journey: Optional[str] = None, commit: bool = True) -> None:
    """Note une étape (une fois par visiteur). `user` : un User, ou son id. Sans parcours : rien. Ne lève jamais.
    `commit=False` : dans la transaction de l'appelant (point de sauvegarde : une erreur ici ne la gâche pas)."""
    try:
        if isinstance(user, int):
            from src.models.user import User
            user = await db.get(User, user)
        if user is None:
            return
        journey = journey or user.cm_signup_journey
        if journey not in JOURNEYS or step not in STEPS:
            return
        visitor = visitor or await _visitor_of(db, user.id, journey)
        if not visitor:
            return
        stmt = pg_insert(CmJourneyMilestone).values(journey=journey, step=step, visitor=visitor, user_id=user.id,
                                                   created_at=utcnow()).on_conflict_do_nothing(
            constraint="uq_cm_journey_milestones_step")
        async with db.begin_nested():
            await db.execute(stmt)
        if commit:
            await db.commit()
    except Exception:                               # noqa: BLE001 — la mesure ne casse jamais le parcours
        logger.exception("cm : étape de parcours %s non notée", step)


async def record_anonymous(db: AsyncSession, journey: str, step: str, visitor: str, user_id: Optional[int] = None) -> None:
    """Étape sans compte (départ du parcours « classique »)."""
    await db.execute(pg_insert(CmJourneyMilestone).values(
        journey=journey, step=step, visitor=visitor, user_id=user_id, created_at=utcnow())
        .on_conflict_do_nothing(constraint="uq_cm_journey_milestones_step"))
    await db.commit()


async def funnel(db: AsyncSession, days: Optional[int] = None) -> list[dict]:
    """Par parcours : visiteurs à chaque étape (dans l'ordre du parcours), et ceux dont le temps est écoulé.
    `days` : seulement les visiteurs partis dans les N derniers jours."""
    stmt = select(CmJourneyMilestone.journey, CmJourneyMilestone.step,
                  func.count(func.distinct(CmJourneyMilestone.visitor)))
    if days:
        recent = select(CmJourneyMilestone.visitor).where(
            CmJourneyMilestone.step == STARTED, CmJourneyMilestone.created_at >= utcnow() - timedelta(days=days))
        stmt = stmt.where(CmJourneyMilestone.visitor.in_(recent))
    rows = (await db.execute(stmt.group_by(CmJourneyMilestone.journey, CmJourneyMilestone.step))).all()
    counts = {(j, s): int(n) for j, s, n in rows}
    out = []
    for j in JOURNEYS:
        out.append({"journey": j, "steps": [{"step": s, "count": counts.get((j, s), 0)} for s in ORDER[j]],
                    "expired": counts.get((j, EXPIRED), 0), "plan_notify": counts.get((j, PLAN_NOTIFY), 0)})
    return out
