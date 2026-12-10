"""Administration → Utilisateurs et Quotas : profil d'une personne, liste des personnes triée et filtrée, comptes
connectés de toutes les personnes avec leurs quotas.

- Fonctionnalités : états de services/cm_features.py (`decide`), rangés par app ; Chain liste ses briques. Chaque
  fonctionnalité porte aussi son état canal mcp (`mcp`, `decide_mcp`).
- Quotas : limite effective, source et nombre compté de services/cm_quotas.py (`owner_rules`, `usage`) : règles du
  propriétaire du compte et règles globales, qui visent tout le monde.
- Réseaux : accès de la personne à chaque réseau (`platform_<réseau>`), natures acceptées et quotas, en un appel.
- Comptes connectés : comptes non déconnectés d'un tiroir personnel (`owner_user_id`) ; les comptes d'une équipe de
  l'Espace client chapote.fr n'en font pas partie.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import and_, exists, func, not_, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.models.cm_admin import CmQuota, CmUserFeature
from src.models.user import User
from src.services import cm_features, cm_quotas, memberships, platforms
from src.services import cm_paging as paging

ACCOUNTS_PAGE = 50
NEAR = 0.8

# Règle automatique des accès aux apps, en SQL (même règle que REGISTRY : tout le monde, ou admins de cm).
_ACCESS_AUTO_SQL = {"app_content": lambda: true(), "app_community": lambda: true(),
                    "app_clip": lambda: memberships.admin_filter("cm"),
                    "app_chain": lambda: memberships.admin_filter("cm")}


def _iso(dt) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


def _access_key(app: str) -> str:
    return next(f.key for f in cm_features.REGISTRY if f.app == app and f.kind == cm_features.ACCESS)


# --------------------------------------------------------------------------
# Liste des personnes
# --------------------------------------------------------------------------

def order_by(sort: str):
    if sort == "seen":
        return (User.last_login.desc().nulls_last(), User.id.desc())
    if sort == "name":
        return (func.lower(func.coalesce(User.name, User.email)).asc(), User.id.asc())
    return (User.created_at.desc(), User.id.desc())


async def app_filter(db: AsyncSession, app: str):
    """Condition SQL « l'app est ouverte pour cette personne », dans l'ordre de `cm_features.decide`."""
    key = _access_key(app)
    default = (await cm_features.defaults(db)).get(key)
    on = exists().where(CmUserFeature.user_id == User.id, CmUserFeature.key == key, CmUserFeature.enabled.is_(True))
    off = exists().where(CmUserFeature.user_id == User.id, CmUserFeature.key == key, CmUserFeature.enabled.is_(False))
    if default is False:
        return on
    if default is True:
        return not_(off)
    return or_(on, and_(not_(off), _ACCESS_AUTO_SQL[key]()))


def override_filter():
    """Personnes qui ont une exception : fonctionnalité du registre ou règle de quota personnelle."""
    return or_(exists().where(CmUserFeature.user_id == User.id, CmUserFeature.key.in_(list(cm_features.BY_KEY))),
               exists().where(CmQuota.user_id == User.id))


async def row_extras(db: AsyncSession, user_ids: list[int]) -> dict[int, dict]:
    """Par personne : `accounts` {count, platforms} (comptes connectés) et `overrides` (exceptions de
    fonctionnalités du registre + règles de quota personnelles)."""
    out = {i: {"accounts": {"count": 0, "platforms": []}, "overrides": 0} for i in user_ids}
    if not user_ids:
        return out
    for adapter in platforms.ALL:
        model = adapter.model
        rows = (await db.execute(select(model.owner_user_id, func.count()).where(
            model.owner_user_id.in_(user_ids), model.revoked_at.is_(None)).group_by(model.owner_user_id))).all()
        for uid, n in rows:
            out[uid]["accounts"]["count"] += int(n)
            out[uid]["accounts"]["platforms"].append(adapter.name)
    feats = (await db.execute(select(CmUserFeature.user_id, func.count()).where(
        CmUserFeature.user_id.in_(user_ids), CmUserFeature.key.in_(list(cm_features.BY_KEY)))
        .group_by(CmUserFeature.user_id))).all()
    rules = (await db.execute(select(CmQuota.user_id, func.count()).where(CmQuota.user_id.in_(user_ids))
                              .group_by(CmQuota.user_id))).all()
    for uid, n in [*feats, *rules]:
        out[uid]["overrides"] += int(n)
    return out


# --------------------------------------------------------------------------
# Comptes connectés et quotas
# --------------------------------------------------------------------------

def platforms_out() -> list[dict]:
    """Plateformes, natures qu'elles acceptent et limite connue de la plateforme (`known_limit`)."""
    known = {"youtube": {"max": settings.YOUTUBE_DAILY_POSTS, "per": "space"},
             "instagram": {"max": None, "per": "checked_on_send"},
             "threads": {"max": None, "per": "checked_on_send"},
             "linkedin": {"max": None, "per": "checked_on_send"}}
    return [{"platform": a.name, "label": a.label, "kinds": _kinds(a), "known_limit": known.get(a.name)}
            for a in platforms.ALL]


def _kinds(adapter) -> list[str]:
    return [k for k in platforms.base.KNOWN_KINDS if k in adapter.kinds]


async def _connected(db: AsyncSession, *, owner_id: Optional[int] = None, platform: Optional[str] = None,
                     q: Optional[str] = None) -> list[tuple]:
    out = []
    needle = f"%{paging.escape_like(q.strip().lstrip('@').lower())}%" if q and q.strip() else None
    for adapter in platforms.ALL:
        if platform is not None and adapter.name != platform:
            continue
        model = adapter.model
        stmt = select(model).where(model.revoked_at.is_(None), model.owner_user_id.is_not(None))
        if owner_id is not None:
            stmt = stmt.where(model.owner_user_id == owner_id)
        if needle is not None:
            stmt = stmt.join(User, User.id == model.owner_user_id).where(or_(
                *[func.lower(getattr(model, c)).like(needle, escape="\\") for c in adapter.name_cols],
                func.lower(User.email).like(needle, escape="\\"),
                func.lower(func.coalesce(User.name, "")).like(needle, escape="\\")))
        out += [(adapter, acc) for acc in (await db.execute(stmt.order_by(model.id))).scalars()]
    return out


async def _account_items(db: AsyncSession, found: list[tuple]) -> list[dict]:
    owner_ids = {acc.owner_user_id for _, acc in found}
    owners = {u.id: u for u in (await db.execute(select(User).where(User.id.in_(owner_ids)))).scalars()} \
        if owner_ids else {}
    rules = await cm_quotas.all_rules(db)
    pairs = [(a.name, acc.id) for a, acc in found]
    counts = await cm_quotas.used_by_account(db, pairs if len(pairs) <= 500 else None)
    items = []
    for adapter, acc in found:
        owner = owners.get(acc.owner_user_id)
        mine = cm_quotas.owner_rules(rules, acc.owner_user_id)
        kinds = [cm_quotas.usage(mine, adapter.name, k, counts.get((adapter.name, acc.id), {}))
                 for k in _kinds(adapter)]
        ratios = [k["ratio"] for k in kinds if k["ratio"] is not None]
        items.append({
            "platform": adapter.name, "id": acc.id, "name": adapter.account_name(acc),
            "slug": f"{adapter.name}:@{adapter.slug_handle(acc).lower()}", "avatar_url": adapter.avatar(acc),
            "connected_at": _iso(acc.created_at),
            "owner": None if owner is None else {"id": owner.id, "name": owner.name, "email": owner.email},
            "personal_rules": any(r.user_id == acc.owner_user_id for r in rules),
            "kinds": kinds, "max_ratio": max(ratios) if ratios else None})
    return items


async def accounts_page(db: AsyncSession, *, platform: Optional[str] = None, q: Optional[str] = None,
                        near: bool = False, personal: bool = False, offset: int = 0,
                        limit: int = ACCOUNTS_PAGE) -> dict:
    """Comptes connectés de toutes les personnes, les plus proches de leur quota d'abord."""
    items = await _account_items(db, await _connected(db, platform=platform, q=q))
    if personal:
        items = [i for i in items if i["personal_rules"]]
    if near:
        items = [i for i in items if i["max_ratio"] is not None and i["max_ratio"] >= NEAR]
    order = {name: n for n, name in enumerate(platforms.NAMES)}
    items.sort(key=lambda i: (-(i["max_ratio"] if i["max_ratio"] is not None else -1),
                              ((i["owner"] or {}).get("name") or (i["owner"] or {}).get("email") or "").lower(),
                              order.get(i["platform"], 99), i["id"]))
    return {"total": len(items), "offset": offset, "limit": limit, "items": items[offset:offset + limit]}


async def quotas_settings(db: AsyncSession) -> dict:
    """Règles globales, règles personnelles (avec leur personne), plateformes et limites connues."""
    rules = await cm_quotas.all_rules(db)
    ids = {r.user_id for r in rules if r.user_id is not None}
    users = {u.id: u for u in (await db.execute(select(User).where(User.id.in_(ids)))).scalars()} if ids else {}
    personal = []
    for r in rules:
        if r.user_id is None:
            continue
        u = users.get(r.user_id)
        personal.append({**cm_quotas.rule_out(r), "user": None if u is None else {
            "id": u.id, "name": u.name, "email": u.email}})
    return {"kinds": list(platforms.base.KNOWN_KINDS), "platforms": platforms_out(),
            "cm_daily_posts": {"max": settings.CM_DAILY_POSTS, "per": "space"},
            "rules": [cm_quotas.rule_out(r) for r in rules if r.user_id is None], "personal_rules": personal}


# --------------------------------------------------------------------------
# Profil
# --------------------------------------------------------------------------

def _mcp_out(app_state: dict, override, default: Optional[bool]) -> dict:
    return {**cm_features.decide_mcp(app_state, override, default), "default": default}


def _feature_out(f, state: dict, default: Optional[bool], mcp: dict) -> dict:
    out = {"key": f.key, "label": f.label, "description": f.description, "kind": f.kind, "auto": f.auto_text,
           "default": default, **state, "mcp": mcp}
    if f.group is not None:
        out.update(group=f.group, label_en=f.label_en, description_en=f.description_en)
    return out


async def apps_of(db: AsyncSession, user) -> list[dict]:
    """Une entrée par app : son accès (`access`) et ses fonctionnalités, briques de Chain comprises."""
    await memberships.load(db, user)
    defaults = await cm_features.defaults(db)
    overrides = (await cm_features.overrides(db, [user.id])).get(user.id, {})
    mcp_defaults = await cm_features.defaults(db, cm_features.MCP)
    mcp_overrides = (await cm_features.overrides(db, [user.id], cm_features.MCP)).get(user.id, {})
    plan = await cm_features.user_plan(db, user.id)
    keys = None if plan is None else plan.features
    apps = {app: {"app": app, "access": None, "features": []} for app in cm_features.APPS}
    for f in [*cm_features.REGISTRY, *cm_features.dynamic()]:
        state = cm_features.decide(f, user, overrides.get(f.key), defaults.get(f.key), keys)
        out = _feature_out(f, state, defaults.get(f.key),
                           _mcp_out(state, mcp_overrides.get(f.key), mcp_defaults.get(f.key)))
        if f.kind == cm_features.ACCESS:
            apps[f.app]["access"] = out
        else:
            apps[f.app]["features"].append(out)
    return list(apps.values())


async def platforms_of(db: AsyncSession, user) -> list[dict]:
    """Par réseau (ordre du registre, puis Twitch) : accès de la personne (`source` « user » : son exception, sinon
    « default » : réglage global ou règle automatique), natures que le réseau accepte avec la fonctionnalité qui les
    ouvre (la vidéo n'en a pas : toujours ouverte), et limite effective de chaque nature sur ses comptes (`scope` :
    règle personnelle « user », globale « global », aucune null ; `global_max_posts` : limite des seules règles
    globales, celle qui s'applique sans règle personnelle). Canal mcp : `mcp` pour le réseau, `mcp_kinds` par nature
    (null pour la vidéo)."""
    await memberships.load(db, user)
    defaults = await cm_features.defaults(db)
    overrides = (await cm_features.overrides(db, [user.id])).get(user.id, {})
    mcp_defaults = await cm_features.defaults(db, cm_features.MCP)
    mcp_overrides = (await cm_features.overrides(db, [user.id], cm_features.MCP)).get(user.id, {})
    rules = await cm_quotas.rules_for(db, user.id)
    global_rules = [r for r in rules if r.user_id is None]
    out = []
    for name, key in cm_features.PLATFORM_FEATURES.items():
        state = cm_features.decide(cm_features.get(key), user, overrides.get(key), defaults.get(key))
        adapter = platforms.find(name)
        kinds, quotas, mcp_kinds = [], [], {}
        for kind in _kinds(adapter) if adapter is not None else []:
            kind_key = cm_features.POST_KIND_FEATURES.get(kind)
            if kind_key is None:
                kinds.append({"kind": kind, "feature_key": None, "effective": True, "user_override": None})
                mcp_kinds[kind] = None
            else:
                k = cm_features.decide(cm_features.get(kind_key), user, overrides.get(kind_key), defaults.get(kind_key))
                kinds.append({"kind": kind, "feature_key": kind_key, "effective": k["on"],
                              "user_override": k["override"]})
                mcp_kinds[kind] = _mcp_out(k, mcp_overrides.get(kind_key), mcp_defaults.get(kind_key))
            rule = cm_quotas.pick(rules, name, kind)
            global_rule = cm_quotas.pick(global_rules, name, kind)
            quotas.append({"kind": kind, "max_posts": None if rule is None else rule.max_posts,
                           "scope": None if rule is None else ("user" if rule.user_id is not None else "global"),
                           "rule": None if rule is None else {"platform": rule.platform, "kind": rule.kind},
                           "global_max_posts": None if global_rule is None else global_rule.max_posts})
        out.append({"platform": name, "label": cm_features.PLATFORM_LABELS[name], "feature_key": key,
                    "access": {"effective": state["on"], "source": "user" if state["source"] == "user" else "default",
                               "user_override": state["override"], "global_default": defaults.get(key),
                               "note": state["note"]},
                    "kinds": kinds, "quotas": quotas,
                    "mcp": _mcp_out(state, mcp_overrides.get(key), mcp_defaults.get(key)), "mcp_kinds": mcp_kinds})
    return out


async def profile(db: AsyncSession, user) -> dict:
    """Ce que le profil ajoute à la ligne de la liste : apps, comptes connectés avec leurs quotas, règles
    personnelles, « MCP disponible » (`mcp`)."""
    order = {name: n for n, name in enumerate(platforms.NAMES)}
    accounts = await _account_items(db, await _connected(db, owner_id=user.id))
    accounts.sort(key=lambda i: (order.get(i["platform"], 99), (i["name"] or "").lower(), i["id"]))
    rules = [cm_quotas.rule_out(r) for r in await cm_quotas.all_rules(db) if r.user_id == user.id]
    return {"apps": await apps_of(db, user), "accounts": accounts, "quota_rules": rules,
            "mcp": await cm_features.mcp_access(db, user.id)}

