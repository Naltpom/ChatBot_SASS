"""Apps Chapote d'un compte (chapote.fr, cm, music.chapote.fr, emails, outils à venir).

Un compte Chapote = une identité commune ; une adhésion par app (`user_apps` : état, rôle, première et dernière
utilisation ; règles dans services/memberships.py) et une connexion par app (cookie de session limité au site).
On garde aussi l'app par laquelle le compte a été créé (`users.signup_app`).

Le front indique son app par l'en-tête `X-Chapote-App` (défaut : chapote ; l'app mobile « cm-mobile » = cm). Il ne
sert qu'à noter l'usage : les droits d'admin sont fixés par chaque routeur, jamais lus de cet en-tête.
"""
import hmac
from typing import Optional

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.user import User, UserApp

APPS = ("chapote", "music", "cm", "emails")
DEFAULT_APP = "chapote"


def app_from_request(request: Optional[Request]) -> str:
    raw = (request.headers.get("x-chapote-app") if request is not None else None) or DEFAULT_APP
    raw = raw.strip().lower()
    if raw == "cm-mobile":
        return "cm"
    return raw if raw in APPS else DEFAULT_APP


def host_app(request: Optional[Request]) -> Optional[str]:
    """App du site d'où vient la requête, d'après son hôte (cm.chapote.fr, music…, emails…, chapote.fr et l'API de
    chapote.fr) ; None si l'hôte n'est pas reconnu (développement en localhost, tests). Sert à lier une session à
    son site : une connexion par app."""
    if request is None:
        return None
    from urllib.parse import urlparse
    host = (request.headers.get("host") or "").split(":")[0].strip().lower()
    if not host:
        return None
    for app, url in (("cm", settings.CM_URL), ("music", settings.MUSIC_URL), ("emails", settings.EMAILS_URL),
                     ("chapote", settings.API_URL), ("chapote", settings.APP_URL)):
        h = (urlparse(url or "").hostname or "").lower()
        if h and h not in ("localhost", "127.0.0.1") and host == h:
            return app
    return None


def session_app(raw: Optional[str]) -> Optional[str]:
    """App d'une session à partir de `user_sessions.app` (« cm-mobile » = cm)."""
    if not raw:
        return None
    return "cm" if raw == "cm-mobile" else (raw if raw in APPS else None)


async def record_app(db: AsyncSession, user: User, app: str, *, signup: bool = False) -> None:
    """Passage sur une app (connexion, inscription) : adhésion créée selon la règle de l'app (membre, liste d'attente
    de cm, refus d'emails) ou dernière utilisation notée ; app d'inscription si `signup`. Pas de commit."""
    from src.services import memberships
    await memberships.touch(db, user, app, signup=signup)


async def apps_of(db: AsyncSession, user_id: int) -> list[dict]:
    rows = (await db.execute(select(UserApp).where(UserApp.user_id == user_id).order_by(UserApp.first_seen_at))).scalars()
    return [{"app": r.app, "status": r.status, "role": r.role,
             "first_seen_at": r.first_seen_at.isoformat() + "Z",
             "last_seen_at": r.last_seen_at.isoformat() + "Z",
             "joined_at": r.joined_at.isoformat() + "Z" if r.joined_at else None} for r in rows]


def client_ip(request: Request) -> str:
    """IP du visiteur pour les limiteurs. Derrière le nginx de music.chapote.fr ou de
    cm.chapote.fr, toutes les requêtes arrivent du même conteneur : il transmet la vraie IP
    signée par une clé partagée (music : X-Music-Client-IP + X-Music-Proxy-Key =
    MUSIC_INGEST_TOKEN ; cm : X-Cm-Client-IP + X-Cm-Proxy-Key = CM_PROXY_KEY ;
    emails : X-Emails-Client-IP + X-Emails-Proxy-Key = EMAILS_PROXY_KEY).
    Sans clé valable, l'IP vue par uvicorn."""
    for key, ip_header, key_header in (
        (settings.MUSIC_INGEST_TOKEN, "x-music-client-ip", "x-music-proxy-key"),
        (settings.CM_PROXY_KEY, "x-cm-client-ip", "x-cm-proxy-key"),
        (settings.EMAILS_PROXY_KEY, "x-emails-client-ip", "x-emails-proxy-key"),
    ):
        given = request.headers.get(key_header) or ""
        forwarded = (request.headers.get(ip_header) or "").strip()
        if key and forwarded and given and hmac.compare_digest(given, key):
            return forwarded[:64]
    return request.client.host if request.client else "unknown"
