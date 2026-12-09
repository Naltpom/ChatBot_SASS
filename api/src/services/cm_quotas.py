"""Ce qu'une personne peut publier : natures ouvertes (services/cm_features.py, clés `kind_*`) et quotas par compte.

- Nature : contrôlée sur la personne qui publie, à chaque création (`cm_post_ready.plan`) et à chaque ajout de
  cibles (`cm_posts.add_targets`) ; fermée : 403 `feature_off`. La vidéo n'est jamais fermée.
- Quota (`CmQuota`) : nombre de publications par 24 h glissantes sur chaque compte cible, pour une plateforme et une
  nature (`'*'` : toutes). Les quotas tiennent les limites des API des réseaux : les règles globales (`user_id`
  vide) visent tout le monde, superadmins, admins de cm et routines compris. Une règle personnelle, posée sur le
  propriétaire de l'espace des comptes, ne peut que baisser la limite.
- Règles qui visent une cible : la plus précise des règles personnelles et la plus précise des règles globales (le
  plus de champs précis, puis la plateforme précise avant la nature précise). Les deux s'appliquent : la limite
  effective est la plus petite (`pick`, à égalité la globale). Sans règle : pas de limite.
- Compte : cibles créées sur ce compte depuis 24 h, ni annulées ni en pause (elles ne partiront pas), de la nature de
  la règle si elle en vise une. Une règle dépassée : 429 `quota_reached`. Contrôle à la création seulement : une cible
  en pause qui reprend (services/cm_platform_access.py) repart sans nouveau contrôle, quitte à dépasser la limite.
- Administration : `usage` donne, pour un compte et une nature, la limite effective, sa source et le nombre compté,
  à partir des règles du propriétaire (`owner_rules`) et des comptes relevés en une requête (`used_by_account`).
  `set_rules` écrit les règles d'une personne ou les règles globales.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Iterable, Mapping, Optional, Sequence

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select, text, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import T_CANCELLED, T_PAUSED, CmPost, CmTarget
from src.models.cm_admin import CmQuota
from src.services import cm_features
from src.services import platforms

ALL = "*"
WINDOW = timedelta(hours=24)


def _precision(r: CmQuota) -> tuple[int, bool]:
    return (r.platform != ALL) + (r.kind != ALL), r.platform != ALL


def applying(rules: Sequence[CmQuota], platform: str, kind: str) -> list[CmQuota]:
    """La plus précise des règles personnelles et la plus précise des règles globales qui visent (`platform`,
    `kind`) : zéro, une ou deux règles, toutes à respecter."""
    matching = [r for r in rules if r.platform in (platform, ALL) and r.kind in (kind, ALL)]
    out = []
    for personal in (True, False):
        group = [r for r in matching if (r.user_id is not None) == personal]
        if group:
            out.append(max(group, key=_precision))
    return out


def pick(rules: Sequence[CmQuota], platform: str, kind: str) -> Optional[CmQuota]:
    """Règle qui donne la limite effective de (`platform`, `kind`) : la plus petite de `applying`, la globale à
    égalité ; None sans règle."""
    found = applying(rules, platform, kind)
    if not found:
        return None
    return min(found, key=lambda r: (r.max_posts, r.user_id is not None))


async def require_kind(db: AsyncSession, user, kind: str) -> None:
    key = cm_features.POST_KIND_FEATURES.get(kind)
    if key is not None and not await cm_features.has(db, user, key):
        raise HTTPException(status.HTTP_403_FORBIDDEN, {
            "code": "feature_off", "kind": kind,
            "message": "Cette nature de publication n'est pas ouverte pour votre compte."})


async def rules_for(db: AsyncSession, owner_id: Optional[int]) -> list[CmQuota]:
    """Règles du propriétaire `owner_id` et règles globales, en une requête."""
    aimed = CmQuota.user_id.is_(None) if owner_id is None else or_(CmQuota.user_id == owner_id,
                                                                   CmQuota.user_id.is_(None))
    return list((await db.execute(select(CmQuota).where(aimed))).scalars())


def _counted():
    return (CmTarget.status.not_in((T_CANCELLED, T_PAUSED)), CmTarget.created_at >= utcnow() - WINDOW)


def _used(by_kind: Mapping[str, int], rule: CmQuota) -> int:
    return sum(by_kind.values()) if rule.kind == ALL else int(by_kind.get(rule.kind, 0))


async def check(db: AsyncSession, owner_id: Optional[int], kind: str, targets: Iterable[tuple[str, int]]) -> None:
    """429 `quota_reached` si une cible (`platform`, `account_id`) dépasse une des règles qui la visent."""
    targets = list(targets)
    if not targets:
        return
    rules = await rules_for(db, owner_id)
    if not rules:
        return
    aimed = [(platform, account_id, found) for platform, account_id in targets
             if (found := applying(rules, platform, kind))]
    if not aimed:
        return
    counts = await used_by_account(db, [(p, a) for p, a, _ in aimed])
    for platform, account_id, found in aimed:
        by_kind = counts.get((platform, account_id), {})
        for rule in sorted(found, key=lambda r: r.max_posts):
            if _used(by_kind, rule) >= rule.max_posts:
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, {
                    "code": "quota_reached", "platform": platform, "kind": kind, "limit": rule.max_posts,
                    "message": f"Limite de {rule.max_posts} publications par 24 h atteinte sur ce compte "
                               f"({platform}, {'toutes natures' if rule.kind == ALL else kind}). "
                               "Réessayez plus tard."})


async def check_post(db: AsyncSession, user, owner_id: Optional[int], kind: str,
                     targets: Iterable[tuple[str, int]]) -> None:
    """Nature ouverte pour `user`, puis quotas des cibles."""
    await require_kind(db, user, kind)
    await check(db, owner_id, kind, targets)


# --------------------------------------------------------------------------
# Administration
# --------------------------------------------------------------------------

class RuleError(ValueError):
    pass


async def all_rules(db: AsyncSession) -> list[CmQuota]:
    return list((await db.execute(select(CmQuota).order_by(CmQuota.user_id.nulls_first(), CmQuota.platform,
                                                           CmQuota.kind))).scalars())


def owner_rules(rules: Sequence[CmQuota], owner_id: Optional[int]) -> list[CmQuota]:
    """Règles qui visent les comptes de `owner_id` : les siennes et les globales."""
    return [r for r in rules if r.user_id is None or r.user_id == owner_id]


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
    """Quota d'un compte pour une nature : `limit` = limite effective (la plus petite de la règle personnelle et de
    la règle globale, `source` dit laquelle), null = sans limite, 0 = bloqué ; `used` = ce que cette règle compte
    (toutes natures si elle vise `*`), `used_kind` = cette nature seule."""
    rule = pick(rules, platform, kind)
    used_kind = int(counts.get(kind, 0))
    used = used_kind if rule is None else _used(counts, rule)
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
    # Upsert sur l'index unique partiel : deux enregistrements simultanés de la même règle ne lèvent pas d'erreur.
    keys, where = (["platform", "kind"], text("user_id IS NULL")) if user_id is None else \
        (["user_id", "platform", "kind"], text("user_id IS NOT NULL"))
    for platform, kind, max_posts in items:
        if max_posts is None:
            await db.execute(delete(CmQuota).where(owner, CmQuota.platform == platform, CmQuota.kind == kind))
            continue
        now = utcnow()
        await db.execute(pg_insert(CmQuota).values(
            user_id=user_id, platform=platform, kind=kind, max_posts=max_posts, set_by_id=by_id, updated_at=now,
        ).on_conflict_do_update(index_elements=keys, index_where=where,
                                set_={"max_posts": max_posts, "set_by_id": by_id, "updated_at": now}))
    await db.commit()
