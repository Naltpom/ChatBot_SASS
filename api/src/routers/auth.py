"""Auth dashboard : inscription perso/entreprise (+ invitations), login local,
SSO Google et Apple, auto-login admin en dev, profil (nom, mdp), vérification souple de
l'email + réinitialisation de mot de passe, appareils connectés (sessions révocables,
services/auth_sessions.py), suppression du compte (services/account_deletion.py)."""
import secrets
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import (
    AUTH_COOKIE_NAME,
    account_fingerprint,
    clear_auth_cookie,
    create_password_reset_token,
    create_twofa_challenge_token,
    decode_token,
    get_current_user,
    hash_password,
    require_verified_session,
    user_has_2fa,
    verify_password,
)
from src.models.user import (
    Invitation,
    Membership,
    Organization,
    OrgOut,
    SsoSignupExtras,
    User,
    UserLogin,
    UserOut,
    WebAuthnCredential,
    UserRegister,
)
from src.core.time import utcnow
from src.models.apple_identity import AppleIdentity, AppleUsedToken
from src.models.auth_session import TrustedDevice, UserSession
from src.models.cm_mobile import CmMobileDevice
from src.models.signup_signal import KIND_SIGNUP
from src.services import (
    account_deletion,
    auth_sessions,
    cm_journeys,
    cm_provisional,
    memberships,
    signup_guard,
    signup_signals,
)
from src.services.auth_service import AuthenticationError, adopt_sso_account, authenticate
from src.services.avatar import fetch_and_store_avatar
from src.services.email_service import (
    HELLO_EMAIL,
    HELLO_FROM,
    build_password_changed_email,
    build_reset_email,
    build_verify_email,
    build_welcome_email,
    email_languages,
    send_account_email,
    send_org_member_email,
    verify_email_link,
)
from src.i18n import LANG
from src.services.apple_oauth import (
    AppleAuthError,
    AppleNotConfigured,
    keep_refresh_token,
    token_digest,
    verify_apple_id_token,
)
from src.services.google_oauth import GoogleAuthError, verify_google_id_token
from src.services.org_service import consume_invitations
from src.services.rate_limit import auth_limiter, login_account_limiter, password_reset_email_limiter
from src.services.stripe_service import billing_enabled
from src.services.user_apps import app_from_request, client_ip, record_app

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Longueur minimale du mot de passe — partagée par /register, /password/reset et
# le changement de mot de passe (même règle de robustesse partout).
PASSWORD_MIN_LENGTH = 8

def _request_lang() -> str:
    """Langue des e-mails envoyés à la personne qui fait la requête : celle demandée par
    Chapote CM (en-tête X-Chapote-Lang, posé dans src.i18n.LANG) ; chapote.fr : français."""
    return LANG.get()


def _send_verify_email(user: User, request: Optional[Request] = None) -> None:
    """Envoie le mail brandé de confirmation (fire-and-forget), avec le lien vers le site de l'app de la requête
    (sans requête, comme la finalisation d'un compte provisoire : l'app d'inscription du compte)."""
    link = verify_email_link(user, app_from_request(request) if request is not None else user.signup_app)
    lang = _request_lang()
    subject, body = build_verify_email(user, link, lang)
    send_account_email([user.email], subject, body, kind="verify", lang=lang,
                       error_label="Envoi e-mail auth échoué")


def _send_password_changed(user: User) -> None:
    """Notif de sécurité (fire-and-forget) après un changement de mot de passe.
    Partagée par /password (changement) et /password/reset (réinitialisation)."""
    lang = _request_lang()
    subject, mail_body = build_password_changed_email(user, settings.APP_URL, lang)
    send_account_email([user.email], subject, mail_body, kind="password_changed", lang=lang,
                       error_label="Envoi e-mail sécurité échoué")


async def _check_auth_rate(request: Request) -> None:
    """Anti-bruteforce : limite les tentatives login/register par IP."""
    ip = client_ip(request)
    if not await auth_limiter.check(ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Trop de tentatives, réessayez dans quelques minutes")


_BOT_CHECK_FAILED = "Vérification anti-robot échouée. Réessayez."


async def _check_signup_guard(body: UserRegister, request: Request) -> signup_guard.GuardResult:
    """Garde anti-robot de l'inscription selon le client (services/signup_guard.py) : 400 `signup_rejected` ou
    `captcha_failed` en enforce ; en observe, le refus qu'elle aurait fait part dans le relevé du compte."""
    guard = await signup_guard.evaluate(body, request.headers.get("x-chapote-app"), client_ip(request))
    if guard.rejected:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": guard.rejected, "message": _BOT_CHECK_FAILED})
    return guard


async def _user_out(db: AsyncSession, user: User, request: Optional[Request] = None) -> UserOut:
    """UserOut avec organisations + role + permissions par bot du user.

    Pose aussi les champs facturation (spec §1.3) :
    - `is_owner` par org (`org.owner_user_id == user.id`) ;
    - `owned_org_ids` (orgs possedees, derivees des `is_owner`) ;
    - `billing_enabled` (calcule serveur, pilote l'affichage front)."""
    out = UserOut.model_validate(user)
    app = app_from_request(request)
    await memberships.load(db, user)
    out.app = app
    out.is_superadmin = memberships.is_admin(user, app)       # admin de l'app de la requête
    out.is_platform_owner = memberships.is_owner(user)
    out.memberships = memberships.out(user)
    if user.is_superadmin:
        orgs = (await db.execute(select(Organization).order_by(Organization.name))).scalars().all()
        out.organizations = [
            OrgOut(id=o.id, name=o.name, role="admin", permissions={},
                   is_owner=(o.owner_user_id == user.id))
            for o in orgs
        ]
    else:
        rows = (await db.execute(
            select(Organization, Membership)
            .join(Membership, Membership.organization_id == Organization.id)
            .where(Membership.user_id == user.id, Organization.is_active.is_(True))
            .order_by(Organization.name)
        )).all()
        out.organizations = [
            OrgOut(id=o.id, name=o.name,
                   role=m.role, permissions=m.permissions or {},
                   is_owner=(o.owner_user_id == user.id))
            for o, m in rows
        ]
    out.owned_org_ids = [o.id for o in out.organizations if o.is_owner]
    out.billing_enabled = billing_enabled()
    # 2FA : obligatoire pour l'admin de n'importe quelle app ; `enabled` si TOTP OU au moins une passkey.
    out.twofa_required = await memberships.is_any_admin(db, user)
    out.twofa_enabled = await user_has_2fa(db, user)
    return out


async def twofa_challenge_response(db: AsyncSession, user: User) -> JSONResponse:
    """Réponse *challenge* d'un compte qui a une 2FA (à échanger contre une session via
    /api/auth/2fa/login/*). Sert au login et à la re-vérification (/api/auth/2fa/step-up)."""
    has_pk = (await db.execute(
        select(WebAuthnCredential.id).where(WebAuthnCredential.user_id == user.id).limit(1)
    )).first() is not None
    return JSONResponse({
        "twofa_required": True,
        "challenge": create_twofa_challenge_token(user.id),
        "methods": {
            "totp": user.totp_enabled,
            "passkey": has_pk,
            "recovery": bool(user.twofa_recovery),
        },
    })


async def _login(db: AsyncSession, user: User, request: Request, response: Response, *,
                 method: str, signup: bool = False):
    """Premier facteur validé (mot de passe, Google). 2FA active -> challenge, SANS cookie, sauf si ce
    navigateur est un appareil de confiance de ce compte (« C'est mon appareil », cm.chapote.fr) : la
    session s'ouvre alors sans second facteur (`trusted`, jamais `mfa`)."""
    trusted: Optional[TrustedDevice] = None
    if await user_has_2fa(db, user):
        trusted = await auth_sessions.trusted_device_for(db, request, user.id)
        if trusted is None:
            return await twofa_challenge_response(db, user)
    return await _issue_session(db, user, response, request, signup=signup, method=method, trusted_device=trusted)


async def _issue_session(db: AsyncSession, user: User, response: Response,
                         request: Optional[Request] = None, signup: bool = False, *,
                         method: str = "password", trusted_device: Optional[TrustedDevice] = None) -> UserOut:
    """Connexion réussie : ouvre une session (table user_sessions) dont le JWT vit dans le
    cookie httpOnly (le token ne quitte JAMAIS le cookie) et renvoie l'UserOut pour hydrater le front.
    `request` : note le service utilisé (en-tête X-Chapote-App : chapote, music…)
    et, à l'inscription (`signup`), le service d'inscription du compte."""
    if request is not None:
        await record_app(db, user, app_from_request(request), signup=signup)
        await db.commit()
    await auth_sessions.open_session(db, user, request, response, method="signup" if signup else method,
                                     trusted_device=trusted_device)
    return await _user_out(db, user, request)


@router.post("/register", response_model=UserOut)
async def register(body: UserRegister, request: Request, response: Response,
                   db: AsyncSession = Depends(get_db)):
    await _check_auth_rate(request)
    guard = await _check_signup_guard(body, request)
    # Email normalise (lower) : evite doublons et invitations non consommees
    email = body.email.lower().strip()
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "Un compte existe déjà avec cet email")
    if len(body.password) < PASSWORD_MIN_LENGTH:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Mot de passe trop court ({PASSWORD_MIN_LENGTH} caractères minimum)")
    if body.account_type == "entreprise" and not (body.organization_name or "").strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Nom d'entreprise requis")

    user = User(email=email, hashed_password=hash_password(body.password), name=body.name)
    db.add(user)
    await db.flush()
    if signup_signals.records_signup(request):
        await signup_signals.record(db, user, request, KIND_SIGNUP, "email", guard, body.context)

    # Mails d'invitation/ajout à envoyer APRÈS commit (email, role, existing).
    org_member_mails: list[tuple[str, str, str, bool]] = []

    # Perso = utilisateur SEUL (aucune org, aucun membership) : ses bots
    # appartiendront directement a lui (Bot.owner_user_id). Entreprise = une
    # organisation (equipe) creee avec le createur en admin + invitations.
    if body.account_type == "entreprise":
        # Owner d'org = createur (payeur des bots d'equipe, spec §1.2 a). Il est
        # TOUJOURS membre admin (invariant §1.2 d, pose juste apres le flush).
        org = Organization(name=(body.organization_name or "").strip()[:120],
                           owner_user_id=user.id)
        db.add(org)
        await db.flush()
        db.add(Membership(user_id=user.id, organization_id=org.id, role="admin", permissions={}))
        # Invitations : compte existant -> membre direct ; sinon invitation en
        # attente (consommee a l'inscription de la personne invitee)
        for inv in body.invites:
            inv_email = inv.email.lower().strip()
            if inv_email == user.email:
                continue
            target = (await db.execute(select(User).where(User.email == inv_email))).scalar_one_or_none()
            if target:
                db.add(Membership(user_id=target.id, organization_id=org.id,
                                  role=inv.role, permissions={}))
                org_member_mails.append((inv_email, org.name, inv.role, True))
            else:
                db.add(Invitation(organization_id=org.id, email=inv_email, role=inv.role))
                org_member_mails.append((inv_email, org.name, inv.role, False))

    # Invitations en attente vers des équipes (pour cette adresse) : consommées seulement une fois l'adresse
    # prouvée (confirm_email_verification, ou Google). Sinon quiconque inscrit l'adresse d'une personne invitée
    # avant elle hériterait de son rôle dans l'équipe.
    if user.email_verified:
        await consume_invitations(db, user)
    await db.commit()
    await db.refresh(user)
    # Vérification souple : le compte est déjà actif. On envoie le mail de
    # confirmation en fire-and-forget — l'inscription ne bloque pas et n'échoue
    # jamais si l'envoi (ou le SMTP) échoue.
    _send_verify_email(user, request)
    # Notifie les personnes invitées/ajoutées à la nouvelle équipe (fire-and-forget).
    # Langue : compte existant -> sa préférence Chapote CM ; sinon celle de la requête.
    prefs = await email_languages(db, [m[0] for m in org_member_mails if m[3]])
    for inv_email, org_name, role, existing in org_member_mails:
        lang = prefs.get(inv_email.lower()) if existing else _request_lang()
        send_org_member_email(inv_email, org_name, role, lang=lang,
                              existing=existing, app_url=settings.APP_URL)
    # Parcours d'inscription caché (cm.chapote.fr/parcours/…) : marqueur signé vérifié ici -> accès bêta.
    await cm_journeys.apply_signup_marker(db, user, request, response)
    return await _issue_session(db, user, response, request, signup=True)


@router.post("/login", response_model=UserOut)
async def login(body: UserLogin, request: Request, response: Response,
                db: AsyncSession = Depends(get_db)):
    await _check_auth_rate(request)
    email = body.email.lower().strip()
    if not await login_account_limiter.check(email):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de tentatives, réessayez dans quelques minutes")
    try:
        user = await authenticate(db, email, body.password)
    except AuthenticationError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e))
    await login_account_limiter.reset(email)
    if await cm_provisional.is_provisional(db, user.id):
        # Compte d'un parcours d'inscription pas encore finalisé : seulement dans son navigateur d'origine.
        raise HTTPException(status.HTTP_403_FORBIDDEN, cm_provisional.LOGIN_REFUSED)
    # 2FA active -> on ne pose PAS de cookie : un challenge à valider (2nd facteur).
    return await _login(db, user, request, response, method="password")


class GoogleAuthPayload(SsoSignupExtras):
    credential: str  # ID token JWT renvoyé par Google Identity Services (front)


@router.post("/google", response_model=UserOut)
async def google_login(body: GoogleAuthPayload, request: Request, response: Response,
                       db: AsyncSession = Depends(get_db)):
    """SSO Google (flux ID token). Connecte un compte existant (rapprochement
    par email) ou en crée un PERSO (sans organisation), comme une inscription
    perso, avec son relevé anti-fraude depuis le site ou l'app cm (`azp` du jeton, contexte et jeton Turnstile
    facultatifs, jamais bloquants).
    Désactivé (401) tant que GOOGLE_CLIENT_ID n'est pas configuré."""
    await _check_auth_rate(request)
    try:
        claims = await verify_google_id_token(body.credential)
    except GoogleAuthError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e))

    email = claims["email"].lower().strip()
    # Adresse seulement tapée (jamais prouvée) sur un compte provisoire de parcours d'inscription : rendue, Google
    # vient de prouver qu'elle est à l'appelant (sinon n'importe qui bloquerait sa connexion pendant un parcours).
    await cm_provisional.release_unproven_claim(db, email)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    created = user is None
    unproven = False
    if user is None:
        # Création perso : aucune org, aucun membership (cf. register perso). Pas
        # de mot de passe utilisable -> on hash un secret aléatoire (la colonne
        # est NOT NULL ; la connexion par mot de passe reste donc impossible).
        name = (claims.get("name") or email.split("@")[0]).strip()[:120] or email
        avatar = await fetch_and_store_avatar(claims.get("picture"))
        # email_verified=True : Google a déjà vérifié l'adresse (verify_google_id_token
        # rejette un email non vérifié) -> pas de bannière de confirmation inutile.
        record = signup_signals.records_signup(request)
        guard = await signup_guard.check_sso(body.turnstile_token, client_ip(request)) if record else None
        user = User(email=email, hashed_password=hash_password(secrets.token_urlsafe(32)),
                    name=name, auth_source="google", avatar_url=avatar, email_verified=True)
        db.add(user)
        await db.flush()
        if record:
            await signup_signals.record(db, user, request, KIND_SIGNUP, "google", guard, body.context, claims)
        # Un nouvel arrivant peut avoir des invitations d'équipe en attente.
        await consume_invitations(db, user)
    elif not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Compte désactivé")
    elif await cm_provisional.is_provisional(db, user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, cm_provisional.LOGIN_REFUSED)
    else:
        if user.auth_source != "google":
            # Google vient de prouver que l'appelant contrôle l'adresse d'un compte à mot de passe qu'un autre a pu
            # créer avant lui : le compte passe en SSO Google et, si l'adresse n'avait jamais été prouvée, perd les
            # accès posés par son auteur.
            unproven = await adopt_sso_account(db, user, "google")
        if not user.avatar_url:
            # Backfill ponctuel : on récupère la photo une seule fois (compte créé
            # avant cette feature, ou avatar vide). Pas à chaque login -> évite
            # d'accumuler des fichiers orphelins. Une photo Google modifiée plus
            # tard ne se propage donc pas (compromis v1 assumé).
            user.avatar_url = await fetch_and_store_avatar(claims.get("picture"))

    user.last_login = utcnow()
    # Adoption et fermeture des sessions partent dans le même commit (revoke_others commite tout ce qui est en
    # attente), avant _login : sinon défi 2FA au titulaire, ou sessions de l'auteur gardées si la fermeture échouait
    # seule sans jamais être retentée. request=None : même une session portée par cette requête est fermée.
    if unproven:
        await auth_sessions.revoke_api_grants(db, user.id)
        await auth_sessions.revoke_others(db, user.id, None)
    else:
        await db.commit()
    await db.refresh(user)
    if created:
        await cm_journeys.apply_signup_marker(db, user, request, response)
    # 2FA active (même via SSO Google) -> challenge avant pose du cookie.
    return await _login(db, user, request, response, method="google", signup=created)


class AppleAuthPayload(SsoSignupExtras):
    id_token: str = Field(max_length=4096)
    # Nonce brut, dont Apple n'a reçu que le SHA-256. Vide : refusé en 401 par la vérification du jeton.
    nonce: str = Field(default="", max_length=200)
    # Apple ne donne le nom qu'au client, à la première autorisation seulement, jamais dans le jeton.
    name: Optional[str] = Field(default=None, max_length=200)
    # Code d'autorisation à usage unique, échangé contre le jeton de rafraîchissement qui permet de révoquer l'accès
    # chez Apple.
    authorization_code: Optional[str] = Field(default=None, max_length=1024)


# Comptes sans mot de passe utilisable : un compte trouvé par son adresse est relié sans changer de fournisseur.
_SSO_SOURCES = ("google", "apple")
_APPLE_CONFLICT = "Connexion déjà en cours : réessayez."
_APPLE_NO_EMAIL = "Apple n'a pas transmis d'adresse e-mail vérifiée : connectez-vous avec votre e-mail."
_APPLE_NEW_ACCOUNT_NAME = "Nouveau compte"


async def _refuse_closed_account(db: AsyncSession, user: User) -> None:
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Compte désactivé")
    if await cm_provisional.is_provisional(db, user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, cm_provisional.LOGIN_REFUSED)


async def _use_apple_token_once(db: AsyncSession, id_token: str, exp: int) -> None:
    """Note l'empreinte du jeton jusqu'à son expiration : la même requête rejouée (jeton et nonce brut) n'ouvre pas
    une seconde session. Deux requêtes simultanées : la seconde attend la première sur la clé primaire."""
    await db.execute(delete(AppleUsedToken).where(AppleUsedToken.expires_at < utcnow()))
    db.add(AppleUsedToken(digest=token_digest(id_token),
                          expires_at=datetime.fromtimestamp(int(exp), timezone.utc).replace(tzinfo=None)))
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton Apple déjà utilisé")


def _apple_account_name(given: Optional[str], email: str, private: bool) -> str:
    name = (given or "").strip()[:120]
    if name:
        return name
    # Adresse relais privée : sa partie locale est tirée au hasard par Apple, ce n'est pas un nom.
    return _APPLE_NEW_ACCOUNT_NAME if private else email.split("@")[0][:120]


async def _apple_account_by_email(db: AsyncSession, email: str, private: bool,
                                  given_name: Optional[str]) -> tuple[User, bool, bool]:
    """Compte d'une adresse qu'Apple a vérifiée, rapproché comme par google_login : existant (un compte à mot de passe
    est adopté), sinon créé en perso. Renvoie (compte, créé, adresse encore jamais prouvée au moment de l'adoption)."""
    # Adresse seulement tapée sur un compte provisoire de parcours : rendue, Apple vient de la prouver.
    await cm_provisional.release_unproven_claim(db, email)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        user = User(email=email, hashed_password=hash_password(secrets.token_urlsafe(32)),
                    name=_apple_account_name(given_name, email, private), auth_source="apple", email_verified=True)
        db.add(user)
        await db.flush()
        await consume_invitations(db, user)
        return user, True, False
    await _refuse_closed_account(db, user)
    unproven = user.auth_source not in _SSO_SOURCES and await adopt_sso_account(db, user, "apple")
    return user, False, unproven


@router.post("/apple", response_model=UserOut)
async def apple_login(body: AppleAuthPayload, request: Request, response: Response,
                      db: AsyncSession = Depends(get_db)):
    """« Se connecter avec Apple » (app iOS et site), même suite que Google : session, 2FA, appareil de confiance,
    marqueur de parcours d'inscription, relevé anti-fraude du compte créé depuis cm. Le compte est retrouvé par le
    `sub` Apple (apple_identities), seule clé stable : l'adresse peut manquer, changer ou être un relais privé. `sub`
    inconnu : adresse vérifiée par Apple obligatoire (sinon 422), rapprochée comme par Google. Le code d'autorisation
    est échangé tant que l'identité n'a pas de jeton de rafraîchissement. 503 si Apple n'est pas configuré, 401 pour un
    jeton refusé ou déjà utilisé, 409 si une première connexion du même compte est en cours."""
    await _check_auth_rate(request)
    try:
        claims = await verify_apple_id_token(body.id_token, body.nonce)
    except AppleNotConfigured as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    except AppleAuthError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e))

    email = (claims.get("email") or "").lower().strip()
    proven = email if email and claims["email_verified"] else None
    private = claims["is_private_email"]
    sub = str(claims["sub"])
    ident = (await db.execute(select(AppleIdentity).where(AppleIdentity.sub == sub))).scalar_one_or_none()
    if ident is None and proven is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, _APPLE_NO_EMAIL)
    # `sub` inconnu : le compte sera peut-être créé ; jeton Turnstile vérifié avant d'écrire quoi que ce soit.
    record = ident is None and signup_signals.records_signup(request)
    guard = await signup_guard.check_sso(body.turnstile_token, client_ip(request)) if record else None
    await _use_apple_token_once(db, body.id_token, claims["exp"])
    created = unproven = False
    try:
        if ident is not None:
            user = await db.get(User, ident.user_id)
            await _refuse_closed_account(db, user)
            if proven:
                ident.email, ident.is_private_email = proven, private
        else:
            user, created, unproven = await _apple_account_by_email(db, proven, private, body.name)
            ident = AppleIdentity(user_id=user.id, sub=sub, email=proven, is_private_email=private)
            db.add(ident)
            if created and record:
                await signup_signals.record(db, user, request, KIND_SIGNUP, "apple", guard, body.context, claims)
        exchange = bool(body.authorization_code) and not ident.refresh_token
        ident.last_login_at = user.last_login = utcnow()
        # Adoption et fermeture des sessions dans un même commit, puis seulement _login (voir google_login).
        if unproven:
            await auth_sessions.revoke_api_grants(db, user.id)
            await auth_sessions.revoke_others(db, user.id, None)
        else:
            await db.commit()
    except IntegrityError:
        # users.email ou apple_identities.sub uniques : deux premières connexions simultanées du même compte.
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, _APPLE_CONFLICT)
    if exchange:
        await keep_refresh_token(db, ident.id, body.authorization_code, claims["aud"])
    await db.refresh(user)
    if created:
        await cm_journeys.apply_signup_marker(db, user, request, response)
    return await _login(db, user, request, response, method="apple", signup=created)


@router.post("/dev-login", response_model=UserOut)
async def dev_login(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """Auto-login superadmin SANS credentials — uniquement ENV=dev +
    AUTO_LOGIN_ADMIN_DEV=true. Le frontend l'appelle au chargement (comptes de test
    sans 2FA pour cm : api/scripts/seed_test_accounts.py)."""
    if settings.is_production or not settings.AUTO_LOGIN_ADMIN_DEV:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    result = await db.execute(select(User).where(User.email == settings.ADMIN_EMAIL))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin dev non initialisé")
    return await _issue_session(db, user, response, request, method="dev")


@router.post("/logout")
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """Déconnexion : révoque la session du cookie (le JWT ne vaut plus, même rejoué) et
    efface le cookie. Idempotent (aucune session requise) : un client sans cookie reçoit
    aussi 200. L'appareil de confiance de ce navigateur reste valable (14 jours au plus) ;
    un ancien jeton sans session (24 h) n'est que retiré du navigateur."""
    await auth_sessions.revoke_current(db, request)
    clear_auth_cookie(response)
    return {"ok": True}


@router.post("/logout-all")
async def logout_all(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """« Se déconnecter de partout » : ferme la session de ce site ET celles de ce navigateur sur les autres apps
    Chapote (chapote.fr, cm, music, emails : une connexion par app). Les autres appareils restent connectés
    (Sécurité → « Déconnecter les autres appareils »). Idempotent."""
    n = await auth_sessions.revoke_browser(db, request)
    clear_auth_cookie(response)
    return {"ok": True, "closed": n}


@router.get("/me", response_model=UserOut, responses={204: {"description": "`optional=true` et aucun cookie de session"}})
async def me(request: Request, optional: bool = False, db: AsyncSession = Depends(get_db)):
    """`optional=true` (pages publiques du site) : un visiteur sans cookie reçoit 204 plutôt que 401, une réponse
    d'erreur que les navigateurs affichent dans la console. Un cookie présent mais invalide reste un 401."""
    if optional and not request.cookies.get(AUTH_COOKIE_NAME):
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    user = await get_current_user(request, db)
    return await _user_out(db, user, request)


class DeleteAccountBody(BaseModel):
    password: Optional[str] = Field(default=None, max_length=200)


@router.delete("/me")
async def delete_me(request: Request, response: Response, body: Optional[DeleteAccountBody] = None,
                    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """« Supprimer mon compte » (site et app cm) : fermeture tout de suite, purge des données sous 7 jours.
    `{password}` pour un compte à mot de passe ; Google ou Apple : connexion de moins de 15 minutes, sans corps.
    Refus, dans cet ordre : 429, 403 `twofa_session_required` (appareil de confiance sans second facteur), 403
    `reauth_failed`, 403 `reauth_required`, puis 403 `account_admin`, 409 `subscription_active`, 409
    `organization_has_members`. Contrat : docs/ACCOUNT_DELETION.md."""
    await _check_auth_rate(request)
    await require_verified_session(request, db, user)
    # Revérification avant les refus : qui n'a que le cookie n'apprend rien du compte (admin, abonnement, équipe).
    await account_deletion.check_reauth(db, request, user, body.password if body else None)
    await account_deletion.refuse_if_blocked(db, user)
    await account_deletion.close_account(db, user)
    clear_auth_cookie(response)
    await account_deletion.revoke_apple(db, user.id)
    return {"deleted": True, "purge_within_days": account_deletion.DELETION_DAYS}


# ---------- Profil ----------

class MePatch(BaseModel):
    name: Optional[str] = None


class PasswordChange(BaseModel):
    current_password: str
    new_password: str


@router.patch("/me", response_model=UserOut)
async def patch_me(body: MePatch, request: Request, user: User = Depends(get_current_user),
                   db: AsyncSession = Depends(get_db)):
    """Mise a jour du profil. L'email n'est PAS editable : c'est la cle
    d'identite (login, invitations en attente)."""
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Nom requis")
        user.name = name[:120]
        await db.commit()
    return await _user_out(db, user, request)


@router.post("/password")
async def change_password(body: PasswordChange, request: Request,
                          user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    """Changement de mot de passe des comptes LOCAUX uniquement : les comptes
    SSO (Google, Apple) n'ont pas de mot de passe utilisable (secret aléatoire), il
    n'y a rien à changer ici.

    Déconnecte tous les AUTRES appareils (sessions, téléphones, appareils de confiance) ;
    celui-ci reste connecté."""
    await _check_auth_rate(request)  # anti-bruteforce du mot de passe actuel
    if user.auth_source == "apple":
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Compte géré par Apple : la connexion passe par Apple, sans mot de passe local")
    if user.auth_source != "local":
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Compte géré par Google : la connexion passe par Google, sans mot de passe local")
    if not verify_password(body.current_password, user.hashed_password):
        # 403 et non 401 : cote front, 401 = token invalide (purge + /login).
        # Une faute de frappe ne doit pas deconnecter une session valide.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Mot de passe actuel incorrect")
    if len(body.new_password) < PASSWORD_MIN_LENGTH:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Mot de passe trop court ({PASSWORD_MIN_LENGTH} caractères minimum)")
    user.hashed_password = hash_password(body.new_password)
    await auth_sessions.revoke_api_grants(db, user.id)
    await db.commit()
    await auth_sessions.revoke_others(db, user.id, request)
    _send_password_changed(user)
    return {"changed": True}


# ---------- Vérification email (souple) + réinitialisation mot de passe ----------

class TokenBody(BaseModel):
    token: str


class ForgotPasswordBody(BaseModel):
    email: EmailStr


class ResetPasswordBody(BaseModel):
    token: str
    new_password: str


@router.post("/verify-email/request")
async def request_email_verification(request: Request,
                                     user: User = Depends(get_current_user)):
    """(Re)envoie le mail de confirmation à l'utilisateur connecté. Idempotent :
    si l'email est déjà vérifié, on ne renvoie rien (200). Anti-abus : passe par
    le limiteur d'auth (par IP)."""
    await _check_auth_rate(request)
    if not user.email_verified:
        _send_verify_email(user, request)
    return {"sent": True}


@router.post("/verify-email/confirm")
async def confirm_email_verification(body: TokenBody, db: AsyncSession = Depends(get_db)):
    """Valide le token de confirmation et passe email_verified=True. Idempotent
    (déjà vérifié -> 200). Le token est lié à l'email courant : rejeté (401) s'il
    a changé depuis l'émission, et sur un compte fermé (suppression en cours). Mail de
    bienvenue de chapote.fr, sauf pour un compte inscrit depuis cm (signup_app « cm »)."""
    payload = decode_token(body.token, expected_scope="verify_email")
    user = await db.get(User, int(payload["sub"]))
    if (user is None or user.deletion_requested_at is not None
            or payload.get("fp") != account_fingerprint(user.email)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Lien de confirmation invalide ou expiré")
    if not user.email_verified:
        user.email_verified = True
        # Adresse prouvée : les invitations d'équipe en attente pour elle deviennent des appartenances.
        await consume_invitations(db, user)
        await db.commit()
        if user.signup_app == "cm":
            return {"verified": True}
        # Bienvenue : envoyé UNE SEULE fois, à la transition False->True (jamais à
        # l'inscription ni sur un confirm idempotent déjà vérifié).
        # Langue : celle de la requête, sinon la préférence Chapote CM (le lien de
        # confirmation s'ouvre souvent sur une page qui n'envoie pas X-Chapote-Lang).
        lang = _request_lang()
        if lang != "en":
            lang = (await email_languages(db, [user.email])).get(user.email.lower())
        subject, body = build_welcome_email(user, settings.APP_URL, lang)
        # Email relationnel -> expéditeur hello@ (meilleur placement Gmail).
        send_account_email([user.email], subject, body, kind="welcome", lang=lang,
                           from_addr=HELLO_FROM,
                           reply_to=HELLO_EMAIL,
                           error_label="Envoi e-mail bienvenue échoué")
    return {"verified": True}


@router.post("/password/forgot")
async def forgot_password(body: ForgotPasswordBody, request: Request,
                          db: AsyncSession = Depends(get_db)):
    """Demande de réinitialisation. Réponse TOUJOURS neutre (200, même message)
    que le compte existe ou non : aucune énumération d'utilisateurs. Si le compte
    existe (et est un compte local actif), envoie le mail de réinitialisation."""
    await _check_auth_rate(request)
    email = body.email.lower().strip()
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    # Comptes SSO (Google, Apple) : le mot de passe local n'est pas la source de
    # vérité (secret aléatoire inutilisé) -> on n'envoie pas de lien, mais la
    # réponse reste neutre (pas d'énumération du type de compte non plus).
    # Plafond PAR DESTINATAIRE (anti email-bombing : le limiteur par IP ne protège
    # pas la victime d'un attaquant multi-IP). Vérifié uniquement quand un envoi
    # est dû -> ne révèle rien (réponse neutre identique quoi qu'il arrive).
    if (user is not None and user.is_active and user.auth_source == "local"
            and not await cm_provisional.is_provisional(db, user.id)
            and await password_reset_email_limiter.check(email)):
        token = create_password_reset_token(user.id, user.hashed_password)
        link = f"{settings.APP_URL}/reset-password?token={token}"
        lang = _request_lang()
        subject, mail_body = build_reset_email(user, link, lang)
        send_account_email([user.email], subject, mail_body, kind="reset", lang=lang,
                           error_label="Envoi e-mail auth échoué")
    return {"message": "Si un compte existe pour cette adresse, un e-mail vient d'être envoyé."}


@router.post("/password/reset")
async def reset_password(body: ResetPasswordBody, request: Request,
                         db: AsyncSession = Depends(get_db)):
    """Applique un nouveau mot de passe via un token de réinitialisation valide.
    Le token est lié au hash courant du mot de passe : changer le mot de passe
    l'invalide (usage unique de fait). Mêmes règles de robustesse qu'à
    l'inscription. Déconnecte tous les appareils du compte, sauf la session de ce
    navigateur si elle est à ce compte."""
    await _check_auth_rate(request)
    payload = decode_token(body.token, expected_scope="password_reset")
    user = await db.get(User, int(payload["sub"]))
    # is_active + auth_source revérifiés ici (et pas seulement à l'émission du
    # lien) : un compte désactivé entre-temps, ou non local, ne doit pas pouvoir
    # réinitialiser via un lien encore dans sa fenêtre de validité.
    if (user is None or not user.is_active or user.auth_source != "local"
            or payload.get("fp") != account_fingerprint(user.hashed_password)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Lien de réinitialisation invalide ou expiré")
    if len(body.new_password) < PASSWORD_MIN_LENGTH:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Mot de passe trop court ({PASSWORD_MIN_LENGTH} caractères minimum)")
    user.hashed_password = hash_password(body.new_password)
    await auth_sessions.revoke_api_grants(db, user.id)
    await db.commit()
    await auth_sessions.revoke_others(db, user.id, request)
    _send_password_changed(user)
    return {"changed": True}


# ---------- Appareils et navigateurs connectés (Réglages → Sécurité) ----------

@router.get("/sessions")
async def list_sessions(request: Request, user: User = Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    """Sessions des navigateurs + téléphones (app cm) + appareils de confiance de la personne.
    Contrat : services/auth_sessions.list_devices."""
    return await auth_sessions.list_devices(db, user.id, request)


@router.delete("/sessions/{kind}/{item_id}")
async def revoke_session(kind: Literal["web", "mobile"], item_id: int, request: Request, response: Response,
                         user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """« Déconnecter » un appareil. Navigateur : la session ET la confiance accordée à ce navigateur ;
    c'est celui-ci (`current`) -> cookie effacé aussi. Téléphone : son jeton de l'app ne vaut plus."""
    current = False
    if kind == "web":
        row = await db.get(UserSession, item_id)
        if row is None or row.user_id != user.id or row.revoked_at is not None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Appareil introuvable")
        current = row.sid == (auth_sessions.session_claims(request) or {}).get("sid")
        await auth_sessions.revoke_session(db, row, with_trust=True)
    else:
        dev = await db.get(CmMobileDevice, item_id)
        if dev is None or dev.user_id != user.id or dev.revoked_at is not None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Appareil introuvable")
        dev.revoked_at, dev.push_token = utcnow(), None
        auth_sessions.forget_device(dev.id)
    await db.commit()
    if current:
        clear_auth_cookie(response)
    return {"ok": True, "current": current}


@router.post("/sessions/revoke-others")
async def revoke_other_sessions(request: Request, user: User = Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)):
    """« Se déconnecter de tous les autres appareils » : navigateurs, téléphones et appareils de confiance,
    sauf celui-ci."""
    return {"ok": True, "signed_out": await auth_sessions.revoke_others(db, user.id, request)}


@router.delete("/trusted-devices/{device_id}")
async def revoke_trusted_device(device_id: int, user: User = Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)):
    """Retire la confiance d'un appareil : la prochaine connexion y redemandera le second facteur. Les
    sessions déjà ouvertes restent (les déconnecter : DELETE /sessions/web/{id})."""
    dev = await db.get(TrustedDevice, device_id)
    if dev is None or dev.user_id != user.id or dev.revoked_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Appareil introuvable")
    dev.revoked_at = utcnow()
    await db.commit()
    return {"ok": True}
