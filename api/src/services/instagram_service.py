"""Client Instagram (API Instagram avec connexion Instagram, Meta) — côté serveur.

Utilisé par cm.chapote.fr. TOUS les appels Instagram passent par ici : le
navigateur ne voit ni la clé secrète de l'app ni les jetons.

Contrats Meta (https://developers.facebook.com/docs/instagram-platform/) :
- Autorisation : www.instagram.com/oauth/authorize (compte professionnel :
  Créateur ou Entreprise). Code (un « #_ » final peut être ajouté par Instagram)
  échangé sur api.instagram.com/oauth/access_token (jeton court, 1 h), puis
  graph.instagram.com/access_token?grant_type=ig_exchange_token (jeton long,
  60 jours), rafraîchi par /refresh_access_token?grant_type=ig_refresh_token
  (jeton d'au moins 24 h, encore valable).
- Publication d'un Reel : POST /{ig-user-id}/media (media_type=REELS, video_url
  PUBLIQUE que Meta télécharge), suivi du conteneur (status_code IN_PROGRESS ->
  FINISHED | ERROR | EXPIRED), puis POST /{ig-user-id}/media_publish.
  100 publications par 24 h et par compte.
- Photo : même chemin avec image_url (JPEG seulement, 8 Mo). Carrousel : un
  conteneur par élément (is_carousel_item=true, image_url, ou media_type=VIDEO +
  video_url), chacun attendu jusqu'à FINISHED, puis media_type=CAROUSEL avec
  children (ids séparés par des virgules) et caption ; un carrousel compte pour une
  seule publication. Story : media_type=STORIES avec image_url ou video_url (vidéo
  de 3 à 60 s, 100 Mo), sans légende ni sticker (lien, sondage, lieu) par l'API.
- Erreurs : {"error": {message, type, code, error_subcode, fbtrace_id}} ;
  code 190 = jeton invalide (à reconnecter) ; 4, 17, 32, 613 = trop de requêtes.
- Désautorisation / suppression des données : `signed_request` signé
  HMAC-SHA256 avec la clé secrète de l'app.

Aucun jeton n'est jamais loggé.
"""
import base64
import hashlib
import hmac
import json
import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import IG_MODE_API, InstagramAccount
from src.services.crypto import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

SCOPE_BASIC = "instagram_business_basic"
SCOPE_PUBLISH = "instagram_business_content_publish"
SCOPE_INSIGHTS = "instagram_business_manage_insights"
SCOPES = f"{SCOPE_BASIC},{SCOPE_PUBLISH},{SCOPE_INSIGHTS}"
# Boîte de réception : demandées seulement quand INSTAGRAM_EXTRA_SCOPES les liste (revue Meta à part).
SCOPE_COMMENTS = "instagram_business_manage_comments"
SCOPE_MESSAGES = "instagram_business_manage_messages"
EXTRA_KNOWN = (SCOPE_COMMENTS, SCOPE_MESSAGES)
REPLY_FIELDS = "id,text,username,from{id,username},timestamp,like_count"
COMMENT_FIELDS = f"id,text,username,from{{id,username}},timestamp,like_count,replies{{{REPLY_FIELDS}}}"
# Boîte de réception : plafonds par vidéo et par passage (pages de 50 ; le passage suivant reprend la vidéo si son
# nombre de commentaires reste au-dessus de celui de cm, services/cm_inbox.py).
COMMENTS_MAX = 1000
REPLIES_MAX = 200
# Réponses incluses dans un commentaire : Instagram en donne une page ; au-delà (lien `paging.next`, ou page pleine),
# elles sont relues par /{comment-id}/replies.
EMBEDDED_REPLIES_PAGE = 25


def missing_scopes(acc) -> list[str]:
    """Permissions que l'app demande maintenant mais que ce compte n'a pas encore données (connecté avant) :
    une reconnexion les ajoute. Vide pour un compte géré par la routine."""
    if getattr(acc, "mode", "api") != "api":
        return []
    have = set((acc.scopes or "").replace(" ", "").split(","))
    return [s for s in scopes().split(",") if s and s not in have]


def scopes() -> str:
    extra = [x.strip() for x in (settings.INSTAGRAM_EXTRA_SCOPES or "").split(",") if x.strip() in EXTRA_KNOWN]
    return ",".join([SCOPES] + extra)


def has_scope(account: InstagramAccount, scope: str) -> bool:
    return scope in [x.strip() for x in (account.scopes or "").split(",")]
PROFILE_FIELDS = "user_id,username,name,account_type,profile_picture_url,followers_count,media_count"
MEDIA_FIELDS = "id,caption,media_type,media_product_type,permalink,thumbnail_url,timestamp,like_count,comments_count"

# Reel : 3 s à 15 min, MP4 ou MOV, 300 Mo au plus (limites Meta).
MIN_DURATION_SEC = 3
MAX_DURATION_SEC = 900
MAX_VIDEO_SIZE = 300 * 1024 * 1024
ALLOWED_MIME = {"video/mp4", "video/quicktime"}
CAPTION_MAX = 2200
HASHTAGS_MAX = 30
# Photo (et image d'un carrousel ou d'une story) : Instagram n'accepte que le JPEG, 8 Mo au plus. PNG et WebP sont
# reçus puis convertis en JPEG par Chapote avant l'envoi (cm_post_store.ensure_jpeg_media).
IMAGE_MIME = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_SIZE = 8 * 1024 * 1024
# Carrousel : 2 à 10 éléments (photos et vidéos mélangées ; les Reels n'en sont pas). La documentation récente de
# Meta parle de 20 : on garde 10, la limite sûre retenue pour cm (user story 48).
CAROUSEL_MIN, CAROUSEL_MAX = 2, 10
# Story vidéo : 3 à 60 s, 100 Mo au plus.
STORY_MIN_SEC = 3
STORY_MAX_SEC = 60
STORY_MAX_VIDEO_SIZE = 100 * 1024 * 1024
# Reel d'essai : partagé aux abonnés automatiquement s'il marche, ou à la main dans l'app Instagram.
TRIAL_STRATEGY = {"auto": "SS_PERFORMANCE", "manual": "MANUAL"}
MENTIONS_MAX = 20

LONG_TOKEN_TTL = timedelta(days=60)
# Rafraîchi quand il expire dans moins de 10 jours.
REFRESH_AHEAD = timedelta(days=10)

_transport: Optional[httpx.AsyncBaseTransport] = None

ERROR_MESSAGES = {
    "invalid_token": "L'autorisation Instagram a expiré ou a été retirée : reconnectez le compte.",
    "rate_limited": "Trop de requêtes vers Instagram. Réessayez dans quelques minutes.",
    "not_professional": "Ce compte Instagram n'est pas un compte professionnel (Créateur ou Entreprise). Passez-le en compte professionnel dans l'app Instagram, puis reconnectez-le.",
    "publish_limit": "Ce compte a atteint la limite de 100 publications par 24 h.",
    "container_error": "Instagram n'a pas pu traiter la vidéo (format, durée ou dimensions refusés).",
    # Photo, carrousel, story : le fichier n'est pas forcément une vidéo.
    "media_error": "Instagram n'a pas pu traiter le fichier (format, durée, dimensions ou proportions refusés).",
    "container_expired": "Instagram a abandonné le traitement de la vidéo. Relancez la publication.",
    "container_timeout": "Instagram n'a pas fini de traiter la vidéo dans l'heure. Relancez la publication.",
    "scope_missing": "Chapote n'a pas reçu l'autorisation de publier sur ce compte : reconnectez-le en acceptant toutes les autorisations.",
    "trial_unavailable": "Instagram n'ouvre pas les Reels d'essai à ce compte : publiez la vidéo en Reel normal, "
                         "ou en Reel d'essai vous-même dans l'app Instagram si le compte y a accès.",
    "access_denied": "Vous avez refusé l'accès : aucun compte n'a été connecté.",
    "network": "Instagram ne répond pas pour le moment. Réessayez dans quelques minutes.",
    # Meta refuse de lire le compte (erreur 100 « Unsupported … request ») : en phase de test, le compte
    # n'a pas de rôle sur l'app (testeur Instagram non ajouté ou invitation pas encore acceptée).
    "no_access": "Ce compte Instagram n'a pas encore accès à Chapote Publisher. Pendant la phase de test, "
                 "seuls les comptes invités comme testeurs peuvent être connectés : demandez une invitation, "
                 "acceptez-la sur instagram.com (Applications et sites web → onglet « Invitations de testeur » → "
                 "Accepter ; elle peut mettre quelques minutes à apparaître), vérifiez que le compte est "
                 "professionnel, puis reconnectez-le.",
    "no_access_reviewed": "Instagram refuse l'accès à ce compte. Vérifiez qu'il s'agit d'un compte professionnel "
                          "(Créateur ou Entreprise), puis reconnectez-le en acceptant toutes les autorisations.",
}


# Erreurs passagères (Meta conseille de réessayer plus tard) : 1 et 2 = erreur temporaire du
# service, 4 / 17 / 32 / 613 = trop de requêtes.
TRANSIENT_CODES = (1, 2, 4, 17, 32, 613)


class InstagramError(Exception):
    def __init__(self, code: str, message: str = "", http_status: int = 0, subcode: Optional[int] = None,
                 transient: bool = False, fbtrace_id: Optional[str] = None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.http_status = http_status
        self.subcode = subcode
        self.transient = transient
        self.fbtrace_id = fbtrace_id

    def log_ref(self) -> str:
        """Pour les logs : code et identifiant de trace Meta (à donner au support Meta)."""
        return f"{self.code}, fbtrace_id={self.fbtrace_id}" if self.fbtrace_id else self.code

    def describe(self) -> str:
        if self.code == "no_access" and settings.INSTAGRAM_APP_REVIEWED:
            return ERROR_MESSAGES["no_access_reviewed"]
        txt = ERROR_MESSAGES.get(self.code)
        if txt is None:
            txt = "Erreur Instagram"
            if self.message:
                txt += f" : {self.message}"
        return txt


class ReconnectRequired(Exception):
    """Le compte doit être reconnecté (jeton expiré, retiré ou illisible)."""


def is_enabled() -> bool:
    return bool(settings.INSTAGRAM_CLIENT_ID and settings.INSTAGRAM_CLIENT_SECRET)


def _client(**kw) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=kw.pop("timeout", 30), transport=_transport, **kw)


def _graph(path: str) -> str:
    return f"{settings.INSTAGRAM_GRAPH_BASE}/{settings.INSTAGRAM_API_VERSION}{path}"


def authorize_url(state: str) -> str:
    params = {
        "client_id": settings.INSTAGRAM_CLIENT_ID,
        "redirect_uri": settings.INSTAGRAM_REDIRECT_URI,
        "response_type": "code",
        "scope": scopes(),
        "state": state,
        # Toujours l'écran de connexion (pour connecter un 2e compte).
        "force_reauth": "true",
    }
    return f"{settings.INSTAGRAM_AUTHORIZE_URL}?{urlencode(params)}"


# --------------------------------------------------------------------------
# Appels HTTP
# --------------------------------------------------------------------------

def _json(resp: httpx.Response) -> dict:
    if not resp.content.strip():
        return {}
    try:
        body = resp.json()
    except ValueError:
        raise InstagramError("invalid_response", f"Réponse non JSON (HTTP {resp.status_code})", resp.status_code)
    return body if isinstance(body, dict) else {}


def _oauth_name(message: str, default: str) -> str:
    """« Insufficient developer role » : le compte n'est pas testeur de l'app en phase de test."""
    return "no_access" if "developer role" in message.lower() else default


def _error(resp: httpx.Response, body: dict) -> InstagramError:
    err = body.get("error")
    if isinstance(err, dict):
        code = err.get("code")
        sub = err.get("error_subcode")
        msg = err.get("error_user_msg") or err.get("message") or ""
        if code == 190 or err.get("type") == "OAuthException" and resp.status_code == 401:
            name = "invalid_token"
        elif code in (4, 17, 32, 613):
            name = "rate_limited"
        elif code == 9 or sub == 2207042:
            name = "publish_limit"
        elif code == 10 or code == 200:
            name = "scope_missing"
        elif code == 100 and str(err.get("message") or "").lower().startswith("unsupported"):
            name = "no_access"         # « Unsupported get request » / « Unsupported request - method type: get »
        else:
            name = f"ig_{code}" if code else f"http_{resp.status_code}"
        transient = name != "invalid_token" and (
            bool(err.get("is_transient")) or code in TRANSIENT_CODES or resp.status_code >= 500)
        return InstagramError(name, msg, resp.status_code, sub, transient=transient,
                              fbtrace_id=err.get("fbtrace_id"))
    if isinstance(err, str):     # format OAuth d'api.instagram.com
        msg = body.get("error_description") or body.get("error_message") or ""
        return InstagramError(_oauth_name(msg, err if err in ERROR_MESSAGES else "oauth_error"), msg, resp.status_code)
    if body.get("error_type"):   # {"error_type": "OAuthException", "code": 400, "error_message": "..."}
        msg = body.get("error_message") or ""
        return InstagramError(_oauth_name(msg, "oauth_error"), msg, resp.status_code)
    return InstagramError(f"http_{resp.status_code}", "", resp.status_code, transient=resp.status_code >= 500)


async def _request(method: str, url: str, *, token: Optional[str] = None, params: Optional[dict] = None,
                   data: Optional[dict] = None) -> dict:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        async with _client() as c:
            resp = await c.request(method, url, params=params, data=data, headers=headers)
    except httpx.TransportError as e:      # réseau coupé, délai dépassé : à réessayer
        raise InstagramError("network", type(e).__name__, 0, transient=True)
    body = _json(resp)
    if resp.status_code >= 400 or (isinstance(body.get("error"), (dict, str)) and body.get("error")) \
            or body.get("error_type"):
        raise _error(resp, body)
    return body


# --------------------------------------------------------------------------
# OAuth
# --------------------------------------------------------------------------

def clean_code(code: str) -> str:
    return code.split("#")[0].strip()


async def exchange_code(code: str) -> dict:
    """Code -> jeton court : {access_token, user_id, permissions}."""
    body = await _request("POST", f"{settings.INSTAGRAM_OAUTH_BASE}/oauth/access_token", data={
        "client_id": settings.INSTAGRAM_CLIENT_ID,
        "client_secret": settings.INSTAGRAM_CLIENT_SECRET,
        "grant_type": "authorization_code",
        "redirect_uri": settings.INSTAGRAM_REDIRECT_URI,
        "code": clean_code(code),
    })
    if isinstance(body.get("data"), list) and body["data"]:   # ancien format
        body = body["data"][0]
    perms = body.get("permissions")
    if isinstance(perms, list):
        perms = ",".join(str(p) for p in perms)
    return {"access_token": body.get("access_token"), "user_id": str(body.get("user_id") or ""),
            "permissions": perms or ""}


async def long_lived_token(short_token: str) -> dict:
    """{access_token, expires_in} (60 jours)."""
    return await _request("GET", f"{settings.INSTAGRAM_GRAPH_BASE}/access_token", params={
        "grant_type": "ig_exchange_token",
        "client_secret": settings.INSTAGRAM_CLIENT_SECRET,
        "access_token": short_token,
    })


async def refresh_token(token: str) -> dict:
    return await _request("GET", f"{settings.INSTAGRAM_GRAPH_BASE}/refresh_access_token", params={
        "grant_type": "ig_refresh_token", "access_token": token,
    })


async def profile(token: str) -> dict:
    return await _request("GET", _graph("/me"), token=token, params={"fields": PROFILE_FIELDS})


async def daily_history(token: str, ig_user_id: str, first: date, last: date) -> list[dict]:
    """Chiffres du compte jour par jour, de `first` à `last` inclus : {day, views (vues du jour),
    followers_gained (nouveaux abonnés du jour, Instagram ne les donne que sur ~30 jours)}.
    Vues : une requête par jour (Instagram ne donne les vues du compte qu'en total sur une période)."""
    out: dict[date, dict] = {}
    day = first
    while day <= last:
        start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        try:
            body = await _request("GET", _graph(f"/{ig_user_id}/insights"), token=token, params={
                "metric": "views", "period": "day", "metric_type": "total_value",
                "since": int(start.timestamp()), "until": int((start + timedelta(days=1)).timestamp())})
            tv = ((body.get("data") or [{}])[0].get("total_value") or {}).get("value")
        except InstagramError:
            tv = None
        out[day] = {"day": day.isoformat(), "views": tv, "followers_gained": None}
        day += timedelta(days=1)
    # Nouveaux abonnés : par fenêtres de 30 jours ; la valeur finie à end_time compte pour la veille.
    w = first
    while w <= last:
        end = min(w + timedelta(days=29), last)
        try:
            body = await _request("GET", _graph(f"/{ig_user_id}/insights"), token=token, params={
                "metric": "follower_count", "period": "day",
                "since": int(datetime(w.year, w.month, w.day, tzinfo=timezone.utc).timestamp()),
                "until": int(datetime(end.year, end.month, end.day, tzinfo=timezone.utc).timestamp()) + 86400})
            for v in (body.get("data") or [{}])[0].get("values") or []:
                d = (datetime.fromisoformat(v["end_time"].replace("+0000", "+00:00")) - timedelta(days=1)).date()
                if d in out and v.get("value") is not None:
                    out[d]["followers_gained"] = int(v["value"])
        except (InstagramError, KeyError, ValueError):
            pass
        w = end + timedelta(days=1)
    return [out[d] for d in sorted(out)]


# --------------------------------------------------------------------------
# Publication d'un Reel
# --------------------------------------------------------------------------

async def create_reel_container(token: str, ig_user_id: str, video_url: str, caption: str,
                                share_to_feed: bool = True, thumb_offset_ms: Optional[int] = None,
                                cover_url: Optional[str] = None, collaborators: Optional[list] = None,
                                trial: Optional[str] = None) -> str:
    data = {"media_type": "REELS", "video_url": video_url, "caption": caption or "",
            "share_to_feed": "true" if share_to_feed else "false"}
    if trial in ("auto", "manual"):    # Reel d'essai : montré d'abord aux non-abonnés
        data["trial_params"] = json.dumps({"graduation_strategy": TRIAL_STRATEGY[trial]})
    if collaborators:
        data["collaborators"] = json.dumps(list(collaborators)[:3])
    if cover_url:
        data["cover_url"] = cover_url              # image personnalisée (prioritaire sur thumb_offset)
    elif thumb_offset_ms is not None:
        data["thumb_offset"] = str(int(thumb_offset_ms))
    body = await _request("POST", _graph(f"/{ig_user_id}/media"), token=token, data=data)
    if not body.get("id"):
        raise InstagramError("invalid_response", "Identifiant de conteneur absent")
    return str(body["id"])


async def create_media_container(token: str, ig_user_id: str, *, media_type: Optional[str] = None,
                                 image_url: Optional[str] = None, video_url: Optional[str] = None,
                                 caption: Optional[str] = None, carousel_item: bool = False,
                                 children: Optional[list[str]] = None,
                                 collaborators: Optional[list] = None) -> str:
    """Conteneur d'une photo (image_url), d'un élément de carrousel (carousel_item ; vidéo : media_type=VIDEO),
    d'un carrousel (media_type=CAROUSEL + children) ou d'une story (media_type=STORIES + image_url ou video_url).
    Ni légende ni collaborateurs sur un élément de carrousel ou une story (Instagram ne les prend pas)."""
    data: dict = {}
    if media_type:
        data["media_type"] = media_type
    if carousel_item:
        data["is_carousel_item"] = "true"
    if image_url:
        data["image_url"] = image_url
    if video_url:
        data["video_url"] = video_url
    if children:
        data["children"] = ",".join(children)
    if not carousel_item and media_type != "STORIES":
        if caption is not None:
            data["caption"] = caption
        if collaborators:
            data["collaborators"] = json.dumps(list(collaborators)[:3])
    body = await _request("POST", _graph(f"/{ig_user_id}/media"), token=token, data=data)
    if not body.get("id"):
        raise InstagramError("invalid_response", "Identifiant de conteneur absent")
    return str(body["id"])


async def publishing_quota(token: str, ig_user_id: str) -> Optional[tuple[int, int]]:
    """(publications des dernières 24 h, limite) ; None si Instagram ne répond pas clairement."""
    body = await _request("GET", _graph(f"/{ig_user_id}/content_publishing_limit"), token=token,
                          params={"fields": "quota_usage,config"})
    row = (body.get("data") or [{}])[0]
    usage, total = row.get("quota_usage"), (row.get("config") or {}).get("quota_total")
    if isinstance(usage, int) and isinstance(total, int) and total > 0:
        return usage, total
    return None


async def container_status(token: str, container_id: str) -> dict:
    """{status_code: IN_PROGRESS | FINISHED | ERROR | EXPIRED | PUBLISHED, status}."""
    return await _request("GET", _graph(f"/{container_id}"), token=token,
                          params={"fields": "status_code,status"})


async def publish_container(token: str, ig_user_id: str, container_id: str) -> str:
    body = await _request("POST", _graph(f"/{ig_user_id}/media_publish"), token=token,
                          data={"creation_id": container_id})
    if not body.get("id"):
        raise InstagramError("invalid_response", "Identifiant de publication absent")
    return str(body["id"])


async def media_info(token: str, media_id: str) -> dict:
    return await _request("GET", _graph(f"/{media_id}"), token=token,
                          params={"fields": "id,permalink,timestamp"})


# --------------------------------------------------------------------------
# Statistiques
# --------------------------------------------------------------------------

async def recent_media(token: str, ig_user_id: str, limit: int = 50) -> list[dict]:
    body = await _request("GET", _graph(f"/{ig_user_id}/media"), token=token,
                          params={"fields": MEDIA_FIELDS, "limit": str(limit)})
    return [m for m in (body.get("data") or []) if isinstance(m, dict)]


async def all_media(token: str, ig_user_id: str, max_items: int = 500) -> list[dict]:
    """Toutes les publications du compte (pages de 100), jusqu'à `max_items`."""
    out: list[dict] = []
    params = {"fields": MEDIA_FIELDS, "limit": "100"}
    while len(out) < max_items:
        body = await _request("GET", _graph(f"/{ig_user_id}/media"), token=token, params=params)
        out += [m for m in (body.get("data") or []) if isinstance(m, dict)]
        after = ((body.get("paging") or {}).get("cursors") or {}).get("after")
        if not after or not (body.get("paging") or {}).get("next"):
            break
        params = {**params, "after": after}
    return out[:max_items]


def _insight_values(body: dict) -> dict:
    out: dict[str, Any] = {}
    for item in body.get("data") or []:
        vals = item.get("values") or []
        if item.get("name") and vals:
            out[item["name"]] = vals[0].get("value")
        elif item.get("name") and "total_value" in item:
            out[item["name"]] = (item["total_value"] or {}).get("value")
    return out


async def media_insights(token: str, media_id: str, *, account: str = "", product_type: Optional[str] = None) -> dict:
    """{views, shares, saved, reach, ig_reels_avg_watch_time, total_interactions} d'une publication (valeurs à vie).
    Instagram refuse toute la requête si UN des chiffres n'existe pas pour ce média (anciens Reels, certaines
    musiques) : on redemande alors chaque chiffre seul (portée comprise), avec « plays » (ancien compteur) en secours
    des vues. Trop de requêtes, permission absente, jeton refusé : l'erreur remonte (rien n'est redemandé). Les
    chiffres des bilans (_extra_insights) partent toujours dans une requête à part ; `account` (id Instagram du
    compte) et `product_type` (media_product_type) servent à ne demander que ce qui a un sens pour ce compte et ce
    média."""
    try:
        out = _insight_values(await _request("GET", _graph(f"/{media_id}/insights"), token=token,
                                             params={"metric": "views,shares,saved,reach"}))
    except InstagramError as e:
        if e.code in ("invalid_token", "rate_limited", "scope_missing"):
            raise
        out = {}
        for metric in ("views", "shares", "saved", "reach", "plays"):
            if metric == "plays" and out.get("views") is not None:
                continue
            try:
                out.update(_insight_values(await _request("GET", _graph(f"/{media_id}/insights"), token=token,
                                                          params={"metric": metric})))
            except InstagramError as e2:
                if e2.code in ("invalid_token", "rate_limited"):
                    raise
        if out.get("views") is None and out.get("plays") is not None:
            out["views"] = out["plays"]
    out.update(await _extra_insights(token, media_id, account, product_type))
    return out


# Chiffres en plus pour les bilans des routines (docs/CM_ROUTINES.md §11), demandés à part pour qu'un refus ne
# change jamais la requête principale (views,shares,saved,reach) : temps moyen regardé d'un Reel (ms) et total des
# interactions. ig_reels_avg_watch_time n'est demandé que pour un Reel (refusé pour une vidéo du fil). Instagram
# refuse toute la requête si un chiffre n'existe pas pour ce média : chacun est alors redemandé seul. Seul un refus
# du chiffre lui-même (erreur #100, définitive) compte ; trop de requêtes, panne, réseau ou permission absente ne
# comptent jamais et arrêtent la lecture des chiffres en plus de ce média. Un chiffre refusé EXTRA_OFF_AFTER fois de
# suite POUR UN COMPTE (jamais accepté entre-temps) n'est plus demandé pour ce compte pendant EXTRA_OFF_FOR, pour ne
# pas doubler ses appels ; les autres comptes ne sont pas touchés.
EXTRA_METRICS = ("ig_reels_avg_watch_time", "total_interactions")
REELS_ONLY_METRICS = ("ig_reels_avg_watch_time",)
EXTRA_OFF_AFTER = 20
EXTRA_OFF_FOR = timedelta(hours=24)
_extra_fails: dict[tuple[str, str], int] = {}
_extra_off_until: dict[tuple[str, str], datetime] = {}


def _extra_on(key: tuple[str, str]) -> bool:
    until = _extra_off_until.get(key)
    if until is None:
        return True
    if until <= utcnow():
        _extra_off_until.pop(key, None)
        _extra_fails[key] = 0
        return True
    return False


def _metric_refused(e: "InstagramError") -> bool:
    """Refus définitif du chiffre demandé (« (#100) metric[0] must be one of… », « not supported… »)."""
    return e.code == "ig_100" and not e.transient


async def _extra_insights(token: str, media_id: str, account: str = "", product_type: Optional[str] = None) -> dict:
    metrics = [m for m in EXTRA_METRICS
               if _extra_on((account, m)) and not (m in REELS_ONLY_METRICS and product_type not in (None, "REELS"))]
    if not metrics:
        return {}

    async def ask(names: list[str]) -> dict:
        got = _insight_values(await _request("GET", _graph(f"/{media_id}/insights"), token=token,
                                             params={"metric": ",".join(names)}))
        for m in names:
            _extra_fails[(account, m)] = 0
        return {k: v for k, v in got.items() if k in names}

    def refused(metric: str, e: "InstagramError") -> None:
        key = (account, metric)
        _extra_fails[key] = _extra_fails.get(key, 0) + 1
        if _extra_fails[key] >= EXTRA_OFF_AFTER:
            _extra_off_until[key] = utcnow() + EXTRA_OFF_FOR
            logger.info("instagram : chiffre %s refusé %s fois de suite pour le compte %s, plus demandé pendant "
                        "24 h (%s)", metric, _extra_fails[key], account or "?", e.code)

    try:
        return await ask(metrics)
    except InstagramError as e:
        if e.code == "invalid_token":
            raise
        if not _metric_refused(e):          # trop de requêtes, panne, permission : rien compté, rien redemandé
            return {}
        if len(metrics) == 1:
            refused(metrics[0], e)
            return {}
    out: dict[str, Any] = {}
    for metric in metrics:
        try:
            out.update(await ask([metric]))
        except InstagramError as e:
            if e.code == "invalid_token":
                raise
            if not _metric_refused(e):
                break
            refused(metric, e)
    return out


# Audience : abonnés en ligne par heure (« online_followers », période « lifetime »). Instagram rend un objet
# {"0": n, …, "23": n} par jour (heures dans le fuseau du Pacifique, America/Los_Angeles) ; rien sous 100 abonnés.
ONLINE_FOLLOWERS_TZ = "America/Los_Angeles"


async def online_followers(token: str, ig_user_id: str) -> dict:
    """{"hours": {"0".."23": n} | None, "end_time": str | None, "days": [{end_time, hours}]} : jours rendus par
    Instagram (du plus ancien au plus récent) ; `hours` = le dernier jour non vide."""
    body = await _request("GET", _graph(f"/{ig_user_id}/insights"), token=token,
                          params={"metric": "online_followers", "period": "lifetime"})
    days: list[dict] = []
    for item in body.get("data") or []:
        if not isinstance(item, dict) or item.get("name") != "online_followers":
            continue
        vals = list(item.get("values") or [])
        if not vals and isinstance(item.get("total_value"), dict):
            vals = [{"value": item["total_value"].get("value")}]
        for v in vals:
            if not isinstance(v, dict):
                continue
            hours = v.get("value")
            if isinstance(hours, dict):
                clean = {str(int(h)): int(n) for h, n in hours.items()
                         if str(h).isdigit() and 0 <= int(h) <= 23 and isinstance(n, (int, float))}
            else:
                clean = {}
            days.append({"end_time": v.get("end_time"), "hours": clean or None})
    last = next((d for d in reversed(days) if d["hours"]), None)
    return {"hours": last["hours"] if last else None, "end_time": last["end_time"] if last else None, "days": days}


# Droits musicaux : contrôle fait par Instagram sur chaque vidéo (champ `copyright_check_information` de l'objet
# IG Media). Jamais ajouté à MEDIA_FIELDS : un refus de ce champ casserait tout le relevé des chiffres.
COPYRIGHT_FIELDS = "id,timestamp,permalink,media_type,media_product_type,copyright_check_information"
COPYRIGHT_LIST_FIELDS = "id,timestamp,permalink,media_type,media_product_type"


def copyright_view(m: dict) -> dict:
    """Une vidéo -> {media_id, permalink, published_at, media_type, field_present, check_status, matches_found,
    matches[{title, author, actions}], titles, actions, muted, blocked, field_refused}. Champ absent (pas rendu par
    Instagram pour ce média) : field_present False, check_status None : pas une alerte ; field_refused True : Instagram
    a refusé le champ pour ce média (inconnu, pas « propre »)."""
    c = m.get("copyright_check_information")
    present = isinstance(c, dict)
    st = (c.get("status") or {}) if present and isinstance(c.get("status"), dict) else {}
    matches, titles, actions = [], [], set()
    for x in (c.get("copyright_matches") or []) if present else []:
        if not isinstance(x, dict):
            continue
        acts = sorted({str(a.get("action") or "").upper() for a in
                       ((x.get("owner_copyright_policy") or {}).get("actions") or []) if isinstance(a, dict)} - {""})
        matches.append({"title": x.get("content_title"), "author": x.get("author"), "actions": acts})
        titles.append(x.get("content_title") or x.get("author") or "?")
        actions.update(acts)
    return {"media_id": str(m.get("id") or ""), "permalink": m.get("permalink"), "published_at": m.get("timestamp"),
            "media_type": m.get("media_type"), "media_product_type": m.get("media_product_type"),
            "field_present": present, "field_refused": bool(m.get("_field_refused")),
            "check_status": st.get("status") if present else None,
            "matches_found": st.get("matches_found") if present else None, "matches": matches, "titles": titles,
            "actions": sorted(actions), "muted": "MUTE" in actions, "blocked": "BLOCK" in actions}


async def copyright_one(token: str, media_id: str) -> dict:
    return await _request("GET", _graph(f"/{media_id}"), token=token, params={"fields": COPYRIGHT_FIELDS})


def _field_refused(e: "InstagramError") -> bool:
    """Instagram refuse le champ lui-même (« (#100) Tried accessing nonexisting field… ») : erreur #100 définitive,
    hors « Unsupported get request » (no_access : objet introuvable ou inaccessible)."""
    return e.code == "ig_100" and not e.transient


async def copyright_media(token: str, media_id: str) -> dict:
    """Une vidéo avec son contrôle des droits. Champ refusé pour elle : relue sans le champ, rendue avec
    `_field_refused` True (field_present False). Vidéo introuvable : InstagramError no_access (ou ig_100 à la
    relecture) ; permission absente : scope_missing ; le reste remonte tel quel."""
    try:
        return await copyright_one(token, media_id)
    except InstagramError as e:
        if not _field_refused(e):
            raise
    m = await _request("GET", _graph(f"/{media_id}"), token=token, params={"fields": COPYRIGHT_LIST_FIELDS})
    return {**m, "_field_refused": True}


async def copyright_recent(token: str, ig_user_id: str, since: datetime, max_items: int = 100,
                           field_off: bool = False) -> dict:
    """Vidéos publiées depuis `since` (UTC naïf) avec leur contrôle des droits (`max_items` VIDÉOS au plus : photos
    et carrousels ne comptent pas). Liste lue avec le champ ; si Instagram refuse la liste à cause de lui, liste
    relue sans le champ puis chaque vidéo lue seule (champ refusé pour une vidéo : rendue sans, `_field_refused`
    True). `field_off` (champ déjà refusé partout pour ce compte) : liste sans le champ seulement, aucune lecture une à
    une. Une erreur qui n'est pas un refus du champ (trop de requêtes, panne, réseau, permission) remonte : jamais une
    vidéo présentée « sans le champ » à cause d'une panne.
    -> {"media": [...], "field_refused": bool, "field_refused_everywhere": bool, "truncated": bool}."""
    def _is_video(m):
        return m.get("media_type") == "VIDEO" or m.get("media_product_type") == "REELS"

    async def _list(fields):
        out, params, truncated = [], {"fields": fields, "limit": "50"}, False
        while True:
            body = await _request("GET", _graph(f"/{ig_user_id}/media"), token=token, params=params)
            page = [m for m in (body.get("data") or []) if isinstance(m, dict)]
            stop = False
            for m in page:
                ts = _parse_ts(m.get("timestamp"))
                if ts is not None and ts < since:
                    stop = True           # liste du plus récent au plus ancien
                    break
                if not _is_video(m):
                    continue
                if len(out) >= max_items:
                    stop = truncated = True
                    break
                out.append(m)
            after = ((body.get("paging") or {}).get("cursors") or {}).get("after")
            if stop or not page or not after or not (body.get("paging") or {}).get("next"):
                break
            params = {**params, "after": after}
        return out, truncated

    if not field_off:
        try:
            media, truncated = await _list(COPYRIGHT_FIELDS)
            return {"media": media, "field_refused": False, "field_refused_everywhere": False, "truncated": truncated}
        except InstagramError as e:
            if not _field_refused(e):
                raise
    media, truncated = await _list(COPYRIGHT_LIST_FIELDS)
    if field_off:
        return {"media": [{**m, "_field_refused": True} for m in media], "field_refused": True,
                "field_refused_everywhere": True, "truncated": truncated}
    out, accepted = [], 0
    for m in media:
        try:
            out.append(await copyright_one(token, str(m["id"])))
            accepted += 1
        except InstagramError as e:
            if not _field_refused(e):
                raise
            out.append({**m, "_field_refused": True})
    return {"media": out, "field_refused": True, "field_refused_everywhere": bool(media) and accepted == 0,
            "truncated": truncated}


def _parse_ts(value) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%S%z").astimezone(timezone.utc).replace(tzinfo=None)
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Jetons stockés
# --------------------------------------------------------------------------

def apply_long_token(account: InstagramAccount, tok: dict, now: Optional[datetime] = None) -> None:
    now = now or utcnow()
    account.access_token_enc = encrypt_secret(tok["access_token"])
    ttl = int(tok.get("expires_in") or LONG_TOKEN_TTL.total_seconds())
    account.access_token_expires_at = now + timedelta(seconds=ttl)
    account.needs_reconnect = False


def clear_tokens(account: InstagramAccount) -> None:
    account.access_token_enc = None
    account.access_token_expires_at = None


def can_publish(account: InstagramAccount) -> bool:
    if account.mode != IG_MODE_API:
        return True
    return SCOPE_PUBLISH in (account.scopes or "").split(",")


async def valid_token(db: AsyncSession, account: InstagramAccount) -> str:
    """Jeton valable (mode api). Expiré ou illisible => « à reconnecter »."""
    if account.mode != IG_MODE_API or account.revoked_at is not None:
        raise ReconnectRequired("compte sans jeton")
    token = decrypt_secret(account.access_token_enc) if account.access_token_enc else None
    if not token or (account.access_token_expires_at and account.access_token_expires_at <= utcnow()):
        account.needs_reconnect = True
        await db.commit()
        raise ReconnectRequired("jeton expiré")
    return token


async def refresh_if_due(db: AsyncSession, account: InstagramAccount) -> None:
    """Rafraîchit le jeton long s'il expire bientôt (tâche planifiée)."""
    if account.mode != IG_MODE_API or account.revoked_at is not None or account.needs_reconnect:
        return
    if account.access_token_expires_at and account.access_token_expires_at - REFRESH_AHEAD > utcnow():
        return
    locked = (await db.execute(
        select(InstagramAccount).where(InstagramAccount.id == account.id).with_for_update()
    )).scalar_one_or_none() or account
    try:
        token = await valid_token(db, locked)
        tok = await refresh_token(token)
    except ReconnectRequired:
        return
    except InstagramError as e:
        if e.code in ("invalid_token", "oauth_error"):
            if e.code == "invalid_token":     # jeton refusé par Meta : effacé (confidentialité, section 7)
                clear_tokens(locked)          # oauth_error (erreur OAuth non reconnue, config…) : gardé
            locked.needs_reconnect = True
            await db.commit()
        logger.warning("Instagram : rafraîchissement du compte %s en échec (%s)", locked.id, e.code)
        return
    if tok.get("access_token"):
        apply_long_token(locked, tok)
        await db.commit()
        logger.info("Instagram : jeton rafraîchi pour le compte %s", locked.id)


# --------------------------------------------------------------------------
# Désautorisation / suppression des données (rappels Meta)
# --------------------------------------------------------------------------

def _b64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def parse_signed_request(signed: str) -> Optional[dict]:
    """Payload d'un signed_request Meta si la signature est bonne, sinon None."""
    secret = settings.INSTAGRAM_CLIENT_SECRET
    if not secret or not signed or "." not in signed:
        return None
    sig, payload = signed.split(".", 1)
    try:
        expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(_b64(sig), expected):
            return None
        data = json.loads(_b64(payload))
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


# --------------------------------------------------------------------------
# Commentaires et messages (permissions manage_comments / manage_messages)
# --------------------------------------------------------------------------

async def _pages(url: str, token: str, params: dict, max_items: Optional[int]) -> list[dict]:
    """Toutes les pages d'une liste du Graph (curseur `after` tant que `paging.next` existe), `max_items` au plus ;
    `max_items` None : la première page seulement."""
    out: list[dict] = []
    while True:
        body = await _request("GET", url, token=token, params=params)
        out += [c for c in (body.get("data") or []) if isinstance(c, dict)]
        if max_items is None:
            return out
        paging = body.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after")
        if len(out) >= max_items or not after or not paging.get("next"):
            return out[:max_items]
        params = {**params, "after": after}


async def media_comments(token: str, media_id: str, limit: int = 50, max_items: Optional[int] = None) -> list[dict]:
    """Commentaires d'un média, avec la première page de leurs réponses. Par défaut la première page (`limit`)
    seulement : vidéos récentes relues à chaque passage et à chaque webhook, 1 appel par vidéo ; `max_items`
    (COMMENTS_MAX) : toutes les pages, `max_items` au plus (relecture complète, services/cm_inbox._read_videos)."""
    return await _pages(_graph(f"/{media_id}/comments"), token, {"fields": COMMENT_FIELDS, "limit": str(limit)},
                        max_items)


def replies_truncated(comment: dict) -> bool:
    """Les réponses incluses dans le commentaire ne sont qu'une partie : lien de page suivante, ou page pleine."""
    rep = comment.get("replies") or {}
    return bool((rep.get("paging") or {}).get("next")) or len(rep.get("data") or []) >= EMBEDDED_REPLIES_PAGE


async def comment_replies(token: str, comment_id: str, limit: int = 50, max_items: int = REPLIES_MAX) -> list[dict]:
    """Toutes les réponses d'un commentaire (/{comment-id}/replies, toutes les pages, `max_items` au plus)."""
    return await _pages(_graph(f"/{comment_id}/replies"), token, {"fields": REPLY_FIELDS, "limit": str(limit)},
                        max_items)


async def reply_comment(token: str, comment_id: str, text: str) -> str:
    body = await _request("POST", _graph(f"/{comment_id}/replies"), token=token, data={"message": text})
    return str(body.get("id") or "")


async def hide_comment(token: str, comment_id: str, hide: bool = True) -> None:
    await _request("POST", _graph(f"/{comment_id}"), token=token, data={"hide": "true" if hide else "false"})


async def private_reply(token: str, ig_user_id: str, comment_id: str, text: str) -> str:
    """Réponse privée à un commentaire (7 jours après le commentaire, une seule fois)."""
    body = await _request("POST", _graph(f"/{ig_user_id}/messages"), token=token,
                          data={"recipient": json.dumps({"comment_id": comment_id}), "message": json.dumps({"text": text})})
    return str(body.get("message_id") or "")


async def conversations(token: str, ig_user_id: str, limit: int = 25) -> list[dict]:
    body = await _request("GET", _graph(f"/{ig_user_id}/conversations"), token=token, params={
        "platform": "instagram", "limit": str(limit),
        "fields": "id,updated_time,participants,messages.limit(1){id,message,from,created_time}"})
    return [c for c in (body.get("data") or []) if isinstance(c, dict)]


async def conversation_with(token: str, ig_user_id: str, user_id: str) -> list[dict]:
    """Conversation du compte avec une personne (son id Instagram, celui du commentaire), [] si aucune."""
    body = await _request("GET", _graph(f"/{ig_user_id}/conversations"), token=token, params={
        "platform": "instagram", "user_id": str(user_id), "fields": "id,messages.limit(5){id,from,created_time}"})
    return [c for c in (body.get("data") or []) if isinstance(c, dict)]


async def conversation_messages(token: str, conversation_id: str, limit: int = 30) -> list[dict]:
    body = await _request("GET", _graph(f"/{conversation_id}"), token=token,
                          params={"fields": f"messages.limit({int(limit)}){{id,message,from,created_time}}"})
    return [m for m in ((body.get("messages") or {}).get("data") or []) if isinstance(m, dict)]


async def subscribe_messages(token: str) -> bool:
    """Abonne le compte aux webhooks « messages » de l'app (messages privés en direct). Idempotent."""
    body = await _request("POST", _graph("/me/subscribed_apps"), token=token, data={"subscribed_fields": "messages"})
    return bool(body.get("success"))


async def send_message(token: str, ig_user_id: str, recipient_id: str, text: str) -> str:
    body = await _request("POST", _graph(f"/{ig_user_id}/messages"), token=token,
                          data={"recipient": json.dumps({"id": recipient_id}), "message": json.dumps({"text": text})})
    return str(body.get("message_id") or "")


# --------------------------------------------------------------------------
# Routine : messages privés par id de la personne, pièces jointes, commentaire d'appel sous ses propres Reels
# (docs/CM_ROUTINES.md, « Messages privés et commentaire d'appel »)
# --------------------------------------------------------------------------

DM_LOOKUP_MAX = 50
_NODE_ID = re.compile(r"[0-9A-Za-z_-]+")


def _node(node_id) -> str:
    """Id placé dans le CHEMIN d'un appel Graph : lettres, chiffres, « _ » et « - » seulement. Sinon un « / », « ? » ou
    « # » choisirait un autre nœud ou d'autres paramètres avec le jeton du compte (les routeurs valident déjà ;
    garde-fou du client)."""
    s = str(node_id or "")
    if not _NODE_ID.fullmatch(s):
        raise InstagramError("invalid_id", "Identifiant Instagram invalide.", 400)
    return s


def _participant_ids(cv: dict) -> set[str]:
    return {str(p.get("id")) for p in ((cv.get("participants") or {}).get("data") or [])
            if isinstance(p, dict) and p.get("id")}


async def conversation_with_messages(token: str, ig_user_id: str, user_id: str,
                                     limit: int = DM_LOOKUP_MAX) -> tuple[Optional[str], list[dict]]:
    """Conversation du compte avec une personne (son id Instagram, celui du commentaire) : (id, messages du plus
    récent au plus ancien, pièces jointes comprises) ; (None, []) si elle n'a jamais écrit au compte. Seule une
    conversation dont `user_id` est PARTICIPANT est retenue : jamais le fil d'une autre personne (filtre ignoré par
    Graph, id d'un autre espace…), qui donnerait ses messages et sa fenêtre de 24 h."""
    body = await _request("GET", _graph(f"/{_node(ig_user_id)}/conversations"), token=token, params={
        "platform": "instagram", "user_id": str(user_id),
        "fields": f"id,participants,messages.limit({int(limit)}){{id,message,from,created_time,attachments}}"})
    who = str(user_id)
    cv = next((c for c in (body.get("data") or []) if isinstance(c, dict) and who in _participant_ids(c)), None)
    if cv is None:
        return None, []
    msgs = [m for m in ((cv.get("messages") or {}).get("data") or []) if isinstance(m, dict)]
    return (str(cv.get("id")) if cv.get("id") else None), msgs


async def user_follows_business(token: str, user_id: str) -> Optional[bool]:
    """La personne suit-elle le compte ? (`is_user_follow_business` de l'API des profils : Instagram ne répond
    qu'après son consentement, c.-à-d. après qu'elle a écrit au compte ; sinon erreur 230, levée ici.)"""
    body = await _request("GET", _graph(f"/{_node(user_id)}"), token=token, params={"fields": "is_user_follow_business"})
    v = body.get("is_user_follow_business")
    return v if isinstance(v, bool) else None


async def send_attachment(token: str, ig_user_id: str, recipient_id: str, kind: str, url: str) -> str:
    """Message privé avec une pièce jointe par lien (`image`, `file` = PDF) : Instagram télécharge le fichier."""
    body = await _request("POST", _graph(f"/{ig_user_id}/messages"), token=token, data={
        "recipient": json.dumps({"id": recipient_id}),
        "message": json.dumps({"attachment": {"type": kind, "payload": {"url": url}}})})
    return str(body.get("message_id") or "")


async def comment_media(token: str, media_id: str, text: str) -> str:
    """Commentaire de premier niveau du compte sous l'une de ses publications → id du commentaire."""
    body = await _request("POST", _graph(f"/{_node(media_id)}/comments"), token=token, data={"message": text})
    return str(body.get("id") or "")


async def pin_comment(token: str, comment_id: str) -> bool:
    """Épingler un commentaire : non documenté par l'API Instagram (essai ; souvent refusé). Vrai si accepté."""
    body = await _request("POST", _graph(f"/{_node(comment_id)}"), token=token, data={"is_pinned": "true"})
    return bool(body.get("success"))


def _clean_username(u: str) -> str:
    u = u.strip().lstrip("@").strip()
    if not u or any(c.isspace() for c in u) or len(u) > 30:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Nom d'utilisateur Instagram invalide.")
    return u
