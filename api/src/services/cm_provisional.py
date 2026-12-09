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
  Une révocation en échec ne bloque jamais le ménage. Finalisation et ménage verrouillent la ligne du compte
  provisoire (`locked`) : jamais un compte tout juste finalisé supprimé ; temps écoulé = trop tard pour finaliser
  (et plus rien ne se prépare : 410 `journey_expired`).
- Adresse seulement tapée (e-mail + mot de passe) : rendue dès que Google prouve ailleurs qu'elle appartient à
  quelqu'un d'autre (`release_unproven_claim`), pour que personne ne bloque la connexion d'une autre personne.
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
# (TikTok, YouTube, Instagram, Google Drive), l'étape d'identité, l'apparence et la déconnexion.
# Chemin entier (fullmatch : pas de « \n » final toléré comme avec `$`).
# Noms de plateformes gardés LITTÉRAUX (contrat du registre, « Kept as literals ») : liste blanche de sécurité
# figée, à relire à la main ; une plateforme ajoutée au registre n'ouvre aucune route provisoire d'elle-même.
_ALLOWED = re.compile(
    r"/api/(?:"
    r"auth/(?:me|logout)"
    r"|cm/(?:journeys(?:/.*)?|launch/(?:me|status)|profile|public-config|health|mobile/identity"
    r"|posts/\d+/parts/\d+|(?:instagram|threads|facebook)/oauth/(?:start|exchange)|facebook/pages/connect|drive/oauth/(?:start|exchange))"
    r"|tiktok/(?:oauth/(?:start|exchange)|accounts/\d+/creator-info)"
    r"|youtube/oauth/(?:start|exchange)"
    r")")
# En lecture seulement : le compte et l'état du lancement (ni nom changé, ni formulaire de liste d'attente).
_READ_ONLY = re.compile(r"/api/(?:auth/me|cm/launch/(?:me|status))")
# Entrées limitées à certaines méthodes : les réglages de notifications de la personne (question du parcours
# « discussion », services/cm_discussion.py), lus et changés, rien d'autre (ni la cloche, ni les appareils).
_BY_METHOD = ((re.compile(r"/api/cm/notifications/settings"), ("GET", "HEAD", "PATCH")),)


def window() -> timedelta:
    return timedelta(minutes=max(1, settings.CM_JOURNEY_WINDOW_MINUTES))


def path_allowed(path: str, method: str = "GET") -> bool:
    path = path or ""
    for pattern, methods in _BY_METHOD:
        if pattern.fullmatch(path):
            return (method or "GET").upper() in methods
    if not _ALLOWED.fullmatch(path):
        return False
    return (method or "GET").upper() in ("GET", "HEAD") or not _READ_ONLY.fullmatch(path)


def is_expired(prov: CmProvisional) -> bool:
    return prov.expires_at <= utcnow()


def expired_response() -> HTTPException:
    return HTTPException(status.HTTP_410_GONE, {"code": "journey_expired", "message":
                         "Le temps est écoulé : l'inscription n'a pas été finalisée à temps et tout va être effacé."})


def is_placeholder(email: Optional[str]) -> bool:
    return (email or "").lower().endswith("@" + PLACEHOLDER_DOMAIN)


def refused_response() -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, {"code": "provisional", "message":
                         "Terminez d'abord votre inscription : cette page n'est pas encore ouverte."},
                         headers={"X-Cm-Access": "provisional"})


async def of(db: AsyncSession, user_id: Optional[int]) -> Optional[CmProvisional]:
    return await db.get(CmProvisional, user_id) if user_id else None


async def locked(db: AsyncSession, user_id: int) -> Optional[CmProvisional]:
    """La ligne du compte provisoire, verrouillée jusqu'au commit (relue en base) : finalisation, ménage, choix de
    la vidéo. Deux actions sur le même compte provisoire passent l'une après l'autre ; celle qui arrive après une
    suppression ou une finalisation trouve None."""
    return (await db.execute(select(CmProvisional).where(CmProvisional.user_id == user_id)
                             .with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()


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
        if (cm_post_id is not None and prov.test_post_id == cm_post_id and prov.journey == journeys.DISCUSSION
                and not is_expired(prov)):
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


async def release_unproven_claim(db: AsyncSession, email: str, except_user_id: Optional[int] = None) -> bool:
    """Google vient de prouver que l'appelant contrôle `email` : un compte provisoire qui l'avait seulement tapée
    (e-mail + mot de passe, jamais vérifiée) la rend. Sinon n'importe qui bloquerait, pendant toute la durée d'un
    parcours, la connexion Google et l'inscription de la vraie personne. Le compte provisoire garde ce qu'il a
    préparé, sans adresse (« Votre compte » est à refaire). Rend True s'il y en avait un. Pas de commit."""
    from src.core.security import hash_password

    stmt = (select(User).join(CmProvisional, CmProvisional.user_id == User.id)
            .where(User.email == email, User.email_verified.is_not(True)))
    if except_user_id is not None:
        stmt = stmt.where(User.id != except_user_id)
    other = (await db.execute(stmt.limit(1))).scalar_one_or_none()
    if other is None:
        return False
    other.email = f"p-{secrets.token_hex(12)}@{PLACEHOLDER_DOMAIN}"
    other.auth_source, other.email_verified = AUTH_SOURCE, False
    other.hashed_password = hash_password(secrets.token_urlsafe(32))
    await db.flush()
    logger.info("cm : adresse non vérifiée rendue par le compte provisoire %s (prouvée par Google ailleurs)", other.id)
    return True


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
    await release_unproven_claim(db, email, except_user_id=user.id)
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


async def _to_drive(db: AsyncSession, post: CmPost) -> list[tuple[str, str]]:
    """La vidéo programmée quitte la zone temporaire et sera rangée dans le Drive (cm_archive, au prochain passage
    de la tâche de fond, dans la minute) : `<compte>/<AAAA-MM>/<date — titre>/`, comme les publications archivées.
    Elle va aussi dans le magasin de médias (CM_MEDIA_STORE=s3) : rend ce qui a été versé (`cm.drop_sources` après
    le commit)."""
    from src.services import cm_archive
    from src.services import cm_service as cm
    from src.services import platforms

    temp.move_to_media(post)
    stored = await cm.store_post_files(db, post, source=cm.SOURCE_JOURNEY, user_id=post.user_id)
    if post.status != POST_READY:
        return stored
    if not post.ref:
        first = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id, CmTarget.status != T_CANCELLED)
                                  .order_by(CmTarget.id).limit(1))).scalar_one_or_none()
        acc = await db.get(platforms.get(first.platform).model, first.account_id) if first is not None else None
        compte = cm_archive.clean_name(cm.account_name(first.platform, acc) or "", 60) if acc is not None else "Chapote"
        post.ref = f"{compte.replace('/', ' ')}/parcours-{post.id}"[:200]
    post.archive_state, post.archive_synced_at = "pending", None
    return stored


async def finalise(db: AsyncSession, user: User, request: Optional[Request], response: Optional[Response]) -> bool:
    """Le compte provisoire devient un compte normal avec l'accès bêta, si plus rien ne manque. Rend True s'il vient
    d'être finalisé. Committe ; nouvelle session (cookie) si `response` est donné."""
    from src.services import auth_sessions
    from src.services import cm_service as cm
    from src.services.user_apps import app_from_request, record_app

    # Verrou : jamais en même temps que le ménage (qui supprimerait un compte tout juste finalisé) ni qu'une
    # autre finalisation (la vidéo ne se déplace qu'une fois). Temps écoulé : trop tard, le ménage passe.
    prov = await locked(db, user.id)
    if prov is None or is_expired(prov) or await missing_steps(db, user):
        await db.commit()                        # verrou rendu
        return False
    post = await temp.video_of(db, user.id)
    stored: list[tuple[str, str]] = []
    if post is not None:
        if post.status == POST_RECEIVING:         # vidéo jamais programmée : rien à garder
            post.status = POST_CANCELLED
            temp.discard(post)
        else:
            stored = await _to_drive(db, post)
    try:
        await journeys.grant_beta(db, user, prov.journey)
        await db.delete(prov)
        if request is not None:
            await record_app(db, user, app_from_request(request), signup=True)
        await db.commit()
    except BaseException:
        await cm.undo_store(stored)
        raise
    cm.drop_sources(stored)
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


async def _quietly(label: str, user_id: int, coro) -> None:
    """Révocation chez une plateforme : une erreur (réseau, clé de chiffrement…) ne bloque jamais le ménage."""
    try:
        await coro
    except Exception as e:                       # noqa: BLE001 — jetons effacés quand même
        logger.info("cm : révocation %s du compte provisoire %s en échec (%s)", label, user_id, type(e).__name__)


# ------------------------------------------------------------------ ménage ---

async def _revoke_accounts(db: AsyncSession, user_id: int) -> None:
    """Jetons des comptes connectés : révoqués chez la plateforme quand elle le permet, puis effacés."""
    from src.services import platforms

    for adapter in platforms.ALL:
        platform, model = adapter.name, adapter.model
        rows = (await db.execute(select(model).where(model.owner_user_id == user_id))).scalars().all()
        for acc in rows:
            # TikTok / YouTube : révocation chez la plateforme si le module est actif et qu'un refresh token
            # existe ; les autres : rien (adapter.revoke_remote). Erreurs avalées par _quietly.
            await _quietly(platform, user_id, adapter.revoke_remote(db, acc))
            adapter.clear_tokens(acc)
            acc.revoked_at = utcnow()
    await db.flush()


async def delete_user(db: AsyncSession, user_id: int, *, expired: bool = True) -> bool:
    """Supprime un compte provisoire et tout ce qu'il a créé. Committe. Rend False s'il n'y avait rien à faire :
    déjà finalisé ou supprimé, ou (ménage, `expired`) temps pas écoulé.
    Verrou de la ligne d'abord (voir `finalise`) ; le temps est ensuite marqué écoulé, ainsi une finalisation qui
    arrive pendant les révocations (dont un commit peut lâcher le verrou) est refusée."""
    from src.services import cm_archive

    prov = await locked(db, user_id)
    if prov is None or (expired and not is_expired(prov)):
        await db.commit()                        # verrou rendu
        return False
    if not is_expired(prov):                     # « Recommencer »
        prov.expires_at = utcnow() - timedelta(seconds=1)
    if expired:
        await journeys.milestone(db, user_id, journeys.EXPIRED, commit=False)
    await db.flush()
    await _revoke_accounts(db, user_id)
    for link in await cm_archive.links_of(db, None, user_id):
        await _quietly("Google Drive", user_id, cm_archive.revoke(link))
    for post in (await db.execute(select(CmPost).where(CmPost.owner_user_id == user_id))).scalars().all():
        temp.discard(post)
    await db.execute(delete(User).where(User.id == user_id))
    await db.commit()
    return True


async def purge_expired(db: AsyncSession, batch: int = 20) -> int:
    """Comptes provisoires dont le temps est écoulé : supprimés (étape de cm_jobs.tick, chaque minute)."""
    ids = (await db.execute(select(CmProvisional.user_id).where(CmProvisional.expires_at <= utcnow())
                            .order_by(CmProvisional.expires_at).limit(batch))).scalars().all()
    done = 0
    for uid in ids:
        try:
            done += int(await delete_user(db, uid))
        except Exception:                        # noqa: BLE001 — repris au passage suivant
            logger.exception("cm : suppression du compte provisoire %s en échec", uid)
            await db.rollback()
    await temp.purge_orphans(db)
    return done
