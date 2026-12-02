"""Références des publications (docs/CM.md, « Références » ; docs/CM_ROUTINES.md §3 bis).

Une référence est une clé du tiroir (« url_music », « lien_produit »…) qui prend une valeur par publication :
- sur une publication de cm (post_id) ; une version d'essai Instagram (CmPost.variant_of) hérite de la valeur de sa
  publication principale ;
- ou sur un média déjà en ligne sans publication cm (platform, account_id, media_id : anciens Reels, CmVideo sans
  cible).
Les messages des mots-clés la citent ({url_music}) : sans valeur, la variante n'est pas utilisable et rien n'est
envoyé (services/cm_keywords). Les routines la lisent sur chaque commentaire (video_refs) et la posent par lot
(PUT /api/cm/references/values).

Un commentaire retrouve sa publication par son média : CmTarget(platform, account_id, external_id = media_id) non
annulée, sinon CmVideo(external_id = media_id).target_id → CmTarget (id court gardé par la routine).
"""
import re
from typing import Iterable, Optional

from sqlalchemy import and_, delete, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import (
    POST_CANCELLED,
    POST_RECEIVING,
    T_CANCELLED,
    T_FINAL,
    T_PUBLISHED,
    CmComment,
    CmKeywordRule,
    CmPost,
    CmRefKey,
    CmRefValue,
    CmTarget,
    CmVideo,
)

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]{1,39})\}")
RESERVED = frozenset({"pseudo"})          # {pseudo} = la personne (cm_keywords), jamais une référence
KINDS = ("url", "text")
MAX_KEYS = 30
MAX_VALUE = 1000
MAX_BULK = 500


class RefError(Exception):
    """Refus d'une règle des références (code stable repris par l'API)."""

    def __init__(self, code: str, key: Optional[str] = None, message: Optional[str] = None):
        super().__init__(code)
        self.code, self.key, self.message = code, key, message


# --------------------------------------------------------------------------
# Modèles de messages
# --------------------------------------------------------------------------

def placeholders(texts: Iterable[Optional[str]]) -> list[str]:
    """Clés citées ({cle}) dans ces textes, dans l'ordre, sans doublon (pseudo compris)."""
    out: list[str] = []
    for t in texts or []:
        for k in PLACEHOLDER.findall(t or ""):
            if k not in out:
                out.append(k)
    return out


def ref_keys_of(texts: Iterable[Optional[str]]) -> list[str]:
    """Références citées (sans pseudo)."""
    return [k for k in placeholders(texts) if k not in RESERVED]


def missing_in(template: Optional[str], refs: Optional[dict]) -> list[str]:
    """Références citées par ce modèle et sans valeur."""
    refs = refs or {}
    return [k for k in ref_keys_of([template]) if not (refs.get(k) or "").strip()]


def render(template: Optional[str], author: Optional[str], refs: Optional[dict] = None) -> Optional[str]:
    """{pseudo} = la personne (sans @) ; {cle} = valeur de la référence. Une référence sans valeur (ou inconnue) :
    None (la variante n'est pas utilisable). Une accolade qui n'est pas une clé reste telle quelle."""
    refs = refs or {}
    missing = False

    def sub(m: re.Match) -> str:
        nonlocal missing
        k = m.group(1)
        if k == "pseudo":
            return (author or "").lstrip("@")
        v = (refs.get(k) or "").strip()
        if not v:
            missing = True
            return ""
        return v
    out = PLACEHOLDER.sub(sub, template or "")
    return None if missing else out.strip()


# --------------------------------------------------------------------------
# Clés
# --------------------------------------------------------------------------

def drawer_of(tenant) -> tuple:
    """(owner_user_id, organization_id) du tiroir (comme sur les lignes)."""
    return (None, tenant.org_id) if tenant.org_id else (tenant.owner_user_id, None)


def row_drawer(row) -> tuple:
    return (row.owner_user_id, None) if row.owner_user_id is not None else (None, row.organization_id)


def drawer_where(model, drawer: tuple):
    owner, org = drawer
    return model.owner_user_id == owner if owner is not None else model.organization_id == org


async def drawer_keys(db: AsyncSession, drawer: tuple) -> list[CmRefKey]:
    return list((await db.execute(select(CmRefKey).where(drawer_where(CmRefKey, drawer))
                                  .order_by(CmRefKey.key))).scalars().all())


async def key_named(db: AsyncSession, drawer: tuple, key: str) -> Optional[CmRefKey]:
    return (await db.execute(select(CmRefKey).where(drawer_where(CmRefKey, drawer),
                                                    CmRefKey.key == (key or "").strip().lower()))).scalar_one_or_none()


def clean_key(key: Optional[str]) -> str:
    k = (key or "").strip().lower()
    if not KEY_RE.match(k):
        raise RefError("invalid_key", k[:40], "Clé attendue : une lettre puis 1 à 39 lettres, chiffres ou « _ » (ex. url_music).")
    if k in RESERVED:
        raise RefError("reserved_key", k, "« pseudo » est réservé (la personne qui commente).")
    return k


def clean_value(kind: str, value: Optional[str]) -> Optional[str]:
    """Valeur nettoyée ; None = effacer (vide). url : https:// obligatoire. RefError("invalid") sinon."""
    if value is None:
        return None
    v = str(value).strip()
    if not v:
        return None
    if len(v) > MAX_VALUE:
        raise RefError("invalid", None, f"Valeur trop longue ({MAX_VALUE} caractères au plus).")
    if kind == "url" and (not v.lower().startswith("https://") or any(ch.isspace() for ch in v)):
        raise RefError("invalid", None, "Lien attendu (https://…).")
    return v


async def rules_using(db: AsyncSession, drawer: tuple, key: str) -> list[int]:
    """Règles de mots-clés du tiroir dont un message cite {key}."""
    rows = (await db.execute(select(CmKeywordRule).where(drawer_where(CmKeywordRule, drawer))
                             .order_by(CmKeywordRule.id))).scalars().all()
    return [r.id for r in rows
            if key in ref_keys_of([*(r.messages or []), *(r.public_replies or []), *(r.public_replies_new or [])])]


async def check_templates(db: AsyncSession, drawer: tuple, texts: Iterable[Optional[str]]) -> None:
    """Chaque {cle} d'un modèle est « pseudo » ou une référence du tiroir : sinon RefError("unknown_reference")."""
    keys = ref_keys_of(texts)
    if not keys:
        return
    known = {k.key for k in await drawer_keys(db, drawer)}
    for k in keys:
        if k not in known:
            raise RefError("unknown_reference", k, f"Référence inconnue dans ce message : {{{k}}} (créez-la d'abord).")


# --------------------------------------------------------------------------
# Valeurs
# --------------------------------------------------------------------------

def _key_of_post_drawer():
    """La clé appartient au tiroir de la publication (une publication déplacée garde les lignes des clés de son ancien
    tiroir : jamais lues)."""
    return or_(and_(CmPost.owner_user_id.is_not(None), CmRefKey.owner_user_id == CmPost.owner_user_id),
               and_(CmPost.owner_user_id.is_(None), CmRefKey.organization_id == CmPost.organization_id))


async def post_values(db: AsyncSession, post_ids: Iterable[int], *, inherit: bool = False,
                      drawer: Optional[tuple] = None) -> dict[int, dict[str, str]]:
    """{publication: {clé: valeur}} posées sur ces publications, clés du tiroir de chaque publication (et de `drawer`
    s'il est donné : celui du commentaire qui les lit) ; `inherit` : une version d'essai sans valeur prend celle de sa
    publication principale."""
    ids = [int(i) for i in set(post_ids or []) if i]
    out: dict[int, dict[str, str]] = {i: {} for i in ids}
    if not ids:
        return out
    parents: dict[int, int] = {}
    if inherit:
        parents = {pid: par for pid, par in (await db.execute(select(CmPost.id, CmPost.variant_of).where(
            CmPost.id.in_(ids), CmPost.variant_of.is_not(None)))).all()}
    wanted = set(ids) | set(parents.values())
    conds = [CmRefValue.post_id.in_(list(wanted)), _key_of_post_drawer()]
    if drawer is not None:
        conds.append(drawer_where(CmRefKey, drawer))
    rows = (await db.execute(select(CmRefValue.post_id, CmRefKey.key, CmRefValue.value)
                             .join(CmRefKey, CmRefKey.id == CmRefValue.key_id)
                             .join(CmPost, CmPost.id == CmRefValue.post_id)
                             .where(*conds))).all()
    own: dict[int, dict[str, str]] = {}
    for pid, k, v in rows:
        if (v or "").strip():
            own.setdefault(pid, {})[k] = v
    for pid in ids:
        vals = dict(own.get(parents[pid], {})) if pid in parents else {}
        vals.update(own.get(pid, {}))
        out[pid] = vals
    return out


async def posts_of_media(db: AsyncSession, keys: set[tuple]) -> dict[tuple, int]:
    """(plateforme, compte, média) → publication cm (cible non annulée ; une publiée d'abord), par la cible elle-même,
    sinon par la fiche vidéo (CmVideo.target_id)."""
    keys = {k for k in keys if k[2]}
    if not keys:
        return {}
    found: dict[tuple, tuple] = {}
    rows = (await db.execute(select(CmTarget.platform, CmTarget.account_id, CmTarget.external_id, CmTarget.post_id,
                                    CmTarget.status).join(CmPost, CmPost.id == CmTarget.post_id).where(
        or_(*[and_(CmTarget.platform == p, CmTarget.account_id == a, CmTarget.external_id == m) for p, a, m in keys]),
        CmTarget.status != T_CANCELLED, CmPost.status != POST_CANCELLED))).all()
    for p, a, m, pid, st in rows:
        rank = 0 if st == T_PUBLISHED else 1
        cur = found.get((p, a, m))
        if cur is None or rank < cur[1]:
            found[(p, a, m)] = (pid, rank)
    rest = keys - set(found)
    if rest:
        rows = (await db.execute(select(CmVideo.platform, CmVideo.account_id, CmVideo.external_id, CmTarget.post_id)
                                 .join(CmTarget, CmTarget.id == CmVideo.target_id)
                                 .join(CmPost, CmPost.id == CmTarget.post_id).where(
            or_(*[and_(CmVideo.platform == p, CmVideo.account_id == a, CmVideo.external_id == m) for p, a, m in rest]),
            CmTarget.status != T_CANCELLED, CmPost.status != POST_CANCELLED))).all()
        for p, a, m, pid in rows:
            found.setdefault((p, a, m), (pid, 1))
    return {k: v[0] for k, v in found.items()}


async def media_values(db: AsyncSession, keys: set[tuple], drawer: Optional[tuple] = None) -> dict[tuple, dict[str, str]]:
    """{(plateforme, compte, média): {clé: valeur}} posées sur ces médias ; `drawer` : clés de ce tiroir seulement."""
    keys = {k for k in keys if k[2]}
    if not keys:
        return {}
    rows = (await db.execute(select(CmRefValue.platform, CmRefValue.account_id, CmRefValue.media_id, CmRefKey.key,
                                    CmRefValue.value).join(CmRefKey, CmRefKey.id == CmRefValue.key_id).where(
        CmRefValue.media_id.is_not(None), *([drawer_where(CmRefKey, drawer)] if drawer is not None else []),
        or_(*[and_(CmRefValue.platform == p, CmRefValue.account_id == a, CmRefValue.media_id == m) for p, a, m in keys])))).all()
    out: dict[tuple, dict[str, str]] = {}
    for p, a, m, k, v in rows:
        if (v or "").strip():
            out.setdefault((p, a, m), {})[k] = v
    return out


async def resolve(db: AsyncSession, comments: Iterable[CmComment], keys: Optional[Iterable[str]] = None) -> dict[int, dict[str, str]]:
    """{commentaire: {clé: valeur}} : valeur de la publication du média, sinon de sa publication principale (version
    d'essai), sinon du média lui-même. `keys` : seulement ces clés (None : toutes). Seulement les clés du tiroir du
    commentaire (un compte transféré : les valeurs de l'ancien tiroir ne sont jamais lues). Une requête par étape et
    par tiroir."""
    comments = [c for c in comments or [] if c is not None]
    out: dict[int, dict[str, str]] = {c.id: {} for c in comments}
    wanted = set(keys) if keys is not None else None
    if wanted is not None and not wanted:
        return out
    by_drawer: dict[tuple, list[CmComment]] = {}
    for c in comments:
        if c.media_id:
            by_drawer.setdefault(row_drawer(c), []).append(c)
    for drawer, group in by_drawer.items():
        media = {(c.platform, c.account_id, c.media_id) for c in group}
        by_media = await posts_of_media(db, media)
        per_post = await post_values(db, set(by_media.values()), inherit=True, drawer=drawer)
        loose = await media_values(db, media, drawer)
        for c in group:
            k = (c.platform, c.account_id, c.media_id)
            vals = dict(loose.get(k, {}))
            if k in by_media:
                vals.update(per_post.get(by_media[k], {}))
            out[c.id] = {kk: v for kk, v in vals.items() if wanted is None or kk in wanted}
    return out


async def set_value(db: AsyncSession, key: CmRefKey, value: Optional[str], *, set_by: str, user_id: Optional[int],
                    post_id: Optional[int] = None, platform: Optional[str] = None, account_id: Optional[int] = None,
                    media_id: Optional[str] = None) -> bool:
    """Pose (ou efface : None) la valeur ; True si elle a changé. Valeur déjà nettoyée (clean_value). Ne valide pas."""
    if post_id is not None:
        cond = and_(CmRefValue.key_id == key.id, CmRefValue.post_id == post_id)
    else:
        cond = and_(CmRefValue.key_id == key.id, CmRefValue.platform == platform, CmRefValue.account_id == account_id,
                    CmRefValue.media_id == media_id)
    row = (await db.execute(select(CmRefValue).where(cond))).scalar_one_or_none()
    if value is None:
        if row is None:
            return False
        await db.execute(delete(CmRefValue).where(CmRefValue.id == row.id))
        return True
    if row is not None:
        if row.value == value:
            return False
        row.value, row.set_by, row.updated_by_user_id, row.updated_at = value, set_by[:48], user_id, utcnow()
        return True
    db.add(CmRefValue(key_id=key.id, post_id=post_id, platform=None if post_id is not None else platform,
                      account_id=None if post_id is not None else account_id,
                      media_id=None if post_id is not None else (media_id or "")[:100],
                      value=value, set_by=set_by[:48], updated_by_user_id=user_id, updated_at=utcnow()))
    await db.flush()
    return True


async def set_post_refs(db: AsyncSession, drawer: tuple, post_id: int, refs: dict, *, set_by: str,
                        user_id: Optional[int]) -> None:
    """{clé: valeur|None} sur une publication (création, PATCH /posts) : clés du tiroir, valeurs vérifiées avant
    d'écrire (RefError). Ne valide pas."""
    plan = await check_post_refs(db, drawer, refs)
    for key, value in plan:
        await set_value(db, key, value, set_by=set_by, user_id=user_id, post_id=post_id)


async def check_post_refs(db: AsyncSession, drawer: tuple, refs: Optional[dict]) -> list[tuple]:
    """[(clé, valeur nettoyée|None)] ; RefError unknown_reference / invalid."""
    if not refs:
        return []
    known = {k.key: k for k in await drawer_keys(db, drawer)}
    plan = []
    for raw, value in refs.items():
        k = str(raw or "").strip().lower()
        if k not in known:
            raise RefError("unknown_reference", k[:40], f"Référence inconnue : {k[:40]} (créez-la d'abord).")
        try:
            plan.append((known[k], clean_value(known[k].kind, value)))
        except RefError as e:
            raise RefError("invalid", k, e.message)
    return plan


# --------------------------------------------------------------------------
# Publications sans valeur
# --------------------------------------------------------------------------

def missing_conds(key: CmRefKey, drawer: tuple) -> list:
    """Publications du tiroir (reçues, pas annulées) sans valeur pour cette clé, ni sur elles ni sur leur
    publication principale."""
    from sqlalchemy.orm import aliased
    own = select(CmRefValue.id).where(CmRefValue.key_id == key.id, CmRefValue.post_id == CmPost.id).correlate(CmPost)
    parent = aliased(CmRefValue)
    inherited = select(parent.id).where(parent.key_id == key.id, parent.post_id == CmPost.variant_of).correlate(CmPost)
    return [drawer_where(CmPost, drawer), CmPost.status.not_in((POST_CANCELLED, POST_RECEIVING)),
            ~own.exists(), ~inherited.exists()]


def status_cond(status_: Optional[str]):
    """published : une cible publiée ; upcoming : une cible pas encore finie."""
    if status_ == "published":
        return select(CmTarget.id).where(CmTarget.post_id == CmPost.id, CmTarget.status == T_PUBLISHED).correlate(CmPost).exists()
    if status_ == "upcoming":
        return select(CmTarget.id).where(CmTarget.post_id == CmPost.id, CmTarget.status.not_in(T_FINAL)).correlate(CmPost).exists()
    return None


def visible_cond(tenant):
    """Accès partagé : seulement les publications qui ont une cible sur un compte partagé avec lui."""
    allowed = getattr(tenant, "allowed", None)
    if allowed is None:
        return None
    if not allowed:
        return false()
    return select(CmTarget.id).where(CmTarget.post_id == CmPost.id, or_(*[
        and_(CmTarget.platform == p, CmTarget.account_id == a) for p, a in allowed])).correlate(CmPost).exists()
