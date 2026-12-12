"""Fonctionnalités par utilisateur (Administration → Utilisateurs).

Une seule question pour tout le code : `has(db, user, key)` — cette personne a-t-elle cette fonctionnalité ?
Ordre de décision (aucune variable du serveur : tout se règle dans l'administration) :
1. exception de la personne (`cm_user_features`, source « user ») ;
2. réglage global « désactivée » (`cm_feature_defaults`, source « default ») : un plan ne rouvre pas une coupure ;
3. plan de la personne, pour les clés `brick.*` seulement (`cm_user_plans`, source « plan ») : permise si le plan la
   cite, fermée sinon ;
4. réglage global « activée » (source « default ») ;
5. règle automatique du registre (source « auto ») : équipe Chapote, superadmins…

Chaque fonctionnalité appartient à une app (`app` : content, community, clip, chain) et a une nature (`kind`) :
`access` ouvre l'app elle-même, `feature` règle une fonction à l'intérieur. Les natures de publication autres que la
vidéo ont chacune la leur (`kind_<nature>`, POST_KIND_FEATURES) : la vidéo n'est jamais coupée. Chaque réseau a la
sienne (`platform_<réseau>`, PLATFORM_FEATURES, appliquée par services/cm_platform_access.py) : ouverte à tous, sauf
Twitch, fermé pour tous tant qu'on ne l'ouvre pas à la main.

Ajouter une fonctionnalité : une entrée dans REGISTRY, puis `await cm_features.has(db, user, "<clé>")` là où elle
s'applique. La page de l'administration la montre aussitôt (GET /api/cm/admin/features).

Fonctionnalités dynamiques : un module déclare par `source(fn)` une fonction relue à chaque appel qui rend ses
fonctionnalités par clé (briques de Chain : `brick.<clé>`, enregistrées par cm_bricks). Elles restent hors de
REGISTRY : l'administration les liste à part ; elles ont un réglage global et des exceptions par personne.

Le plan d'une personne est lu une fois par `cache` (`user_plan`), partagé avec `cm_plans.plan_of` et `limit_of`.

Canal « mcp » (MCP utilisateur, `has(..., channel="mcp")`), réglé à part (`cm_feature_defaults_mcp`,
`cm_user_features_mcp`) et jamais plus ouvert que l'app (`decide_mcp`) :
1. fonctionnalité fermée dans l'app (canal app ci-dessus) : fermée (source « app ») ;
2. exception mcp de la personne (source « user ») ;
3. réglage global mcp (source « default ») ;
4. sinon ouverte, comme dans l'app (source « app »).
Le MCP d'une personne ne sert que si son interrupteur « MCP disponible » est allumé (`cm_mcp_access`, `mcp_enabled`) :
éteint sans ligne. L'activation d'un compte cm l'allume s'il n'a jamais été réglé (`enable_mcp_on_activation`) ; un
admin l'éteint ou le rallume à la main (`set_mcp_access`), et une activation suivante ne rallume jamais un interrupteur
éteint. Sans canal donné, `has` lit `CHANNEL` : « mcp » le temps d'un appel du pont du MCP utilisateur
(services/cm_user_mcp_bridge.py), « app » partout ailleurs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Collection, Iterable, Literal, Mapping, Optional

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import request_context
from src.core.time import utcnow
from src.models.cm import (
    PLATFORMS, POST_KIND_AUDIO, POST_KIND_CAROUSEL, POST_KIND_DOCUMENT, POST_KIND_IMAGE, POST_KIND_LONG_TEXT,
    POST_KIND_POLL, POST_KIND_STORY, POST_KIND_TEXT, POST_KIND_THREAD,
)
from src.models.cm_admin import CmFeatureDefault, CmFeatureDefaultMcp, CmMcpAccess, CmUserFeature, CmUserFeatureMcp
from src.models.cm_plans import CmPlan, CmUserPlan


def _cm_admin(user) -> bool:
    from src.services import memberships
    return memberships.is_admin(user, "cm")


def _staff(user) -> bool:
    from src.services import cm_launch
    return cm_launch.is_staff(user)


APPS = ("content", "community", "clip", "chain")
Channel = Literal["app", "mcp"]
APP: Channel = request_context.APP_CHANNEL
MCP: Channel = request_context.MCP_CHANNEL
_TABLES = {APP: (CmFeatureDefault, CmUserFeature), MCP: (CmFeatureDefaultMcp, CmUserFeatureMcp)}
CHANNEL = request_context.CHANNEL
ACCESS = "access"
FEATURE = "feature"


@dataclass(frozen=True)
class Feature:
    key: str
    label: str
    description: str
    auto_text: str                       # la règle automatique, en clair
    auto: Callable[[object], bool]       # la règle automatique (personne -> oui/non)
    group: Optional[str] = None
    label_en: Optional[str] = None
    description_en: Optional[str] = None
    app: str = field(kw_only=True)
    kind: str = field(default=FEATURE, kw_only=True)

    def __post_init__(self) -> None:
        if self.app not in APPS or self.kind not in (ACCESS, FEATURE):
            raise ValueError(f"fonctionnalité {self.key!r} : app {self.app!r} ou nature {self.kind!r} inconnue")


def _everyone(user) -> bool:
    return True


def _nobody(user) -> bool:
    return False


def _kind(key: str, label: str, description: str) -> Feature:
    return Feature(key=key, label=label, description=description, auto_text="Tout le monde", auto=_everyone,
                   app="content")


PLATFORM_PREFIX = "platform_"
TWITCH = "twitch"
PLATFORM_LABELS: Mapping[str, str] = {"tiktok": "TikTok", "youtube": "YouTube", "instagram": "Instagram",
                                      "threads": "Threads", "facebook": "Facebook", "podcast": "Podcast",
                                      "linkedin": "LinkedIn",
                                      TWITCH: "Twitch"}


def _platform(name: str) -> Feature:
    label = PLATFORM_LABELS[name]
    if name == TWITCH:
        return Feature(key=PLATFORM_PREFIX + name, label=f"Réseau : {label}",
                       description="Connecter une chaîne Twitch (lecture des clips et des streams, aucune "
                                   "publication).",
                       auto_text="Personne (ouverture à la main)", auto=_nobody, app="content")
    return Feature(key=PLATFORM_PREFIX + name, label=f"Réseau : {label}",
                   description=f"Connecter un compte {label} et y publier. Fermé : ses comptes déjà connectés restent "
                               "visibles avec leurs statistiques, sans publication.",
                   auto_text="Tout le monde", auto=_everyone, app="content")


REGISTRY: tuple[Feature, ...] = (
    Feature(
        key="flags",
        label="Étiquettes des commentaires",
        description="Trier les commentaires avec des étiquettes (avis, question, demande de lien…). "
                    "S'applique à l'espace de la personne : celles avec qui elle partage ses comptes en profitent.",
        auto_text="Équipe Chapote",
        auto=_staff,
        app="community",
    ),
    Feature(
        key="ig_trials_unlimited",
        label="Essais Instagram sans limite",
        description="Plus de plafond de versions d'essai par Reel (reste la limite d'Instagram).",
        auto_text="Admins de CM",
        auto=lambda u: _cm_admin(u),
        app="content",
    ),
    # Apps du lanceur (GET /api/cm/config → apps) et clip_relay (→ features.clip_relay). app_clip et clip_relay sont
    # aussi exigés par l'API de Proto Cut (src/protocut/router.py).
    Feature(
        key="app_content",
        label="App Content",
        description="Planning, publication et statistiques des vidéos.",
        auto_text="Tout le monde",
        auto=lambda u: True,
        app="content",
        kind=ACCESS,
    ),
    Feature(
        key="app_community",
        label="App Community",
        description="Commentaires, messages privés et mots-clés.",
        auto_text="Tout le monde",
        auto=lambda u: True,
        app="community",
        kind=ACCESS,
    ),
    Feature(
        key="app_clip",
        label="App Clip",
        description="Découpe de vidéos, import d'un fichier. La recherche et les liens demandent aussi "
                    "“Clip Maker : recherche et liens”.",
        auto_text="Admins de CM",
        auto=_cm_admin,
        app="clip",
        kind=ACCESS,
    ),
    Feature(
        key="clip_relay",
        label="Clip Maker : recherche et liens",
        description="Recherche YouTube, tendances, fiche et téléchargement d'une vidéo par son lien (relais du PC). "
                    "Seulement avec l'app Clip.",
        auto_text="Admins de CM",
        auto=_cm_admin,
        app="clip",
    ),
    Feature(
        key="app_chain",
        label="App Chain",
        description="Automatisations « Quand / Et si / Alors faire ». Réservée aux admins de CM : la donner à une "
                    "autre personne ne l'ouvre pas.",
        auto_text="Admins de CM",
        auto=_cm_admin,
        app="chain",
        kind=ACCESS,
    ),
    _kind("kind_image", "Publication : photo", "Publier une photo (Instagram, Threads, Facebook)."),
    _kind("kind_carousel", "Publication : carrousel", "Publier un carrousel de photos et de vidéos."),
    _kind("kind_story", "Publication : story", "Publier une story (Instagram, Facebook)."),
    _kind("kind_text", "Publication : texte",
          "Publier un texte, un sondage, un texte long ou un fil (Threads, Facebook)."),
    _kind("kind_audio", "Publication : son", "Publier un épisode de podcast."),
    _kind("kind_document", "Publication : document", "Publier un document PDF (LinkedIn)."),
    *(_platform(name) for name in (*PLATFORMS, TWITCH)),
)
BY_KEY = {f.key: f for f in REGISTRY}
POST_KIND_FEATURES: Mapping[str, str] = {
    POST_KIND_IMAGE: "kind_image", POST_KIND_CAROUSEL: "kind_carousel", POST_KIND_STORY: "kind_story",
    POST_KIND_TEXT: "kind_text", POST_KIND_POLL: "kind_text", POST_KIND_LONG_TEXT: "kind_text",
    POST_KIND_THREAD: "kind_text", POST_KIND_AUDIO: "kind_audio", POST_KIND_DOCUMENT: "kind_document",
}
PLATFORM_FEATURES: Mapping[str, str] = {name: PLATFORM_PREFIX + name for name in (*PLATFORMS, TWITCH)}
BRICK_PREFIX = "brick."
_SOURCES: list[Callable[[], Mapping[str, Feature]]] = []


class UnknownFeature(Exception):
    pass


@dataclass(frozen=True)
class UserPlan:
    """Plan d'une personne, copié de la base : gardé dans un cache de requête, il survit aux commits."""
    id: int
    code: str
    label: str
    features: frozenset[str]
    limits: Mapping[str, Optional[int]]


def source(fn: Callable[[], Mapping[str, Feature]]) -> Callable[[], Mapping[str, Feature]]:
    _SOURCES.append(fn)
    return fn


def dynamic() -> list[Feature]:
    return [f for fn in _SOURCES for f in fn().values()]


def _kept(key: str) -> bool:
    return key in BY_KEY or key.startswith(BRICK_PREFIX)


def get(key: str) -> Feature:
    f = BY_KEY.get(key) or next((found[key] for found in (fn() for fn in _SOURCES) if key in found), None)
    if f is None:
        raise UnknownFeature(key)
    return f


def _tables(channel: Channel) -> tuple[type, type]:
    if channel not in _TABLES:
        raise ValueError(f"canal {channel!r} inconnu")
    return _TABLES[channel]


async def defaults(db: AsyncSession, channel: Channel = APP) -> dict[str, bool]:
    model = _tables(channel)[0]
    rows = (await db.execute(select(model.key, model.enabled))).all()
    return {k: bool(v) for k, v in rows if _kept(k)}


async def overrides(db: AsyncSession, user_ids: Iterable[int],
                    channel: Channel = APP) -> dict[int, dict[str, CmUserFeature | CmUserFeatureMcp]]:
    model = _tables(channel)[1]
    ids = list({int(i) for i in user_ids if i is not None})
    out: dict[int, dict] = {i: {} for i in ids}
    if not ids:
        return out
    for r in (await db.execute(select(model).where(model.user_id.in_(ids)))).scalars():
        if _kept(r.key):
            out.setdefault(r.user_id, {})[r.key] = r
    return out


async def user_plan(db: AsyncSession, user_id: int, cache: Optional[dict] = None) -> Optional[UserPlan]:
    """Plan de la personne `user_id`, ou None ; lu une seule fois par `cache`."""
    ck = ("plan", user_id)
    if cache is not None and ck in cache:
        return cache[ck]
    row = (await db.execute(select(CmPlan).join(CmUserPlan, CmUserPlan.plan_id == CmPlan.id)
                            .where(CmUserPlan.user_id == user_id))).scalar_one_or_none()
    plan = None if row is None else UserPlan(id=row.id, code=row.code, label=row.label,
                                             features=frozenset(row.features or ()), limits=dict(row.limits or {}))
    if cache is not None:
        cache[ck] = plan
    return plan


def decide(f: Feature, user, override: Optional[CmUserFeature], default: Optional[bool],
           plan: Optional[Collection[str]] = None) -> dict:
    """État d'une fonctionnalité pour une personne : {on, source, override, note}. `plan` : clés permises par le plan
    de la personne (None : sans plan)."""
    ov = None if override is None else bool(override.enabled)
    note = None if override is None else override.note
    if ov is not None:
        return {"on": ov, "source": "user", "override": ov, "note": note}
    if default is False:
        return {"on": False, "source": "default", "override": None, "note": None}
    if plan is not None and f.key.startswith(BRICK_PREFIX):
        return {"on": f.key in plan, "source": "plan", "override": None, "note": None}
    if default is not None:
        return {"on": bool(default), "source": "default", "override": None, "note": None}
    return {"on": bool(user is not None and f.auto(user)), "source": "auto", "override": None, "note": None}


def decide_mcp(app_state: Mapping, override: Optional[CmUserFeatureMcp], default: Optional[bool]) -> dict:
    """État canal mcp : {on, source, override, note}, d'après l'état app (`decide`). L'exception mcp reste visible
    (`override`, `note`) même quand l'app ferme la fonctionnalité."""
    ov = None if override is None else bool(override.enabled)
    note = None if override is None else override.note
    if not app_state["on"]:
        return {"on": False, "source": "app", "override": ov, "note": note}
    if ov is not None:
        return {"on": ov, "source": "user", "override": ov, "note": note}
    if default is not None:
        return {"on": bool(default), "source": "default", "override": None, "note": None}
    return {"on": True, "source": "app", "override": None, "note": None}


async def has(db: AsyncSession, user, key: str, cache: Optional[dict] = None,
              channel: Optional[Channel] = None) -> bool:
    """La personne a-t-elle la fonctionnalité ? `cache` (facultatif) : dict partagé le temps d'une requête ;
    `channel` : « app » (site et app mobile) ou « mcp » (MCP utilisateur, jamais plus ouvert que l'app) ; absent :
    `CHANNEL`."""
    if channel is None:
        channel = CHANNEL.get()
    if channel == MCP:
        return await _has_mcp(db, user, key, cache)
    if channel != APP:
        raise ValueError(f"canal {channel!r} inconnu")
    f = get(key)
    if user is None:                     # personne inconnue : seul le réglage global « pour tous » compte
        row = await db.get(CmFeatureDefault, key)
        return bool(row is not None and row.enabled)
    ck = (getattr(user, "id", None), key)
    if cache is not None and ck in cache:
        return cache[ck]
    from src.services import memberships
    await memberships.load(db, user)                     # règles automatiques (admin de cm, équipe)
    uid = getattr(user, "id", None)
    ov = None
    if uid is not None:
        ov = await db.get(CmUserFeature, (uid, key))
    d = None
    plan = None
    if ov is None:
        row = await db.get(CmFeatureDefault, key)
        d = None if row is None else bool(row.enabled)
        if d is not False and uid is not None and key.startswith(BRICK_PREFIX):
            found = await user_plan(db, uid, cache)
            plan = None if found is None else found.features
    ok = decide(f, user, ov, d, plan)["on"]
    if cache is not None:
        cache[ck] = ok
    return ok


async def _has_mcp(db: AsyncSession, user, key: str, cache: Optional[dict]) -> bool:
    if not await has(db, user, key, cache, channel=APP):
        return False
    return await mcp_setting_allows(db, user, key, cache)


async def mcp_setting_allows(db: AsyncSession, user, key: str, cache: Optional[dict] = None) -> bool:
    """Réglages propres au canal mcp seuls (exception de la personne, sinon réglage global, sinon ouvert), sans
    l'état app : pour une fonctionnalité dont l'app ne juge pas cette personne."""
    uid = getattr(user, "id", None)
    ck = (MCP, uid, key)
    if cache is not None and ck in cache:
        return cache[ck]
    ov = None if uid is None else await db.get(CmUserFeatureMcp, (uid, key))
    d = None
    if ov is None:
        row = await db.get(CmFeatureDefaultMcp, key)
        d = None if row is None else bool(row.enabled)
    ok = decide_mcp({"on": True}, ov, d)["on"]
    if cache is not None:
        cache[ck] = ok
    return ok


async def states_for(db: AsyncSession, users: list) -> dict[int, dict[str, dict]]:
    """États des fonctionnalités de REGISTRY pour une liste de personnes (page de l'administration)."""
    from src.services import memberships
    for u in users:
        await memberships.load(db, u)
    d = await defaults(db)
    ov = await overrides(db, [u.id for u in users])
    return {u.id: {f.key: decide(f, u, ov.get(u.id, {}).get(f.key), d.get(f.key)) for f in REGISTRY} for u in users}


def closed_kinds(states: Mapping[str, dict]) -> set[str]:
    """Natures de publication fermées d'après les états d'une personne (`states_for`)."""
    return {k for k, key in POST_KIND_FEATURES.items() if not states[key]["on"]}


def _out(f: Feature, default: Optional[bool], counts: dict) -> dict:
    out = {"key": f.key, "label": f.label, "description": f.description, "auto": f.auto_text, "app": f.app,
           "kind": f.kind, "default": default, "users_on": counts.get((f.key, True), 0),
           "users_off": counts.get((f.key, False), 0)}
    if f.group is not None:
        out.update(group=f.group, label_en=f.label_en, description_en=f.description_en)
    return out


async def feature_out(db: AsyncSession, key: Optional[str] = None, *, dynamic_only: bool = False,
                      channel: Channel = APP) -> list[dict]:
    """Une fonctionnalité (`key`), sinon celles de REGISTRY, ou les dynamiques seules (`dynamic_only`) : réglage
    global (`default`) et nombre d'exceptions (`users_on`, `users_off`) du canal `channel`."""
    model = _tables(channel)[1]
    d = await defaults(db, channel)
    counts = dict(((k, bool(e)), int(n)) for k, e, n in (await db.execute(
        select(model.key, model.enabled, func.count()).group_by(model.key, model.enabled))).all())
    feats = [get(key)] if key is not None else dynamic() if dynamic_only else REGISTRY
    return [_out(f, d.get(f.key), counts) for f in feats]


async def mcp_default_map(db: AsyncSession) -> dict[str, Optional[bool]]:
    """Réglage global mcp de chaque fonctionnalité, briques comprises (null : suit l'app)."""
    d = await defaults(db, MCP)
    return {f.key: d.get(f.key) for f in (*REGISTRY, *dynamic())}


async def set_default(db: AsyncSession, key: str, enabled: Optional[bool], by_id: Optional[int],
                      channel: Channel = APP) -> None:
    get(key)
    model = _tables(channel)[0]
    row = await db.get(model, key)
    if enabled is None:
        if row is not None:
            await db.delete(row)
    elif row is None:
        db.add(model(key=key, enabled=enabled, set_by_id=by_id, updated_at=utcnow()))
    else:
        row.enabled, row.set_by_id, row.updated_at = enabled, by_id, utcnow()
    await db.commit()


_KEEP = object()


async def set_user(db: AsyncSession, user_id: int, key: str, enabled: Optional[bool], note=_KEEP,
                   by_id: Optional[int] = None, channel: Channel = APP) -> None:
    """Exception d'une personne, pour une clé de REGISTRY ou une clé `brick.*` connue ; `note` absente (_KEEP) : la
    note existante est gardée."""
    get(key)
    if not _kept(key):
        raise UnknownFeature(key)
    model = _tables(channel)[1]
    row = await db.get(model, (user_id, key))
    if note is _KEEP:
        note = row.note if row is not None else None
    note = (note or "").strip()[:300] or None
    if enabled is None:
        if row is not None:
            await db.delete(row)
    elif row is None:
        db.add(model(user_id=user_id, key=key, enabled=enabled, note=note, set_by_id=by_id, updated_at=utcnow()))
    else:
        row.enabled, row.note, row.set_by_id, row.updated_at = enabled, note, by_id, utcnow()
    await db.commit()


async def mcp_enabled(db: AsyncSession, user) -> bool:
    """« MCP disponible » allumé pour cette personne."""
    uid = getattr(user, "id", None)
    row = None if uid is None else await db.get(CmMcpAccess, uid)
    return bool(row is not None and row.enabled)


async def mcp_enabled_ids(db: AsyncSession, user_ids: Iterable[int]) -> set[int]:
    """Parmi ces personnes, celles dont « MCP disponible » est allumé."""
    ids = list({int(i) for i in user_ids if i is not None})
    if not ids:
        return set()
    return set((await db.execute(select(CmMcpAccess.user_id).where(
        CmMcpAccess.user_id.in_(ids), CmMcpAccess.enabled.is_(True)))).scalars())


async def mcp_access(db: AsyncSession, user_id: int) -> dict:
    """{enabled, set_by_id, updated_at} de « MCP disponible » (jamais réglé : éteint, sans auteur ni date)."""
    row = await db.get(CmMcpAccess, user_id)
    if row is None:
        return {"enabled": False, "set_by_id": None, "updated_at": None}
    return {"enabled": bool(row.enabled), "set_by_id": row.set_by_id,
            "updated_at": row.updated_at.isoformat() + "Z" if row.updated_at else None}


async def enable_mcp_on_activation(db: AsyncSession, user_id: int, by_id: Optional[int]) -> None:
    """Compte cm activé : « MCP disponible » allumé s'il n'a pas de ligne ; une ligne existante, éteinte par un admin
    comprise, reste telle quelle (deux activations simultanées n'en écrivent qu'une). `by_id` : l'admin qui active,
    None pour une activation sans admin (connexion, parcours). Pas de commit."""
    await db.execute(pg_insert(CmMcpAccess).values(user_id=user_id, enabled=True, set_by_id=by_id, updated_at=utcnow())
                     .on_conflict_do_nothing(index_elements=[CmMcpAccess.user_id]))


async def set_mcp_access(db: AsyncSession, user_id: int, enabled: bool, by_id: Optional[int]) -> None:
    row = await db.get(CmMcpAccess, user_id)
    if row is None:
        db.add(CmMcpAccess(user_id=user_id, enabled=enabled, set_by_id=by_id, updated_at=utcnow()))
    else:
        row.enabled, row.set_by_id, row.updated_at = enabled, by_id, utcnow()
    await db.commit()
