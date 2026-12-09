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
- Administration : `usage` donne, pour un compte et une nature, la règle effective, sa source et le nombre compté,
  à partir des règles du propriétaire (`owner_rules`) et des comptes relevés en une requête (`used_by_account`).
  `set_rules` écrit les règles d'une personne ou les règles globales.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Iterable, Mapping, Optional, Sequence

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import T_CANCELLED, CmPost, CmTarget
from src.models.cm_admin import CmQuota
from src.models.user import User, UserApp
from src.services import cm_features
from src.services import memberships
from src.services import platforms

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


def _counted():
    return (CmTarget.status != T_CANCELLED, CmTarget.created_at >= utcnow() - WINDOW)


async def _used(db: AsyncSession, platform: str, account_id: int, kind: str) -> int:
    stmt = (select(func.count()).select_from(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id).where(
        CmTarget.platform == platform, CmTarget.account_id == account_id, *_counted()))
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


# --------------------------------------------------------------------------
# Administration
# --------------------------------------------------------------------------

class RuleError(ValueError):
    pass


def exempt_filter():
    """Condition SQL sur `users` : personnes que les règles globales ne visent pas (même règle que `_exempt`)."""
    service = select(UserApp.user_id).where(UserApp.app == "cm", UserApp.role == memberships.SERVICE,
                                            UserApp.status == memberships.ACTIVE)
    return or_(User.is_superadmin.is_(True), memberships.admin_filter("cm"), User.id.in_(service))


async def exempt_ids(db: AsyncSession, user_ids: Iterable[int]) -> set[int]:
    ids = list({int(i) for i in user_ids if i is not None})
    if not ids:
        return set()
    return set((await db.execute(select(User.id).where(User.id.in_(ids), exempt_filter()))).scalars())


async def all_rules(db: AsyncSession) -> list[CmQuota]:
    return list((await db.execute(select(CmQuota).order_by(CmQuota.user_id.nulls_first(), CmQuota.platform,
                                                           CmQuota.kind))).scalars())


def owner_rules(rules: Sequence[CmQuota], owner_id: Optional[int], exempt: bool) -> list[CmQuota]:
    """Règles qui visent les comptes de `owner_id` quand une personne ordinaire publie pour eux."""
    return [r for r in rules if (r.user_id is not None and r.user_id == owner_id) or (r.user_id is None and not exempt)]


async def used_by_account(db: AsyncSession, accounts: Optional[Iterable[tuple[str, int]]] = None
                          ) -> dict[tuple[str, int], dict[str, int]]:
    """{(plateforme, compte): {nature: cibles comptées}} en une requête ; `accounts` None : tous les comptes."""
    stmt = (select(CmTarget.platform, CmTarget.account_id, CmPost.kind, func.count())
            .join(CmPost, CmPost.id == CmTarget.post_id).where(*_counted())
            .group_by(CmTarget.platform, CmTarget.account_id, CmPost.kind))
    if accounts is not None:
        pairs = list({(p, int(a)) for p, a in accounts})
        if not pairs:
            return {}
        stmt = stmt.where(tuple_(CmTarget.platform, CmTarget.account_id).in_(pairs))
    out: dict[tuple[str, int], dict[str, int]] = {}
    for platform, account_id, kind, n in (await db.execute(stmt)).all():
        out.setdefault((platform, account_id), {})[kind or "video"] = int(n)
    return out


def usage(rules: Sequence[CmQuota], platform: str, kind: str, counts: Mapping[str, int]) -> dict:
    """Quota d'un compte pour une nature : `used` = ce que la règle compte (toutes natures si elle vise `*`),
    `used_kind` = cette nature seule, `limit` null = sans limite, 0 = bloqué."""
    rule = pick(rules, platform, kind)
    used_kind = int(counts.get(kind, 0))
    used = sum(counts.values()) if rule is not None and rule.kind == ALL else used_kind
    limit = None if rule is None else rule.max_posts
    personal = next((r.max_posts for r in rules if r.user_id is not None and r.platform == platform
                     and r.kind == kind), None)
    return {"kind": kind, "used": used, "used_kind": used_kind, "limit": limit,
            "source": None if rule is None else ("personal" if rule.user_id is not None else "global"),
            "rule": None if rule is None else {"platform": rule.platform, "kind": rule.kind},
            "personal": personal, "ratio": None if limit is None else (1.0 if limit == 0 else round(used / limit, 3))}


def rule_out(r: CmQuota) -> dict:
    return {"platform": r.platform, "kind": r.kind, "max_posts": r.max_posts,
            "updated_at": r.updated_at.isoformat() + "Z" if r.updated_at else None}


def _validate(platform: str, kind: str) -> None:
    if platform != ALL and platform not in platforms.NAMES:
        raise RuleError(f"Plateforme inconnue : {platform}.")
    if kind != ALL and kind not in platforms.base.KNOWN_KINDS:
        raise RuleError(f"Nature inconnue : {kind}.")
    if platform != ALL and kind != ALL and kind not in platforms.get(platform).kinds:
        raise RuleError(f"{platforms.get(platform).label} n'accepte pas la nature « {kind} ».")


async def set_rules(db: AsyncSession, user_id: Optional[int], items: Iterable[tuple[str, str, Optional[int]]],
                    by_id: Optional[int]) -> None:
    """Règles de `user_id` (None : règles globales) ; `max_posts` None efface la règle. Tout est validé avant
    d'écrire : une règle refusée (RuleError) n'en enregistre aucune."""
    items = list(items)
    for platform, kind, max_posts in items:
        _validate(platform, kind)
        if max_posts is not None and max_posts < 0:
            raise RuleError("Le nombre de publications ne peut pas être négatif.")
    owner = CmQuota.user_id.is_(None) if user_id is None else CmQuota.user_id == user_id
    for platform, kind, max_posts in items:
        row = (await db.execute(select(CmQuota).where(owner, CmQuota.platform == platform,
                                                      CmQuota.kind == kind))).scalar_one_or_none()
        if max_posts is None:
            if row is not None:
                await db.delete(row)
        elif row is None:
            db.add(CmQuota(user_id=user_id, platform=platform, kind=kind, max_posts=max_posts, set_by_id=by_id,
                           updated_at=utcnow()))
        else:
            row.max_posts, row.set_by_id, row.updated_at = max_posts, by_id, utcnow()
    await db.commit()
