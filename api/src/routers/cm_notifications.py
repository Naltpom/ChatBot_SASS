"""cm.chapote.fr : cloche du site (centre de notifications), notifications du navigateur (Web Push) et réglages
des notifications d'une personne (les mêmes sur tous ses appareils, services/cm_notif_prefs.py).

- `GET /api/cm/notifications` : les 50 dernières notifications (`muted` : type coupé partout pour ce compte ;
  `state` : `open` | `resolved` | `expired`, `closed_at`) et le nombre de non lues ouvertes que la personne veut
  voir (pastille) ; sans celles d'une plateforme que le client ne sait pas afficher (services/cm_clients.py), ni dans
  la liste ni dans la pastille. Relue par la cloche : note la langue du client et, depuis le site, l'activité récente
  (pas de téléphone pendant qu'on est sur le site).
- `POST /api/cm/notifications/read {ids?}` : marque lues celles-ci (ou toutes, sans `ids`).
- `GET /api/cm/notifications/settings[?endpoint=]` : tout ce que la page Notifications affiche (voir `_settings`).
  `endpoint` (abonnement Web Push de ce navigateur) ou l'en-tête `X-Chapote-Device` (`device_id` rendu par
  GET /api/cm/mobile/push, jamais le jeton de l'app) : marque « Cet appareil » dans la liste.
- `PATCH /api/cm/notifications/settings[?endpoint=]` : change les réglages (voir `SettingsIn`) ; rend la même
  chose que GET.
- `GET /api/cm/web-push/key` : clé publique VAPID (null = Web Push désactivé sur le serveur).
- `PUT /api/cm/web-push {subscription, prefs?, locale?}` : enregistre ce navigateur (ou le met à jour). `prefs` :
  ancien réglage par navigateur (anciennes pages encore ouvertes), traduit en réglages de la personne (canal
  navigateur). Rend `{enabled, prefs, id, receive}` (`receive` : « Recevoir ici »).
- `DELETE /api/cm/web-push?endpoint=` : ce navigateur ne reçoit plus rien (aussi à la déconnexion du site).
Les notifications sont écrites par services/cm_push.py (même texte que sur le téléphone).
"""
import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.cm_launch import gate as cm_launch_gate
from src.core.database import get_db
from src.core.time import utcnow
from src.i18n import lang_of
from src.models.cm import CmProfile
from src.models.cm_mobile import CmMobileDevice
from src.models.cm_notifications import CmNotification, CmWebPushSubscription
from src.models.user import User
from src.routers.cm import capture_clients, get_cm_user
from src.services import cm_notif_catalog as catalog
from src.services import auth_sessions, cm_clients, cm_notif_prefs, platforms, web_push
from src.services.cm_notif_prefs import PersonPrefs, PrefsError
from src.services.rate_limit import RateLimiter
from src.services import cm_access, cm_features, memberships

router = APIRouter(prefix="/api/cm", tags=["cm-notifications"],
                   dependencies=[Depends(cm_launch_gate), Depends(capture_clients)])

LIMIT = 50
# Pastille calculée sur les non lues (30 jours au plus) : au-delà de ce nombre, le compte reste approché.
MAX_UNREAD_SCAN = 5000
KEY_RE = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")
sub_limiter = RateLimiter("rl:cmwebpush:", 60, 3600)


def _iso(dt) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


def _type_of(n_kind: str, data: Optional[dict]) -> Optional[str]:
    """Type du catalogue d'une ligne de la cloche (`data.pref`, sinon d'après `kind` pour les anciennes lignes)."""
    pref = (data or {}).get("pref")
    return pref if pref in catalog.TYPES else catalog.BELL_KINDS.get(n_kind)


def _wanted(prefs: PersonPrefs, kind: str, data: Optional[dict]) -> bool:
    data = data or {}
    key = _type_of(kind, data)
    if key is None:
        return True
    acc = data.get("account_id")
    return prefs.wanted(key, data.get("platform"), int(acc) if isinstance(acc, int) else None)


def _shown() -> tuple:
    """Conditions SQL : notifications d'une plateforme que le client sait afficher (sans plateforme : toujours)."""
    hidden = cm_clients.hidden()
    if not hidden:
        return ()
    platform = CmNotification.data["platform"].as_string()
    return (platform.is_(None) | platform.not_in(hidden),)


def _out(n: CmNotification, prefs: PersonPrefs) -> dict:
    return {"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "data": n.data or {},
            "read": n.read_at is not None, "created_at": _iso(n.created_at), "muted": not _wanted(prefs, n.kind, n.data),
            "state": n.closed_state if n.closed_at is not None else "open", "closed_at": _iso(n.closed_at)}


@router.get("/notifications")
async def list_notifications(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    await cm_notif_prefs.note_client(db, user.id, request.headers)
    prefs = await cm_notif_prefs.prefs_of(db, user.id)
    rows = (await db.execute(select(CmNotification).where(CmNotification.user_id == user.id, *_shown())
                             .order_by(CmNotification.created_at.desc(), CmNotification.id.desc()).limit(LIMIT))).scalars().all()
    return {"items": [_out(n, prefs) for n in rows], "unread": await _unread(db, user, prefs)}


class ReadIn(BaseModel):
    ids: Optional[list[int]] = Field(None, max_length=200)


@router.post("/notifications/read")
async def read_notifications(body: Optional[ReadIn] = None, db: AsyncSession = Depends(get_db),
                             user: User = Depends(get_cm_user)):
    q = update(CmNotification).where(CmNotification.user_id == user.id, CmNotification.read_at.is_(None))
    prefs = await cm_notif_prefs.prefs_of(db, user.id)
    if body is not None and body.ids is not None:
        if not body.ids:
            return {"ok": True, "unread": await _unread(db, user, prefs)}
        q = q.where(CmNotification.id.in_(body.ids))
    await db.execute(q.values(read_at=utcnow()))
    await db.commit()
    return {"ok": True, "unread": await _unread(db, user, prefs)}


async def _unread(db: AsyncSession, user: User, prefs: PersonPrefs) -> int:
    """Non lues ouvertes que la personne veut voir : ce qu'elle a coupé partout et ce qui est fermé restent dans
    la liste, hors pastille."""
    unread = (CmNotification.user_id == user.id, CmNotification.read_at.is_(None), CmNotification.closed_at.is_(None),
              *_shown())
    if not prefs.mutes_anything():
        return (await db.execute(select(func.count()).select_from(CmNotification).where(*unread))).scalar_one()
    rows = (await db.execute(select(CmNotification.kind, CmNotification.data).where(*unread)
                             .order_by(CmNotification.id.desc()).limit(MAX_UNREAD_SCAN))).all()
    return sum(1 for kind, data in rows if _wanted(prefs, kind, data))


# --------------------------------------------------------------------------
# Réglages des notifications (page Notifications du site et de l'app)
# --------------------------------------------------------------------------

BROWSERS = (("Edg/", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung Internet"), ("Firefox/", "Firefox"),
            ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari"))
SYSTEMS = (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("CrOS", "ChromeOS"),
           ("Mac OS X", "macOS"), ("Macintosh", "macOS"), ("Linux", "Linux"))


def browser_label(user_agent: Optional[str]) -> str:
    """« Chrome · Windows » d'après l'agent du navigateur (« Navigateur » s'il est inconnu)."""
    ua = user_agent or ""
    name = next((label for token, label in BROWSERS if token in ua), None)
    system = next((label for token, label in SYSTEMS if token in ua), None)
    return " · ".join(x for x in (name, system) if x) or "Navigateur"


async def _accounts(db: AsyncSession, user: User) -> list:
    """Comptes que la personne voit (tous ses espaces), sur les plateformes que le client sait afficher :
    [(plateforme, compte)]."""
    from src.services import cm_access, memberships
    scope = await cm_access.resolve_scope(db, user, "all")
    out = []
    for adapter in platforms.ALL:
        platform, model = adapter.name, adapter.model
        ids = [a for p, a in scope.allowed if p == platform]
        if ids and cm_clients.shows(platform):
            out += [(platform, a) for a in (await db.execute(select(model).where(
                model.id.in_(ids), model.revoked_at.is_(None)).order_by(model.id))).scalars()]
    return out


async def _settings(db: AsyncSession, user: User, request: Request, endpoint: Optional[str]) -> dict:
    """Réglages pour la page Notifications :
    - `types` : les types que la personne peut recevoir avec ses comptes (catalogue, dans sa langue), chacun avec
      `channels` {phone, web[, email]} → {on, locked} (email seulement quand il est proposé) ;
    - `categories` : ordre et libellés des rubriques ;
    - `accounts` : ses comptes, avec leur exception (`mode`, `off`) et les types que chacun peut produire ;
    - `devices` : `phones` (app) et `browsers` (Web Push), « Recevoir ici » (`enabled`) et `current` ;
    - `email` : son adresse ; `language` : réglage du profil et langue effective des notifications ;
    - `web_push` : notifications du navigateur activées sur le serveur."""
    from src.services import cm_service as cm
    lang = "en" if lang_of(request.headers) == "en" else None
    levels = await catalog.levels(db)
    profile = await db.get(CmProfile, user.id)
    person = cm_notif_prefs.person_of(profile, levels)
    prefs = person.prefs
    accounts, present = [], set()
    for platform, acc in await _accounts(db, user):
        ig_mode = platforms.get(platform).notif_mode(acc)      # Instagram : mode du compte ; les autres : None
        present.add((platform, ig_mode))
        exc = prefs.account_mode(platform, acc.id)
        accounts.append({"key": f"{platform}:{acc.id}", "platform": platform, "id": acc.id,
                         "name": cm.account_name(platform, acc), "avatar_url": cm.account_avatar(platform, acc),
                         "org_id": cm_access.space_of(acc, user.id), "needs_reconnect": bool(acc.needs_reconnect),
                         "mode": exc["mode"], "off": exc["off"],
                         "types": cm_notif_prefs.account_types(platform, ig_mode)})
    types, features = [], {}
    for entry in catalog.catalog_out(lang, levels):
        t = catalog.TYPES[entry["key"]]
        if t.platforms is not None and not any(t.applies(p, m) for p, m in present):
            continue
        if t.staff_only and not memberships.is_admin(user, "cm"):
            continue
        if t.feature and not await cm_features.has(db, user, t.feature, features):
            continue
        entry["channels"] = {c: {"on": prefs.channel_on(t.key, c), "locked": c in t.always}
                             for c in catalog.CHANNELS if c != "email" or entry["email_offered"]}
        types.append(entry)
    device = (request.headers.get("x-chapote-device") or "").strip()
    device_id = int(device) if device.isdigit() and len(device) <= 10 else None
    phones = (await db.execute(select(CmMobileDevice).where(
        CmMobileDevice.user_id == user.id, CmMobileDevice.revoked_at.is_(None))
        .order_by(CmMobileDevice.last_used_at.desc().nullslast(), CmMobileDevice.id.desc()))).scalars().all()
    browsers = (await db.execute(select(CmWebPushSubscription).where(CmWebPushSubscription.user_id == user.id)
                                 .order_by(CmWebPushSubscription.id))).scalars().all()
    shown = {e["category"] for e in types}
    reserved = catalog.reserved_categories()
    return {
        "types": types,
        "categories": [{"key": k, "label": v[1] if lang == "en" else v[0]} for k, v in catalog.CATEGORY_LABEL.items()
                       if k not in reserved or k in shown],
        "accounts": accounts,
        "devices": {
            "phones": [{"id": d.id, "name": d.name, "platform": d.platform, "enabled": d.enabled,
                        "push": bool(d.push_token), "last_used_at": _iso(d.last_used_at),
                        "current": d.id == device_id} for d in phones],
            "browsers": [{"id": s.id, "label": browser_label(s.user_agent), "enabled": s.enabled,
                          "created_at": _iso(s.created_at), "last_used_at": _iso(s.last_used_at),
                          "current": bool(endpoint) and s.endpoint == endpoint} for s in browsers],
        },
        "email": user.email,
        "language": {"setting": (profile.language if profile else None) or "system",
                     "effective": "en" if person.lang() == "en" else "fr"},
        "web_push": web_push.enabled(),
    }


@router.get("/notifications/settings")
async def get_settings(request: Request, endpoint: Optional[str] = Query(None, max_length=1000),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    return await _settings(db, user, request, endpoint)


class ChannelsIn(BaseModel):
    phone: Optional[bool] = None
    web: Optional[bool] = None
    email: Optional[bool] = None


class AccountIn(BaseModel):
    mode: Literal["default", "important", "none", "custom"]
    off: list[str] = Field(default_factory=list, max_length=20)


class DeviceIn(BaseModel):
    kind: Literal["phone", "browser"]
    id: int
    enabled: bool


class SettingsIn(BaseModel):
    """Seulement ce qui change :
    - `prefs` : {type: {phone?, web?, email?}} (réglage général, pour tous les appareils) ;
    - `accounts` : {"instagram:9": {mode, off} | null} (null ou mode « default » : comme le réglage général) ;
    - `devices` : [{kind: phone|browser, id, enabled}] (« Recevoir ici »)."""
    prefs: Optional[dict[str, ChannelsIn]] = Field(None, max_length=50)
    accounts: Optional[dict[str, Optional[AccountIn]]] = Field(None, max_length=500)
    devices: Optional[list[DeviceIn]] = Field(None, max_length=200)


@router.patch("/notifications/settings")
async def patch_settings(body: SettingsIn, request: Request, endpoint: Optional[str] = Query(None, max_length=1000),
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    prefs = await cm_notif_prefs.prefs_of(db, user.id)
    try:
        for key, chans in (body.prefs or {}).items():
            for channel, on in chans.model_dump(exclude_none=True).items():
                prefs.set_channel(key, channel, on)
        if body.accounts:
            visible = {f"{p}:{a.id}" for p, a in await _accounts(db, user)}
            for acc, exc in body.accounts.items():
                if exc is None or exc.mode == "default":
                    prefs.set_account(acc, "default")
                elif acc not in visible:
                    raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable.")
                else:
                    prefs.set_account(acc, exc.mode, exc.off)
    except PrefsError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    for d in body.devices or []:
        model = CmMobileDevice if d.kind == "phone" else CmWebPushSubscription
        row = await db.get(model, d.id)
        if row is None or row.user_id != user.id or getattr(row, "revoked_at", None) is not None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Appareil introuvable.")
        row.enabled = d.enabled
    if body.prefs or body.accounts:
        await cm_notif_prefs.save_prefs(db, user.id, prefs)
    await db.commit()
    return await _settings(db, user, request, endpoint)


# --------------------------------------------------------------------------
# Notifications du navigateur (Web Push)
# --------------------------------------------------------------------------

@router.get("/web-push/key")
async def web_push_key(user: User = Depends(get_cm_user)):
    return {"key": web_push.public_key()}


class SubKeys(BaseModel):
    p256dh: str = Field(..., min_length=20, max_length=200)
    auth: str = Field(..., min_length=8, max_length=100)


class SubIn(BaseModel):
    endpoint: str = Field(..., max_length=1000)
    keys: SubKeys


class WebPushIn(BaseModel):
    subscription: SubIn
    prefs: Optional[dict[str, bool]] = None
    locale: Optional[str] = Field(None, max_length=10)


@router.put("/web-push")
async def put_web_push(body: WebPushIn, request: Request, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    if not web_push.enabled():
        raise HTTPException(status.HTTP_409_CONFLICT, "Les notifications du navigateur ne sont pas activées sur Chapote.")
    sub = body.subscription
    if not web_push.endpoint_ok(sub.endpoint) or not KEY_RE.match(sub.keys.p256dh) or not KEY_RE.match(sub.keys.auth):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Abonnement du navigateur invalide.")
    if not await sub_limiter.check(str(user.id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop d’essais : réessayez dans une heure.")
    row = (await db.execute(select(CmWebPushSubscription).where(
        CmWebPushSubscription.endpoint == sub.endpoint))).scalar_one_or_none()
    agent = " ".join((request.headers.get("user-agent") or "").split())[:120] or None
    if row is None:
        row = CmWebPushSubscription(endpoint=sub.endpoint, user_id=user.id, created_at=utcnow(), enabled=True)
        db.add(row)
    elif row.user_id != user.id:
        # Même navigateur, autre compte : l'abonnement passe au compte connecté et reçoit ici.
        row.user_id, row.enabled = user.id, True
    row.p256dh, row.auth, row.user_agent, row.last_used_at = sub.keys.p256dh, sub.keys.auth, agent, utcnow()
    # Session de ce navigateur : la déconnecter (Sécurité, « tous les autres », mot de passe) supprime l'abonnement.
    sess = await auth_sessions.current_session(db, request, user.id)
    row.session_id = sess.id if sess is not None else None
    row.locale = cm_notif_prefs.locale_of(body.locale) or cm_notif_prefs.client_locale(request.headers) or row.locale
    prefs = await cm_notif_prefs.prefs_of(db, user.id)
    if body.prefs is not None:
        prefs.apply_legacy("web", body.prefs)
        await cm_notif_prefs.save_prefs(db, user.id, prefs)
    await db.commit()
    return {"enabled": True, "prefs": prefs.legacy_view("web"), "id": row.id, "receive": row.enabled}


@router.delete("/web-push")
async def delete_web_push(endpoint: str = Query(..., max_length=1000), db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_cm_user)):
    await db.execute(delete(CmWebPushSubscription).where(
        CmWebPushSubscription.endpoint == endpoint, CmWebPushSubscription.user_id == user.id))
    await db.commit()
    return {"enabled": False}
