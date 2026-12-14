"""Application mobile de cm.chapote.fr (Expo, Android / iOS) : connexion et notifications.

Ajout pur : aucune route existante ne change. L'app appelle les mêmes routes que le site
(/api/cm/…, /api/tiktok/…, /api/youtube/…, /api/auth/…) avec une session ordinaire
(cookie `chapote_session`), qu'elle obtient ainsi :

1. Connexion, au choix :
   a. par le navigateur intégré (Google, double authentification, passkey : tout ce que le site sait
      faire) : `GET /connect?redirect_uri=chapotecm://auth&challenge=<S256>&state=…` montre une page
      « Connecter l'application à <compte> ? ». Pas connecté sur le site : la page le dit, avec un lien
      vers cm.chapote.fr. « Autoriser » (formulaire, même site) renvoie vers l'app avec un code à usage
      unique de 3 minutes, lié au `challenge` (PKCE : sha256 du `verifier` gardé par l'app).
      L'app l'échange : `POST /token {code, verifier, name, platform}`. Retour raté (page fermée, Expo Go) :
      `POST /token/pending {verifier, pair}`, `pair` étant le code de 6 caractères affiché par la page après
      « Autoriser » et tapé dans l'app. Un nouvel appareil relié déclenche l'alerte « Nouvelle connexion ».
   b. par le formulaire de l'app (`POST /api/auth/login`, cookie de la réponse), puis
      `POST /devices {name, platform}` avec ce cookie.
   Les deux rendent `{refresh_token, session, expires_in, user}`. `refresh_token` : longue durée,
   révocable, gardé dans le coffre du téléphone ; seule son empreinte SHA-256 est en base.
2. `POST /refresh {refresh_token}` → `{session, expires_in}` : un cookie de session d'une heure
   (envoyé par l'app dans l'en-tête Cookie). Il porte l'identifiant de l'appareil (`did`) : révoquer
   l'appareil le refuse aussitôt (services/auth_sessions.check_session).
2 bis. `POST /step-up {challenge, method: totp|recovery|biometric, code? | key_id+secret?}` (session du téléphone) :
   re-vérification exigée par l'administration de cm (403 `twofa_session_required`) ; défi de POST
   /api/auth/2fa/step-up, rend `{session, expires_in}` avec la marque `mfa` pour une heure.
3. `POST /logout {refresh_token}` : révoque l'appareil. `GET /devices` / `DELETE /devices/{id}` :
   ses appareils (depuis le site ou l'app).
4. `POST /push/read {refresh_token}` : réglages de notifications de ce téléphone, jeton dans le corps (jamais
   dans l'adresse, écrite dans les journaux).
   `PUT /push {refresh_token, push_token?, prefs?, locale?, receive?}` : jeton de notifications Expo de ce
   téléphone ; `receive` : « Recevoir ici » (le jeton est gardé quand on le coupe : réactivable d'ailleurs).
   `prefs` (ancien réglage par appareil, versions de l'app déjà installées) est traduit en réglages de la
   personne, canal téléphone (services/cm_notif_prefs.py) ; la réponse les présente dans l'ancien format, avec
   `device_id` et `receive` (« Recevoir ici », aussi réglé par PATCH /api/cm/notifications/settings).
   Envoi : services/cm_push.py.
5. `GET /turnstile` (+ `turnstile.js`) : widget anti-robot de l'inscription par e-mail, chargé dans une WebView
   invisible de l'app ; le jeton part avec `POST /api/auth/register`.
"""
import base64
import hashlib
import hmac
import html
import json
import re
import secrets
import time
import uuid
from datetime import timedelta
from typing import Literal, Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
import jwt
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import _encode, get_current_user, get_optional_user, require_verified_session
from src.core.time import utcnow
from src.models.cm_mobile import CmAppOpen, CmFeedback, CmMobileDevice, CmUserIdentity
from src.models.user import User
from src.i18n import browser_lang, tr
from src.services import auth_sessions, cm_clients, cm_identity, cm_notif_prefs, memberships
from src.services.captcha import verify_turnstile_token
from src.services.email_service import send_account_email
from src.services.user_apps import client_ip
from src.services.rate_limit import RateLimiter, SingleUseTokens

router = APIRouter(prefix="/api/cm/mobile", tags=["cm-mobile"])

CODE_SCOPE = "cm_mobile_code"
CODE_TTL = timedelta(minutes=3)
SESSION_TTL = timedelta(hours=1)
# Appareil gardé connecté tant que l'app est ouverte au moins une fois tous les 7 jours (prévenu la veille).
IDLE_LIMIT = timedelta(days=7)
# Schémas de retour acceptés : l'app de production et sa préversion installable à côté ; Expo Go (exp://) hors
# production seulement, car n'importe quel projet Expo Go reçoit ce lien.
_REDIRECT_TAIL = r"://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]{1,300}$"
REDIRECT_RE = re.compile(r"^(chapotecm|chapotecmpreview)" + _REDIRECT_TAIL)
DEV_REDIRECT_RE = re.compile(r"^(exp|exps)" + _REDIRECT_TAIL)
CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
PUSH_RE = re.compile(r"^(ExponentPushToken|ExpoPushToken)\[[A-Za-z0-9_-]{10,200}\]$")

code_store = SingleUseTokens("rl:cmmobcode:", int(CODE_TTL.total_seconds()))
# Code de liaison affiché sur la page après « Autoriser », à taper dans l'app quand le retour automatique n'a pas
# marché : celui qui a préparé le lien détient le verifier, mais ne voit pas l'écran de la personne.
PAIR_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
PAIR_LEN = 6
pair_limiter = RateLimiter("rl:cmmobpair:", 5, int(CODE_TTL.total_seconds()))
connect_limiter = RateLimiter("rl:cmmobconnect:", 30, 3600)
token_limiter = RateLimiter("rl:cmmobtoken:", 60, 3600)
refresh_limiter = RateLimiter("rl:cmmobrefresh:", 240, 3600)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def _session_token(user_id: int, device_id: int, mfa: bool = False) -> str:
    """Session d'une heure du téléphone. `mfa` : seulement après une re-vérification (POST /step-up) ; le
    renouvellement suivant (/refresh) rend une session sans `mfa`, l'administration redemande alors le facteur."""
    claims = {"sub": str(user_id), "scope": "dashboard", "via": "mobile", "did": device_id}
    if mfa:
        claims["mfa"] = True
    return _encode(claims, SESSION_TTL)


def _user_out(user: User) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name, "avatar_url": getattr(user, "avatar_url", None)}


async def _record_open(db: AsyncSession, user_id: int) -> None:
    """Jour d'ouverture de l'app (une ligne par jour et par personne) : mesure des retours J1, J3, J7."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    await db.execute(pg_insert(CmAppOpen).values(user_id=user_id, day=utcnow().date()).on_conflict_do_nothing())


async def _new_device(db: AsyncSession, user: User, name: Optional[str], platform: Optional[str]) -> dict:
    token = secrets.token_urlsafe(48)
    await _record_open(db, user.id)
    # `platform` = système du téléphone (ios / android), pas une plateforme du registre.
    dev = CmMobileDevice(user_id=user.id, token_hash=_hash(token), name=(name or "").strip()[:120] or None,
                         platform=platform if platform in ("ios", "android") else None,
                         last_used_at=utcnow())
    db.add(dev)
    await db.commit()
    return {"refresh_token": token, "session": _session_token(user.id, dev.id),
            "expires_in": int(SESSION_TTL.total_seconds()), "user": _user_out(user)}


async def _device(db: AsyncSession, token: str) -> CmMobileDevice:
    if not token or len(token) > 200:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Appareil déconnecté : reconnectez-vous.")
    dev = (await db.execute(select(CmMobileDevice).where(
        CmMobileDevice.token_hash == _hash(token)))).scalar_one_or_none()
    if dev is None or dev.revoked_at is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Appareil déconnecté : reconnectez-vous.")
    if dev.last_used_at is not None and utcnow() - dev.last_used_at > IDLE_LIMIT:
        dev.revoked_at, dev.push_token = utcnow(), None
        await db.commit()
        auth_sessions.forget_device(dev.id)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Déconnecté après 7 jours sans ouvrir l'app : reconnectez-vous.")
    return dev


# --------------------------------------------------------------------------
# Connexion par le navigateur intégré
# --------------------------------------------------------------------------

_PAGE = """<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">{head}<title>Chapote CM</title>
<style>
:root{{color-scheme:light dark;--bg:#FAFAF9;--fg:#1C1917;--mute:#57534E;--line:#E7E5E4;--card:#fff;--accent:#1D4ED8}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0C0A09;--fg:#F5F5F4;--mute:#A8A29E;--line:#292524;--card:#1C1917;--accent:#3B82F6}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,sans-serif}}
main{{max-width:420px;margin:0 auto;padding:48px 20px;display:flex;flex-direction:column;gap:16px}}
h1{{font-size:24px;margin:0}} p{{margin:0;color:var(--mute)}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}}
.btn{{display:flex;align-items:center;justify-content:center;min-height:52px;border-radius:14px;border:0;
font:inherit;font-weight:600;text-decoration:none;background:var(--accent);color:#fff;width:100%;cursor:pointer}}
.sec{{background:transparent;color:var(--fg);border:1px solid var(--line)}}
</style></head><body><main>{body}</main></body></html>"""


GSI = "https://accounts.google.com/gsi/"


def _tx(text: str, lang: str) -> str:
    """Texte d'une page, dans sa langue (src/i18n/en_pages.py), échappé pour le HTML."""
    return html.escape(tr(text, lang), quote=False)


def _page(body: str, code: int = 200, google: bool = False, head: str = "", lang: str = "fr") -> HTMLResponse:
    """Page de connexion de l'app ; `lang` (« fr » | « en », voir src.i18n.browser_lang) : <html lang>, textes
    déjà traduits par l'appelant."""
    # Le nginx de cm ajoute sa propre CSP (form-action 'self') : le retour vers l'app ne passe donc
    # jamais par une redirection de formulaire, mais par un lien (voir connect_confirm).
    csp = ("default-src 'none'; style-src 'unsafe-inline'"
           + (f" {GSI}style; script-src 'self' {GSI}client; frame-src {GSI}; connect-src 'self' {GSI}" if google else "")
           + "; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
    return HTMLResponse(_PAGE.format(body=body, head=head, lang=lang), status_code=code,
                        headers={"Content-Security-Policy": csp, "Cache-Control": "no-store",
                                 "Referrer-Policy": "no-referrer"})


def _check_connect(redirect_uri: str, challenge: str, state: str) -> None:
    # fullmatch : avec match, « $ » accepterait aussi un saut de ligne final.
    redirect_ok = REDIRECT_RE.fullmatch(redirect_uri or "") or (
        not settings.is_production and DEV_REDIRECT_RE.fullmatch(redirect_uri or ""))
    if not redirect_ok or not CHALLENGE_RE.fullmatch(challenge or "") or len(state or "") > 200:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Lien de connexion invalide : relancez la connexion depuis l'app.")


# Connexion Google sur la page même (même bouton que le site, même Client ID autorisé pour cm.chapote.fr),
# puis code de double authentification si besoin ; la page se recharge connectée.
_CONNECT_JS = """(function () {
  var box = document.getElementById('g'), msg = document.getElementById('m'), form = document.getElementById('f');
  var challenge = null, en = document.documentElement.lang === 'en';
  function say(t) { msg.textContent = t || ''; }
  function post(url, body) {
    return fetch(url, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-Chapote-App': 'cm', 'X-Chapote-Lang': en ? 'en' : 'fr' },
      body: JSON.stringify(body) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (b) {
        if (!r.ok) throw new Error((b && (typeof b.detail === 'string' ? b.detail : b.message)) || ((en ? 'Error ' : 'Erreur ') + r.status));
        return b; }); });
  }
  function done(b) {
    if (b && b.twofa_required) { challenge = b.challenge; form.hidden = false; form.code.focus(); say(''); return; }
    location.reload();
  }
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    post('/api/auth/2fa/login/totp', { challenge: challenge, code: form.code.value.trim() }).then(done, function (err) { say(err.message); });
  });
  window.addEventListener('load', function () {
    if (!window.google || !box) return;
    google.accounts.id.initialize({ client_id: box.dataset.client, ux_mode: 'popup', callback: function (r) {
      say(en ? 'Signing in…' : 'Connexion…');
      post('/api/auth/google', { credential: r.credential }).then(done, function (err) { say(err.message); });
    } });
    google.accounts.id.renderButton(box, { theme: 'outline', size: 'large', width: 300, text: 'continue_with', locale: en ? 'en' : 'fr' });
  });
})();
"""


@router.get("/connect.js")
async def connect_js():
    return Response(_CONNECT_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/connect", response_class=HTMLResponse)
async def connect_page(request: Request, redirect_uri: str = "", challenge: str = "", state: str = "",
                       db: AsyncSession = Depends(get_db)):
    _check_connect(redirect_uri, challenge, state)
    lang = browser_lang(request)
    user = await get_optional_user(request, db)
    here = html.escape(str(request.url))
    if user is None:
        site = html.escape(settings.CM_URL.rstrip("/") + "/")
        client = settings.GOOGLE_CLIENT_ID
        google = (f'<div id="g" data-client="{html.escape(client)}" style="display:flex;justify-content:center;min-height:44px"></div>'
                  f'<form id="f" hidden><p>{_tx("Code de double authentification", lang)}</p>'
                  '<input name="code" inputmode="numeric" autocomplete="one-time-code" aria-label="Code" '
                  'style="font:inherit;width:100%;box-sizing:border-box;min-height:48px;border-radius:12px;border:1px solid var(--line);padding:0 12px;margin:8px 0">'
                  f'<button class="btn" type="submit">{_tx("Valider", lang)}</button></form>'
                  '<p id="m" role="status"></p>'
                  f'<script src="{GSI}client" async></script><script src="connect.js"></script>') if client else ""
        return _page(
            "<h1>" + _tx("Connexion", lang) + "</h1>"
            "<p>" + _tx("Connectez-vous avec votre compte Chapote pour relier l'application.", lang) + "</p>"
            + google
            + f'<a class="btn sec" href="{site}">' + _tx("E-mail et mot de passe sur cm.chapote.fr", lang) + "</a>"
            + f'<a class="btn sec" href="{here}">' + _tx("Je suis connecté, continuer", lang) + "</a>",
            google=bool(client), lang=lang)
    who = html.escape(user.email or user.name or "")
    fields = "".join(f'<input type="hidden" name="{k}" value="{html.escape(v)}">'
                     for k, v in (("redirect_uri", redirect_uri), ("challenge", challenge), ("state", state)))
    return _page(
        "<h1>" + _tx("Connecter l'application", lang) + "</h1>"
        '<div class="card"><p>' + _tx("Compte", lang) + f"</p><strong>{who}</strong></div>"
        "<p>" + _tx("L'application Chapote CM pourra voir et gérer votre planning, vos comptes et vos commentaires, "
                    "comme sur le site. Vous pourrez la déconnecter à tout moment.", lang) + "</p>"
        "<p><strong>" + _tx("N'autorisez que si vous venez de lancer la connexion depuis l'application Chapote CM, "
                            "sur votre téléphone.", lang) + "</strong></p>"
        f'<form method="post" action="connect">{fields}<button class="btn" type="submit">'
        + _tx("Autoriser", lang) + "</button></form>",
        lang=lang)


@router.post("/connect", response_class=HTMLResponse)
async def connect_confirm(request: Request, redirect_uri: str = Form(""), challenge: str = Form(""),
                          state: str = Form(""), db: AsyncSession = Depends(get_db)):
    _check_connect(redirect_uri, challenge, state)
    lang = browser_lang(request)
    user = await get_current_user(request, db)
    # Jeton de téléphone sans marque `trusted` : jamais depuis une session ouverte par la seule confiance.
    await require_verified_session(request, db, user)
    if not await connect_limiter.check(f"u:{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de tentatives : réessayez dans une heure.")
    code = _encode({"sub": str(user.id), "scope": CODE_SCOPE, "ch": challenge, "jti": uuid.uuid4().hex}, CODE_TTL)
    pair = "".join(secrets.choice(PAIR_ALPHABET) for _ in range(PAIR_LEN))
    await _pending_put(challenge, json.dumps({"code": code, "pair": pair}))
    sep = "&" if "?" in redirect_uri else "?"
    back = html.escape(redirect_uri + sep + urlencode({"code": code, "state": state}))
    # Lien (et rafraîchissement automatique) plutôt qu'une redirection : la CSP form-action du site
    # bloquerait la redirection vers chapotecm:// ou exp://.
    return _page(
        "<h1>" + _tx("C'est fait", lang) + "</h1><p>"
        + _tx("Retour dans l'application… Si rien ne se passe, revenez dans l'application et tapez ce code :", lang)
        + f'</p><div class="card" style="text-align:center"><strong style="font-size:32px;letter-spacing:6px">{pair}'
        + "</strong></div><p>"
        + _tx("Ne le donnez à personne : il relie un téléphone à votre compte.", lang) + "</p>"
        + f'<a class="btn" href="{back}">' + _tx("Ouvrir l'application", lang) + "</a>",
        head=f'<meta http-equiv="refresh" content="0;url={back}">', lang=lang)


# Le retour automatique dans l'app (lien chapotecm:// ou exp://) n'est pas fiable partout (Expo Go…) :
# le code est aussi gardé 3 minutes sous le challenge, et l'app le reprend elle-même en prouvant qu'elle
# détient le verifier et le code de liaison affiché par la page (POST /token/pending).
_PENDING_PREFIX = "rl:cmmobpend:"
_pending_memory: dict[str, tuple[str, float]] = {}


async def _pending_put(challenge: str, code: str) -> None:
    from src.services.rate_limit import _get_redis, _redis_failed
    ttl = int(CODE_TTL.total_seconds())
    client = _get_redis()
    if client is not None:
        try:
            await client.set(_PENDING_PREFIX + challenge, code, ex=ttl)
            return
        except Exception as exc:  # repli mémoire, comme rate_limit
            _redis_failed(exc)
    now = time.monotonic()
    for k in [k for k, (_, exp) in _pending_memory.items() if exp < now]:
        _pending_memory.pop(k, None)
    _pending_memory[challenge] = (code, now + ttl)


async def _pending_get(challenge: str) -> Optional[dict]:
    """{code, pair} gardé sous ce challenge, ou None."""
    from src.services.rate_limit import _get_redis, _redis_failed
    client = _get_redis()
    raw = None
    if client is not None:
        try:
            value = await client.get(_PENDING_PREFIX + challenge)
            raw = value.decode() if isinstance(value, bytes) else value
        except Exception as exc:
            _redis_failed(exc)
            client = None
    if client is None:
        value, exp = _pending_memory.get(challenge, (None, 0.0))
        raw = value if value and exp > time.monotonic() else None
    return json.loads(raw) if raw else None


async def _pending_drop(challenge: str) -> None:
    from src.services.rate_limit import _get_redis, _redis_failed
    client = _get_redis()
    if client is not None:
        try:
            await client.delete(_PENDING_PREFIX + challenge)
        except Exception as exc:
            _redis_failed(exc)
    _pending_memory.pop(challenge, None)


class TokenIn(BaseModel):
    code: str = Field(..., max_length=2000)
    verifier: str = Field(..., min_length=43, max_length=128)
    name: Optional[str] = Field(None, max_length=120)
    platform: Optional[str] = Field(None, max_length=20)


@router.post("/token")
async def token(body: TokenIn, request: Request, db: AsyncSession = Depends(get_db)):
    if not await token_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de tentatives : réessayez plus tard.")
    invalid = HTTPException(status.HTTP_400_BAD_REQUEST, "Code de connexion invalide ou expiré : recommencez.")
    try:
        claims = jwt.decode(body.code, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        raise invalid
    if claims.get("scope") != CODE_SCOPE or not claims.get("jti"):
        raise invalid
    if not secrets.compare_digest(_s256(body.verifier), str(claims.get("ch", ""))):
        raise invalid
    if not await code_store.claim(claims["jti"]):
        raise invalid
    user = await db.get(User, int(claims["sub"]))
    if user is None or not user.is_active:
        raise invalid
    out = await _new_device(db, user, body.name, body.platform)
    from src.services import login_alerts
    system = {"ios": "iPhone", "android": "Android"}.get(body.platform or "")
    await login_alerts.notify_new_login(db, user, f"Application · {system}" if system else "Application", utcnow(),
                                        ref=f"mobile-link:{claims['jti']}")
    return out


class PendingIn(BaseModel):
    verifier: str = Field(..., min_length=43, max_length=128)
    pair: Optional[str] = Field(None, max_length=20)
    name: Optional[str] = Field(None, max_length=120)
    platform: Optional[str] = Field(None, max_length=20)


PAIR_REQUIRED = "Tapez le code affiché sur la page de connexion."
PAIR_WRONG = "Code incorrect : tapez celui affiché sur la page de connexion."


@router.post("/token/pending")
async def token_pending(body: PendingIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Après « Autoriser », si le retour automatique dans l'app n'a pas marché : 404 tant que rien n'est autorisé ;
    403 `pair_required` une fois autorisé, sans le code de la page ; 403 `pair_wrong` (5 essais, puis tout est à
    recommencer)."""
    if not await token_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de tentatives : réessayez plus tard.")
    challenge = _s256(body.verifier)
    entry = await _pending_get(challenge)
    if not entry:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas encore autorisé.")
    given = re.sub(r"[\s-]", "", body.pair or "").upper()
    if not given:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "pair_required", "message": PAIR_REQUIRED})
    if not secrets.compare_digest(given, entry["pair"]):
        if not await pair_limiter.check(challenge):
            await _pending_drop(challenge)
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "pair_wrong", "message": PAIR_WRONG})
    await _pending_drop(challenge)
    return await token(TokenIn(code=entry["code"], verifier=body.verifier, name=body.name, platform=body.platform),
                       request, db)


class DeviceIn(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    platform: Optional[str] = Field(None, max_length=20)


@router.post("/devices")
async def create_device(body: DeviceIn, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_current_user)):
    """Après une connexion par le formulaire de l'app (cookie de session de /api/auth/login). Refusé (403
    `twofa_session_required`) depuis une session ouverte par un appareil de confiance seul : le jeton du téléphone
    ne porte pas cette marque et franchirait sinon la re-vérification de l'administration."""
    await require_verified_session(request, db, user)
    return await _new_device(db, user, body.name, body.platform)


class RefreshIn(BaseModel):
    refresh_token: str = Field(..., max_length=200)


@router.post("/refresh")
async def refresh(body: RefreshIn, request: Request, db: AsyncSession = Depends(get_db)):
    if not await refresh_limiter.check(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de tentatives : réessayez plus tard.")
    dev = await _device(db, body.refresh_token)
    user = await db.get(User, dev.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Compte désactivé.")
    dev.last_used_at = utcnow()
    # Langue affichée par l'app (langue « Automatique » des notifications de ce téléphone).
    dev.locale = cm_notif_prefs.client_locale(request.headers) or dev.locale
    # Ouverte à nouveau : le prochain avertissement « déconnexion demain » pourra repartir.
    from src.models.cm_mobile import CmPushEvent
    await db.execute(delete(CmPushEvent).where(CmPushEvent.kind == "idle", CmPushEvent.ref_id == dev.id))
    await db.commit()
    return {"session": _session_token(user.id, dev.id), "expires_in": int(SESSION_TTL.total_seconds()), "user": _user_out(user)}


class StepUpIn(BaseModel):
    challenge: str = Field(..., max_length=4000)
    method: Literal["totp", "recovery", "biometric"]
    code: Optional[str] = Field(None, max_length=64)
    key_id: Optional[int] = None
    secret: Optional[str] = Field(None, max_length=200)


@router.post("/step-up")
async def step_up(body: StepUpIn, request: Request, db: AsyncSession = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """Re-vérification depuis l'app (administration de cm : 403 `twofa_session_required`). Comme sur le site : défi
    de POST /api/auth/2fa/step-up, puis le second facteur (code de l'application, code de secours ou empreinte de ce
    téléphone) ; mêmes garde-fous que /api/auth/2fa/login/* (limite par adresse, plafond par défi, usage unique).
    Rend une session `mfa` pour ce téléphone, valable une heure (le renouvellement suivant ne l'est plus)."""
    from src.models.cm_mobile import CmBiometricKey
    from src.routers.twofa import (
        _consume_challenge, _enforce_2fa_verify, _reset_2fa_counters, _user_by_challenge,
    )
    from src.services import twofa_service as tf
    from src.services.crypto import decrypt_secret

    claims = auth_sessions.session_claims(request) or {}
    did = claims.get("did")
    if claims.get("via") != "mobile" or not did:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Réservé à l'application mobile.")
    owner, challenge_key = await _user_by_challenge(db, body.challenge)
    if owner.id != user.id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Challenge 2FA déjà utilisé ou expiré.")
    await _enforce_2fa_verify(request, user.id, challenge_key)
    key = None
    if body.method == "totp":
        secret = decrypt_secret(user.totp_secret)
        if not (user.totp_enabled and secret and tf.verify_totp(secret, body.code or "")):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Code invalide.")
    elif body.method == "recovery":
        matched, remaining = tf.consume_recovery_code(user.twofa_recovery, body.code or "")
        if not matched:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Code de secours invalide.")
        user.twofa_recovery = remaining
    else:
        key = await db.get(CmBiometricKey, body.key_id) if body.key_id else None
        if not (key is not None and key.user_id == user.id and key.revoked_at is None and body.secret
                and hmac.compare_digest(key.secret_hash, hashlib.sha256(body.secret.encode()).hexdigest())):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Empreinte non reconnue pour ce compte : réactivez-la dans Réglages.")
    await _consume_challenge(challenge_key)
    await _reset_2fa_counters(request, user.id, challenge_key)
    if key is not None:
        key.last_used_at = utcnow()
    await db.commit()
    return {"session": _session_token(user.id, int(did), mfa=True), "expires_in": int(SESSION_TTL.total_seconds())}


@router.post("/logout")
async def logout(body: RefreshIn, db: AsyncSession = Depends(get_db)):
    try:
        dev = await _device(db, body.refresh_token)
    except HTTPException:
        return {"ok": True}
    dev.revoked_at, dev.push_token = utcnow(), None
    await db.commit()
    auth_sessions.forget_device(dev.id)
    return {"ok": True}


def _device_out(d: CmMobileDevice) -> dict:
    return {"id": d.id, "name": d.name, "platform": d.platform, "push": bool(d.push_token),
            "created_at": d.created_at.isoformat() + "Z" if d.created_at else None,
            "last_used_at": d.last_used_at.isoformat() + "Z" if d.last_used_at else None}


@router.get("/devices")
async def list_devices(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (await db.execute(select(CmMobileDevice).where(
        CmMobileDevice.user_id == user.id, CmMobileDevice.revoked_at.is_(None))
        .order_by(CmMobileDevice.last_used_at.desc().nullslast(), CmMobileDevice.id.desc()))).scalars().all()
    return [_device_out(d) for d in rows]


@router.delete("/devices/{device_id}")
async def revoke_device(device_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    dev = await db.get(CmMobileDevice, device_id)
    if dev is None or dev.user_id != user.id or dev.revoked_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Appareil introuvable")
    dev.revoked_at, dev.push_token = utcnow(), None
    await db.commit()
    auth_sessions.forget_device(dev.id)
    return {"ok": True}


# --------------------------------------------------------------------------
# Notifications
# --------------------------------------------------------------------------

class PushIn(BaseModel):
    refresh_token: str = Field(..., max_length=200)
    push_token: Optional[str] = Field(None, max_length=255)
    prefs: Optional[dict[str, bool]] = None
    locale: Optional[str] = Field(None, max_length=10)
    receive: Optional[bool] = None       # « Recevoir ici » (app récente) ; absent : inchangé (anciennes versions)


async def _push_out(db: AsyncSession, dev: CmMobileDevice) -> dict:
    """Ancien format (réglage du téléphone) lu dans les réglages de la personne, canal téléphone."""
    prefs = await cm_notif_prefs.prefs_of(db, dev.user_id)
    return {"enabled": bool(dev.push_token), "prefs": prefs.legacy_view("phone"), "device_id": dev.id,
            "receive": dev.enabled}


class PushReadIn(BaseModel):
    refresh_token: str = Field(..., max_length=200)


@router.post("/push/read")
async def read_push(body: PushReadIn, db: AsyncSession = Depends(get_db)):
    return await _push_out(db, await _device(db, body.refresh_token))


@router.get("/push")
async def get_push(refresh_token: str, db: AsyncSession = Depends(get_db)):
    """Versions de l'app qui lisent leurs réglages avec le jeton dans l'adresse : à retirer quand plus aucun
    GET /api/cm/mobile/push n'apparaît dans les journaux d'accès."""
    return await _push_out(db, await _device(db, refresh_token))


@router.put("/push")
async def put_push(body: PushIn, request: Request, db: AsyncSession = Depends(get_db)):
    dev = await _device(db, body.refresh_token)
    if body.push_token is not None and body.push_token != "" and not PUSH_RE.match(body.push_token):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Jeton de notifications invalide")
    if body.push_token is not None:
        token = body.push_token or None
        if token:
            # Un téléphone = un jeton : retiré d'un appareil plus ancien (reconnexion, autre compte).
            for other in (await db.execute(select(CmMobileDevice).where(
                    CmMobileDevice.push_token == token, CmMobileDevice.id != dev.id))).scalars():
                other.push_token = None
        dev.push_token = token
    locale = cm_notif_prefs.locale_of(body.locale) or cm_notif_prefs.client_locale(request.headers)
    if locale:
        dev.locale = locale
    # Plateformes que cette version de l'app sait afficher : relues à chaque enregistrement (mise à jour de l'app).
    dev.platforms = cm_clients.announced(request.headers)
    if body.receive is not None:
        dev.enabled = body.receive
    elif body.push_token:
        # Ancienne app (n'envoie jamais `receive`) qui active les notifications : choix explicite de la personne,
        # « Recevoir ici » revient donc à oui (sinon un arrêt décidé depuis le site ne pourrait plus être levé).
        dev.enabled = True
    if body.prefs is not None:
        prefs = await cm_notif_prefs.prefs_of(db, dev.user_id)
        prefs.apply_legacy("phone", body.prefs)
        await cm_notif_prefs.save_prefs(db, dev.user_id, prefs)
    await db.commit()
    return await _push_out(db, dev)


# --------------------------------------------------------------------------
# Connexion d'un compte TikTok / YouTube / Instagram / Drive depuis l'app
# --------------------------------------------------------------------------
# L'autorisation se fait dans le navigateur du téléphone, et la page de retour du site
# (cm.chapote.fr/<plateforme>/callback) termine la connexion avec le cookie de session du
# navigateur. Si ce navigateur n'est pas connecté, ou l'est à un autre compte Chapote, l'échange
# est refusé (le state est lié à l'utilisateur qui a commencé). L'app demande donc un lien à usage
# unique (2 minutes) : il connecte le navigateur au compte de l'app, puis l'envoie chez la plateforme.

WEB_SCOPE = "cm_mobile_web"
WEB_TTL = timedelta(minutes=2)
WEB_SESSION_TTL = timedelta(days=1)       # session ouverte dans le navigateur du téléphone par ce lien
# Liste blanche de sécurité gardée littérale (contrat du registre, cm_mobile:500) : hôtes d'autorisation exacts
# (accounts.google.com sert YouTube ET Google Drive) ; une plateforme ajoutée ne s'y ajoute jamais d'elle-même.
WEB_HOSTS = ("accounts.google.com", "www.tiktok.com", "www.instagram.com", "threads.com", "www.threads.com",
             "www.facebook.com", "id.twitch.tv")
WEB_CONFIRM_COOKIE = "cm_web_link"
web_store = SingleUseTokens("rl:cmmobweb:", int(WEB_TTL.total_seconds()) + 30)
web_limiter = RateLimiter("rl:cmmobweblink:", 60, 3600)


def _web_next_ok(url: str) -> bool:
    from urllib.parse import urlsplit
    if not url or len(url) > 4000:
        return False
    u = urlsplit(url)
    return u.scheme == "https" and u.hostname in WEB_HOSTS and u.port is None and not u.username


class WebLinkIn(BaseModel):
    next: str = Field(..., max_length=4000)


@router.post("/web-link")
async def web_link(body: WebLinkIn, request: Request, user: User = Depends(get_current_user),
                   db: AsyncSession = Depends(get_db)):
    """Lien à ouvrir dans le navigateur : `/api/cm/mobile/web-session?t=…`. Pas depuis une session ouverte par
    un appareil de confiance seul (même raison que POST /devices)."""
    await require_verified_session(request, db, user)
    if not _web_next_ok(body.next):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Adresse d'autorisation non acceptée")
    if not await web_limiter.check(str(user.id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de tentatives : réessayez plus tard.")
    t = _encode({"sub": str(user.id), "scope": WEB_SCOPE, "next": body.next, "jti": uuid.uuid4().hex}, WEB_TTL)
    return {"path": "/api/cm/mobile/web-session?" + urlencode({"t": t}), "expires_in": int(WEB_TTL.total_seconds())}


@router.get("/web-session")
async def web_session(request: Request, t: str = "", db: AsyncSession = Depends(get_db)):
    lang = browser_lang(request)
    invalid = _page("<h1>" + _tx("Lien expiré", lang) + "</h1><p>"
                    + _tx("Revenez dans l'app Chapote CM et recommencez la connexion du compte.", lang) + "</p>",
                    400, lang=lang)
    try:
        claims = jwt.decode(t, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        return invalid
    nxt = str(claims.get("next") or "")
    if claims.get("scope") != WEB_SCOPE or not claims.get("jti") or not _web_next_ok(nxt):
        return invalid
    user = await db.get(User, int(claims["sub"]))
    if user is None or not user.is_active or await web_store.is_used(claims["jti"]):
        return invalid
    # Le lien connecte ce navigateur au compte qui l'a demandé : envoyé par un tiers, il ferait relier le compte de la
    # plateforme de la personne à ce compte-là. Une page nomme donc le compte d'abord ; « Continuer » ne marche que
    # dans le navigateur qui l'a affichée (cookie SameSite=Strict), un lien « go=1 » envoyé tout fait n'y suffit pas.
    proof = hashlib.sha256(f"{claims['jti']}:{settings.JWT_SECRET_KEY}".encode()).hexdigest()
    if request.query_params.get("go") != "1" or not hmac.compare_digest(request.cookies.get(WEB_CONFIRM_COOKIE, ""),
                                                                          proof):
        who = html.escape(user.email or user.name or "")
        go = html.escape("web-session?" + urlencode({"t": t, "go": "1"}))
        page = _page(
            "<h1>" + _tx("Relier un compte", lang) + "</h1>"
            '<div class="card"><p>' + _tx("Compte Chapote", lang) + f"</p><strong>{who}</strong></div>"
            "<p><strong>" + _tx("Ne continuez que si vous venez de relier un compte depuis l'application Chapote CM, "
                                "sur votre téléphone.", lang) + "</strong></p>"
            f'<a class="btn" href="{go}">' + _tx("Continuer", lang) + "</a>",
            lang=lang)
        page.set_cookie(WEB_CONFIRM_COOKIE, proof, max_age=int(WEB_TTL.total_seconds()),
                        path="/api/cm/mobile/web-session", httponly=True, samesite="strict",
                        secure=settings.is_production)
        return page
    if not await web_store.claim(claims["jti"]):
        return invalid
    resp = RedirectResponse(nxt, status_code=status.HTTP_303_SEE_OTHER,
                            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    # Vraie session (listée, révocable), courte : ce navigateur ne sert qu'à finir la connexion du compte.
    await auth_sessions.open_session(db, user, request, resp, method="mobile_link", max_age=WEB_SESSION_TTL)
    resp.delete_cookie(WEB_CONFIRM_COOKIE, path="/api/cm/mobile/web-session")
    return resp


# --------------------------------------------------------------------------
# Inscription dans l'app : nom, date de naissance, conditions acceptées, âge minimum
# --------------------------------------------------------------------------
# Une personne sous l'âge minimum (CM_MIN_AGE) termine son inscription, mais l'app reste bloquée
# jusqu'à son anniversaire (`blocked_until`). La date de naissance ne se modifie plus ensuite.

LEGAL_DOCS = {"cgu": "https://chapote.fr/legal/cgu", "cgv": "https://chapote.fr/legal/cgv",
              "privacy": "https://chapote.fr/legal/confidentialite"}


def _birthday(born, years: int):
    return cm_identity.birthday(born, years)


def _identity_out(row: Optional[CmUserIdentity]) -> dict:
    min_age = settings.CM_MIN_AGE
    out = {"done": False, "first_name": None, "last_name": None, "birth_date": None, "terms_version": None,
           "terms_current": settings.CM_TERMS_VERSION, "terms_ok": False, "min_age": min_age,
           "blocked_until": None, "legal": LEGAL_DOCS}
    if row is None:
        return out
    until = cm_identity.blocked_until(row)
    out.update(first_name=row.first_name, last_name=row.last_name, birth_date=row.birth_date.isoformat(),
               terms_version=row.terms_version, terms_ok=row.terms_version == settings.CM_TERMS_VERSION,
               blocked_until=until.isoformat() if until else None)
    # Étape faite = informations enregistrées (les conditions du moment acceptées ce jour-là). Une nouvelle version
    # des conditions ne la rouvre pas (le site renverrait tout le monde à /bienvenue, l'app à l'inscription) : elle
    # passe par le bandeau « Nos conditions évoluent » (services/cm_legal.py). `terms_ok` reste informatif.
    out["done"] = True
    return out


class IdentityIn(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=80)
    last_name: str = Field(..., min_length=1, max_length=80)
    birth_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    accept_terms: bool


def _name_guess(user: User) -> tuple[Optional[str], Optional[str]]:
    """Prénom et nom proposés tant que l'étape n'est pas faite : le nom du compte (Google : « Prénom Nom »), coupé
    au premier espace. Rien si le nom n'est que le début de l'adresse e-mail (repli de la création du compte)."""
    name = " ".join((user.name or "").split())
    if not name or name.lower() == (user.email or "").split("@")[0].lower():
        return None, None
    first, _, last = name.partition(" ")
    return first[:80] or None, last[:80] or None


@router.get("/identity")
async def get_identity(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    row = await db.get(CmUserIdentity, user.id)
    out = _identity_out(row)
    if row is None:                       # pré-remplissage (pas enregistré : la personne confirme ou corrige)
        if user.first_name or user.last_name:     # données communes du compte Chapote (déjà données sur une autre app)
            out["first_name"], out["last_name"] = user.first_name, user.last_name
        else:
            out["first_name"], out["last_name"] = _name_guess(user)
        if user.birth_date and "birth_date" in out:
            out["birth_date"] = user.birth_date.isoformat()
    return out


@router.put("/identity")
async def put_identity(body: IdentityIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    from datetime import date
    if not body.accept_terms:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Acceptez les conditions pour continuer.")
    first, last = " ".join(body.first_name.split()), " ".join(body.last_name.split())
    if not first or not last:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Prénom et nom obligatoires.")
    try:
        born = date.fromisoformat(body.birth_date)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Date de naissance invalide.")
    today = date.today()
    if born >= today or born < date(today.year - 120, 1, 1):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Date de naissance invalide.")
    row = await db.get(CmUserIdentity, user.id)
    now = utcnow()
    if user.birth_date and user.birth_date != born:     # donnée commune du compte Chapote : ne change pas ici
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "La date de naissance ne se modifie pas ici : contactez-nous en cas d'erreur.")
    if row is None:
        row = CmUserIdentity(user_id=user.id, first_name=first, last_name=last, birth_date=born,
                             terms_version=settings.CM_TERMS_VERSION, terms_accepted_at=now, created_at=now, updated_at=now)
        db.add(row)
    else:
        if row.birth_date != born:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "La date de naissance ne se modifie pas ici : contactez-nous en cas d'erreur.")
        row.first_name, row.last_name = first, last
        row.terms_version, row.terms_accepted_at, row.updated_at = settings.CM_TERMS_VERSION, now, now
    user.name = f"{first} {last}"[:200]
    # Données communes du compte Chapote (docs/COMPTES.md) : les mêmes sur toutes les apps.
    user.first_name, user.last_name, user.birth_date = first[:80], last[:80], born
    await db.commit()
    return _identity_out(row)


# --------------------------------------------------------------------------
# Mesure : de l'inscription à la 1re vidéo, et retours dans l'app (superadmin)
# --------------------------------------------------------------------------

@router.get("/metrics")
async def metrics(weeks: int = 8, db: AsyncSession = Depends(get_db),
                  user: User = Depends(memberships.require_admin("cm"))):
    """Par semaine d'inscription dans l'app (étape « Vos informations ») : inscrits, avec au moins une publication
    créée, revenus le 1er, le 3e et le 7e jour (ouverture de l'app ce jour-là)."""
    from datetime import timedelta as _td
    from sqlalchemy import func
    from src.models.cm import CmPost
    weeks = max(1, min(weeks, 26))
    since = utcnow() - _td(weeks=weeks)
    rows = (await db.execute(select(CmUserIdentity.user_id, CmUserIdentity.created_at).where(CmUserIdentity.created_at >= since))).all()
    opens: dict[int, set] = {}
    if rows:
        ids = [r[0] for r in rows]
        for uid, day in (await db.execute(select(CmAppOpen.user_id, CmAppOpen.day).where(CmAppOpen.user_id.in_(ids)))).all():
            opens.setdefault(uid, set()).add(day)
        posted = set((await db.execute(select(CmPost.user_id).where(CmPost.user_id.in_(ids)).group_by(CmPost.user_id))).scalars())
    else:
        posted = set()
    cohorts: dict[str, dict] = {}
    for uid, created in rows:
        d0 = created.date()
        wk = (d0 - _td(days=d0.weekday())).isoformat()
        c = cohorts.setdefault(wk, {"week": wk, "signed_up": 0, "first_post": 0, "d1": 0, "d3": 0, "d7": 0})
        c["signed_up"] += 1
        c["first_post"] += uid in posted
        days = opens.get(uid, set())
        for n in (1, 3, 7):
            c[f"d{n}"] += (d0 + _td(days=n)) in days
    return {"weeks": sorted(cohorts.values(), key=lambda c: c["week"], reverse=True)}


# --------------------------------------------------------------------------
# Question courte au moment d'un abandon (une réponse, facultative), et « Donner mon avis » (texte libre)
# --------------------------------------------------------------------------

feedback_limiter = RateLimiter("rl:cmmobfeedback:", 20, 86400)
FEEDBACK_CONTEXTS = ("new_post_abandon", "general")
FEEDBACK_MAX = {"general": 2000}   # texte libre plus long pour « Donner mon avis » ; 500 sinon
FEEDBACK_REASONS = ("no_video", "too_complex", "when", "accounts", "other")


class ClientInfo(BaseModel):
    """D'où part l'avis (ajouté tout seul par le site et l'app) : pour retrouver un bogue. Tout est facultatif."""
    platform: Optional[str] = Field(None, max_length=20)      # web, android, ios
    os: Optional[str] = Field(None, max_length=120)           # app : « Android 14 · Pixel 7 » (site : lu dans l'agent)
    app_version: Optional[str] = Field(None, max_length=40)   # site : tag du déploiement ; app : 1.0.0
    app_build: Optional[str] = Field(None, max_length=40)     # app : numéro de build
    bundle: Optional[str] = Field(None, max_length=80)        # app : mise à jour EAS en cours


class FeedbackIn(BaseModel):
    context: str = Field(..., max_length=40)
    reason: Optional[str] = Field(None, max_length=40)
    text: Optional[str] = Field(None, max_length=2000)
    client: Optional[ClientInfo] = None


CLIENT_PLATFORMS = ("web", "android", "ios")


def _one_line(value: Optional[str], limit: int) -> Optional[str]:
    return " ".join((value or "").split())[:limit] or None


def client_fields(client: Optional[ClientInfo], request: Request) -> dict:
    """Colonnes « version » d'un avis : ce que le site ou l'app dit d'eux-mêmes, le système lu dans l'agent du
    navigateur s'ils ne le disent pas, et la version de l'API (celle du serveur, jamais celle annoncée)."""
    c = client or ClientInfo()
    platform = (c.platform or "").strip().lower()
    return {
        "platform": platform if platform in CLIENT_PLATFORMS else None,
        "os": _one_line(c.os, 120) or _one_line(auth_sessions.device_label(request.headers.get("user-agent")), 120),
        "app_version": _one_line(c.app_version, 40),
        "app_build": _one_line(c.app_build, 40),
        "bundle": _one_line(c.bundle, 80),
        "api_version": settings.APP_VERSION,
    }


def client_line(f: dict) -> str:
    """« site v1.1.2 · API v1.1.2 · Chrome · Windows », « app Android 1.0.0 (build 7, mise à jour 1a2b3c4d) · … »."""
    if f.get("platform") in ("android", "ios"):
        extra = ", ".join(x for x in (f.get("app_build") and f"build {f['app_build']}",
                                      f.get("bundle") and f"mise à jour {f['bundle']}") if x)
        app = f"app {'Android' if f['platform'] == 'android' else 'iOS'} {f.get('app_version') or '?'}"
        app += f" ({extra})" if extra else ""
    elif f.get("platform") == "web":
        app = f"site {f.get('app_version') or '?'}"
    else:                                   # ancien site ou ancienne app : ne disent rien d'eux-mêmes
        app = "version inconnue"
    return " · ".join(x for x in (app, f"API {f.get('api_version') or '?'}", f.get("os")) if x)


@router.post("/feedback")
async def feedback(body: FeedbackIn, request: Request, db: AsyncSession = Depends(get_db),
                   user: User = Depends(get_current_user)):
    if body.context not in FEEDBACK_CONTEXTS or (body.reason and body.reason not in FEEDBACK_REASONS):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Réponse non reconnue")
    if body.context == "general" and body.reason:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Réponse non reconnue")
    if not body.reason and not (body.text or "").strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Réponse vide")
    if not await feedback_limiter.check(str(user.id)):
        return {"ok": True}
    text = (body.text or "").strip()[:FEEDBACK_MAX.get(body.context, 500)] or None
    fields = client_fields(body.client, request)
    db.add(CmFeedback(user_id=user.id, context=body.context, reason=body.reason, text=text, created_at=utcnow(), **fields))
    await db.commit()
    if body.context == "general" and text:
        await _mail_feedback(db, user, text, client_line(fields))
    return {"ok": True}


async def _admin_emails(db: AsyncSession) -> list[str]:
    return [u.email for u in await memberships.admins(db, "cm")]


async def _mail_feedback(db: AsyncSession, user: User, text: str, versions: str = "") -> None:
    """« Donner mon avis » : copie par e-mail aux admins de cm, avec qui l'a écrit et depuis
    quelle version. Répondre à l'e-mail répond à l'auteur. Envoi en arrière-plan : n'échoue jamais l'enregistrement."""
    to = await _admin_emails(db)
    if not to:
        return
    when = utcnow().strftime("%d/%m/%Y %H:%M UTC")
    body = (f"Nouvel avis sur Chapote CM.\n\n"
            f"De : {user.name} <{user.email}> (compte n° {user.id}, inscrit le {user.created_at:%d/%m/%Y})\n"
            f"Envoyé le : {when}\n" + (f"Depuis : {versions}\n" if versions else "") +
            f"\n{text}\n\nRépondez à cet e-mail pour lui répondre directement.")
    send_account_email(to, f"Avis Chapote CM — {user.name}", body, error_label="cm_feedback_mail", reply_to=user.email)


@router.get("/feedback")
async def list_feedback(limit: int = 100, db: AsyncSession = Depends(get_db),
                        user: User = Depends(memberships.require_admin("cm"))):
    """Dernières réponses (admins de cm)."""
    rows = (await db.execute(select(CmFeedback).order_by(CmFeedback.id.desc()).limit(max(1, min(limit, 500))))).scalars()
    return [{"context": f.context, "reason": f.reason, "text": f.text, "created_at": f.created_at.isoformat(),
             "platform": f.platform, "os": f.os, "app_version": f.app_version, "app_build": f.app_build,
             "bundle": f.bundle, "api_version": f.api_version} for f in rows]


# --------------------------------------------------------------------------
# « Donner mon avis » sans compte (page /avis, visiteur non connecté)
# Anti-robot : Turnstile (clés Chapote), champ piège invisible, délai minimum de saisie, 5 envois par heure et par IP.
# En production, sans clé Turnstile, le formulaire est fermé (404) : jamais de formulaire public sans captcha.
# Rien n'est stocké : le message part par e-mail aux superadmins, « répondre » répond au visiteur.
# --------------------------------------------------------------------------

contact_limiter = RateLimiter("rl:cmcontact:", 5, 3600)
CONTACT_MIN_MS = 3000
_EMAIL_RE = re.compile(r"^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]{2,}$")


def _contact_open() -> bool:
    return not settings.is_production or bool(settings.TURNSTILE_SECRET_KEY and settings.TURNSTILE_SITE_KEY)


class ContactIn(BaseModel):
    name: str = Field("", max_length=80)
    email: str = Field(..., max_length=200)
    message: str = Field(..., max_length=2000)
    website: str = Field("", max_length=200)          # champ piège : invisible pour un humain
    elapsed_ms: int = Field(0, ge=0)
    turnstile_token: Optional[str] = Field(None, max_length=4000)
    client: Optional[ClientInfo] = None


@router.get("/contact-config")
async def contact_config():
    """Pour la page /avis : le formulaire est-il ouvert, et la clé publique Turnstile à afficher."""
    return {"enabled": _contact_open(), "turnstile_site_key": settings.TURNSTILE_SITE_KEY or None}


@router.post("/contact")
async def contact(body: ContactIn, request: Request, db: AsyncSession = Depends(get_db)):
    if not _contact_open():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Formulaire indisponible")
    if body.website.strip() or body.elapsed_ms < CONTACT_MIN_MS:
        return {"ok": True}                              # robot : on ne lui dit rien
    ip = client_ip(request)
    if not await contact_limiter.check(ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop d’envois. Réessayez dans une heure.")
    email, message = body.email.strip(), body.message.strip()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Adresse e-mail incomplète (ex. vous@exemple.fr).")
    if len(message) < 5:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Écrivez votre message.")
    if not await verify_turnstile_token(body.turnstile_token, ip):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Vérification anti-robot échouée. Réessayez.")
    to = await _admin_emails(db)
    if to:
        name = " ".join(body.name.split())[:80] or email.split("@")[0]
        text = (f"Nouvel avis sur Chapote CM, par un visiteur sans compte.\n\n"
                f"De : {name} <{email}>\nEnvoyé le : {utcnow():%d/%m/%Y %H:%M UTC}\n"
                f"Depuis : {client_line(client_fields(body.client, request))}\n\n{message}\n\n"
                f"Répondez à cet e-mail pour lui répondre directement.")
        send_account_email(to, f"Avis Chapote CM (visiteur) — {name}", text, error_label="cm_contact_mail", reply_to=email)
    return {"ok": True}


# --------------------------------------------------------------------------
# Vérification anti-robot de l'inscription dans l'app
# --------------------------------------------------------------------------

TURNSTILE_ORIGIN = "https://challenges.cloudflare.com"

# Page ouverte dans une WebView invisible de l'app : elle sert depuis cm.chapote.fr, seul nom d'hôte autorisé pour le
# widget. Le jeton et les états du widget sont remis à l'app par window.ReactNativeWebView.postMessage, en JSON
# {type: token|error|expired|interactive|no-key}. api.js est chargé par ce script pour signaler un échec de
# chargement (hors ligne) : la CSP interdit les gestionnaires d'événements dans le HTML.
_TURNSTILE_JS = """(() => {
  const box = document.getElementById('t');
  const send = msg => { if (window.ReactNativeWebView) window.ReactNativeWebView.postMessage(JSON.stringify(msg)); };
  const key = box ? box.getAttribute('data-sitekey') : '';
  if (!key) { send({ type: 'no-key' }); return; }
  const s = document.createElement('script');
  s.src = '""" + TURNSTILE_ORIGIN + """/turnstile/v0/api.js?render=explicit';
  s.async = true;
  s.addEventListener('error', () => send({ type: 'error', code: 'load' }));
  s.addEventListener('load', () => {
    if (!window.turnstile) { send({ type: 'error', code: 'load' }); return; }
    window.turnstile.render(box, {
      sitekey: key,
      language: box.getAttribute('data-lang') || 'auto',
      appearance: 'interaction-only',
      'response-field': false,
      callback: token => send({ type: 'token', token }),
      'error-callback': code => { send({ type: 'error', code: String(code || '') }); return true; },
      'expired-callback': () => send({ type: 'expired' }),
      'timeout-callback': () => send({ type: 'error', code: 'timeout' }),
      'before-interactive-callback': () => send({ type: 'interactive' })
    });
  });
  document.head.append(s);
})();
"""

_TURNSTILE_CSP = (f"default-src 'none'; script-src 'self' {TURNSTILE_ORIGIN}; frame-src {TURNSTILE_ORIGIN}; "
                  "connect-src 'self'; style-src 'unsafe-inline'; form-action 'none'; frame-ancestors 'none'; "
                  "base-uri 'none'")


@router.get("/turnstile.js")
async def turnstile_js():
    return Response(_TURNSTILE_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/turnstile", response_class=HTMLResponse)
async def turnstile_page(request: Request):
    """Widget Turnstile de l'onglet « Créer » de l'app. Clé publique seulement si la vérification est possible
    (clé secrète posée aussi) : sinon le script répond « no-key » et l'app inscrit sans jeton."""
    lang = browser_lang(request)
    key = settings.TURNSTILE_SITE_KEY if settings.TURNSTILE_SITE_KEY and settings.TURNSTILE_SECRET_KEY else ""
    body = (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{_tx("Vérification anti-robot", lang)}</title>'
            '<style>html,body{margin:0;background:transparent}'
            '#t{display:flex;justify-content:center;padding:8px 0}</style></head><body>'
            f'<div id="t" data-sitekey="{html.escape(key)}" data-lang="{lang}"></div>'
            '<script src="turnstile.js"></script></body></html>')
    return HTMLResponse(body, headers={"Content-Security-Policy": _TURNSTILE_CSP, "Cache-Control": "no-store",
                                       "Referrer-Policy": "no-referrer"})
