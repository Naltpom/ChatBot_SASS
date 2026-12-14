"""Comptes connectés de cm : liste, réglages, synchronisation, audience et droits Instagram, effacement."""
from datetime import datetime, timedelta
from typing import Literal, Optional

from fastapi import Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import (
    IG_MODE_API,
    CmGroupAccount,
    InstagramAccount,
)
from src.models.user import User
from src.services import cm_access, cm_account_data, cm_clients, cm_debug, cm_features, cm_platform_access, platforms
from src.services import cm_service as cm
from src.services import instagram_service as ig
from src.services import tiktok_service as tt
from src.services import twitch_service as tw
from src.services.cm_account_stats import _latest_stats_bulk, _sort_rows
from src.services.cm_deps import ACCOUNT_SCOPE, cm_router, get_cm_user, in_group, only_account, tenant_index
from src.services.cm_tenant import Tenant
from src.services.cm_tenant import tenant as _tenant
from src.services.cm_tenant import tenant_of as _tenant_of
from src.services.platforms import PlatformName
from src.services.rate_limit import RateLimiter

router = cm_router()


sync_limiter = RateLimiter("rl:cmsync:", 6, 3600)
# Relecture complète (tous les Reels d'un coup) : une fois par heure et par compte, sinon par tournées.
full_sync_limiter = RateLimiter("rl:cmsyncfull:", 1, 3600)


async def _fill_tiktok_usernames(db: AsyncSession, accounts, limit: int = 5) -> None:
    """Pseudo TikTok (pour « tiktok:@pseudo ») : lu une fois auprès de TikTok, sans permission en plus."""
    # Propre à TikTok (pseudo absent de l'autorisation, lu par creator_info) : seul cas, gardé tel quel.
    todo = [a for p, a in accounts if p == "tiktok" and not a.username and not a.needs_reconnect][:limit]
    for a in todo:
        try:
            info = await tt.creator_info(await tt.valid_access_token(db, a))
            if info.get("creator_username"):
                a.username = info["creator_username"]
        except Exception:                       # jeton, réseau : on réessaiera plus tard
            continue
    if todo:
        await db.commit()


async def _annotate_accounts(db: AsyncSession, user: User, accounts, out: list) -> None:
    """Chaque compte porte son tiroir (org_id : null = le mien, -N = celui de la personne N), son propriétaire, ses
    groupes et le rôle de la personne qui demande."""
    owners: dict = {}
    keys = {(p, a.id) for p, a in accounts}
    groups: dict = {}
    if keys:
        for gid, p, aid in (await db.execute(select(CmGroupAccount.group_id, CmGroupAccount.platform,
                                                    CmGroupAccount.account_id))).all():
            if (p, aid) in keys:
                groups.setdefault((p, aid), []).append(gid)
    tenants: dict = {}
    for (p, a), v in zip(accounts, out):
        k = a.owner_user_id
        if k not in owners:
            u = await db.get(User, k) if k else None
            owners[k] = {"name": (u.name or u.email) if u else None, "you": k == user.id}
            tenants[k] = await _tenant_of(db, user, a)
        t = tenants[k]
        # can_manage : droits réservés au propriétaire du compte (déconnecter, changer de propriétaire, réglages).
        # can_reconnect : même règle que la route de reconnexion. OAuth (POST …/oauth/start, connect_group sans
        # groupe) : l'administrateur du tiroir du compte ; sans OAuth (podcast, …/reconnect) : son propriétaire.
        v.update({"org_id": cm_access.space_of(a, user.id), "owner": owners[k]["name"], "mine": owners[k]["you"],
                  "groups": sorted(g for g in groups.get((p, a.id), []) if t is not None and cm_access.group_allowed(t, g)),
                  "role": cm_access.role_for(t, p, a.id) if t is not None else "viewer",
                  "can_manage": t is not None and cm_access.owns_account(t, p, a, user),
                  "can_reconnect": t is not None and _can_reconnect(t, p, a, user)})


async def _annotate_can_post(db: AsyncSession, user: User, accounts, out: list) -> None:
    cache: dict = {}
    for (p, a), v in zip(accounts, out):
        ok = await cm_platform_access.allowed(db, user, p, cache) \
            and await cm_platform_access.owner_allowed(db, a.owner_user_id, p, cache)
        v.update({"can_post": ok, "blocked_reason": None if ok else cm_platform_access.PLATFORM_OFF})


async def _twitch_rows(db: AsyncSession, user: User) -> list[dict]:
    """Mes chaînes Twitch, aux clés des autres comptes : jamais de publication."""
    can_connect = await cm_platform_access.allowed(db, user, cm_features.TWITCH)
    owner = user.name or user.email
    out = []
    for acc in await tw.list_accounts(db, user.id):
        a = tw.account_out(acc)
        out.append({"platform": cm_features.TWITCH, "id": a["id"], "name": a["display_name"],
                    "slug": f"twitch:{a['login']}", "avatar_url": a["profile_image_url"],
                    "needs_reconnect": bool(acc.needs_reconnect),
                    "status": "expired" if acc.needs_reconnect else "connected", "disconnected_at": None,
                    "can_publish": False, "stats_available": False, "connected_at": cm.iso(acc.created_at),
                    "mode": "api", "username": a["login"], "broadcaster_type": a["broadcaster_type"], "stats": None,
                    "org_id": None, "owner": owner, "mine": True, "groups": [], "role": "admin", "can_manage": True,
                    "can_reconnect": can_connect, "can_post": False,
                    "blocked_reason": cm_platform_access.NO_PUBLISHING})
    return out


def _can_reconnect(tenant, platform: str, acc, user) -> bool:
    adapter = platforms.find(platform)
    if adapter is not None and not adapter.oauth_state_scope:
        return cm_access.owns_account(tenant, platform, acc, user)
    return getattr(tenant, "cm_role", "admin") == "admin"


@router.get("/accounts")
async def list_accounts(org_id: Optional[int] = Query(None), days: int = Query(7, ge=1, le=90),
                        group_id: Optional[int] = Query(None), q: Optional[str] = Query(None, max_length=100),
                        sort: Optional[Literal["name", "followers", "views", "connected", "platform"]] = None,
                        order: Literal["asc", "desc"] = "asc", disconnected: bool = Query(False),
                        twitch: bool = Query(False),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Comptes du périmètre. `q` : nom ou pseudo ; `sort` : nom, abonnés, vues, date de connexion.
    `disconnected=1` (clients à jour) : aussi les comptes déconnectés gardés (`status: "disconnected"`), à la fin.
    `can_post` : réseau ouvert pour la personne qui demande et pour le propriétaire du compte, sinon `blocked_reason:
    "platform_off"` (le compte reste listé, ses statistiques lisibles ; `can_publish` dit l'état de la connexion).
    `twitch=1` (mon tiroir, sans groupe ni `?account=`) : aussi mes chaînes Twitch (`platform: "twitch"`, `can_post`
    faux, `blocked_reason: "no_publishing"`), qui n'entrent ni dans le planning, ni dans les groupes, ni dans les
    cibles."""
    tenant = await _tenant(db, user, org_id)
    accounts = await _scoped(db, tenant, group_id)
    await _fill_tiktok_usernames(db, accounts)
    stats = await _latest_stats_bulk(db, accounts, days)
    out = [cm.account_view(p, a, *stats.get((p, a.id), (None, None))) for p, a in accounts]
    if disconnected:
        gone = cm_clients.accounts(await cm_account_data.disconnected_accounts(db, tenant))
        if group_id is not None:
            gone = await in_group(db, tenant, group_id, gone)
        gone = only_account(gone)
        accounts = accounts + gone
        out += [cm.account_view(p, a) for p, a in gone]
    await _annotate_accounts(db, user, accounts, out)
    await _annotate_can_post(db, user, accounts, out)
    if twitch and group_id is None and ACCOUNT_SCOPE.get() is None and tenant.org_id is None \
            and tenant.owner_user_id == user.id:
        out += await _twitch_rows(db, user)
    needle = (q or "").strip().lower().lstrip("@")
    if needle:
        out = [v for v in out if needle in " ".join(str(v.get(f) or "") for f in ("name", "handle", "username")).lower()]
    if sort:
        value = {"name": lambda v: (v.get("name") or "").lower().lstrip("@"),
                 "followers": lambda v: (v.get("stats") or {}).get("followers"),
                 "views": lambda v: (v.get("stats") or {}).get("views"),
                 "connected": lambda v: v.get("connected_at"),
                 "platform": lambda v: v["platform"]}[sort]
        out = _sort_rows(out, sort, order, value)
    if disconnected:
        out = [v for v in out if v["status"] != "disconnected"] + [v for v in out if v["status"] == "disconnected"]
    return out


class AccountSettingsIn(BaseModel):
    public_domain_only: Optional[bool] = None


@router.patch("/accounts/youtube/{account_id}")
async def update_youtube_account(account_id: int, body: AccountSettingsIn, org_id: Optional[int] = Query(None),
                                 db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Réglages d'une chaîne YouTube dans cm : « domaine public seulement » (refuse les œuvres protégées)."""
    tenant = await _tenant(db, user, org_id)
    acc = await cm.get_account(db, tenant, "youtube", account_id)
    cm_access.require_owner(tenant, "youtube", acc, user)
    if body.public_domain_only is not None:
        acc.public_domain_only = body.public_domain_only
    await db.commit()
    return cm.account_view("youtube", acc)


@router.post("/accounts/{platform}/{account_id}/sync")
async def sync_account(platform: PlatformName, account_id: int,
                       org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    acc = await cm.get_account(db, tenant, platform, account_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, platform, acc.id, "edit")
    if not await sync_limiter.check(f"{platform}:{acc.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Chiffres déjà actualisés récemment : réessayez plus tard.")
    full = platforms.get(platform).supports_full_sync and await full_sync_limiter.check(f"{platform}:{acc.id}")
    stat = await cm.sync_account(db, platform, acc, full=full)
    return cm.account_view(platform, acc, stat)


# Bilans des routines (docs/CM_ROUTINES.md §11) : audience et droits musicaux d'un compte Instagram, lus par cm avec
# son propre jeton (claude-cloud n'a plus de jeton Instagram direct). Lecture seule, rôle « Lecture seule » suffisant
# (comme GET /videos) ; compte hors du périmètre : 404. Réponses gardées en mémoire (une par processus) pour ne pas
# rappeler Instagram à chaque passage d'une routine.
_IG_AUDIENCE_CACHE: dict[int, tuple[datetime, dict]] = {}
_IG_AUDIENCE_TTL = timedelta(hours=24)
_IG_AUDIENCE_REFRESH_MIN = timedelta(minutes=15)
_IG_COPYRIGHT_CACHE: dict[tuple, tuple[datetime, dict]] = {}
_IG_COPYRIGHT_TTL = timedelta(minutes=10)
# Lectures chez Instagram (réponses pas gardées) par compte : au plus _IG_COPYRIGHT_READS par _IG_COPYRIGHT_WINDOW,
# quels que soient days et media_id (le quota Graph du compte sert aussi aux publications, réponses et messages).
_IG_COPYRIGHT_READS = 6
_IG_COPYRIGHT_WINDOW = timedelta(minutes=10)
_IG_COPYRIGHT_HITS: dict[int, list[datetime]] = {}
# Champ copyright_check_information refusé pour la liste ET pour chaque vidéo d'un compte : plus redemandé pour ce
# compte pendant 24 h (liste lue sans le champ seulement, aucune lecture une à une).
_IG_COPYRIGHT_FIELD_OFF: dict[int, datetime] = {}
_IG_COPYRIGHT_FIELD_OFF_FOR = timedelta(hours=24)


async def _visible_ig_account(db: AsyncSession, user: User, org_id: Optional[int], account_id: int) -> InstagramAccount:
    tenant = await _tenant(db, user, org_id)
    accounts, _ = await tenant_index(db, tenant)
    acc = next((a for p, a in accounts if p == "instagram" and a.id == account_id), None)
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte Instagram introuvable.")
    return acc


async def _ig_read_error(db: AsyncSession, acc: InstagramAccount, e: "ig.InstagramError") -> Optional[HTTPException]:
    """Jeton refusé -> 409 reconnect_required ; trop de requêtes / panne -> 502 platform_error ; le reste (chiffre
    refusé pour ce compte) -> None : réponse `available: false`."""
    adapter = platforms.get("instagram")
    if e.code == "invalid_token":
        return await adapter.routine_error(db, acc, e, "comments_ig")
    if e.code == "rate_limited" or e.transient:
        return HTTPException(status.HTTP_502_BAD_GATEWAY, {"code": "platform_error", "message": e.describe()})
    return None


def _cache_put(cache: dict, key, value, cap: int = 500) -> None:
    cache[key] = (utcnow(), value)
    if len(cache) > cap:
        cache.pop(next(iter(cache)))


@router.get("/accounts/instagram/{account_id}/audience")
async def instagram_audience(account_id: int, org_id: Optional[int] = Query(None), refresh: bool = False,
                             db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Abonnés en ligne par heure (Instagram `online_followers`, période « lifetime ») : `hours` = {"0".."23": n}
    du dernier jour rendu, heures dans le fuseau `timezone` (America/Los_Angeles, celui d'Instagram) ; `days` = tous
    les jours rendus. Gardé 24 h (`refresh=1` : relu, pas plus d'une fois par 15 min). `available: false` + `reason` :
    `routine` (compte sans jeton), `scope` (permission des statistiques pas donnée : reconnecter), `no_data` (rien
    rendu : moins de 100 abonnés, ou compte trop récent), `unavailable` (+ `message` : refusé par Instagram)."""
    acc = await _visible_ig_account(db, user, org_id, account_id)
    if acc.mode != IG_MODE_API:
        return {"available": False, "reason": "routine", "account_id": acc.id}
    if not ig.has_scope(acc, ig.SCOPE_INSIGHTS):
        return {"available": False, "reason": "scope", "account_id": acc.id}
    now = utcnow()
    hit = _IG_AUDIENCE_CACHE.get(acc.id)
    if hit and now - hit[0] < (_IG_AUDIENCE_REFRESH_MIN if refresh else _IG_AUDIENCE_TTL):
        return hit[1]
    token = await platforms.get("instagram").routine_token(db, acc)
    try:
        data = await ig.online_followers(token, str(acc.ig_user_id))
    except ig.InstagramError as e:
        err = await _ig_read_error(db, acc, e)
        if err is not None:
            raise err
        out = {"available": False, "reason": "unavailable", "message": e.describe(), "account_id": acc.id,
               "updated_at": cm.iso(now)}
        _cache_put(_IG_AUDIENCE_CACHE, acc.id, out)
        return out
    if not data["hours"]:
        out = {"available": False, "reason": "no_data", "account_id": acc.id, "updated_at": cm.iso(now)}
    else:
        out = {"available": True, "account_id": acc.id, "metric": "online_followers",
               "timezone": ig.ONLINE_FOLLOWERS_TZ, "hours": data["hours"], "end_time": data["end_time"],
               "days": data["days"], "updated_at": cm.iso(now)}
    _cache_put(_IG_AUDIENCE_CACHE, acc.id, out)
    return out


@router.get("/accounts/instagram/{account_id}/copyright")
async def instagram_copyright(account_id: int, org_id: Optional[int] = Query(None),
                              days: int = Query(7, ge=1, le=30),
                              media_id: Optional[str] = Query(None, pattern=r"^[0-9]{1,40}$"),
                              db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Contrôle des droits musicaux fait par Instagram (champ `copyright_check_information` de chaque vidéo) : vidéos
    publiées ces `days` derniers jours (100 au plus), ou la seule vidéo `media_id` du compte. Par vidéo : `check_status`
    (statut du contrôle chez Instagram, null si le champ n'est pas rendu : `field_present: false`, pas une alerte),
    `matches_found`, `matches` [{title, author, actions}], `titles`, `actions` (MUTE, BLOCK…), `muted` (son coupé par
    un ayant droit), `blocked` (vidéo bloquée), `field_refused` (champ refusé par Instagram pour cette vidéo : inconnu,
    pas « propre »). `field_refused: true` au niveau de la réponse : Instagram a refusé le champ (liste relue sans lui,
    vidéos relues une à une ; refusé partout : plus redemandé pendant 24 h pour ce compte, `field_off_until`).
    `truncated: true` : plus de 100 vidéos dans la fenêtre, les plus récentes seulement. Archiver une vidéo reste
    impossible par l'API. Gardé 10 min ; au plus 6 lectures chez Instagram par compte et par 10 min (sinon 429
    too_many_requests + Retry-After). `available: false` + `reason: "routine"` pour un compte sans jeton ;
    409 reconnect_required ; 403 permission_pending (permission absente) ; 404 media_not_found (vidéo introuvable) ;
    502 platform_error (trop de requêtes, panne : rien n'est présenté comme « sans le champ »)."""
    acc = await _visible_ig_account(db, user, org_id, account_id)
    if acc.mode != IG_MODE_API:
        return {"available": False, "reason": "routine", "account_id": acc.id, "items": []}
    key = (acc.id, days, media_id)
    now = utcnow()
    hit = _IG_COPYRIGHT_CACHE.get(key)
    if hit and now - hit[0] < _IG_COPYRIGHT_TTL:
        return hit[1]
    recent = [t for t in _IG_COPYRIGHT_HITS.get(acc.id, []) if now - t < _IG_COPYRIGHT_WINDOW]
    if len(recent) >= _IG_COPYRIGHT_READS:
        wait = max(1, int((_IG_COPYRIGHT_WINDOW - (now - recent[0])).total_seconds()) + 1)
        _IG_COPYRIGHT_HITS[acc.id] = recent
        msg = "Trop de contrôles des droits pour ce compte : réessayez dans quelques minutes."
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            {"code": "too_many_requests", "retry_after": wait, "message": msg},
                            headers={"Retry-After": str(wait)})
    _IG_COPYRIGHT_HITS[acc.id] = recent + [now]
    if len(_IG_COPYRIGHT_HITS) > 500:
        _IG_COPYRIGHT_HITS.pop(next(iter(_IG_COPYRIGHT_HITS)))
    off_until = _IG_COPYRIGHT_FIELD_OFF.get(acc.id)
    field_off = off_until is not None and off_until > now
    token = await platforms.get("instagram").routine_token(db, acc)
    refused, truncated = False, False
    try:
        if media_id:
            raw = [await ig.copyright_media(token, media_id)]
            refused = bool(raw[0].get("_field_refused"))
        else:
            got = await ig.copyright_recent(token, str(acc.ig_user_id), now - timedelta(days=days), field_off=field_off)
            raw, refused, truncated = got["media"], got["field_refused"], got["truncated"]
            if got["field_refused_everywhere"] and not field_off:
                _IG_COPYRIGHT_FIELD_OFF[acc.id] = now + _IG_COPYRIGHT_FIELD_OFF_FOR
    except ig.InstagramError as e:
        err = await _ig_read_error(db, acc, e)
        if err is not None:
            raise err
        if e.code == "scope_missing":
            raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "permission_pending", "message": e.describe()})
        if media_id and e.code in ("no_access", "ig_100"):
            raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "media_not_found", "message": e.describe()})
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, {"code": "platform_error", "message": e.describe()})
    out = {"available": True, "account_id": acc.id, "days": None if media_id else days, "field_refused": refused,
           "truncated": truncated,
           "items": [ig.copyright_view(m) for m in raw if isinstance(m, dict) and m.get("id")],
           "checked_at": cm.iso(now)}
    if field_off:
        out["field_off_until"] = cm.iso(off_until)
    _cache_put(_IG_COPYRIGHT_CACHE, key, out)
    return out


# Supprimer les données d'un compte déconnecté (services/cm_account_data.py) : aperçu, code, suppression.

class EraseIn(BaseModel):
    posts: Literal["future", "all"] = "future"
    drive: bool = False                     # fichiers rangés par Chapote dans le Drive : à la corbeille
    ticket: Optional[str] = Field(default=None, max_length=2000)
    code: Optional[str] = Field(default=None, max_length=12)


async def _erasable(db: AsyncSession, user: User, platform: str, account_id: int, org_id: Optional[int]):
    tenant = await _tenant(db, user, org_id)
    acc = await cm_account_data.get_disconnected(db, tenant, platform, account_id)
    cm_access.require_owner(tenant, platform, acc, user)
    if acc.revoked_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Déconnectez d'abord ce compte.")
    return acc


@router.get("/accounts/{platform}/{account_id}/erase")
async def erase_preview(platform: PlatformName, account_id: int,
                        posts: Literal["future", "all"] = "future", org_id: Optional[int] = Query(None),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Ce que « Supprimer les données » ferait (rien n'est supprimé ici) : publications, groupes, fichiers du Drive."""
    acc = await _erasable(db, user, platform, account_id, org_id)
    return await cm_account_data.preview(db, platform, acc, posts)


@router.post("/accounts/{platform}/{account_id}/erase/code")
async def erase_code(platform: PlatformName, account_id: int,
                     org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    """Code à 6 chiffres par e-mail, exigé pour toute suppression des données (action irréversible)."""
    acc = await _erasable(db, user, platform, account_id, org_id)
    return await cm_account_data.send_code(db, user, platform, acc)


@router.post("/accounts/{platform}/{account_id}/erase")
async def erase_account(platform: PlatformName, account_id: int, body: EraseIn,
                        org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    acc = await _erasable(db, user, platform, account_id, org_id)
    # Action irréversible : toujours confirmée par un code reçu par e-mail (propriétaire du compte seulement).
    await cm_account_data.check_code(user, platform, acc, body.ticket, body.code)
    await cm_debug.record("account.erase", user_id=user.id, platform=platform, account_id=acc.id,
                          org=acc.organization_id, posts=body.posts, drive=body.drive)
    return await cm_account_data.erase(db, platform, acc, body.posts, body.drive, by_user_id=user.id)


async def _scoped(db: AsyncSession, tenant: Tenant, group_id: Optional[int]):
    """Comptes actifs du tenant, restreints au groupe s'il est donné."""
    accounts = cm_clients.accounts(await cm.tenant_accounts(db, tenant))
    return only_account(accounts if group_id is None else await in_group(db, tenant, group_id, accounts))
