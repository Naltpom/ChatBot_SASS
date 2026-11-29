"""Comptes provisoires des parcours d'inscription « planifier » et « discussion » (services/cm_journeys.py).

Pourquoi : on peut programmer une vidéo (et connecter un compte TikTok, YouTube ou Instagram, ce qui demande un
utilisateur cm) AVANT de s'inscrire. Le compte provisoire est une ligne `users` ordinaire + une ligne
`cm_provisional_users` (models/cm_journey.py) ; il cesse d'être provisoire à la finalisation.

Règles :
- Création (`create`) au départ du parcours, limitée par adresse IP (routers/cm_journeys.py). Aucune adresse e-mail :
  `p-<aléa>@provisoire.invalid` (jamais d'envoi : services/email_service.send_email les écarte), mot de passe
  aléatoire jamais donné, `auth_source = "provisional"`.
- Lié au navigateur : la seule façon d'y entrer est le cookie de session posé au départ (session `provisional`,
  courte). Son jeton porte `prov` : `path_allowed` (lu par get_current_user et la garde cm) ne laisse passer que
  ce dont le parcours a besoin ; tout le reste répond 403 (`X-Cm-Access: provisional`), y compris chapote.fr et
  music.chapote.fr qui partagent le cookie. Pas de connexion ailleurs : mot de passe, Google, app mobile,
  lien vers le navigateur et réinitialisation sont refusés tant que le compte n'est pas finalisé
  (routers/auth.py, chemins hors liste).
- Durée : 2 h depuis le départ (`PRE_WINDOW`), puis CM_JOURNEY_WINDOW_MINUTES (15) à partir de `start_window`
  (parcours « planifier » : la programmation ; « discussion » : l'envoi de la publication de test).
- Publication : `publish_refusal` est LE seul endroit qui décide si une publication peut partir pour un compte non
  finalisé (cm_jobs.dispatch_target, et l'envoi des modules TikTok et YouTube). Refus, sauf la publication de test
  du parcours « discussion » (`CmProvisional.test_post_id`, une seule).
- Finalisation (`finalise`) : compte réclamé (e-mail + mot de passe ou Google : `claim_*`), étape d'identité faite
  (âge minimum compris), Google Drive connecté. La vidéo quitte la zone temporaire (cm_temp_storage) et part dans le
  Drive (cm_archive, même rangement que les publications archivées), l'accès bêta est donné, une session normale
  remplace la session provisoire, puis l'e-mail de confirmation habituel part.
- Expiration (`purge_expired`, chaque minute dans cm_jobs.tick) : jetons des comptes connectés révoqués chez la
  plateforme quand elle le permet (TikTok, Google ; Instagram : jetons effacés), Drive révoqué, vidéo supprimée,
  puis le compte (et en cascade publication, comptes, sessions). L'étape « temps écoulé » reste dans les chiffres.
"""
from __future__ import annotations

import logging
import re
import secrets
from datetime import datetime, timedelta
from typing import Iterable, Optional

from fastapi import HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import POST_CANCELLED, POST_READY, POST_RECEIVING, T_CANCELLED, CmDriveLink, CmPost, CmTarget
from src.models.cm_journey import CmProvisional
from src.models.user import User
from src.services import cm_journeys as journeys
from src.services import cm_temp_storage as temp

logger = logging.getLogger(__name__)

PLACEHOLDER_DOMAIN = "provisoire.invalid"
AUTH_SOURCE = "provisional"
SESSION_METHOD = "provisional"
PRE_WINDOW = timedelta(hours=2)
SESSION_MARGIN = timedelta(minutes=30)
PASSWORD_MIN_LENGTH = 8
EMAIL_RE = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,189}\.[^\s@]{2,}$")
# Heure de publication la plus proche permise, par parcours (« planifier » : la publication ne doit jamais tomber
# avant la fin du temps laissé pour finaliser). « discussion » : choisi par son propre écran.
MIN_LEAD = {journeys.PLANIFIER: timedelta(minutes=20)}

REFUSED = "Inscription pas terminée : la publication ne part qu'une fois le compte finalisé."
LOGIN_REFUSED = ("Votre inscription n'est pas terminée : finissez-la dans le navigateur où vous l'avez commencée. "
                 "Sans finalisation, tout est effacé au bout de quelques minutes.")

# Ce qu'une session provisoire peut appeler : le parcours, l'envoi de SA vidéo, la connexion des comptes
# (TikTok, YouTube, Instagram, Google Drive), l'étape d'identité, l'apparence, ses réglages de notifications
# (question du parcours « discussion ») et la déconnexion.
_ALLOWED = re.compile(
    r"^/api/(?:"
    r"auth/(?:me|logout)"
    r"|cm/(?:journeys(?:/.*)?|launch/[a-z]+|profile|public-config|health|mobile/identity|notifications/settings"
    r"|posts/\d+/parts/\d+|instagram/oauth/(?:start|exchange)|drive/oauth/(?:start|exchange))"
    r"|tiktok/(?:oauth/(?:start|exchange)|accounts/\d+/creator-info)"
    r"|youtube/oauth/(?:start|exchange)"
    r")$")


def window() -> timedelta:
    return timedelta(minutes=max(1, settings.CM_JOURNEY_WINDOW_MINUTES))


def path_allowed(path: str) -> bool:
    return bool(_ALLOWED.match(path or ""))


def is_placeholder(email: Optional[str]) -> bool:
    return (email or "").lower().endswith("@" + PLACEHOLDER_DOMAIN)


def refused_response() -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, {"code": "provisional", "message":
                         "Terminez d'abord votre inscription : cette page n'est pas encore ouverte."},
                         headers={"X-Cm-Access": "provisional"})


async def of(db: AsyncSession, user_id: Optional[int]) -> Optional[CmProvisional]:
    return await db.get(CmProvisional, user_id) if user_id else None


async def is_provisional(db: AsyncSession, user_id: Optional[int]) -> bool:
    return await of(db, user_id) is not None


# ----------------------------------------------------------------- création ---

async def create(db: AsyncSession, journey: str, request: Request, response: Response) -> tuple[User, CmProvisional]:
    """Nouveau compte provisoire + sa session (cookie). Étape « départ ». Committe."""
    from src.core.security import hash_password
    from src.services import auth_sessions
    from src.services.user_apps import client_ip

    if journey not in journeys.PROVISIONAL_JOURNEYS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Parcours introuvable.")
    now = utcnow()
    user = User(email=f"p-{secrets.token_hex(12)}@{PLACEHOLDER_DOMAIN}",
                hashed_password=hash_password(secrets.token_urlsafe(32)), name="Nouveau compte",
                auth_source=AUTH_SOURCE, email_verified=False, cm_signup_journey=journey, signup_app="cm")
    db.add(user)
    await db.flush()
    prov = CmProvisional(user_id=user.id, journey=journey, visitor=journeys.new_visitor(), created_at=now,
                         expires_at=now + PRE_WINDOW, ip_hash=auth_sessions.ip_hash(client_ip(request)))
    db.add(prov)
    await db.commit()
    await journeys.milestone(db, user, journeys.STARTED, visitor=prov.visitor)
    await auth_sessions.open_session(db, user, request, response, method=SESSION_METHOD,
                                     max_age=PRE_WINDOW + window() + SESSION_MARGIN)
    return user, prov


def start_window(prov: CmProvisional) -> None:
    """« Il vous reste 15 minutes » : la fin de vie devient maintenant + CM_JOURNEY_WINDOW_MINUTES. Pas de commit."""
    now = utcnow()
    prov.window_started_at = now
    prov.expires_at = now + window()


def check_lead(journey: str, when: datetime) -> None:
    """Heure trop proche pour ce parcours : 400 `too_soon`."""
    lead = MIN_LEAD.get(journey)
    if lead is not None and when < utcnow() + lead - timedelta(seconds=30):
        minutes = int(lead.total_seconds() // 60)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "too_soon", "min_minutes": minutes, "message":
                            f"Choisissez une heure au moins {minutes} minutes après maintenant : le temps de finaliser "
                            "votre inscription."})


# ------------------------------------------------------------- publication ---

async def publish_refusal(db: AsyncSession, user_ids: Iterable[Optional[int]], cm_post_id: Optional[int] = None) -> Optional[str]:
    """None si la publication peut partir ; sinon le message du refus. SEUL endroit de la règle « publier exige un
    compte finalisé » (appelé par cm_jobs.dispatch_target et par l'envoi des modules TikTok et YouTube, donc aussi
    par « Publier maintenant », « Réessayer » et les nouvelles tentatives automatiques).
    Exception : la publication de test du parcours « discussion » (CmProvisional.test_post_id), une seule."""
    ids = {i for i in user_ids if i}
    if not ids:
        return None
    rows = (await db.execute(select(CmProvisional).where(CmProvisional.user_id.in_(ids)))).scalars().all()
    for prov in rows:
        if cm_post_id is not None and prov.test_post_id == cm_post_id and prov.journey == journeys.DISCUSSION:
            await note_test_sent(db, prov)       # elle part : les 15 minutes pour finaliser commencent
            continue
        return REFUSED
    return None


async def note_test_sent(db: AsyncSession, prov: CmProvisional) -> None:
    """Publication de test du parcours « discussion » envoyée : le temps laissé pour finaliser commence (une fois)
    et l'étape « publication de test envoyée » est notée. Pas de commit (celui de l'envoi, ou de l'appelant)."""
    if prov.window_started_at is None:
        start_window(prov)
    await journeys.milestone(db, prov.user_id, journeys.TEST_PUBLISHED, commit=False)


# -------------------------------------------------------------- réclamation ---

def _clean_email(raw: str) -> str:
    email = (raw or "").strip().lower()
    if not EMAIL_RE.match(email) or is_placeholder(email):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Adresse e-mail invalide.")
    return email


async def _email_free(db: AsyncSession, user: User, email: str) -> None:
    other = (await db.execute(select(User.id).where(User.email == email, User.id != user.id))).scalar_one_or_none()
    if other is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "email_taken", "message":
                            "Un compte Chapote existe déjà avec cette adresse. Connectez-vous avec lui : ce qui a été "
                            "préparé ici ne peut pas y être repris."})


async def _commit_claim(db: AsyncSession, user: User) -> None:
    try:
        await db.commit()
    except IntegrityError:                       # même adresse réclamée au même instant ailleurs
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Un compte Chapote existe déjà avec cette adresse.")
    await journeys.milestone(db, user, journeys.ACCOUNT_CREATED)


async def claim_password(db: AsyncSession, user: User, email: str, password: str) -> None:
    """Le compte provisoire prend une adresse et un mot de passe (toujours provisoire jusqu'à la finalisation)."""
    from src.core.security import hash_password

    email = _clean_email(email)
    if len(password or "") < PASSWORD_MIN_LENGTH:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Mot de passe trop court ({PASSWORD_MIN_LENGTH} caractères minimum)")
    await _email_free(db, user, email)
    user.email, user.hashed_password, user.auth_source = email, hash_password(password), "local"
    user.email_verified = False
    if user.name in ("", "Nouveau compte"):
        user.name = email.split("@")[0][:120]
    await _commit_claim(db, user)


async def claim_google(db: AsyncSession, user: User, credential: str) -> None:
    """Même chose avec Google (ID token vérifié : adresse prouvée)."""
    from src.core.security import hash_password
    from src.services.avatar import fetch_and_store_avatar
    from src.services.google_oauth import GoogleAuthError, verify_google_id_token

    try:
        claims = await verify_google_id_token(credential)
    except GoogleAuthError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e))
    email = _clean_email(claims["email"])
    await _email_free(db, user, email)
    user.email, user.auth_source, user.email_verified = email, "google", True
    user.hashed_password = hash_password(secrets.token_urlsafe(32))
    user.name = (claims.get("name") or email.split("@")[0]).strip()[:120] or email
    if not user.avatar_url:
        user.avatar_url = await fetch_and_store_avatar(claims.get("picture"))
    await _commit_claim(db, user)


# ------------------------------------------------------------- finalisation ---

async def missing_steps(db: AsyncSession, user: User) -> list[str]:
    """Ce qui manque pour finaliser : account (adresse), identity (ou `age` : sous l'âge minimum), drive."""
    from src.models.cm_mobile import CmUserIdentity
    from src.services import cm_archive, cm_identity

    out = []
    if is_placeholder(user.email):
        out.append("account")
    ident = await db.get(CmUserIdentity, user.id)
    if ident is None:
        out.append("identity")
    elif cm_identity.blocked_until(ident) is not None:
        out.append("age")
    if not await cm_archive.links_of(db, None, user.id):
        out.append("drive")
    return out


async def _to_drive(db: AsyncSession, post: CmPost) -> None:
    """La vidéo programmée quitte la zone temporaire et sera rangée dans le Drive (cm_archive, au prochain passage
    de la tâche de fond, dans la minute) : `<compte>/<AAAA-MM>/<date — titre>/`, comme les publications archivées."""
    from src.services import cm_archive
    from src.services import cm_service as cm

    temp.move_to_media(post)
    if post.status != POST_READY:
        return
    if not post.ref:
        first = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id, CmTarget.status != T_CANCELLED)
                                  .order_by(CmTarget.id).limit(1))).scalar_one_or_none()
        acc = await db.get(cm.MODELS[first.platform], first.account_id) if first is not None else None
        compte = cm_archive.clean_name(cm.account_name(first.platform, acc) or "", 60) if acc is not None else "Chapote"
        post.ref = f"{compte.replace('/', ' ')}/parcours-{post.id}"[:200]
    post.archive_state, post.archive_synced_at = "pending", None


async def finalise(db: AsyncSession, user: User, request: Optional[Request], response: Optional[Response]) -> bool:
    """Le compte provisoire devient un compte normal avec l'accès bêta, si plus rien ne manque. Rend True s'il vient
    d'être finalisé. Committe ; nouvelle session (cookie) si `response` est donné."""
    from src.services import auth_sessions
    from src.services.user_apps import app_from_request, record_app

    prov = await of(db, user.id)
    if prov is None or await missing_steps(db, user):
        return False
    post = await temp.video_of(db, user.id)
    if post is not None:
        if post.status == POST_RECEIVING:         # vidéo jamais programmée : rien à garder
            post.status = POST_CANCELLED
            temp.discard(post)
        else:
            await _to_drive(db, post)
    journeys.grant_beta(user, prov.journey)
    await db.delete(prov)
    if request is not None:
        await record_app(db, user, app_from_request(request), signup=True)
    await db.commit()
    if response is not None:
        # La session provisoire (courte, limitée au parcours) est remplacée par une session normale.
        await auth_sessions.open_session(db, user, request, response, method="signup")
    if user.auth_source == "local" and not user.email_verified:
        from src.routers.auth import _send_verify_email
        _send_verify_email(user)
    return True


async def on_drive_connected(db: AsyncSession, user: User, request: Optional[Request], response: Optional[Response]) -> None:
    """Après la connexion d'un Google Drive (routers/cm_library.drive_oauth_exchange) : étape mesurée, et
    finalisation d'un compte provisoire. Ne lève jamais pour la mesure ; la finalisation peut lever (Drive)."""
    await journeys.milestone(db, user, journeys.DRIVE_CONNECTED)
    if await is_provisional(db, user.id):
        await finalise(db, user, request, response)


# ------------------------------------------------------------------ ménage ---

async def _revoke_accounts(db: AsyncSession, user_id: int) -> None:
    """Jetons des comptes connectés : révoqués chez la plateforme quand elle le permet, puis effacés."""
    from src.services import cm_service as cm
    from src.services import instagram_service as ig
    from src.services import tiktok_service as tt
    from src.services import youtube_service as yt
    from src.services.crypto import decrypt_secret

    for platform, model in cm.MODELS.items():
        rows = (await db.execute(select(model).where(model.owner_user_id == user_id))).scalars().all()
        for acc in rows:
            try:
                if platform == "tiktok" and tt.is_enabled() and acc.refresh_token_enc:
                    await tt.revoke(await tt.valid_access_token(db, acc))
                elif platform == "youtube" and yt.is_enabled() and acc.refresh_token_enc:
                    await yt.revoke(decrypt_secret(acc.refresh_token_enc))
            except Exception as e:               # noqa: BLE001 — jetons effacés quand même
                logger.info("cm : révocation %s du compte provisoire %s en échec (%s)", platform, user_id, type(e).__name__)
            {"tiktok": tt, "youtube": yt, "instagram": ig}[platform].clear_tokens(acc)
            acc.revoked_at = utcnow()
    await db.flush()


async def delete_user(db: AsyncSession, user_id: int, *, expired: bool = True) -> None:
    """Supprime un compte provisoire et tout ce qu'il a créé. Committe."""
    from src.services import cm_archive

    prov = await of(db, user_id)
    if prov is None:
        return
    if expired:
        await journeys.milestone(db, user_id, journeys.EXPIRED, commit=False)
    await _revoke_accounts(db, user_id)
    for link in await cm_archive.links_of(db, None, user_id):
        await cm_archive._revoke(link)
    for post in (await db.execute(select(CmPost).where(CmPost.owner_user_id == user_id))).scalars().all():
        temp.discard(post)
    await db.execute(delete(User).where(User.id == user_id))
    await db.commit()


async def purge_expired(db: AsyncSession, batch: int = 20) -> int:
    """Comptes provisoires dont le temps est écoulé : supprimés (étape de cm_jobs.tick, chaque minute)."""
    ids = (await db.execute(select(CmProvisional.user_id).where(CmProvisional.expires_at <= utcnow())
                            .order_by(CmProvisional.expires_at).limit(batch))).scalars().all()
    done = 0
    for uid in ids:
        try:
            await delete_user(db, uid)
            done += 1
        except Exception:                        # noqa: BLE001 — repris au passage suivant
            logger.exception("cm : suppression du compte provisoire %s en échec", uid)
            await db.rollback()
    await temp.purge_orphans(db)
    return done
