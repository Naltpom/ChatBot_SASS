"""Connexion Instagram et Threads pendant la phase de test des apps Meta : avis aux admins de cm.

Tant que Meta n'a pas validé l'app, seuls les comptes invités comme testeurs (App Dashboard → Rôles de l'app) et qui
ont accepté l'invitation peuvent se connecter. Un refus de Meta à la connexion prévient les admins de cm (type
`meta_tester` : cloche, téléphones, navigateurs), une fois par personne et par plateforme sur 24 h. Quand Meta arrête
la personne avant que Chapote connaisse son pseudo, elle peut l'envoyer elle-même depuis l'écran d'erreur.

Le nom et l'e-mail de la personne ne partent qu'aux admins de cm. Aucun jeton ni code n'est loggé ni envoyé.
"""
from __future__ import annotations

import re
from typing import Optional

from fastapi import HTTPException, status

from src.core.config import settings
from src.services import cm_oauth
from src.services import cm_push
from src.services import memberships
from src.services.rate_limit import RateLimiter

PLATFORMS = ("instagram", "threads")
LABEL = {"instagram": "Instagram", "threads": "Threads"}
TESTER_CODE = "meta_tester"
USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")
ERROR_MAX = 300
DAY = 24 * 3600

notice_limiter = RateLimiter("rl:metatester:", 1, DAY)
username_limiter = RateLimiter("rl:metatesteruser:", 1, DAY)
report_limiter = RateLimiter("rl:metatesterreport:", 5, 3600)

INVALID_USERNAME = "Pseudo invalide : lettres, chiffres, points et tirets bas, 30 caractères au plus."
TOO_MANY = "Trop d'envois : réessayez dans une heure."


def is_tester_error(platform: str, code: str) -> bool:
    """Refus de Meta qui veut dire « compte pas (encore) testeur de l'app » pendant la phase de test."""
    if platform == "threads":
        return code == "not_tester" or (code == "no_access" and not settings.THREADS_APP_REVIEWED)
    return code == "no_access" and not settings.INSTAGRAM_APP_REVIEWED


def clean_username(raw: Optional[str]) -> Optional[str]:
    """Pseudo Instagram ou Threads sans « @ » ni espaces, ou None s'il n'a pas la forme d'un pseudo."""
    name = (raw or "").strip().lstrip("@").strip()
    return name if USERNAME_RE.fullmatch(name) else None


def _short(text: Optional[str]) -> str:
    return " ".join((text or "").split())[:ERROR_MAX]


async def notify_admins(db, platform: str, user, *, error: str, username: Optional[str]) -> int:
    """Avis aux admins de cm (sans e-mail). Rend le nombre d'admins prévenus. Valide la session `db`."""
    label = LABEL[platform]
    who = f"{user.name or user.email} ({user.email})"
    handle = f"@{username}" if username else None
    error = _short(error)

    def title(lang: Optional[str]) -> str:
        if lang == "en":
            return f"{label} connection refused: tester account?"
        return f"Connexion {label} refusée : compte testeur ?"

    def body(lang: Optional[str]) -> str:
        if lang == "en":
            account = handle or "username unknown"
            hint = "check on Meta (App Dashboard → App roles) that this account is invited as a tester."
            return f"{who} · {account} · {error or 'no details'} · {hint}"
        account = handle or "pseudo inconnu"
        hint = "vérifier sur Meta (App Dashboard → Rôles de l'app) que ce compte est invité comme testeur."
        return f"{who} · {account} · {error or 'sans détail'} · {hint}"

    admins = await memberships.admins(db, "cm")
    data = {"platform": platform, "user_id": user.id, "username": username, "error": error}
    for admin in admins:
        await cm_push.notify_person(db, admin.id, "meta_tester", title=title, body=body, data=data,
                                    link=f"/admin/utilisateurs/{user.id}", email=False)
    return len(admins)


async def connect_refused(db, platform: str, user, error, *, username: Optional[str] = None) -> HTTPException:
    """Refus de Meta à l'échange du code (`error` : InstagramError ou MetaError) : avis aux admins (une fois par
    personne et par plateforme sur 24 h), puis l'erreur à renvoyer. Compte pas testeur : détail
    `{code: "meta_tester", message, platform, username_known}`, que l'écran d'erreur lit pour montrer la page
    d'invitation ; sinon l'erreur Meta habituelle."""
    if await notice_limiter.check(f"{platform}:{user.id}"):
        await notify_admins(db, platform, user, error=f"{error.code} : {error.message}".rstrip(" :"),
                            username=username)
    http = cm_oauth.meta_http(error)
    if not is_tester_error(platform, error.code):
        return http
    return HTTPException(http.status_code, {"code": TESTER_CODE, "message": error.describe(), "platform": platform,
                                            "username_known": bool(username)})


async def report(db, platform: str, user, *, error: Optional[str], username: Optional[str]) -> bool:
    """Échec signalé par l'écran d'erreur : erreur rendue par Meta au retour de l'autorisation, et pseudo donné par
    la personne. Sans pseudo, même limite que les refus vus par l'API ; avec, un avis par pseudo et par 24 h.
    Rend vrai si les admins ont été prévenus. 400 pour un pseudo mal formé, 429 au-delà de 5 envois par heure."""
    name = None
    if username is not None and username.strip():
        name = clean_username(username)
        if name is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, INVALID_USERNAME)
    if not await report_limiter.check(str(user.id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY)
    key = f"{platform}:{user.id}:{name.lower()}" if name else f"{platform}:{user.id}"
    limiter = username_limiter if name else notice_limiter
    if not await limiter.check(key):
        return False
    await notify_admins(db, platform, user, error=error or "", username=name)
    return True
