"""Sessions de connexion révocables et glissantes + appareils de confiance (« C'est mon appareil »).

Commun à tous les services qui partagent l'authentification (api/src/routers/auth.py) : chapote.fr,
cm.chapote.fr, music…

Session (table `user_sessions`, modèle src/models/auth_session.py)
- Chaque connexion réussie crée une ligne ; le JWT du cookie `chapote_session` porte son `sid`.
- Glissante : le JWT vaut 30 jours ; s'il a plus d'un jour, la requête suivante en reçoit un neuf (même `sid`,
  cookie reposé par le middleware `renew_session_cookie` de core/security.py). Plafond absolu : 90 jours après
  l'ouverture, quoi qu'il arrive.
- Révocable : déconnexion, « Déconnecter cet appareil », « Se déconnecter de tous les autres », changement ou
  réinitialisation du mot de passe. `get_current_user` refuse une session révoquée ou expirée.
- Coût : la vérification passe par un petit cache en mémoire (30 s par `sid`). Une révocation faite par un AUTRE
  processus (autre worker uvicorn) prend donc effet en 30 s au plus ; dans le même processus, tout de suite (le
  cache est vidé à la révocation). `last_seen_at` n'est réécrit qu'une fois toutes les 10 minutes.
- Jetons sans `sid` (émis avant cette version, ou par l'app mobile) : toujours acceptés jusqu'à leur expiration
  naturelle (24 h au plus pour le site, 1 h pour l'app) : aucune déconnexion en masse au déploiement. Les jetons
  de l'app portent l'identifiant de l'appareil (`did`) : déconnecter le téléphone les refuse aussitôt.

Appareil de confiance (table `trusted_devices`)
- Après une double authentification réussie sur cm.chapote.fr avec `remember_device`, le navigateur reçoit un
  cookie `chapote_trusted` (httpOnly, Secure en production, SameSite=Lax, limité à l'hôte et au chemin
  /api/auth, 14 jours). Seule l'empreinte SHA-256 du jeton est en base. Plusieurs comptes sur le même navigateur :
  le cookie garde un jeton par compte (5 au plus).
- Connexion suivante (mot de passe, Google) du même compte avec ce cookie : pas de second facteur demandé, session
  `mfa=False, trusted=True`. Les espaces réservés au superadmin (administration, emails.chapote.fr) exigent une
  session `mfa` : la confiance n'y suffit pas (re-vérification par POST /api/auth/2fa/step-up).
- Limité à cm.chapote.fr (en-tête X-Chapote-App: cm), sans le partager avec chapote.fr ni music.
"""
import hashlib
import hmac
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, Request, Response, status
import jwt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.auth_session import TrustedDevice, UserSession
from src.services.user_apps import app_from_request, client_ip

SESSION_IDLE = timedelta(days=30)          # sans activité pendant 30 jours : reconnexion
SESSION_MAX = timedelta(days=90)           # plafond absolu d'une session
SESSION_RENEW_AFTER = timedelta(days=1)    # JWT de plus d'un jour : renouvelé à la requête suivante
TOUCH_EVERY = timedelta(minutes=10)        # fréquence d'écriture de last_seen_at
TRUSTED_TTL = timedelta(days=14)
TRUSTED_COOKIE = "chapote_trusted"
TRUSTED_COOKIE_PATH = "/api/auth"
TRUSTED_PER_BROWSER = 5
# Identifiant long d'un navigateur (httpOnly, 1 an) : reconnaît un appareil déjà vu pour l'alerte « Nouvelle
# connexion » (seule son empreinte est en base, colonne device_hash). Le libellé « Chrome · Windows » ne sert
# plus qu'à l'affichage : deux machines différentes le partagent souvent.
DEVICE_COOKIE = "chapote_device"
DEVICE_COOKIE_TTL = timedelta(days=365)
# Connexions récentes regardées pour décider si un appareil est connu (alerte « Nouvelle connexion »).
RECENT_WINDOW = timedelta(days=90)
# Comptes antérieurs à l'enregistrement des sessions (aucune ligne « signup ») : pendant 14 jours après leur
# première session enregistrée, on apprend leurs appareils sans alerter (sinon chaque navigateur de plus
# déclencherait une fausse alerte dans la journée qui suit la mise en service).
LOGIN_ALERT_LEARNING = timedelta(days=14)
# Purge : sessions et appareils de confiance terminés gardés le temps de l'alerte, puis supprimés.
TRUSTED_KEEP = timedelta(days=30)
CACHE_SECONDS = 30.0
CACHE_MAX = 20_000

SESSION_GONE = "Session expirée : reconnectez-vous."
DEVICE_GONE = "Appareil déconnecté : reconnectez-vous."
# Connexions qui ne déclenchent jamais d'alerte : auto-login de dev, navigateur ouvert par l'app déjà connectée.
NO_ALERT_METHODS = ("signup", "dev", "mobile_link", "provisional")


# ------------------------------------------------------------------- libellés ---

_BROWSERS = (
    (re.compile(r"EdgA?/|Edg/"), "Edge"),
    (re.compile(r"OPR/|Opera"), "Opera"),
    (re.compile(r"SamsungBrowser/"), "Samsung Internet"),
    (re.compile(r"Firefox/|FxiOS/"), "Firefox"),
    (re.compile(r"Chrome/|CriOS/"), "Chrome"),
    (re.compile(r"Safari/"), "Safari"),
)
_SYSTEMS = (
    (re.compile(r"Windows"), "Windows"),
    (re.compile(r"Android"), "Android"),
    (re.compile(r"iPhone"), "iPhone"),
    (re.compile(r"iPad"), "iPad"),
    (re.compile(r"CrOS"), "ChromeOS"),
    (re.compile(r"Mac OS X|Macintosh"), "Mac"),
    (re.compile(r"Linux"), "Linux"),
)


def browser_name(user_agent: Optional[str]) -> Optional[str]:
    """Navigateur reconnu dans le user-agent (« Chrome », « Safari »…), ou None."""
    ua = user_agent or ""
    return next((name for rx, name in _BROWSERS if rx.search(ua)), None)


def system_name(user_agent: Optional[str]) -> Optional[str]:
    """Système reconnu dans le user-agent (« Windows », « Android », « iPhone »…), ou None."""
    ua = user_agent or ""
    return next((name for rx, name in _SYSTEMS if rx.search(ua)), None)


def device_label(user_agent: Optional[str], app: Optional[str] = None) -> str:
    """Libellé lisible d'un navigateur ou de l'app : « Chrome · Windows », « Application · Android ».
    Sert aussi à reconnaître un appareil déjà vu (indépendant du numéro de version du navigateur)."""
    ua = user_agent or ""
    system = system_name(ua)
    if app == "cm-mobile" or re.search(r"okhttp|Expo|CFNetwork", ua):
        if system is None and "CFNetwork" in ua:
            system = "iPhone"
        return f"Application · {system}" if system else "Application"
    browser = browser_name(ua)
    if browser and system:
        return f"{browser} · {system}"
    return browser or system or "Appareil inconnu"


def ip_hash(ip: str) -> str:
    """Empreinte HMAC de l'adresse IP (clé : secret JWT) : comparable entre sessions, jamais réversible."""
    return hmac.new(settings.JWT_SECRET_KEY.encode(), f"ip:{ip}".encode(), hashlib.sha256).hexdigest()


def request_app(request: Optional[Request]) -> str:
    """App d'où vient la connexion : le site (hôte) d'abord, sinon l'en-tête X-Chapote-App (« cm-mobile » gardé tel
    quel pour le libellé). La session ne vaut que sur ce site (une connexion par app, `check_session`)."""
    from src.services.user_apps import host_app
    raw = ((request.headers.get("x-chapote-app") if request is not None else None) or "").strip().lower()
    if raw == "cm-mobile":
        return "cm-mobile"
    return host_app(request) or app_from_request(request)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------------- cache ---

@dataclass(frozen=True)
class _State:
    user_id: int
    active: bool
    expires_at: Optional[datetime] = None
    last_seen_at: Optional[datetime] = None
    app: Optional[str] = None


_cache: dict[str, tuple[float, _State]] = {}


def _cache_get(key: str) -> Optional[_State]:
    hit = _cache.get(key)
    if hit is None or hit[0] < time.monotonic():
        return None
    return hit[1]


def _cache_put(key: str, state: _State) -> None:
    if len(_cache) >= CACHE_MAX:
        _cache.clear()
    _cache[key] = (time.monotonic() + CACHE_SECONDS, state)


def forget_session(sid: str) -> None:
    """À appeler après une révocation : le processus courant la voit tout de suite."""
    _cache.pop(f"s:{sid}", None)


def forget_device(device_id: int) -> None:
    """Appareil mobile déconnecté : ses jetons de session (claim `did`) sont refusés tout de suite."""
    _cache.pop(f"d:{device_id}", None)


# ------------------------------------------------------------------ jetons ---

def session_claims(request: Optional[Request]) -> Optional[dict]:
    """Claims du cookie de session (signature et expiration vérifiées), ou None. Ne consulte pas la base."""
    from src.core.security import AUTH_COOKIE_NAME

    token = request.cookies.get(AUTH_COOKIE_NAME) if request is not None else None
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    return payload if payload.get("scope") == "dashboard" else None


def _token_for(row: UserSession) -> tuple[str, int]:
    """(JWT, durée du cookie en secondes) d'une session : 30 jours, sans dépasser le plafond absolu."""
    from src.core.security import create_dashboard_token

    ttl = min(SESSION_IDLE, row.expires_at - utcnow())
    seconds = max(int(ttl.total_seconds()), 60)
    token = create_dashboard_token(row.user_id, mfa=bool(row.mfa), sid=row.sid,
                                   trusted=bool(row.trusted), ttl=timedelta(seconds=seconds),
                                   prov=row.method == "provisional")
    return token, seconds


def _set_cookie(response: Response, row: UserSession) -> None:
    from src.core.security import set_auth_cookie

    token, seconds = _token_for(row)
    set_auth_cookie(response, token, max_age=seconds)


# ---------------------------------------------------------------- sessions ---

async def open_session(db: AsyncSession, user, request: Optional[Request], response: Response, *,
                       method: str, mfa: bool = False, trusted_device: Optional[TrustedDevice] = None,
                       max_age: Optional[timedelta] = None) -> UserSession:
    """Connexion réussie : nouvelle session (ligne + cookie). La session que ce navigateur avait déjà (autre
    compte, reconnexion) est fermée : son cookie est remplacé. Alerte « Nouvelle connexion » si l'appareil est
    inconnu (ni appareil de confiance, ni vu dans les connexions récentes). Committe."""
    from src.services import login_alerts

    await revoke_current(db, request)
    now = utcnow()
    ua = (request.headers.get("user-agent") or "")[:300] if request is not None else ""
    app = request_app(request)
    label = device_label(ua, app)
    iph = ip_hash(client_ip(request)) if request is not None else None
    device = _device_token(request, response)
    dev_hash = _sha(device) if device else None
    alert = (method not in NO_ALERT_METHODS and trusted_device is None
             and await _unknown_device(db, user.id, label, dev_hash, iph, now))
    row = UserSession(user_id=user.id, sid=secrets.token_urlsafe(32), created_at=now, last_seen_at=now,
                      expires_at=now + (max_age or SESSION_MAX), user_agent=ua or None,
                      ip_hash=iph, device_hash=dev_hash,
                      app=app, method=method, mfa=mfa, trusted=trusted_device is not None,
                      trusted_device_id=trusted_device.id if trusted_device is not None else None)
    db.add(row)
    await db.commit()
    _set_cookie(response, row)
    if alert:
        await login_alerts.notify_new_login(db, user, label, now, ref=f"web-session:{row.id}", ref_id=row.id)
    return row


_DEVICE_RE = re.compile(r"^[A-Za-z0-9_-]{20,80}$")


def _device_token(request: Optional[Request], response: Optional[Response]) -> Optional[str]:
    """Identifiant du navigateur (cookie `chapote_device`), posé s'il manque. Reposé à chaque connexion : il
    reste un an après la dernière."""
    if request is None:
        return None
    token = request.cookies.get(DEVICE_COOKIE) or ""
    if not _DEVICE_RE.match(token):
        token = secrets.token_urlsafe(32)
    if response is not None:
        response.set_cookie(key=DEVICE_COOKIE, value=token, max_age=int(DEVICE_COOKIE_TTL.total_seconds()),
                            httponly=True, samesite="lax", secure=settings.is_production, path="/",
                            domain=settings.cookie_domain)
    return token


async def _unknown_device(db: AsyncSession, user_id: int, label: str, device_hash: Optional[str],
                          iph: Optional[str], now: datetime) -> bool:
    """Vrai si l'appareil n'apparaît dans aucune connexion récente de la personne. Appareil connu : même cookie
    `chapote_device` qu'une connexion des 90 derniers jours, ou même libellé ET même adresse (lignes antérieures
    au cookie, cookie effacé), ou téléphone déjà enregistré pour l'app. Jamais d'alerte, faute d'historique :
    - sans connexion passée autre que l'inscription (compte tout neuf) ;
    - pour un compte antérieur à l'enregistrement des sessions (aucune ligne « signup »), pendant les 14 jours
      qui suivent sa première session enregistrée (apprentissage de ses appareils)."""
    rows = (await db.execute(
        select(UserSession).where(UserSession.user_id == user_id, UserSession.created_at >= now - RECENT_WINDOW)
        .order_by(UserSession.created_at.desc()).limit(200))).scalars().all()
    if not any(r.method != "signup" for r in rows):
        return False
    oldest, signups = (await db.execute(select(
        func.min(UserSession.created_at),
        func.count(UserSession.id).filter(UserSession.method == "signup")).where(
        UserSession.user_id == user_id))).one()
    if not signups and oldest is not None and now - oldest < LOGIN_ALERT_LEARNING:
        return False
    if device_hash and any(r.device_hash == device_hash for r in rows):
        return False
    if iph and any(r.ip_hash == iph and device_label(r.user_agent, r.app) == label for r in rows):
        return False
    # L'app ne se reconnecte que rarement (jetons de l'appareil) : un téléphone déjà enregistré pour l'app, même
    # avant la mise en service des sessions, vaut connexion connue (« Application · Android »).
    if label.startswith("Application"):
        from src.models.cm_mobile import CmMobileDevice

        phones = (await db.execute(select(CmMobileDevice.platform).where(
            CmMobileDevice.user_id == user_id,
            func.coalesce(CmMobileDevice.last_used_at, CmMobileDevice.created_at) >= now - RECENT_WINDOW))).scalars().all()
        systems = {"android": "Android", "ios": "iPhone"}
        if any(label in ("Application", f"Application · {systems.get(p or '', '')}") for p in phones):
            return False
    return True


async def current_session(db: AsyncSession, request: Optional[Request], user_id: int) -> Optional[UserSession]:
    """Session du cookie de cette requête si elle appartient à `user_id` et vaut encore, sinon None."""
    claims = session_claims(request)
    if not claims or not claims.get("sid") or str(claims.get("sub")) != str(user_id):
        return None
    row = await _by_sid(db, claims["sid"])
    return row if row is not None and _alive(row, utcnow()) else None


async def _by_sid(db: AsyncSession, sid: str) -> Optional[UserSession]:
    return (await db.execute(select(UserSession).where(UserSession.sid == sid))).scalar_one_or_none()


def _alive(row: UserSession, now: datetime) -> bool:
    return row.revoked_at is None and row.expires_at > now and now - row.last_seen_at <= SESSION_IDLE


async def upgrade_to_mfa(db: AsyncSession, row: UserSession, response: Response) -> None:
    """Second facteur validé dans une session déjà ouverte (re-vérification) : même session, désormais `mfa`."""
    row.mfa = True
    row.last_seen_at = utcnow()
    await db.commit()
    forget_session(row.sid)
    _set_cookie(response, row)


async def check_session(db: AsyncSession, request: Request, payload: dict) -> None:
    """Appelé par get_current_user : refuse (401) une session révoquée ou expirée, ou le jeton d'un téléphone
    déconnecté ; note l'activité ; prépare le renouvellement du cookie (session glissante)."""
    sid, did = payload.get("sid"), payload.get("did")
    user_id = int(payload["sub"])
    now = utcnow()
    if sid:
        row: Optional[UserSession] = None
        state = _cache_get(f"s:{sid}")
        if state is None:
            row = await _by_sid(db, sid)
            state = (_State(row.user_id, row.revoked_at is None, row.expires_at, row.last_seen_at, row.app)
                     if row is not None else _State(user_id, False))
            _cache_put(f"s:{sid}", state)
        if (not state.active or state.user_id != user_id or state.expires_at <= now
                or now - state.last_seen_at > SESSION_IDLE):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_GONE)
        # Une connexion par app : la session ouverte sur un site ne vaut pas sur un autre (ancien cookie commun aux
        # sous-domaines compris). Hôte non reconnu (développement, tests) : pas de contrôle.
        from src.services.user_apps import host_app, session_app
        here = host_app(request)
        if here is not None and session_app(state.app) not in (None, here):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_GONE)
        issued = datetime.fromtimestamp(payload.get("iat") or 0, timezone.utc).replace(tzinfo=None)
        renew = now - issued > SESSION_RENEW_AFTER
        if renew or now - state.last_seen_at > TOUCH_EVERY:
            row = row or await _by_sid(db, sid)
            if row is None or not _alive(row, now):
                forget_session(sid)
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_GONE)
            if now - row.last_seen_at > TOUCH_EVERY:
                row.last_seen_at = now
                await db.commit()
            _cache_put(f"s:{sid}", _State(row.user_id, True, row.expires_at, row.last_seen_at, row.app))
            if renew:
                request.state.renewed_session = _token_for(row)
    elif did:
        state = _cache_get(f"d:{did}")
        if state is None:
            from src.models.cm_mobile import CmMobileDevice

            dev = await db.get(CmMobileDevice, int(did))
            state = _State(dev.user_id if dev is not None else user_id,
                           dev is not None and dev.revoked_at is None)
            _cache_put(f"d:{did}", state)
        if not state.active or state.user_id != user_id:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, DEVICE_GONE)


async def _drop_web_push(db: AsyncSession, user_id: int, *, session_ids: Optional[list[int]] = None,
                         keep_session: Optional[int] = None) -> None:
    """Abonnements web push des sessions fermées : un navigateur déconnecté (perdu, volé) ne reçoit plus rien,
    textes des messages compris. `session_ids` : ceux de ces sessions ; sinon tous ceux de la personne sauf ceux
    de `keep_session` (abonnements anciens sans session compris : le navigateur gardé se réabonne tout seul)."""
    from sqlalchemy import delete, or_

    from src.models.cm_notifications import CmWebPushSubscription

    q = delete(CmWebPushSubscription).where(CmWebPushSubscription.user_id == user_id)
    if session_ids is not None:
        if not session_ids:
            return
        q = q.where(CmWebPushSubscription.session_id.in_(session_ids))
    elif keep_session is not None:
        q = q.where(or_(CmWebPushSubscription.session_id.is_(None), CmWebPushSubscription.session_id != keep_session))
    await db.execute(q)


async def revoke_session(db: AsyncSession, row: UserSession, *, with_trust: bool = False) -> None:
    """Ferme une session (sans commit) et supprime les abonnements web push de ce navigateur. `with_trust` :
    retire aussi la confiance accordée à ce navigateur."""
    now = utcnow()
    if row.revoked_at is None:
        row.revoked_at = now
    forget_session(row.sid)
    if row.id is not None:
        await _drop_web_push(db, row.user_id, session_ids=[row.id])
    if with_trust and row.trusted_device_id is not None:
        dev = await db.get(TrustedDevice, row.trusted_device_id)
        if dev is not None and dev.revoked_at is None:
            dev.revoked_at = now


async def revoke_current(db: AsyncSession, request: Request) -> None:
    """Déconnexion : ferme la session du cookie (la confiance de l'appareil reste, 14 jours au plus)."""
    claims = session_claims(request)
    if not claims or not claims.get("sid"):
        return
    row = await _by_sid(db, claims["sid"])
    if row is not None and row.revoked_at is None:
        await revoke_session(db, row)
        await db.commit()


async def revoke_browser(db: AsyncSession, request: Request) -> int:
    """« Se déconnecter de partout » : ferme la session du cookie et toutes celles de ce navigateur sur les autres
    apps Chapote (même cookie `chapote_device`, commun aux sous-domaines), de la même personne. Les autres appareils
    ne bougent pas. Rend le nombre de sessions fermées. Committe."""
    claims = session_claims(request) or {}
    user_id = claims.get("sub")
    rows: list[UserSession] = []
    if claims.get("sid"):
        row = await _by_sid(db, claims["sid"])
        if row is not None:
            rows.append(row)
    device = (request.cookies.get(DEVICE_COOKIE) or "") if request is not None else ""
    if user_id and device and _DEVICE_RE.match(device):
        rows += list((await db.execute(select(UserSession).where(
            UserSession.user_id == int(user_id), UserSession.device_hash == _sha(device),
            UserSession.revoked_at.is_(None)))).scalars())
    n = 0
    for row in {r.id: r for r in rows}.values():
        if row.revoked_at is None:
            await revoke_session(db, row)
            n += 1
    await db.commit()
    return n


async def revoke_api_grants(db: AsyncSession, user_id: int) -> None:
    """Retire les accès donnés à des applications (extension WordPress, connecteurs MCP de cm et d'emails) : à
    reprendre quand le mot de passe a pu être connu d'un autre (changement, réinitialisation, adoption par le
    fournisseur SSO). Ne commite pas."""
    from sqlalchemy import update

    from src.models.emails import McpOAuthToken
    from src.models.oauth import OAuthToken
    now = utcnow()
    await db.execute(update(OAuthToken).where(OAuthToken.user_id == user_id, OAuthToken.is_revoked.is_(False))
                     .values(is_revoked=True, revoked_at=now))
    await db.execute(update(McpOAuthToken).where(McpOAuthToken.user_id == user_id, McpOAuthToken.revoked_at.is_(None))
                     .values(revoked_at=now))


async def revoke_others(db: AsyncSession, user_id: int, request: Optional[Request]) -> int:
    """Déconnecte tous les AUTRES appareils de la personne : sessions des navigateurs, téléphones (app) et
    appareils de confiance. Garde la session, le téléphone et la confiance de cette requête. Renvoie le nombre de
    sessions et de téléphones déconnectés. Committe."""
    from src.models.cm_mobile import CmMobileDevice

    claims = session_claims(request) or {}
    mine = str(claims.get("sub")) == str(user_id)
    keep_sid = claims.get("sid") if mine else None
    keep_device = claims.get("did") if mine else None
    # Jeton de l'app émis avant les identifiants d'appareil : on ne sait pas lequel garder, on ne touche à aucun.
    skip_phones = mine and claims.get("via") == "mobile" and not keep_device
    now = utcnow()
    count = 0
    kept_session: Optional[int] = None
    for row in (await db.execute(select(UserSession).where(
            UserSession.user_id == user_id, UserSession.revoked_at.is_(None)))).scalars().all():
        if row.sid != keep_sid:
            count += 1 if _alive(row, now) else 0
            await revoke_session(db, row)
        else:
            kept_session = row.id
    # Navigateurs : seuls les abonnements web push de la session gardée restent (aucun si la demande vient de
    # l'app ou d'un ancien jeton : le navigateur gardé se réabonne à sa prochaine visite).
    if kept_session is not None:
        await _drop_web_push(db, user_id, keep_session=kept_session)
    else:
        await _drop_web_push(db, user_id)
    if not skip_phones:
        for dev in (await db.execute(select(CmMobileDevice).where(
                CmMobileDevice.user_id == user_id, CmMobileDevice.revoked_at.is_(None)))).scalars().all():
            if keep_device is None or dev.id != int(keep_device):
                dev.revoked_at, dev.push_token = now, None
                forget_device(dev.id)
                count += 1
    kept = {_sha(t) for t in _trusted_tokens(request)} if mine else set()
    for dev in (await db.execute(select(TrustedDevice).where(
            TrustedDevice.user_id == user_id, TrustedDevice.revoked_at.is_(None)))).scalars().all():
        if dev.token_hash not in kept:
            dev.revoked_at = now
    await db.commit()
    return count


# ----------------------------------------------------------- appareil de confiance ---

def trust_allowed(request: Optional[Request]) -> bool:
    """« C'est mon appareil » : seulement sur cm.chapote.fr (site web, pas l'app ni chapote.fr / music)."""
    return request is not None and request_app(request) == "cm"


def _trusted_tokens(request: Optional[Request]) -> list[str]:
    raw = request.cookies.get(TRUSTED_COOKIE, "") if request is not None else ""
    return [t for t in raw.split(".") if 20 <= len(t) <= 100][:TRUSTED_PER_BROWSER]


async def _browser_trust(db: AsyncSession, request: Optional[Request]) -> list[TrustedDevice]:
    hashes = [_sha(t) for t in _trusted_tokens(request)]
    if not hashes:
        return []
    return list((await db.execute(select(TrustedDevice).where(TrustedDevice.token_hash.in_(hashes)))).scalars().all())


async def trusted_device_for(db: AsyncSession, request: Optional[Request], user_id: int) -> Optional[TrustedDevice]:
    """Appareil de confiance valide de `user_id` présenté par ce navigateur, sinon None. Note son usage (sans commit)."""
    if not trust_allowed(request):
        return None
    now = utcnow()
    for dev in await _browser_trust(db, request):
        if dev.user_id == user_id and dev.revoked_at is None and dev.expires_at > now:
            dev.last_used_at = now
            return dev
    return None


async def remember_device(db: AsyncSession, request: Request, response: Response, user,
                          session: UserSession) -> Optional[TrustedDevice]:
    """« C'est mon appareil » coché à la double authentification : nouvel appareil de confiance (14 jours) pour
    ce compte, lié à la session. Remplace l'ancien jeton de ce compte dans le cookie ; ceux des autres comptes
    du navigateur sont gardés. Committe."""
    if not trust_allowed(request):
        return None
    now = utcnow()
    token = secrets.token_urlsafe(32)
    keep: list[str] = []
    known = {d.token_hash: d for d in await _browser_trust(db, request)}
    for t in _trusted_tokens(request):
        dev = known.get(_sha(t))
        if dev is None or dev.revoked_at is not None or dev.expires_at <= now:
            continue
        if dev.user_id == user.id:
            dev.revoked_at = now        # remplacé par le nouveau jeton
        else:
            keep.append(t)
    dev = TrustedDevice(user_id=user.id, token_hash=_sha(token), created_at=now, expires_at=now + TRUSTED_TTL,
                        last_used_at=now,
                        user_agent=(request.headers.get("user-agent") or "")[:300] or None)
    db.add(dev)
    await db.flush()
    session.trusted_device_id = dev.id
    await db.commit()
    tokens = (keep + [token])[-TRUSTED_PER_BROWSER:]
    response.set_cookie(key=TRUSTED_COOKIE, value=".".join(tokens), max_age=int(TRUSTED_TTL.total_seconds()),
                        httponly=True, samesite="lax", secure=settings.is_production, path=TRUSTED_COOKIE_PATH)
    return dev


# ----------------------------------------------------------------- liste ---

async def list_devices(db: AsyncSession, user_id: int, request: Optional[Request]) -> dict:
    """Appareils et navigateurs connectés (Réglages → Sécurité) : sessions des navigateurs, téléphones (app),
    et appareils de confiance. `current` : celui de cette requête."""
    from src.models.cm_mobile import CmMobileDevice

    now = utcnow()
    claims = session_claims(request) or {}
    mine = str(claims.get("sub")) == str(user_id)
    cur_sid = claims.get("sid") if mine else None
    cur_dev = int(claims["did"]) if mine and claims.get("did") else None
    trusted = [d for d in (await db.execute(select(TrustedDevice).where(
        TrustedDevice.user_id == user_id, TrustedDevice.revoked_at.is_(None))
        .order_by(TrustedDevice.created_at.desc()))).scalars().all() if d.expires_at > now]
    trusted_ids = {d.id for d in trusted}
    here = {_sha(t) for t in _trusted_tokens(request)} if mine else set()
    web = [r for r in (await db.execute(select(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .order_by(UserSession.last_seen_at.desc()).limit(200))).scalars().all() if _alive(r, now)]
    phones = (await db.execute(select(CmMobileDevice).where(
        CmMobileDevice.user_id == user_id, CmMobileDevice.revoked_at.is_(None))
        .order_by(CmMobileDevice.last_used_at.desc().nullslast(), CmMobileDevice.id.desc()))).scalars().all()
    sessions = [{"kind": "web", "id": r.id, "label": device_label(r.user_agent, r.app), "app": r.app,
                 "platform": None, "current": r.sid == cur_sid, "created_at": _iso(r.created_at), "last_seen_at": _iso(r.last_seen_at),
                 "trusted": r.trusted_device_id in trusted_ids, "mfa": bool(r.mfa)} for r in web]
    sessions += [{"kind": "mobile", "id": d.id, "label": d.name or "Téléphone", "app": "cm-mobile",
                  "platform": d.platform, "current": d.id == cur_dev, "created_at": _iso(d.created_at),
                  "last_seen_at": _iso(d.last_used_at), "trusted": False, "mfa": False} for d in phones]
    # Cet appareil d'abord, puis le plus récemment utilisé.
    sessions.sort(key=lambda s: (s["current"], s["last_seen_at"] or ""), reverse=True)
    return {
        "sessions": sessions,
        "trusted_devices": [{"id": d.id, "label": device_label(d.user_agent), "created_at": _iso(d.created_at),
                             "expires_at": _iso(d.expires_at), "last_used_at": _iso(d.last_used_at),
                             "current": d.token_hash in here} for d in trusted],
    }


# ------------------------------------------------------------------ purge ---

async def purge_expired(db: AsyncSession) -> None:
    """Tâche périodique (cm_jobs.cleanup). Une session vit 90 jours au plus (SESSION_MAX) : au-delà de la fenêtre
    de l'alerte (RECENT_WINDOW, 90 jours), une session terminée ne sert plus à rien et part avec son navigateur et
    l'empreinte de son adresse. Appareils de confiance (14 jours) : gardés 30 jours après leur fin pour la page
    Sécurité. user_sessions.trusted_device_id est ON DELETE SET NULL. Committe."""
    from sqlalchemy import delete, or_

    now = utcnow()
    await db.execute(delete(UserSession).where(UserSession.created_at < now - max(RECENT_WINDOW, SESSION_MAX)))
    await db.execute(delete(UserSession).where(or_(UserSession.revoked_at < now - RECENT_WINDOW,
                                                   UserSession.expires_at < now - RECENT_WINDOW)))
    await db.execute(delete(TrustedDevice).where(or_(TrustedDevice.expires_at < now - TRUSTED_KEEP,
                                                     TrustedDevice.revoked_at < now - TRUSTED_KEEP)))
    await db.commit()
