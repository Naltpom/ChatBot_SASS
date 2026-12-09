"""Ce qu'une personne peut publier : natures ouvertes (services/cm_features.py, clés `kind_*`) et quotas par compte.

- Nature : contrôlée sur la personne qui publie ; fermée, POST /posts et l'ajout de cibles rendent 403
  `feature_off`. La vidéo n'est jamais fermée.
- Quota (`CmQuota`) : nombre de publications par 24 h glissantes sur chaque compte cible, pour une plateforme et une
  nature (`'*'` : toutes). Les règles visées sont celles du propriétaire de l'espace des comptes, puis les règles
  globales (`user_id` vide), sauf si la personne qui publie ou le propriétaire est superadmin, admin de cm ou compte
  de routine : les routines publient pour tous les comptes et ne doivent pas tomber sous une limite pensée pour les
  inscrits. Une règle personnelle s'applique à tout le monde.
- Parmi les règles qui visent une cible, la plus précise gagne : règle personnelle avant règle globale, puis le
  plus de champs précis, puis la plateforme précise avant la nature précise. Sans règle : pas de limite.
- Compte : cibles non annulées créées sur ce compte depuis 24 h, de cette nature si la règle en vise une.
  Dépassé : 429 `quota_reached`.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Iterable, Optional, Sequence

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import T_CANCELLED, CmPost, CmTarget
from src.models.cm_admin import CmQuota
from src.models.user import User
from src.services import cm_features
from src.services import memberships

ALL = "*"
WINDOW = timedelta(hours=24)


def pick(rules: Sequence[CmQuota], platform: str, kind: str) -> Optional[CmQuota]:
    """Règle la plus précise qui vise (`platform`, `kind`), ou None."""
    matching = [r for r in rules if r.platform in (platform, ALL) and r.kind in (kind, ALL)]
    if not matching:
        return None
    return max(matching, key=lambda r: (r.user_id is not None, (r.platform != ALL) + (r.kind != ALL),
                                        r.platform != ALL))


async def _exempt(db: AsyncSession, user) -> bool:
    if user is None:
        return False
    if bool(getattr(user, "is_superadmin", False)) or await memberships.is_admin_db(db, user, "cm"):
        return True
    return memberships.is_service(user, "cm")


async def require_kind(db: AsyncSession, user, kind: str) -> None:
    key = cm_features.POST_KIND_FEATURES.get(kind)
    if key is not None and not await cm_features.has(db, user, key):
        raise HTTPException(status.HTTP_403_FORBIDDEN, {
            "code": "feature_off", "kind": kind,
            "message": "Cette nature de publication n'est pas ouverte pour votre compte."})


async def rules_for(db: AsyncSession, user, owner_id: Optional[int]) -> list[CmQuota]:
    owner = user if owner_id is None or owner_id == getattr(user, "id", None) else await db.get(User, owner_id)
    with_global = not (await _exempt(db, user) or (owner is not user and await _exempt(db, owner)))
    conds = []
    if owner_id is not None:
        conds.append(CmQuota.user_id == owner_id)
    if with_global:
        conds.append(CmQuota.user_id.is_(None))
    if not conds:
        return []
    return list((await db.execute(select(CmQuota).where(or_(*conds)))).scalars())


async def _used(db: AsyncSession, platform: str, account_id: int, kind: str) -> int:
    stmt = (select(func.count()).select_from(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id).where(
        CmTarget.platform == platform, CmTarget.account_id == account_id, CmTarget.status != T_CANCELLED,
        CmTarget.created_at >= utcnow() - WINDOW))
    if kind != ALL:
        stmt = stmt.where(CmPost.kind == kind)
    return (await db.execute(stmt)).scalar() or 0


async def check(db: AsyncSession, user, owner_id: Optional[int], kind: str,
                targets: Iterable[tuple[str, int]]) -> None:
    """429 `quota_reached` si une cible (`platform`, `account_id`) dépasse la règle qui la vise."""
    targets = list(targets)
    if not targets:
        return
    rules = await rules_for(db, user, owner_id)
    if not rules:
        return
    for platform, account_id in targets:
        rule = pick(rules, platform, kind)
        if rule is None:
            continue
        if await _used(db, platform, account_id, rule.kind) >= rule.max_posts:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, {
                "code": "quota_reached", "platform": platform, "kind": kind, "limit": rule.max_posts,
                "message": f"Limite de {rule.max_posts} publications par 24 h atteinte sur ce compte "
                           f"({platform}, {'toutes natures' if rule.kind == ALL else kind}). Réessayez plus tard."})


async def check_post(db: AsyncSession, user, owner_id: Optional[int], kind: str,
                     targets: Iterable[tuple[str, int]]) -> None:
    """Nature ouverte pour `user`, puis quotas des cibles."""
    await require_kind(db, user, kind)
    await check(db, user, owner_id, kind, targets)
