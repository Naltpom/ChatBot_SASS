"""cm.chapote.fr — étiquettes des commentaires (docs/CM_FLAGS.md, lot 1 ; règles dans services/cm_flags.py).

Inclus AVANT cm_inbox dans main.py : POST /api/cm/comments/{id}/{action} de cm_inbox capturerait sinon des chemins
sous /comments ; tout passe donc sous /api/cm/flags et /api/cm/inbox/…. Cookie de session ou jeton de service (Bearer :
une routine). L'origine est décidée ici : Bearer = source « ai », client CM_SERVICE_CLIENT ; cookie = « human ».
Porte de la fonction (cm_flags.require_feature, sur le propriétaire du tiroir) : 403 `feature_off`.

  GET   /api/cm/flags?account=&status=active|proposed|archived|all   catalogue (système + tiroir ; ce compte)
  POST  /api/cm/flags                          créer (admin, cookie) ou proposer (Bearer : « proposed », dédoublonné)
  PATCH /api/cm/flags/{id}                     modifier, archiver (admin, cookie ; jamais une étiquette système)
  POST  /api/cm/flags/{id}/approve|reject      proposée → active | refusée (ses poses supprimées) (admin, cookie)
  GET   /api/cm/flags/settings                 classify_since du tiroir et par compte ; PUT (admin, cookie)
  POST  /api/cm/inbox/comments/flags/batch     {items: [{id, flags, none?}]} (≤ 200), résultat par commentaire
  POST  /api/cm/inbox/comments/{id}/flags      {flags: [{key, value?, confidence?}], none?, replace?} → le commentaire
  DELETE /api/cm/inbox/comments/{id}/flags/{key}           retirer → le commentaire
  POST  /api/cm/inbox/comments/{id}/flags/{key}/confirm    confirmer (cookie) → le commentaire
  GET   /api/cm/inbox/flags/summary?days=30&account=&scope=   À classer, proposées, comptes par étiquette, valeurs
"""
import logging
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.models.cm import CmComment, CmFlag
from src.routers.cm_inbox import _with_videos
from src.services import cm_access
from src.services import cm_flags as fl
from src.services import cm_inbox as inbox
from src.services import cm_service as cm
from src.services import platforms
from src.services.cm_launch import gate as cm_launch_gate
from src.services.rate_limit import RateLimiter
from src.services.cm_deps import capture_account_scope, get_cm_actor, tenant_index
from src.services.cm_tenant import Tenant, tenant as _tenant, tenant_of as _tenant_of

logger = logging.getLogger("cm.flags")
router = APIRouter(prefix="/api/cm", tags=["cm-flags"], dependencies=[Depends(cm_launch_gate), Depends(capture_account_scope)])
# Lot de la routine : 600 commentaires / 10 min par tiroir (un événement par commentaire).
batch_limiter = RateLimiter("rl:cmflags:", 600, 600)

COOKIE_ONLY = "Réservé au site cm.chapote.fr (pas au jeton de service)."


def _source(is_service: bool) -> tuple[str, Optional[str]]:
    return ("ai", settings.CM_SERVICE_CLIENT or "routine") if is_service else ("human", None)


def _cookie_only(is_service: bool) -> None:
    if is_service:
        raise HTTPException(status.HTTP_403_FORBIDDEN, COOKIE_ONLY)


def _account_key(raw: str) -> tuple:
    platform, _, a = (raw or "").partition(":")
    if platform not in platforms.NAMES or not a.isdigit():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Compte invalide.")
    return platform, int(a)


async def _visible_account(db: AsyncSession, tenant, raw: str) -> tuple:
    key = _account_key(raw)
    if key not in {(p, a.id) for p, a in await cm.tenant_accounts(db, tenant)}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    return key


# --------------------------------------------------------------------------
# Catalogue
# --------------------------------------------------------------------------

class FlagIn(BaseModel):
    key: Optional[str] = Field(None, max_length=40)
    label: str = Field(min_length=1, max_length=60)
    color: Optional[str] = Field(None, max_length=20)
    kind: Optional[str] = Field(None, max_length=12)
    description: Optional[str] = Field(None, max_length=fl.MAX_DESCRIPTION)
    value_label: Optional[str] = Field(None, max_length=40)
    reply_mode: Optional[str] = Field(None, max_length=10)
    accounts: list[str] = Field(default_factory=list, max_length=200)
    groups: list[int] = Field(default_factory=list, max_length=100)


class FlagPatch(BaseModel):
    label: Optional[str] = Field(None, max_length=60)
    color: Optional[str] = Field(None, max_length=20)
    kind: Optional[str] = Field(None, max_length=12)
    description: Optional[str] = Field(None, max_length=fl.MAX_DESCRIPTION)
    value_label: Optional[str] = Field(None, max_length=40)
    reply_mode: Optional[str] = Field(None, max_length=10)
    accounts: Optional[list[str]] = Field(None, max_length=200)
    groups: Optional[list[int]] = Field(None, max_length=100)
    position: Optional[int] = Field(None, ge=0, le=10_000)
    status: Optional[str] = Field(None, max_length=10)


@router.get("/flags")
async def list_flags(org_id: Optional[int] = Query(None), account: Optional[str] = Query(None, max_length=40),
                     status_: Literal["active", "proposed", "archived", "all"] = Query("active", alias="status"),
                     db: AsyncSession = Depends(get_db), actor: tuple = Depends(get_cm_actor)):
    """Sans `account` : tout le catalogue (système + tiroir). Avec : ce qui s'applique à ce compte. `active` inclut
    les proposées pour un administrateur (badge) ; `all` n'inclut les refusées que pour lui."""
    user, is_service = actor
    tenant = await _tenant(db, user, org_id)
    await fl.require_feature(db, tenant)
    acc = await _visible_account(db, tenant, account) if account else None
    admin = fl.is_admin(tenant)
    statuses = {"active": ["active"] + (["proposed"] if admin else []), "proposed": ["proposed"], "archived": ["archived"],
                "all": [s for s in fl.STATUSES if admin or s != "rejected"]}[status_]
    return [fl.flag_out(f, t, is_service=is_service) for f, t in await fl.catalog(db, tenant, account=acc, statuses=statuses)]


@router.post("/flags", status_code=201)
async def create_flag(body: FlagIn, response: Response, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), actor: tuple = Depends(get_cm_actor)):
    """Cookie (administrateur du tiroir) : étiquette active. Bearer (routine, « Peut publier » suffit) : proposée, ou
    l'étiquette déjà existante (200, `existing: true`) ; 429 au-delà de 10 propositions en attente."""
    user, is_service = actor
    tenant = await _tenant(db, user, org_id)
    await fl.require_feature(db, tenant)
    cm_access.require(tenant, "edit" if is_service else "admin")
    f, existing = await fl.create_flag(db, tenant, body.model_dump(), is_service=is_service, user_id=user.id,
                                       client=_source(is_service)[1])
    if existing:
        response.status_code = status.HTTP_200_OK
    return {**fl.flag_out(f, tenant if f.created_by != "system" else None, is_service=is_service), "existing": existing}


@router.get("/flags/settings")
async def get_settings(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                       actor: tuple = Depends(get_cm_actor)):
    user, _ = actor
    tenant = await _tenant(db, user, org_id)
    await fl.require_feature(db, tenant)
    return await _settings_out(db, tenant)


async def _settings_out(db: AsyncSession, tenant) -> dict:
    out = {"default": {"classify_since": None}, "accounts": []}
    visible = {(p, a.id) for p, a in await cm.tenant_accounts(db, tenant)}
    for i, t in enumerate(fl.subs(tenant)):
        default, per = await fl.classify_since(db, fl.drawer_key(t))
        if i == 0:
            out["default"]["classify_since"] = cm.iso(default)
        out["accounts"] += [{"account": f"{p}:{a}", "classify_since": cm.iso(since)}
                            for (p, a), since in sorted(per.items()) if (p, a) in visible]
    return out


class SettingsIn(BaseModel):
    account: Optional[str] = Field(None, max_length=40)
    classify_since: Optional[datetime] = None


@router.put("/flags/settings")
async def put_settings(body: SettingsIn, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                       actor: tuple = Depends(get_cm_actor)):
    """« Classer à partir du » : du tiroir (sans `account`) ou d'un compte (`null` = tout l'historique)."""
    user, is_service = actor
    _cookie_only(is_service)
    tenant = await _tenant(db, user, org_id)
    await fl.require_feature(db, tenant)
    cm_access.require(tenant, "admin")
    p, a = await _visible_account(db, tenant, body.account) if body.account else (None, None)
    await fl.put_setting(db, fl.drawer_key(tenant), p, a, fl.naive_utc(body.classify_since), user.id)
    await db.commit()
    return await _settings_out(db, tenant)


async def _flag_admin(db: AsyncSession, user, flag_id: int) -> tuple[CmFlag, Tenant]:
    """Étiquette du tiroir que j'administre (cookie). Étiquette système : 403 ; hors de mes tiroirs : 404 ; vue
    combinée (?scope=) : lecture seule (403)."""
    await _write_scope_guard(db, user)
    f = await db.get(CmFlag, flag_id)
    if f is not None and f.created_by == "system":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Les étiquettes système ne se modifient pas.")
    tenant = await _tenant_of(db, user, f) if f is not None else None
    if tenant is None or not await fl.visible_to(db, tenant, f):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Étiquette introuvable")
    await fl.require_feature(db, tenant)
    cm_access.require(tenant, "admin")
    return f, tenant


@router.patch("/flags/{flag_id}")
async def update_flag(flag_id: int, body: FlagPatch, db: AsyncSession = Depends(get_db),
                      actor: tuple = Depends(get_cm_actor)):
    user, is_service = actor
    _cookie_only(is_service)
    f, tenant = await _flag_admin(db, user, flag_id)
    f = await fl.update_flag(db, tenant, f, body.model_dump(exclude_unset=True))
    return fl.flag_out(f, tenant)


@router.post("/flags/{flag_id}/{decision}")
async def decide_flag(flag_id: int, decision: Literal["approve", "reject"], db: AsyncSession = Depends(get_db),
                      actor: tuple = Depends(get_cm_actor)):
    user, is_service = actor
    _cookie_only(is_service)
    f, tenant = await _flag_admin(db, user, flag_id)
    f = await fl.decide(db, f, decision == "approve")
    return fl.flag_out(f, tenant)


# --------------------------------------------------------------------------
# Étiquettes d'un commentaire
# --------------------------------------------------------------------------

class FlagItem(BaseModel):
    key: str = Field(min_length=1, max_length=40)
    value: Optional[str] = Field(None, max_length=1000)          # coupée à 200 caractères
    confidence: Optional[float] = Field(None, ge=0, le=1)


class FlagsIn(BaseModel):
    flags: list[FlagItem] = Field(default_factory=list, max_length=30)
    none: bool = False
    replace: bool = False


class BatchItem(BaseModel):
    id: int
    flags: list[FlagItem] = Field(default_factory=list, max_length=30)
    none: bool = False


class BatchIn(BaseModel):
    items: list[BatchItem] = Field(min_length=1, max_length=200)


async def _write_scope_guard(db: AsyncSession, user) -> None:
    """Vue combinée (?scope=) : lecture seule, même si le commentaire désigne son tiroir."""
    if cm_access.SCOPE.get() is not None:
        cm_access.require(await _tenant(db, user, None), "edit")


async def _home(db: AsyncSession, c: CmComment):
    """Ligne qui décide du tiroir d'un commentaire : son compte (tiroir ACTUEL), sinon le commentaire (compte disparu).
    None : le commentaire est resté dans un autre tiroir que son compte (déplacé avant cm_flags.on_account_moved), ou
    son compte est déconnecté (commentaires masqués jusqu'à la reconnexion)."""
    acc = await inbox.account_of(db, c.platform, c.account_id)
    if acc is None:
        return c
    if acc.revoked_at is not None:
        return None
    return acc if fl.row_drawer(acc) == fl.row_drawer(c) else None


async def _comment(db: AsyncSession, user, comment_id: int) -> tuple[CmComment, Tenant]:
    """Commentaire visible, résolu dans le tiroir de son compte (pas besoin d'org_id) ; porte ; droit d'agir sur son
    compte."""
    await _write_scope_guard(db, user)
    c = await db.get(CmComment, comment_id)
    home = await _home(db, c) if c is not None else None
    tenant = await _tenant_of(db, user, home) if home is not None else None
    if tenant is None or not cm_access.account_allowed(tenant, c.platform, c.account_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Commentaire introuvable")
    await fl.require_feature(db, tenant)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, c.platform, c.account_id, "edit")
    return c, tenant


async def _out(db: AsyncSession, tenant: Tenant, c: CmComment) -> dict:
    await db.refresh(c)
    names = {(p, a.id): cm.account_name(p, a) for p, a in await cm.tenant_accounts(db, tenant)}
    return (await fl.with_flags(db, await _with_videos(db, [inbox.comment_out(c, names)])))[0]


_ERR_STATUS = {"own_comment": status.HTTP_409_CONFLICT, "unknown_flag": 422,
               "flag_locked": status.HTTP_409_CONFLICT, "flag_absent": status.HTTP_404_NOT_FOUND}


def _raise(e: fl.FlagError):
    raise fl.http_error(e, _ERR_STATUS.get(e.code, status.HTTP_400_BAD_REQUEST))


@router.post("/inbox/comments/flags/batch")
async def flags_batch(body: BatchIn, db: AsyncSession = Depends(get_db), actor: tuple = Depends(get_cm_actor)):
    """Étiquettes de plusieurs commentaires (routine) : chaque commentaire est résolu dans son tiroir et jugé à part.
    Rejouable sans effet de bord. Erreurs par commentaire : not_found, feature_off, forbidden, own_comment,
    unknown_flag:<clé>, rate_limited."""
    user, is_service = actor
    await _write_scope_guard(db, user)
    source, client = _source(is_service)
    tenants: dict = {}
    gates: dict = {}
    idents: dict = {}
    cats: dict = {}                       # catalogue par (tiroir, compte) : une lecture pour tout le lot
    out, done = [], []
    homes: dict = {}                      # (plateforme, compte, tiroir du commentaire) → _home
    for it in body.items:
        c = await db.get(CmComment, it.id)
        d = fl.row_drawer(c) if c is not None else None
        if c is not None and (c.platform, c.account_id, d) not in homes:
            homes[(c.platform, c.account_id, d)] = await _home(db, c)
        home = homes.get((c.platform, c.account_id, d)) if c is not None else None
        if home is not None and d not in tenants:
            tenants[d] = await _tenant_of(db, user, home)
        tenant = tenants.get(d) if home is not None else None
        if tenant is None or not cm_access.account_allowed(tenant, c.platform, c.account_id):
            out.append({"id": it.id, "ok": False, "error": "not_found"})
            continue
        if not await fl.drawer_open(db, d, gates):
            out.append({"id": it.id, "ok": False, "error": "feature_off"})
            continue
        if not (cm_access.LEVEL.get(tenant.cm_role, 0) >= 1 and cm_access.can_edit_account(tenant, c.platform, c.account_id)):
            out.append({"id": it.id, "ok": False, "error": "forbidden"})
            continue
        if d not in idents:
            idents[d] = await fl.own_identities(db, d)
        try:
            fl.check_own(c, idents[d])
            ck = (d, c.platform, c.account_id)
            if ck not in cats:
                cats[ck] = await fl.comment_catalog(db, c)
            cat = cats[ck]
            fl.resolve(cat, [x.key for x in it.flags])
            if not await batch_limiter.check(tenant.key):
                out.append({"id": it.id, "ok": False, "error": "rate_limited"})
                continue
            await fl.set_flags(db, c, [x.model_dump() for x in it.flags], source=source, client=client, user_id=user.id,
                               none=it.none, cat=cat, idents=idents[d])
        except fl.FlagError as e:
            out.append({"id": it.id, "ok": False, "error": f"{e.code}:{e.key}" if e.code == "unknown_flag" else e.code})
            continue
        out.append({"id": it.id, "ok": True})
        done.append(it.id)
    await db.commit()
    poses = await fl.comment_flags(db, done)
    for x in out:
        if x["ok"]:
            x["flags"] = [fl.applied_flag_out(cf, f) for cf, f in poses.get(x["id"], [])]
    return out


@router.post("/inbox/comments/{comment_id}/flags")
async def set_comment_flags(comment_id: int, body: FlagsIn, db: AsyncSession = Depends(get_db),
                            actor: tuple = Depends(get_cm_actor)):
    """Pose des étiquettes (none : « rien à signaler » ; replace, personne seulement : retire celles absentes de la
    liste). 422 unknown_flag, 409 own_comment."""
    user, is_service = actor
    if body.replace and is_service:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "« replace » est réservé aux personnes (pas au jeton de service).")
    c, tenant = await _comment(db, user, comment_id)
    source, client = _source(is_service)
    try:
        await fl.set_flags(db, c, [x.model_dump() for x in body.flags], source=source, client=client, user_id=user.id,
                           none=body.none, replace=body.replace)
    except fl.FlagError as e:
        _raise(e)                 # refusé avant toute écriture
    await db.commit()
    return await _out(db, tenant, c)


@router.delete("/inbox/comments/{comment_id}/flags/{key}")
async def remove_comment_flag(comment_id: int, key: str, db: AsyncSession = Depends(get_db),
                              actor: tuple = Depends(get_cm_actor)):
    """Personne : pierre tombale (une routine ne la reposera pas). Routine : seulement sa pose non confirmée."""
    user, is_service = actor
    c, tenant = await _comment(db, user, comment_id)
    try:
        await fl.remove_flag(db, c, key, source=_source(is_service)[0], user_id=user.id)
    except fl.FlagError as e:
        _raise(e)                 # refusé avant toute écriture
    await db.commit()
    return await _out(db, tenant, c)


@router.post("/inbox/comments/{comment_id}/flags/{key}/confirm")
async def confirm_comment_flag(comment_id: int, key: str, db: AsyncSession = Depends(get_db),
                               actor: tuple = Depends(get_cm_actor)):
    user, is_service = actor
    _cookie_only(is_service)
    c, tenant = await _comment(db, user, comment_id)
    try:
        await fl.confirm_flag(db, c, key, user_id=user.id)
    except fl.FlagError as e:
        _raise(e)                 # refusé avant toute écriture
    await db.commit()
    return await _out(db, tenant, c)


@router.get("/inbox/flags/summary")
async def flags_summary(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                        days: int = Query(30, ge=1, le=365), db: AsyncSession = Depends(get_db),
                        actor: tuple = Depends(get_cm_actor)):
    """Compteurs du périmètre (barre de comptes, `account`, `scope`) : unclassified (vue « Trier »), proposed,
    by_flag et top_values sur les `days` derniers jours."""
    user, _ = actor
    tenant = await _tenant(db, user, org_id)
    await fl.require_feature(db, tenant)
    accounts, _names = await tenant_index(db, tenant, group_id)
    return await fl.summary(db, tenant, accounts, days)

