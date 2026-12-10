"""Étiquettes des commentaires (docs/CM_FLAGS.md, lot 1) : catalogue, poses, règles. Toutes les règles métier sont ici
(routers/cm_flags.py et les filtres de routers/cm_inbox.py n'en sont que l'accès HTTP ; le MCP du lot 3 les reprendra).

- Catalogue : étiquettes système (fournies par Chapote, sans tiroir, posées et tenues à jour par
  `ensure_system_flags`) + étiquettes du tiroir, chacune pour tous les comptes ou pour des comptes / groupes (groupes
  suivis en direct, comme cm_keywords.rule_accounts). Une routine (jeton de service) ne crée pas : elle propose
  (`proposed`), dédoublonnée sur le libellé replié ; une étiquette refusée n'est jamais reproposée.
- Poses : une requête atomique `INSERT … ON CONFLICT (comment_id, flag_id) DO UPDATE … WHERE …` (plusieurs workers,
  routines qui rejouent leurs appels). Humain : (ré)active et confirme. IA : crée, ou met à jour sa propre pose non
  confirmée ; jamais une ligne retirée par un humain (pierre tombale). Retrait humain = pierre tombale ; retrait IA =
  ses propres poses non confirmées seulement, ligne supprimée.
- Pose active = pas retirée, étiquette active ou proposée (une étiquette archivée ne s'affiche plus nulle part).
- Mode de réponse d'un commentaire = le plus strict de ses étiquettes (never > suggest > auto).
- Jamais d'étiquette sur un commentaire écrit par l'un des comptes connectés du tiroir (toutes plateformes : un
  commentaire d'une plateforme est comparé aux comptes de cette plateforme, par author_id et pseudo en minuscules).
- Porte : fonctionnalité « flags » du propriétaire du tiroir (Administration → Utilisateurs, services/cm_features.py :
  exception de la personne, réglage global, sinon équipe Chapote). Toujours le propriétaire du tiroir, jamais la
  personne du jeton de service, et toujours au canal app : un appel du MCP utilisateur suit la personne qui appelle,
  jamais les réglages MCP du propriétaire.
"""
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

from fastapi import HTTPException, status
from sqlalchemy import and_, case, delete, false, func, literal_column, not_, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import CmComment, CmCommentFlag, CmFlag, CmFlagSettings, CmGroup, CmGroupAccount
from src.models.user import User
from src.services import cm_access
from src.services import cm_events
from src.services import cm_service as cm
from src.services import platforms
from src.services.cm_keywords import fold

logger = logging.getLogger("cm.flags")

KINDS = ("intent", "tone", "moderation", "other")
REPLY_MODES = ("never", "suggest", "auto")
STRICTNESS = {"auto": 0, "suggest": 1, "never": 2}
COLORS = ("green", "blue", "amber", "red", "violet", "slate", "teal", "pink", "orange")
STATUSES = ("active", "proposed", "rejected", "archived")
LIVE = ("active", "proposed")          # étiquettes dont les poses comptent (affichage, filtres, mode de réponse)
SOURCES = ("human", "ai", "rule")
MAX_FLAGS = 60                         # étiquettes par tiroir (refusées non comptées)
MAX_PROPOSED = 10                      # propositions en attente par tiroir
MAX_VALUE = 200
MAX_DESCRIPTION = 500
SYSTEM_POSITION = 100                  # les étiquettes du tiroir (positions 0…) passent avant celles du système
KEY_RE = re.compile(r"^[a-z0-9_]{1,40}$")

# (clé, libellé, kind, valeur, mode, poids de modération, couleur, consigne pour classer)
_SYSTEM = (
    ("remerciement", "Remerciement", "intent", None, "auto", 0, "green",
     "Merci, compliment, encouragement (« trop bien », « bravo », cœurs)."),
    ("question", "Question", "intent", None, "suggest", 0, "blue",
     "Question à laquelle on peut répondre (sur la vidéo, le morceau, le matériel…)."),
    ("demande_contenu", "Demande de contenu", "intent", "Sujet", "suggest", 0, "violet",
     "Demande une vidéo, un morceau ou un sujet ; valeur : ce qui est demandé (« Vivaldi – Les Quatre Saisons »)."),
    ("retour_constructif", "Retour constructif", "intent", "Sur quoi", "suggest", 0, "teal",
     "Critique utile ou suggestion d'amélioration ; valeur : sur quoi elle porte."),
    ("correction", "Correction", "intent", "Sur quoi", "suggest", 0, "amber",
     "Signale une erreur dans la vidéo ; valeur : l'erreur signalée."),
    ("tag_ami", "Ami identifié", "intent", None, "auto", 0, "green",
     "Identifie un ami (@pseudo), sans autre message."),
    ("vide_emoji", "Émojis seuls", "other", None, "never", 0, "slate",
     "Seulement des émojis, ou un message sans contenu."),
    ("hors_sujet", "Hors sujet", "other", None, "suggest", 0, "slate",
     "Sans rapport avec la vidéo."),
    ("moquerie", "Moquerie", "tone", None, "suggest", 0, "orange",
     "Ton moqueur ou sarcastique, sans insulte."),
    ("question_ia", "Question sur l'IA", "other", None, "never", 0, "violet",
     "Demande si la vidéo est faite par une IA, ou en parle."),
    ("partenariat", "Partenariat ou presse", "other", None, "never", 0, "blue",
     "Proposition de collaboration ou de partenariat, demande de presse."),
    ("spam", "Spam", "moderation", None, "never", 1, "red",
     "Publicité, autopromotion, message répété."),
    ("arnaque", "Arnaque ou lien douteux", "moderation", None, "never", 2, "red",
     "Arnaque, faux concours, lien douteux, demande d'argent."),
    ("insulte", "Insulte", "moderation", None, "never", 2, "red",
     "Insulte visant la personne ou d'autres commentateurs."),
    ("haine", "Propos haineux", "moderation", None, "never", 3, "red",
     "Propos haineux (origine, religion, genre, orientation…)."),
    ("harcelement", "Harcèlement", "moderation", None, "never", 3, "red",
     "Harcèlement, acharnement sur une personne."),
    ("menace", "Menace", "moderation", None, "never", 5, "red",
     "Menace de violence."),
    ("contenu_sexuel", "Contenu sexuel", "moderation", None, "never", 3, "red",
     "Contenu ou proposition à caractère sexuel."),
    ("a_signaler", "À signaler", "moderation", "Raison", "never", 0, "red",
     "Cas délicat à montrer à un humain ; valeur : la raison."),
    # Neutres (ajoutées le 02/12/2026 : chaque commentaire traité porte au moins une étiquette, plus de « none »).
    ("avis", "Avis ou remarque", "intent", None, "suggest", 0, "slate",
     "Avis, remarque ou réaction sans compliment, question ni demande."),
    ("reponse_video", "Répond à la vidéo", "intent", None, "auto", 0, "teal",
     "Répond à la question posée dans la vidéo (« bloqué au niveau 3 »)."),
)
SYSTEM_FLAGS: tuple[dict, ...] = tuple(
    {"key": k, "label": lab, "kind": kind, "value_label": val, "reply_mode": mode, "moderation_weight": w, "color": col,
     "description": desc, "position": SYSTEM_POSITION + i}
    for i, (k, lab, kind, val, mode, w, col, desc) in enumerate(_SYSTEM))
SYSTEM_KEYS = frozenset(f["key"] for f in SYSTEM_FLAGS)


class FlagError(Exception):
    """Refus d'une règle (code stable, repris tel quel par l'API : unknown_flag, own_comment, flag_locked…)."""

    def __init__(self, code: str, key: Optional[str] = None):
        super().__init__(code)
        self.code, self.key = code, key


MESSAGES = {
    "feature_off": "Les étiquettes ne sont pas encore ouvertes pour ces comptes.",
    "own_comment": "Ce commentaire a été écrit par l'un de vos comptes : pas d'étiquette.",
    "unknown_flag": "Étiquette inconnue pour ce compte (proposez-la d'abord).",
    "flag_locked": "Étiquette posée ou confirmée par une personne : une routine ne peut pas la retirer.",
    "flag_absent": "Cette étiquette n'est pas sur ce commentaire.",
    "reply_blocked_by_flag": "Les étiquettes de ce commentaire interdisent d'y répondre automatiquement (mode « jamais »).",
    "key_taken": "Cette clé ou ce libellé est déjà pris dans ce tiroir.",
}


def http_error(e: FlagError, code: int) -> HTTPException:
    msg = MESSAGES.get(e.code, e.code)
    if e.key:
        msg = f"{msg} ({e.key})"
    return HTTPException(code, {"code": e.code, "message": msg})


def feature_off() -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, {"code": "feature_off", "message": MESSAGES["feature_off"]})


# --------------------------------------------------------------------------
# Repli, clés, valeurs
# --------------------------------------------------------------------------

def slug(text: Optional[str]) -> str:
    """Libellé → clé : minuscules, sans accents, `_` pour le reste (« Demande de morceau » → demande_de_morceau)."""
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]", "_", fold(text or ""))).strip("_")[:40].strip("_")


def value_norm(value: Optional[str]) -> Optional[str]:
    """Valeur repliée (minuscules, sans accents ni espaces doubles) : sert à compter les valeurs (GROUP BY)."""
    v = fold(value or "")[:MAX_VALUE]
    return v or None


def strictest(modes: Iterable[Optional[str]]) -> Optional[str]:
    """Le plus strict des modes de réponse (never > suggest > auto) ; None sans étiquette."""
    ms = [m for m in modes if m in STRICTNESS]
    return max(ms, key=lambda m: STRICTNESS[m]) if ms else None


def naive_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is not None and dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


# --------------------------------------------------------------------------
# Étiquettes système
# --------------------------------------------------------------------------

_DEF_FIELDS = ("label", "kind", "value_label", "reply_mode", "moderation_weight", "color", "description", "position")


async def ensure_system_flags(db: AsyncSession) -> dict[str, CmFlag]:
    """Pose les étiquettes système qui manquent (INSERT … ON CONFLICT DO NOTHING : sûr avec plusieurs workers) et met
    à jour celles dont la définition a changé dans le code. Idempotent ; valide (commit) seulement s'il a écrit."""
    rows = {f.key: f for f in (await db.execute(select(CmFlag).where(
        CmFlag.owner_user_id.is_(None), CmFlag.organization_id.is_(None)))).scalars().all()}
    changed = False
    missing = [d for d in SYSTEM_FLAGS if d["key"] not in rows]
    if missing:
        now = utcnow()
        await db.execute(pg_insert(CmFlag).values([
            {**d, "status": "active", "created_by": "system", "accounts": [], "groups": [], "created_at": now, "updated_at": now}
            for d in missing]).on_conflict_do_nothing(
            index_elements=["key"], index_where=CmFlag.owner_user_id.is_(None) & CmFlag.organization_id.is_(None)))
        changed = True
    for d in SYSTEM_FLAGS:
        f = rows.get(d["key"])
        if f is not None and (any(getattr(f, k) != d[k] for k in _DEF_FIELDS) or f.status != "active"):
            for k in _DEF_FIELDS:
                setattr(f, k, d[k])
            f.status = "active"
            changed = True
    if changed:
        await db.commit()
        if missing:
            rows = {f.key: f for f in (await db.execute(select(CmFlag).where(
                CmFlag.owner_user_id.is_(None), CmFlag.organization_id.is_(None)))).scalars().all()}
    return rows


# --------------------------------------------------------------------------
# Tiroirs, porte
# --------------------------------------------------------------------------

def subs(tenant) -> list:
    """Tiroirs d'un tenant (vue combinée ?scope= : chacun de ses espaces)."""
    return list(tenant.tenants) if getattr(tenant, "multi", False) else [tenant]


def drawer_key(tenant) -> tuple:
    """(owner_user_id, organization_id) du tiroir, comme sur les lignes."""
    return (None, tenant.org_id) if tenant.org_id else (tenant.owner_user_id, None)


def row_drawer(row) -> tuple:
    return (row.owner_user_id, None) if row.owner_user_id is not None else (None, row.organization_id)


def drawer_where(model, drawer: tuple):
    owner, org = drawer
    return model.owner_user_id == owner if owner is not None else model.organization_id == org


async def drawer_owner(db: AsyncSession, drawer: tuple) -> Optional[User]:
    owner, org = drawer
    if owner is None and org is not None:
        owner = await cm_access.org_drawer_owner(db, org)
    return await db.get(User, owner) if owner is not None else None


async def user_open(db: AsyncSession, user: Optional[User]) -> bool:
    """Porte pour une personne propriétaire d'un tiroir : fonctionnalité « flags » au canal app
    (services/cm_features.py : exception de la personne, réglage global de l'administration, sinon équipe Chapote)."""
    from src.services import cm_features
    return await cm_features.has(db, user, "flags", channel=cm_features.APP)


async def drawer_open(db: AsyncSession, drawer: tuple, cache: Optional[dict] = None) -> bool:
    if cache is not None and drawer in cache:
        return cache[drawer]
    ok = await user_open(db, await drawer_owner(db, drawer))
    if cache is not None:
        cache[drawer] = ok
    return ok


async def tenant_open(db: AsyncSession, tenant) -> bool:
    """Vue combinée : ouverte si l'un de ses tiroirs l'est (les lectures ne montrent que ceux-là)."""
    for t in subs(tenant):
        if await drawer_open(db, drawer_key(t)):
            return True
    return False


async def require_feature(db: AsyncSession, tenant) -> None:
    if not await tenant_open(db, tenant):
        raise feature_off()


async def features_for(db: AsyncSession, user: User) -> bool:
    """GET /api/cm/config → features.flags : mon tiroir, ou l'un des tiroirs partagés avec moi, est ouvert."""
    if await user_open(db, user):
        return True
    for t in await cm_access._all_tenants(db, user):
        if await drawer_open(db, drawer_key(t)):
            return True
    return False


# --------------------------------------------------------------------------
# Mes comptes (identités du tiroir)
# --------------------------------------------------------------------------

# Plateformes dont is_own_comment compare aussi le pseudo (pseudo unique). YouTube et Facebook ne comparent que l'id :
# le nom affiché (titre de chaîne, nom de Page) n'est pas unique, un visiteur homonyme ne doit pas passer pour « mon compte ».
_OWN_BY_NAME = ("instagram", "threads")


async def own_identities(db: AsyncSession, drawer: tuple) -> dict[str, tuple[set, set]]:
    """{plateforme: (author_id, pseudos en minuscules)} de chaque compte connecté du tiroir (toutes les plateformes à
    boîte de réception ; tous les comptes du tiroir, même ceux qu'un partage ne montre pas). Pseudos : seulement là où
    is_own_comment les compare (_OWN_BY_NAME)."""
    out: dict[str, tuple[set, set]] = {}
    for a in platforms.INBOX:
        rows = (await db.execute(select(a.model).where(drawer_where(a.model, drawer), a.model.revoked_at.is_(None)))).scalars().all()
        ids, names = set(), set()
        for acc in rows:
            i, n = a.own_ids(acc)
            ids |= {str(x) for x in i if x}
            if a.name in _OWN_BY_NAME:
                names |= {str(x).lstrip("@").lower() for x in n if x}
            app_id = getattr(acc, "ig_app_user_id", None)        # Instagram : is_own_comment lit aussi l'ID app-scoped
            if app_id:
                ids.add(str(app_id))
        if ids or names:
            out[a.name] = (ids, names)
    return out


def is_own(platform: str, author: Optional[str], author_id: Optional[str], idents: dict) -> bool:
    ids, names = idents.get(platform, (set(), set()))
    return bool(author_id and str(author_id) in ids) or bool(author and author.lstrip("@").lower() in names)


def own_sql(idents: dict):
    """Condition SQL « écrit par l'un de mes comptes » (jamais NULL : NOT(…) reste sûr)."""
    conds = []
    for p, (ids, names) in idents.items():
        sub = []
        if ids:
            sub.append(func.coalesce(CmComment.author_id, "").in_(sorted(ids)))
        if names:
            sub.append(func.lower(func.ltrim(func.coalesce(CmComment.author, ""), "@")).in_(sorted(names)))
        if sub:
            conds.append(and_(CmComment.platform == p, or_(*sub)))
    return or_(*conds) if conds else false()


# --------------------------------------------------------------------------
# Réglages de classement (classify_since)
# --------------------------------------------------------------------------

async def classify_since(db: AsyncSession, drawer: tuple) -> tuple[Optional[datetime], dict]:
    """(défaut du tiroir, {(plateforme, compte): date ou None}). Un compte réglé à None : tout l'historique."""
    rows = (await db.execute(select(CmFlagSettings).where(drawer_where(CmFlagSettings, drawer)))).scalars().all()
    default = next((r.classify_since for r in rows if r.platform is None), None)
    return default, {(r.platform, r.account_id): r.classify_since for r in rows if r.platform is not None}


def since_for(default: Optional[datetime], per: dict, platform: str, account_id: int) -> Optional[datetime]:
    return per[(platform, account_id)] if (platform, account_id) in per else default


async def put_setting(db: AsyncSession, drawer: tuple, platform: Optional[str], account_id: Optional[int],
                      since: Optional[datetime], user_id: int) -> None:
    owner, org = drawer
    col = "owner_user_id" if owner is not None else "organization_id"
    tcol = getattr(CmFlagSettings, col)
    if platform is None:
        elements, where = [col], tcol.is_not(None) & CmFlagSettings.platform.is_(None)
    else:
        elements, where = [col, "platform", "account_id"], tcol.is_not(None) & CmFlagSettings.platform.is_not(None)
    now = utcnow()
    await db.execute(pg_insert(CmFlagSettings).values(
        owner_user_id=owner, organization_id=org, platform=platform, account_id=account_id, classify_since=since,
        updated_by_user_id=user_id, updated_at=now).on_conflict_do_update(
        index_elements=elements, index_where=where,
        set_={"classify_since": since, "updated_by_user_id": user_id, "updated_at": now}))


# --------------------------------------------------------------------------
# Catalogue
# --------------------------------------------------------------------------

async def flag_targets(db: AsyncSession, f: CmFlag) -> Optional[set]:
    """Comptes visés par une étiquette du tiroir : ceux qu'elle coche, plus ceux de ses groupes (lus à chaque fois,
    comme cm_keywords.rule_accounts). None = tous les comptes (rien de coché ; et les étiquettes système)."""
    keep = {_akey(k) for k in (f.accounts or [])}
    gids = [int(g) for g in (f.groups or []) if str(g).isdigit()]
    if not keep and not gids:
        return None
    if gids:
        rows = (await db.execute(select(CmGroupAccount.platform, CmGroupAccount.account_id)
                                 .join(CmGroup, CmGroup.id == CmGroupAccount.group_id)
                                 .where(CmGroupAccount.group_id.in_(gids), drawer_where(CmGroup, row_drawer(f))))).all()
        keep |= {(p, a) for p, a in rows}
    return keep


def _akey(k) -> tuple:
    p, _, a = str(k).partition(":")
    return (p, int(a)) if a.isdigit() else (p, -1)


async def drawer_flags(db: AsyncSession, drawer: tuple, statuses: Iterable[str] = LIVE) -> list[CmFlag]:
    return list((await db.execute(select(CmFlag).where(drawer_where(CmFlag, drawer), CmFlag.status.in_(list(statuses)))
                                  .order_by(CmFlag.position, CmFlag.id))).scalars().all())


async def visible_to(db: AsyncSession, tenant, f: CmFlag) -> bool:
    """Accès à tout le tiroir : toutes ses étiquettes. Accès partagé (groupes) : celles pour tous les comptes, ou
    qui visent l'un de ses comptes ou de ses groupes (comme les mots-clés)."""
    if tenant.allowed is None:
        return True
    if set(f.groups or []) & set(tenant.group_ids or []):
        return True
    targets = await flag_targets(db, f)
    return targets is None or bool(targets & set(tenant.allowed))


async def catalog(db: AsyncSession, tenant, *, account: Optional[tuple] = None, statuses: Iterable[str] = ("active",)) -> list[tuple]:
    """[(étiquette, tenant du tiroir ou None pour une système)] : système + étiquettes du tiroir (de chaque tiroir
    ouvert d'une vue combinée), dans l'ordre d'affichage. `account` (plateforme, id) : celles qui s'appliquent à ce
    compte. Étiquettes système : toujours actives (un statut demandé sans « active » n'en rend aucune)."""
    statuses = list(statuses)
    out: list[tuple] = []
    if "active" in statuses:
        out += [(f, None) for f in sorted((await ensure_system_flags(db)).values(), key=lambda f: (f.position, f.id))]
    for t in subs(tenant):
        if not await drawer_open(db, drawer_key(t)):
            continue
        for f in await drawer_flags(db, drawer_key(t), statuses):
            if not await visible_to(db, t, f):
                continue
            if account is not None:
                targets = await flag_targets(db, f)
                if targets is not None and account not in targets:
                    continue
            out.append((f, t))
    out.sort(key=lambda x: (x[0].position, x[0].id))
    return out


def is_admin(tenant) -> bool:
    return not getattr(tenant, "multi", False) and cm_access.LEVEL.get(getattr(tenant, "cm_role", "admin"), 0) >= 2


def flag_out(f: CmFlag, tenant=None, *, is_service: bool = False) -> dict:
    system = f.created_by == "system"
    accounts, groups = list(f.accounts or []), list(f.groups or [])
    if tenant is not None and tenant.allowed is not None:          # accès partagé : seulement ce qui lui est partagé
        accounts = [k for k in accounts if _akey(k) in tenant.allowed]
        groups = [g for g in groups if g in (tenant.group_ids or [])]
    return {"id": f.id, "key": f.key, "label": f.label, "color": f.color, "kind": f.kind, "description": f.description,
            "value_label": f.value_label, "reply_mode": f.reply_mode, "accounts": accounts, "groups": groups,
            "position": f.position, "status": f.status, "created_by": f.created_by, "client": f.client,
            "system": system, "can_edit": (not system and not is_service and tenant is not None and is_admin(tenant))}


async def comment_catalog(db: AsyncSession, c: CmComment) -> dict[str, CmFlag]:
    """Étiquettes qu'on peut poser sur ce commentaire : système + celles de SON tiroir (actives ou proposées) qui
    s'appliquent à son compte. Une clé ne se résout jamais dans un autre tiroir."""
    out = dict(await ensure_system_flags(db))
    for f in await drawer_flags(db, row_drawer(c), LIVE):
        targets = await flag_targets(db, f)
        if targets is None or (c.platform, c.account_id) in targets:
            out[f.key] = f
    return out


def resolve(cat: dict[str, CmFlag], keys: Iterable[str]) -> dict[str, CmFlag]:
    """Clés → étiquettes ; une clé inconnue, archivée, refusée ou hors du compte : FlagError("unknown_flag")."""
    out = {}
    for k in keys:
        f = cat.get(str(k or "").strip().lower())
        if f is None or f.status not in LIVE:
            raise FlagError("unknown_flag", str(k)[:40])
        out[f.key] = f
    return out


# --------------------------------------------------------------------------
# Création, proposition, validation
# --------------------------------------------------------------------------

def _bad(msg: str, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(code, msg)


def clean_def(data: dict) -> dict:
    """Champs de définition vérifiés (création et modification) : libellé, couleur, nature, consigne, valeur, mode."""
    out = {}
    if "label" in data:
        label = re.sub(r"\s+", " ", str(data["label"] or "")).strip()[:60]
        if not label:
            raise _bad("Donnez un libellé à l'étiquette.")
        out["label"] = label
    if data.get("color") is not None:
        if data["color"] not in COLORS:
            raise _bad("Couleur inconnue.")
        out["color"] = data["color"]
    if data.get("kind") is not None:
        if data["kind"] not in KINDS:
            raise _bad("Nature d'étiquette inconnue.")
        out["kind"] = data["kind"]
    if data.get("reply_mode") is not None:
        if data["reply_mode"] not in REPLY_MODES:
            raise _bad("Mode de réponse inconnu.")
        out["reply_mode"] = data["reply_mode"]
    if "description" in data:
        out["description"] = (str(data["description"] or "").strip()[:MAX_DESCRIPTION]) or None
    if "value_label" in data:
        out["value_label"] = (re.sub(r"\s+", " ", str(data["value_label"] or "")).strip()[:40]) or None
    return out


async def clean_targets(db: AsyncSession, tenant, accounts: Optional[list], groups: Optional[list],
                        current_groups: Iterable = ()) -> dict:
    """Comptes et groupes visés : du tiroir, et visibles (accès partagé : seulement les siens). `current_groups` : groupes
    déjà sur l'étiquette (modification) ; l'un d'eux supprimé depuis est retiré sans erreur, un id nouveau inconnu est
    refusé."""
    out = {}
    current = {int(x) for x in current_groups or [] if str(x).isdigit()}
    if accounts is not None:
        known = {f"{p}:{a.id}" for p, a in await cm.tenant_accounts(db, tenant)}
        keys = list(dict.fromkeys(str(x) for x in accounts))
        if any(k not in known for k in keys):
            raise _bad("Compte inconnu pour cette étiquette.")
        out["accounts"] = keys
    if groups is not None:
        ids = []
        for gid in dict.fromkeys(int(x) for x in groups):
            g = await db.get(CmGroup, gid)
            if g is None and gid in current:
                continue                   # groupe supprimé depuis (drop_group l'aurait déjà retiré)
            if g is None or not cm_access._same_tenant(g, tenant):
                raise _bad("Groupe inconnu pour cette étiquette.")
            if not cm_access.group_allowed(tenant, gid):
                raise _bad("Ce groupe ne vous est pas partagé.", status.HTTP_403_FORBIDDEN)
            ids.append(gid)
        out["groups"] = ids
    return out


async def create_flag(db: AsyncSession, tenant, data: dict, *, is_service: bool, user_id: int,
                      client: Optional[str]) -> tuple[CmFlag, bool]:
    """Nouvelle étiquette du tiroir → (étiquette, existante ?). Humain (administrateur) : active. Routine : proposée,
    sauf si son libellé replié (ou sa clé) correspond déjà à une étiquette active, proposée ou refusée (rendue telle
    quelle : une étiquette refusée n'est jamais reproposée). Valide (commit)."""
    drawer = drawer_key(tenant)
    d = clean_def({**data, "label": data.get("label")})
    key = str(data.get("key") or "").strip().lower() or slug(d["label"])
    if not KEY_RE.match(key):
        raise _bad("Clé invalide : lettres minuscules, chiffres et _ (40 au plus).", 422)
    system = await ensure_system_flags(db)
    mine = list((await db.execute(select(CmFlag).where(drawer_where(CmFlag, drawer)))).scalars().all())
    if is_service:
        wanted = {key, slug(d["label"])}
        for f in list(system.values()) + [f for f in mine if f.status in ("active", "proposed", "rejected")]:
            if wanted & {f.key, slug(f.label)}:
                if await _may_see_existing(db, tenant, f):
                    return f, True
                raise key_taken()          # existante mais cachée à cet accès : jamais sa définition
    if key in SYSTEM_KEYS or any(f.key == key for f in mine):
        raise key_taken() if is_service else _bad("Cette clé est déjà prise.", status.HTTP_409_CONFLICT)
    if tenant.allowed is not None and not (data.get("accounts") or data.get("groups")):
        # Accès partagé (groupes) : « tous les comptes » viserait tout le tiroir, y compris ce qui ne lui est pas partagé.
        raise _bad("Choisissez les comptes ou les groupes de comptes où cette étiquette s'applique.")
    if sum(1 for f in mine if f.status != "rejected") >= MAX_FLAGS:
        raise _bad(f"{MAX_FLAGS} étiquettes au plus.")
    if is_service and sum(1 for f in mine if f.status == "proposed") >= MAX_PROPOSED:
        raise _bad(f"{MAX_PROPOSED} étiquettes proposées attendent déjà d'être validées.", status.HTTP_429_TOO_MANY_REQUESTS)
    targets = await clean_targets(db, tenant, data.get("accounts") or [], data.get("groups") or [])
    owner, org = drawer
    f = CmFlag(owner_user_id=owner, organization_id=org, key=key, label=d["label"], color=d.get("color") or "slate",
               kind=d.get("kind") or "other", description=d.get("description"), value_label=d.get("value_label"),
               reply_mode=d.get("reply_mode") or "suggest", accounts=targets["accounts"], groups=targets["groups"],
               position=max([x.position for x in mine if x.position < SYSTEM_POSITION] + [-1]) + 1,
               status="proposed" if is_service else "active", created_by="ai" if is_service else "user",
               client=client if is_service else None, created_by_user_id=user_id)
    db.add(f)
    try:
        await db.commit()
    except IntegrityError:
        # Même clé créée en même temps (deux routines qui rejouent, double clic) : l'index unique tranche.
        await db.rollback()
        same = (await db.execute(select(CmFlag).where(drawer_where(CmFlag, drawer), CmFlag.key == key))).scalar_one_or_none()
        if is_service and same is not None and await _may_see_existing(db, tenant, same):
            return same, True
        raise key_taken() if is_service else _bad("Cette clé est déjà prise.", status.HTTP_409_CONFLICT)
    return f, False


def key_taken() -> HTTPException:
    """409 d'une proposition (Bearer) dont la clé ou le libellé correspond à une étiquette que cet accès ne voit pas."""
    return HTTPException(status.HTTP_409_CONFLICT, {"code": "key_taken", "message": MESSAGES["key_taken"]})


async def _may_see_existing(db: AsyncSession, tenant, f: CmFlag) -> bool:
    """Proposition dédoublonnée : l'existante n'est rendue (avec sa définition) qu'à qui la voit ; une refusée, seulement
    à un administrateur ou à un accès à tout le tiroir."""
    if f.created_by != "system" and not await visible_to(db, tenant, f):
        return False
    return f.status != "rejected" or is_admin(tenant) or tenant.allowed is None


async def update_flag(db: AsyncSession, tenant, f: CmFlag, data: dict) -> CmFlag:
    if f.created_by == "system":
        raise _bad("Les étiquettes système ne se modifient pas.", status.HTTP_403_FORBIDDEN)
    for k, v in clean_def(data).items():
        setattr(f, k, v)
    t = await clean_targets(db, tenant, data.get("accounts"), data.get("groups"), current_groups=f.groups or [])
    for k, v in t.items():
        setattr(f, k, v)
    if data.get("position") is not None:
        f.position = max(0, min(int(data["position"]), 10_000))
    if data.get("status") is not None:
        if data["status"] not in ("active", "archived"):
            raise _bad("Statut inconnu (active ou archived).", 422)
        if f.status not in ("active", "archived"):
            raise _bad("Validez ou refusez d'abord cette étiquette proposée.", status.HTTP_409_CONFLICT)
        f.status = data["status"]
    await db.commit()
    return f


async def decide(db: AsyncSession, f: CmFlag, approve: bool) -> CmFlag:
    """Proposée → active (valider) ou refusée (refuser : ses poses sont supprimées). Valide (commit)."""
    if f.status != "proposed":
        raise _bad("Cette étiquette n'est pas en attente de validation.", status.HTTP_409_CONFLICT)
    f.status = "active" if approve else "rejected"
    if not approve:
        await db.execute(delete(CmCommentFlag).where(CmCommentFlag.flag_id == f.id))
    await db.commit()
    return f


# --------------------------------------------------------------------------
# Poses
# --------------------------------------------------------------------------

def check_own(c: CmComment, idents: dict) -> None:
    if is_own(c.platform, c.author, c.author_id, idents):
        raise FlagError("own_comment")


async def classify(db: AsyncSession, comment_id: int, source: str, client: Optional[str]) -> None:
    """Classé : classified_at (s'il ne l'était pas) et classified_by (human | ai:<client>). Une IA n'écrase jamais
    le classement d'une personne ; une personne écrase celui d'une IA."""
    who = "human" if source == "human" else f"ai:{client or 'ai'}"[:48]
    by = who if source == "human" else case(
        (or_(CmComment.classified_by.is_(None), CmComment.classified_by.like("ai:%")), who), else_=CmComment.classified_by)
    await db.execute(update(CmComment).where(CmComment.id == comment_id).values(
        classified_at=func.coalesce(CmComment.classified_at, utcnow()), classified_by=by)
        .execution_options(synchronize_session=False))


def clean_items(items: Iterable[dict]) -> list[dict]:
    """[{key, value?, confidence?}] dédoublonnés par clé (la dernière gagne)."""
    out: dict[str, dict] = {}
    for it in items or []:
        k = str(it.get("key") or "").strip().lower()
        conf = it.get("confidence")
        if conf is not None:
            conf = max(0.0, min(1.0, float(conf)))
        v = it.get("value")
        out[k] = {"key": k, "value": (re.sub(r"\s+", " ", str(v)).strip()[:MAX_VALUE] or None) if v is not None else None,
                  "confidence": conf}
    return list(out.values())


async def set_flags(db: AsyncSession, c: CmComment, items: list[dict], *, source: str, client: Optional[str],
                    user_id: Optional[int], none: bool = False, replace: bool = False,
                    cat: Optional[dict] = None, idents: Optional[dict] = None) -> None:
    """Pose des étiquettes sur un commentaire (règles en tête du module). `none` : « rien à signaler » (classé sans
    étiquette). `replace` (personne seulement) : retire les étiquettes actives absentes de la liste. Source « rule »
    (automatisation, client « chain:<règle> ») : comme une IA, sans classer ni noter « Traité MCP ». Vérifie tout
    avant d'écrire (FlagError : own_comment, unknown_flag). Ne valide pas (le routeur valide)."""
    if idents is None:
        idents = await own_identities(db, row_drawer(c))
    check_own(c, idents)
    items = clean_items(items)
    flags = resolve(cat if cat is not None else await comment_catalog(db, c), [it["key"] for it in items])
    human = source == "human"
    now = utcnow()
    table = CmCommentFlag.__tablename__
    inserted = literal_column(f"{table}.xmax = 0")
    # Sous-requête du RETURNING : elle voit la ligne d'avant l'upsert (instantané de la requête).
    was_removed = literal_column(f"(SELECT b.removed_at IS NOT NULL FROM {table} b WHERE b.id = {table}.id)")
    posted = []
    for it in items:
        f = flags[it["key"]]
        value = it["value"] if f.value_label else None
        row = {"comment_id": c.id, "flag_id": f.id, "source": source, "client": None if human else client,
               "confidence": it["confidence"], "value": value, "value_norm": value_norm(value), "by_user_id": user_id,
               "created_at": now, "confirmed_at": now if human else None, "confirmed_by_user_id": user_id if human else None}
        ins = pg_insert(CmCommentFlag).values(**row)
        x, cur = ins.excluded, CmCommentFlag
        if human:
            stmt = ins.on_conflict_do_update(index_elements=["comment_id", "flag_id"], set_={
                "source": "human", "client": None, "by_user_id": user_id,
                "value": func.coalesce(x.value, cur.value), "value_norm": func.coalesce(x.value_norm, cur.value_norm),
                "confirmed_at": now,
                "confirmed_by_user_id": user_id, "removed_at": None, "removed_by_user_id": None, "removed_source": None})
        else:
            stmt = ins.on_conflict_do_update(index_elements=["comment_id", "flag_id"], set_={
                "confidence": x.confidence, "client": x.client,
                "value": func.coalesce(x.value, cur.value), "value_norm": func.coalesce(x.value_norm, cur.value_norm)},
                where=and_(cur.source == source, cur.confirmed_at.is_(None), cur.removed_at.is_(None)))
        got = (await db.execute(stmt.returning(inserted, was_removed))).first()
        if got is not None and (got[0] or got[1]):
            posted.append(it["key"])
    if replace and human:
        keep = [flags[it["key"]].id for it in items]
        await db.execute(update(CmCommentFlag).where(
            CmCommentFlag.comment_id == c.id, CmCommentFlag.removed_at.is_(None),
            CmCommentFlag.flag_id.not_in(keep or [-1])).values(removed_at=now, removed_by_user_id=user_id, removed_source="human")
            .execution_options(synchronize_session=False))
    if posted:
        await cm_events.emit(db, "community.comment.flagged", drawer=c, subject=("comment", c.id),
                             data={"platform": c.platform, "account_id": c.account_id, "source": source,
                                   "flags": posted})
    if source != "rule" and (items or none or (replace and human)):
        await classify(db, c.id, source, client)
    if source == "ai" and (items or none):
        # « Traité MCP » (étiquetée) seulement si aucune action plus forte n'est déjà notée (réponse, masquage…).
        await db.execute(update(CmComment).where(
            CmComment.id == c.id, or_(CmComment.agent_action.is_(None), CmComment.agent_action == "flagged"))
            .values(agent_processed_at=now, agent_processed_by=f"{client or 'routine'}"[:48], agent_action="flagged",
                    agent_note=None).execution_options(synchronize_session=False))
    if service_reply(c) and any(flags[it["key"]].reply_mode == "never" for it in items) \
            and await reply_mode_of(db, c.id) == "never":
        await block_queued_reply(db, c)


def service_reply(c: CmComment) -> bool:
    """Réponse (publique ou privée) en file pour la routine, demandée avec le jeton de service, par une règle de
    mot-clé (via « rule:<id> »), par une automatisation (via « chain:<règle> ») ou par un assistant du MCP utilisateur
    (via « mcp:<personne> »)."""
    act = c.pending_action or {}
    via = str(act.get("via") or "")
    return (via == "service" or via.startswith(("rule:", "chain:", "mcp:"))) \
        and act.get("type") in ("reply", "private_reply")


def block_service_reply(c: CmComment) -> None:
    """Commentaire passé en « never » : la réponse demandée par le jeton de service, une règle de mot-clé, une
    automatisation ou un assistant du MCP utilisateur n'est jamais livrée (GET /routine/actions ne la rend plus ;
    erreur visible sur le commentaire). Celles d'une personne ne sont pas touchées. Le « Traité MCP » posé à la
    demande de l'agent est retiré (rien n'est parti). Ne valide pas."""
    from src.services import cm_inbox
    cm_inbox.unmark_queued_agent(c)
    c.pending_action = None
    c.action_error = "reply_blocked_by_flag"


async def block_queued_reply(db: AsyncSession, c: CmComment) -> None:
    """block_service_reply, et pour une règle de mot-clé, l'envoi noté en échec (historique, état « failed ») :
    services/cm_inbox.cancel_queued. Ne valide pas."""
    from src.services import cm_inbox
    await cm_inbox.cancel_queued(db, c, "reply_blocked_by_flag")


async def remove_flag(db: AsyncSession, c: CmComment, key: str, *, source: str, user_id: Optional[int]) -> None:
    """Retrait. Personne : pierre tombale (la ligne reste, une IA ou une automatisation ne la repose jamais). IA ou
    automatisation (« rule ») : seulement une pose non confirmée de sa source (ligne supprimée) ; sinon
    FlagError("flag_locked"). Absente : rien."""
    f = (await comment_catalog(db, c)).get(str(key or "").strip().lower())
    if f is None:          # étiquette archivée ou hors du compte depuis la pose : on peut toujours la retirer
        f = {x.key: x for x in await drawer_flags(db, row_drawer(c), STATUSES)}.get(str(key or "").strip().lower())
    if f is None:
        raise FlagError("unknown_flag", str(key)[:40])
    row = (await db.execute(select(CmCommentFlag).where(CmCommentFlag.comment_id == c.id, CmCommentFlag.flag_id == f.id,
                                                        CmCommentFlag.removed_at.is_(None)))).scalar_one_or_none()
    if row is None:
        return
    if source == "human":
        await db.execute(update(CmCommentFlag).where(CmCommentFlag.id == row.id, CmCommentFlag.removed_at.is_(None))
                         .values(removed_at=utcnow(), removed_by_user_id=user_id, removed_source="human")
                         .execution_options(synchronize_session=False))
        return
    res = await db.execute(delete(CmCommentFlag).where(
        CmCommentFlag.id == row.id, CmCommentFlag.source == source, CmCommentFlag.confirmed_at.is_(None),
        CmCommentFlag.removed_at.is_(None)).execution_options(synchronize_session=False))
    if not res.rowcount:
        raise FlagError("flag_locked", f.key)


async def confirm_flag(db: AsyncSession, c: CmComment, key: str, *, user_id: int) -> None:
    """Une personne confirme une pose (IA) active : elle compte alors comme une pose humaine confirmée."""
    f = (await comment_catalog(db, c)).get(str(key or "").strip().lower())
    if f is None:
        raise FlagError("unknown_flag", str(key)[:40])
    res = await db.execute(update(CmCommentFlag).where(
        CmCommentFlag.comment_id == c.id, CmCommentFlag.flag_id == f.id, CmCommentFlag.removed_at.is_(None))
        .values(confirmed_at=func.coalesce(CmCommentFlag.confirmed_at, utcnow()), confirmed_by_user_id=user_id)
        .execution_options(synchronize_session=False))
    if not res.rowcount:
        raise FlagError("flag_absent", f.key)
    await classify(db, c.id, "human", None)


# --------------------------------------------------------------------------
# Lecture : poses d'une page de commentaires
# --------------------------------------------------------------------------

def _here():
    """Étiquette système, ou du tiroir du commentaire : une pose d'une étiquette d'un autre tiroir (compte déplacé avant
    move_account → on_account_moved) ne compte nulle part. Demande cm_comments dans la requête (jointe ou corrélée)."""
    return or_(CmFlag.created_by == "system", CmFlag.owner_user_id == CmComment.owner_user_id,
               CmFlag.organization_id == CmComment.organization_id)


def _live():
    return and_(CmCommentFlag.removed_at.is_(None), CmFlag.status.in_(LIVE), _here())


async def comment_flags(db: AsyncSession, comment_ids: list[int]) -> dict[int, list[tuple]]:
    """{commentaire: [(pose, étiquette)]} des poses actives, dans l'ordre d'affichage des étiquettes."""
    out: dict[int, list[tuple]] = {}
    if not comment_ids:
        return out
    rows = (await db.execute(select(CmCommentFlag, CmFlag).join(CmFlag, CmFlag.id == CmCommentFlag.flag_id)
                             .join(CmComment, CmComment.id == CmCommentFlag.comment_id)
                             .where(CmCommentFlag.comment_id.in_(comment_ids), _live())
                             .order_by(CmFlag.position, CmFlag.id))).all()
    for cf, f in rows:
        out.setdefault(cf.comment_id, []).append((cf, f))
    return out


def pose_out(cf: CmCommentFlag, f: CmFlag) -> dict:
    return {"key": f.key, "label": f.label, "color": f.color, "kind": f.kind, "source": cf.source, "client": cf.client,
            "confidence": cf.confidence, "value": cf.value, "confirmed": cf.confirmed_at is not None,
            "proposed": f.status == "proposed"}


async def reply_modes(db: AsyncSession, comment_ids: list[int]) -> dict[int, str]:
    """{commentaire: mode de réponse le plus strict} des commentaires qui ont des étiquettes actives."""
    if not comment_ids:
        return {}
    rows = (await db.execute(select(CmCommentFlag.comment_id, CmFlag.reply_mode)
                             .join(CmFlag, CmFlag.id == CmCommentFlag.flag_id)
                             .join(CmComment, CmComment.id == CmCommentFlag.comment_id)
                             .where(CmCommentFlag.comment_id.in_(comment_ids), _live()))).all()
    by: dict[int, list] = {}
    for cid, mode in rows:
        by.setdefault(cid, []).append(mode)
    return {cid: strictest(ms) for cid, ms in by.items()}


async def flagged_with(db: AsyncSession, comment_ids: list[int], keys: Iterable[str]) -> set[int]:
    """Commentaires (parmi ceux-là) qui portent une pose active de l'une de ces étiquettes."""
    keys = [k for k in keys or [] if k]
    if not comment_ids or not keys:
        return set()
    return set((await db.execute(select(CmCommentFlag.comment_id).join(CmFlag, CmFlag.id == CmCommentFlag.flag_id)
                                 .join(CmComment, CmComment.id == CmCommentFlag.comment_id)
                                 .where(CmCommentFlag.comment_id.in_(comment_ids), CmFlag.key.in_(keys), _live())))
               .scalars().all())


async def reply_mode_of(db: AsyncSession, comment_id: int) -> Optional[str]:
    rows = (await db.execute(select(CmFlag.reply_mode).join(CmCommentFlag, CmCommentFlag.flag_id == CmFlag.id)
                             .join(CmComment, CmComment.id == CmCommentFlag.comment_id)
                             .where(CmCommentFlag.comment_id == comment_id, _live()))).scalars().all()
    return strictest(rows)


async def with_flags(db: AsyncSession, items: list[dict]) -> list[dict]:
    """Ajoute à chaque commentaire (comment_out) : flags (poses actives), reply_mode (le plus strict, None sans
    étiquette), classified_at et own (écrit par l'un de mes comptes). Une requête par page. Tiroir fermé (porte) :
    champs présents mais vides."""
    for c in items:
        c.update({"flags": [], "reply_mode": None, "classified_at": None, "own": False})
    ids = [c["id"] for c in items if c.get("id")]
    if not ids:
        return items
    rows = (await db.execute(select(CmComment.id, CmComment.owner_user_id, CmComment.organization_id, CmComment.platform,
                                    CmComment.author, CmComment.author_id, CmComment.classified_at)
                             .where(CmComment.id.in_(ids)))).all()
    gates, idents, info = {}, {}, {}
    for r in rows:
        d = row_drawer(r)
        if not await drawer_open(db, d, gates):
            continue
        if d not in idents:
            idents[d] = await own_identities(db, d)
        info[r.id] = (r.classified_at, is_own(r.platform, r.author, r.author_id, idents[d]))
    poses = await comment_flags(db, list(info))
    for c in items:
        if c.get("id") not in info:
            continue
        at, own = info[c["id"]]
        mine = poses.get(c["id"], [])
        c.update({"flags": [pose_out(cf, f) for cf, f in mine], "reply_mode": strictest(f.reply_mode for _, f in mine),
                  "classified_at": cm.iso(at), "own": own})
    return items


# --------------------------------------------------------------------------
# Filtres de la boîte de réception (EXISTS / NOT EXISTS)
# --------------------------------------------------------------------------

def parse_keys(raw: Optional[str]) -> list[str]:
    return [k for k in dict.fromkeys(x.strip().lower() for x in (raw or "").split(",")) if KEY_RE.match(k)][:20]


def _exists(*conds):
    return select(CmCommentFlag.id).join(CmFlag, CmFlag.id == CmCommentFlag.flag_id).where(
        CmCommentFlag.comment_id == CmComment.id, _live(), *conds).correlate(CmComment).exists()


def has_flags(keys: list[str]):
    return _exists(CmFlag.key.in_(keys)) if keys else false()


def unconfirmed():
    return _exists(CmCommentFlag.source == "ai", CmCommentFlag.confirmed_at.is_(None))


def _accounts_sql(accounts):
    by: dict[str, list[int]] = {}
    for p, a in accounts:
        by.setdefault(p, []).append(a.id)
    conds = [and_(CmComment.platform == p, CmComment.account_id.in_(ids)) for p, ids in by.items()]
    return or_(*conds) if conds else false()


async def unclassified(db: AsyncSession, accounts) -> object:
    """« À classer » : pas classé, pas écrit par l'un des comptes du tiroir, publié après le classify_since du compte
    (sinon du tiroir). `accounts` : comptes du périmètre (de plusieurs tiroirs dans une vue combinée)."""
    drawers: dict[tuple, list] = {}
    for p, a in accounts:
        drawers.setdefault(row_drawer(a), []).append((p, a))
    out = []
    for d, accs in drawers.items():
        idents = await own_identities(db, d)
        default, per = await classify_since(db, d)
        groups: dict = {}
        for p, a in accs:
            groups.setdefault(since_for(default, per, p, a.id), []).append((p, a))
        parts = []
        for since, group in groups.items():
            cond = _accounts_sql(group)
            if since is not None:
                cond = and_(cond, func.coalesce(CmComment.published_at, CmComment.created_at) >= since)
            parts.append(cond)
        out.append(and_(or_(*parts), not_(own_sql(idents))))
    return and_(CmComment.classified_at.is_(None), or_(*out)) if out else false()


async def open_accounts(db: AsyncSession, accounts, cache: Optional[dict] = None) -> list:
    """Comptes du périmètre dont le tiroir a les étiquettes ouvertes (porte : drawer_open)."""
    gates = {} if cache is None else cache
    return [(p, a) for p, a in accounts if await drawer_open(db, row_drawer(a), gates)]


def accounts_sql(accounts):
    """Condition SQL « commentaire d'un de ces comptes » (faux pour une liste vide)."""
    return _accounts_sql(accounts)


async def filters(db: AsyncSession, accounts, *, flags: Optional[str] = None, no_flags: Optional[str] = None,
                  unclassified_: bool = False, unconfirmed_: bool = False) -> list:
    """Conditions SQL des filtres flags / no_flags / unclassified / unconfirmed (liste vide : aucun filtre)."""
    conds = []
    if flags:
        conds.append(has_flags(parse_keys(flags)))
    keys = parse_keys(no_flags)
    if keys:
        conds.append(not_(has_flags(keys)))
    if unclassified_:
        conds.append(await unclassified(db, accounts))
    if unconfirmed_:
        conds.append(unconfirmed())
    return conds


# --------------------------------------------------------------------------
# Synthèse
# --------------------------------------------------------------------------

async def summary(db: AsyncSession, tenant, accounts, days: int = 30) -> dict:
    """{unclassified, proposed, by_flag, top_values} sur le périmètre : « À classer » (tout l'historique permis par
    classify_since), étiquettes proposées en attente, et sur les `days` derniers jours, le nombre de commentaires par
    étiquette et les valeurs les plus fréquentes (morceaux demandés, sujets…)."""
    open_accounts = []
    gates: dict = {}
    for p, a in accounts:
        if await drawer_open(db, row_drawer(a), gates):
            open_accounts.append((p, a))
    scope = _accounts_sql(open_accounts)
    n = (await db.execute(select(func.count()).select_from(CmComment).where(
        scope, await unclassified(db, open_accounts)))).scalar_one() if open_accounts else 0
    proposed = 0
    for t in subs(tenant):
        if await drawer_open(db, drawer_key(t), gates):
            for f in await drawer_flags(db, drawer_key(t), ("proposed",)):
                if await visible_to(db, t, f):
                    proposed += 1
    since = utcnow() - timedelta(days=days)
    recent = and_(scope, func.coalesce(CmComment.published_at, CmComment.created_at) >= since)
    base = (select(CmFlag.key, func.count(func.distinct(CmComment.id)))
            .select_from(CmCommentFlag).join(CmFlag, CmFlag.id == CmCommentFlag.flag_id)
            .join(CmComment, CmComment.id == CmCommentFlag.comment_id).where(recent, _live()))
    by_flag, top = [], []
    if open_accounts:
        counts = (await db.execute(base.group_by(CmFlag.key))).all()
        meta = {}
        for f, _t in await catalog(db, tenant, statuses=LIVE):
            meta.setdefault(f.key, f)
        by_flag = sorted(({"key": k, "label": meta[k].label if k in meta else k, "color": meta[k].color if k in meta else "slate",
                           "count": cnt} for k, cnt in counts), key=lambda x: (-x["count"], x["key"]))
        rows = (await db.execute(
            select(CmFlag.key, func.max(CmCommentFlag.value), func.count(func.distinct(CmComment.id)).label("n"))
            .select_from(CmCommentFlag).join(CmFlag, CmFlag.id == CmCommentFlag.flag_id)
            .join(CmComment, CmComment.id == CmCommentFlag.comment_id)
            .where(recent, _live(), CmCommentFlag.value_norm.is_not(None))
            .group_by(CmFlag.key, CmCommentFlag.value_norm)
            .order_by(func.count(func.distinct(CmComment.id)).desc(), CmFlag.key).limit(30))).all()
        top = [{"key": k, "value": v, "count": cnt} for k, v, cnt in rows]
    return {"unclassified": n, "proposed": proposed, "by_flag": by_flag, "top_values": top}


# --------------------------------------------------------------------------
# Effacement d'un compte (services/cm_account_data.erase)
# --------------------------------------------------------------------------

async def erase_for_account(db: AsyncSession, platform: str, acc) -> None:
    """Réglages du compte supprimés ; le compte sort des étiquettes qui le visaient. Les poses partent avec les
    commentaires (ON DELETE CASCADE). Ne valide pas.

    Contrairement aux règles de mots-clés, une étiquette sans compte ni groupe vise TOUS les comptes (flag_targets) :
    une étiquette qui ne visait que ce compte est archivée (elle ne doit pas s'élargir au tiroir entier)."""
    await db.execute(delete(CmFlagSettings).where(CmFlagSettings.platform == platform, CmFlagSettings.account_id == acc.id))
    await _drop_target(db, row_drawer(acc), account=f"{platform}:{acc.id}")


async def _drop_target(db: AsyncSession, drawer: tuple, *, account: Optional[str] = None, group: Optional[int] = None) -> None:
    """Retire un compte (« instagram:9 ») ou un groupe des étiquettes du tiroir. Une étiquette active ou proposée qui ne
    vise plus rien est archivée : vide = tous les comptes, elle ne doit pas s'élargir au tiroir entier. Ne valide pas."""
    for f in (await db.execute(select(CmFlag).where(drawer_where(CmFlag, drawer)))).scalars().all():
        accounts, groups = list(f.accounts or []), list(f.groups or [])
        if account is not None and account in accounts:
            accounts = [x for x in accounts if x != account]
        elif group is not None and group in groups:
            groups = [x for x in groups if x != group]
        else:
            continue
        f.accounts, f.groups = accounts, groups
        if not accounts and not groups and f.status in ("active", "proposed"):
            f.status = "archived"
        f.updated_at = utcnow()


async def drop_group(db: AsyncSession, g: CmGroup) -> None:
    """Groupe supprimé (routers/cm.delete_group, cm_account_data._drop_group) : il sort des étiquettes de son tiroir.
    Ne valide pas."""
    await _drop_target(db, row_drawer(g), group=g.id)


# --------------------------------------------------------------------------
# Compte déplacé vers un autre tiroir (cm_access.move_account)
# --------------------------------------------------------------------------

async def on_account_moved(db: AsyncSession, platform: str, account_id: int, old_drawer: tuple, new_drawer: tuple) -> None:
    """Appelé par move_account une fois les commentaires du compte passés dans le nouveau tiroir (même transaction ; ne
    valide pas). Les poses d'étiquettes d'un autre tiroir sur ces commentaires sont supprimées (les étiquettes système
    restent, avec leurs pierres tombales) ; un commentaire qui n'a plus aucune pose active redevient « À classer » ; le
    compte sort des étiquettes de l'ancien tiroir ; les réglages de classement de ce compte dans l'ancien tiroir partent
    (le nouveau tiroir applique les siens)."""
    if old_drawer == new_drawer:
        return
    comments = select(CmComment.id).where(CmComment.platform == platform, CmComment.account_id == account_id)
    owner, org = new_drawer
    elsewhere = (func.coalesce(CmFlag.owner_user_id, -1) != owner if owner is not None
                 else func.coalesce(CmFlag.organization_id, -1) != org)
    foreign = select(CmFlag.id).where(CmFlag.created_by != "system", elsewhere)
    stale = (CmCommentFlag.comment_id.in_(comments), CmCommentFlag.flag_id.in_(foreign))
    touched = list((await db.execute(select(CmCommentFlag.comment_id).where(*stale).distinct())).scalars().all())
    if touched:
        await db.execute(delete(CmCommentFlag).where(*stale).execution_options(synchronize_session=False))
        await db.execute(update(CmComment).where(CmComment.id.in_(touched), not_(_exists()))
                         .values(classified_at=None, classified_by=None).execution_options(synchronize_session=False))
    await db.execute(delete(CmFlagSettings).where(drawer_where(CmFlagSettings, old_drawer), CmFlagSettings.platform == platform,
                                                  CmFlagSettings.account_id == account_id))
    await _drop_target(db, old_drawer, account=f"{platform}:{account_id}")
