"""Auth dashboard : inscription perso/entreprise (+ invitations), login local,
SSO Google et Apple, auto-login admin en dev, profil (nom, mdp), vérification souple de
l'email + réinitialisation de mot de passe, appareils connectés (sessions révocables,
services/auth_sessions.py)."""
import secrets
from datetime import datetime, timedelta, timezone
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
    account_fingerprint,
    clear_auth_cookie,
    create_password_reset_token,
    create_twofa_challenge_token,
    create_verify_email_token,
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
from src.services import auth_sessions, cm_journeys, cm_provisional, memberships
from src.services.auth_service import AuthenticationError, authenticate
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
)
from src.i18n import LANG
from src.services.apple_oauth import (
    AppleAuthError,
    AppleNotConfigured,
    exchange_code,
    revoke_refresh_token,
    token_digest,
    verify_apple_id_token,
)
from src.services.crypto import decrypt_secret, encrypt_secret
from src.services.google_oauth import GoogleAuthError, verify_google_id_token
from src.services.org_service import consume_invitations
from src.services.rate_limit import auth_limiter, password_reset_email_limiter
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


def _send_verify_email(user: User) -> None:
    """Construit le lien de confirmation et envoie le mail brandé
    (fire-and-forget)."""
    token = create_verify_email_token(user.id, user.email)
    link = f"{settings.APP_URL}/verify-email?token={token}"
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
    _send_verify_email(user)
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
    try:
        user = await authenticate(db, body.email.lower().strip(), body.password)
    except AuthenticationError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e))
    if await cm_provisional.is_provisional(db, user.id):
        # Compte d'un parcours d'inscription pas encore finalisé : seulement dans son navigateur d'origine.
        raise HTTPException(status.HTTP_403_FORBIDDEN, cm_provisional.LOGIN_REFUSED)
    # 2FA active -> on ne pose PAS de cookie : un challenge à valider (2nd facteur).
    return await _login(db, user, request, response, method="password")


class GoogleAuthPayload(BaseModel):
    credential: str  # ID token JWT renvoyé par Google Identity Services (front)


@router.post("/google", response_model=UserOut)
async def google_login(body: GoogleAuthPayload, request: Request, response: Response,
                       db: AsyncSession = Depends(get_db)):
    """SSO Google (flux ID token). Connecte un compte existant (rapprochement
    par email) ou en crée un PERSO (sans organisation), comme une inscription
    perso. Désactivé (401) tant que GOOGLE_CLIENT_ID n'est pas configuré."""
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
    adopted = False
    if user is None:
        # Création perso : aucune org, aucun membership (cf. register perso). Pas
        # de mot de passe utilisable -> on hash un secret aléatoire (la colonne
        # est NOT NULL ; la connexion par mot de passe reste donc impossible).
        name = (claims.get("name") or email.split("@")[0]).strip()[:120] or email
        avatar = await fetch_and_store_avatar(claims.get("picture"))
        # email_verified=True : Google a déjà vérifié l'adresse (verify_google_id_token
        # rejette un email non vérifié) -> pas de bannière de confirmation inutile.
        user = User(email=email, hashed_password=hash_password(secrets.token_urlsafe(32)),
                    name=name, auth_source="google", avatar_url=avatar, email_verified=True)
        db.add(user)
        await _flush_or_conflict(db)
        # Un nouvel arrivant peut avoir des invitations d'équipe en attente.
        await consume_invitations(db, user)
    elif not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Compte désactivé")
    elif await cm_provisional.is_provisional(db, user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, cm_provisional.LOGIN_REFUSED)
    else:
        if user.auth_source != "google":
            # Anti pre-hijacking : un attaquant a pu créer ce compte avec l'email
            # de la victime + SON mot de passe avant qu'elle ne se connecte.
            # Google vient de prouver que l'appelant contrôle la boîte mail ->
            # on adopte le compte en SSO Google (voir _adopt : mot de passe
            # invalidé, facteurs posés sans adresse prouvée effacés, et plus bas
            # toutes les sessions déjà ouvertes fermées).
            await _adopt(db, user, "google")
            adopted = True
        if not user.avatar_url:
            # Backfill ponctuel : on récupère la photo une seule fois (compte créé
            # avant cette feature, ou avatar vide). Pas à chaque login -> évite
            # d'accumuler des fichiers orphelins. Une photo Google modifiée plus
            # tard ne se propage donc pas (compromis v1 assumé).
            user.avatar_url = await fetch_and_store_avatar(claims.get("picture"))

    user.last_login = utcnow()
    try:
        await db.commit()
    except IntegrityError:
        # Deux premières connexions simultanées avec la même adresse (users.email unique) : la seconde réessaie.
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Connexion déjà en cours : réessayez.")
    if adopted:
        await auth_sessions.revoke_others(db, user.id, None)
    await db.refresh(user)
    if created:
        await cm_journeys.apply_signup_marker(db, user, request, response)
    # 2FA active (même via SSO Google) -> challenge avant pose du cookie.
    return await _login(db, user, request, response, method="google", signup=created)


# Comptes sans mot de passe local utilisable (secret aléatoire) : la connexion passe par le fournisseur.
SSO_SOURCES = ("google", "apple")


async def _flush_or_conflict(db: AsyncSession) -> None:
    """flush d'une création de compte : deux premières connexions simultanées avec la même adresse (users.email
    unique) donnent 409 « réessayez », pas une erreur 500."""
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Connexion déjà en cours : réessayez.")


async def _adopt(db: AsyncSession, user: User, source: str) -> None:
    """Anti pre-hijacking : Google ou Apple vient de prouver que l'appelant contrôle l'adresse d'un compte à mot de
    passe, qu'un autre a pu créer avant lui. Le compte passe au fournisseur et son mot de passe est remplacé par un
    secret aléatoire. Si l'adresse n'avait jamais été prouvée, l'auteur du compte n'était peut-être pas son titulaire :
    la double authentification et les clés qu'il a posées sont effacées aussi (sinon il garderait la main, et le
    titulaire buterait sur SON code). L'appelant ferme ensuite toutes les sessions déjà ouvertes (revoke_others),
    une fois le commit fait."""
    from src.models.cm_mobile import CmBiometricKey

    user.auth_source = source
    user.hashed_password = hash_password(secrets.token_urlsafe(32))
    if not user.email_verified:
        user.totp_enabled, user.totp_secret, user.twofa_recovery = False, None, None
        for cred in (await db.execute(select(WebAuthnCredential).where(
                WebAuthnCredential.user_id == user.id))).scalars().all():
            await db.delete(cred)
        for key in (await db.execute(select(CmBiometricKey).where(
                CmBiometricKey.user_id == user.id, CmBiometricKey.revoked_at.is_(None)))).scalars().all():
            key.revoked_at = utcnow()
        user.email_verified = True


class AppleAuthPayload(BaseModel):
    id_token: str = Field(min_length=1, max_length=4096)   # jeton d'identité (JWT) donné par Apple
    nonce: str = Field(min_length=16, max_length=200)      # nonce BRUT : Apple a reçu son SHA-256
    # Nom donné par Apple à la toute première autorisation seulement (ni le jeton ni les connexions suivantes ne
    # le contiennent) : l'app et le site le transmettent tel quel quand ils l'ont.
    name: Optional[str] = Field(default=None, max_length=200)
    # Code d'autorisation (usage unique, 5 minutes) : échangé contre un jeton de rafraîchissement, gardé chiffré
    # pour révoquer l'accès chez Apple quand la personne supprime son compte. Absent d'un client plus ancien.
    authorization_code: Optional[str] = Field(default=None, max_length=1024)


@router.post("/apple", response_model=UserOut)
async def apple_login(body: AppleAuthPayload, request: Request, response: Response,
                      db: AsyncSession = Depends(get_db)):
    """« Se connecter avec Apple » (app iOS et site), même suite que Google : session, 2FA, appareil de
    confiance, marqueur de parcours d'inscription. Identité = `sub` Apple (table apple_identities), seule clé
    stable : l'adresse peut être un relais privé et le nom n'arrive qu'une fois.

    `sub` inconnu : rapprochement par e-mail EXACTEMENT comme Google (adresse vérifiée par Apple obligatoire ;
    un compte à mot de passe est adopté et son mot de passe invalidé, anti pre-hijacking), sinon compte PERSO
    créé. Chaque jeton n'ouvre qu'une session (apple_used_tokens). Le code d'autorisation, s'il est donné, est
    échangé contre un jeton de rafraîchissement gardé pour la révocation (DELETE /me). 503 tant qu'aucune audience
    Apple n'est configurée (APPLE_CLIENT_IDS / APPLE_WEB_SERVICE_ID)."""
    await _check_auth_rate(request)
    try:
        claims = await verify_apple_id_token(body.id_token, body.nonce)
    except AppleNotConfigured as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    except AppleAuthError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e))

    sub = str(claims["sub"])
    email = (claims.get("email") or "").lower().strip() or None
    proven = email if (email and claims["email_verified"]) else None
    ident = (await db.execute(select(AppleIdentity).where(AppleIdentity.sub == sub))).scalar_one_or_none()
    created = adopted = False
    try:
        if ident is not None:
            user = await db.get(User, ident.user_id)
            if user is None or not user.is_active:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Compte désactivé")
            if await cm_provisional.is_provisional(db, user.id):
                raise HTTPException(status.HTTP_403_FORBIDDEN, cm_provisional.LOGIN_REFUSED)
            if proven:
                ident.email, ident.is_private_email = proven, claims["is_private_email"]
        else:
            if not proven:
                # Ni compte relié ni adresse prouvée : rien pour rattacher ou créer un compte sans risque.
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    "Apple n'a pas transmis d'adresse e-mail vérifiée : connectez-vous avec votre e-mail.")
            # Même politique que Google, pas à pas (google_login).
            await cm_provisional.release_unproven_claim(db, proven)
            user = (await db.execute(select(User).where(User.email == proven))).scalar_one_or_none()
            created = user is None
            if user is None:
                # Relais privé : la partie avant le @ est une suite de lettres au hasard, pas un nom.
                fallback = "Apple" if claims["is_private_email"] else proven.split("@")[0]
                name = (body.name or "").strip()[:120] or fallback
                user = User(email=proven, hashed_password=hash_password(secrets.token_urlsafe(32)),
                            name=name, auth_source="apple", email_verified=True)
                db.add(user)
                await db.flush()   # users.email unique : une connexion simultanée lève ici (409 plus bas)
                await consume_invitations(db, user)
            elif not user.is_active:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Compte désactivé")
            elif await cm_provisional.is_provisional(db, user.id):
                raise HTTPException(status.HTTP_403_FORBIDDEN, cm_provisional.LOGIN_REFUSED)
            elif user.auth_source not in SSO_SOURCES:
                # Anti pre-hijacking (comme Google, voir _adopt). Un compte Google le reste.
                await _adopt(db, user, "apple")
                adopted = True
            ident = AppleIdentity(user_id=user.id, sub=sub, email=proven, is_private_email=claims["is_private_email"])
            db.add(ident)

        # Jeton à usage unique : la même requête rejouée (jeton + nonce brut) n'ouvre pas une seconde session.
        now = utcnow()
        await db.execute(delete(AppleUsedToken).where(AppleUsedToken.expires_at < now))
        db.add(AppleUsedToken(digest=token_digest(body.id_token),
                              expires_at=datetime.fromtimestamp(int(claims["exp"]), timezone.utc).replace(tzinfo=None)))
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton Apple déjà utilisé")

        # Jeton de rafraîchissement, pour révoquer l'accès chez Apple à la suppression du compte : demandé une
        # fois (et de nouveau si on n'en a pas), jamais bloquant.
        if body.authorization_code and not ident.refresh_token:
            refresh = await exchange_code(body.authorization_code, claims["aud"])
            if refresh:
                ident.refresh_token, ident.client_id = encrypt_secret(refresh), claims["aud"]
        ident.last_login_at = now
        user.last_login = now
        await db.commit()
    except IntegrityError:
        # Deux premières connexions simultanées du même identifiant Apple ou de la même adresse : la seconde réessaie.
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Connexion déjà en cours : réessayez.")
    if adopted:
        # Sessions, téléphones et appareils de confiance ouverts avant l'adoption : fermés (ce navigateur n'en a
        # pas encore, sa session s'ouvre juste après).
        await auth_sessions.revoke_others(db, user.id, None)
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


@router.get("/me", response_model=UserOut)
async def me(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await _user_out(db, user, request)


# ---------- Suppression du compte ----------

# Adresse des demandes sur les données personnelles (politique de confidentialité, shared/cm-core/account-deletion.ts).
PRIVACY_EMAIL = "rgpd@chapote.fr"
# Compte Google ou Apple (pas de mot de passe à redemander) : la session doit avoir été ouverte il y a peu.
DELETE_REAUTH_WINDOW = timedelta(minutes=15)
DELETE_PURGE_DAYS = 7


class DeleteAccountBody(BaseModel):
    password: Optional[str] = Field(default=None, max_length=200)   # comptes à mot de passe seulement


async def _session_opened_at(db: AsyncSession, request: Request) -> Optional[datetime]:
    """Heure de la connexion qui a ouvert la session de cette requête : session du navigateur (sid) ou appareil de
    l'app (did). None si on ne sait pas (ancien jeton) : traité comme une connexion trop ancienne."""
    claims = auth_sessions.session_claims(request) or {}
    if claims.get("sid"):
        row = (await db.execute(select(UserSession).where(UserSession.sid == claims["sid"]))).scalar_one_or_none()
        return row.created_at if row is not None else None
    if claims.get("did"):
        dev = await db.get(CmMobileDevice, int(claims["did"]))
        return dev.created_at if dev is not None else None
    return None


@router.delete("/me")
async def delete_me(request: Request, response: Response, body: Optional[DeleteAccountBody] = None,
                    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """« Supprimer mon compte » depuis le site ou l'app (règle 5.1.1(v) de l'App Store : la suppression se lance
    dans l'app, pas par un e-mail). Revérification d'abord : mot de passe pour un compte local, connexion de moins
    de 15 minutes pour un compte Google ou Apple, et second facteur si la session ne vient que d'un appareil de
    confiance (require_verified_session). Puis, tout de suite : compte désactivé, accès révoqué chez Apple (exigé
    par Apple), identités Apple retirées, toutes les sessions, téléphones et appareils de confiance fermés. L'équipe
    est prévenue à l'adresse RGPD et efface les données sous 7 jours (users.deletion_requested_at)."""
    await _check_auth_rate(request)   # anti-bruteforce du mot de passe
    # Un compte Chapote sert toutes les apps (chapote.fr, cm, music…) : un admin de l'une d'elles ne se supprime pas seul.
    if user.is_superadmin or memberships.is_owner(user) or await memberships.is_any_admin(db, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Compte administrateur : écrivez à l'équipe pour le supprimer.")
    await require_verified_session(request, db, user)
    if user.auth_source in SSO_SOURCES:
        opened = await _session_opened_at(db, request)
        if opened is None or utcnow() - opened > DELETE_REAUTH_WINDOW:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                "Pour confirmer, déconnectez-vous puis reconnectez-vous, et recommencez dans les 15 minutes.")
    elif not body or not body.password or not verify_password(body.password, user.hashed_password):
        # 403 et non 401 : une faute de frappe ne doit pas déconnecter (comme change_password).
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Mot de passe incorrect")

    revoked = kept = 0
    for ident in (await db.execute(select(AppleIdentity).where(AppleIdentity.user_id == user.id))).scalars().all():
        token = decrypt_secret(ident.refresh_token)
        if token and await revoke_refresh_token(token, ident.client_id or ""):
            revoked += 1
        elif ident.refresh_token:
            kept += 1   # Apple injoignable : noté pour l'équipe, qui révoque à la main avant d'effacer
        await db.delete(ident)
    now = utcnow()
    user.is_active = False
    user.deletion_requested_at = now
    await db.commit()
    await auth_sessions.revoke_others(db, user.id, None)
    clear_auth_cookie(response)
    send_account_email(
        [PRIVACY_EMAIL], f"Suppression de compte demandée : {user.email}",
        f"Compte n° {user.id} ({user.email}, connexion : {user.auth_source}) : suppression demandée le "
        f"{now:%d/%m/%Y à %H:%M} UTC depuis {app_from_request(request) or 'un client inconnu'}.\n"
        f"Compte désactivé et appareils déconnectés. Données à effacer avant le "
        f"{now + timedelta(days=DELETE_PURGE_DAYS):%d/%m/%Y}.\n"
        f"Apple : {revoked} accès révoqué(s)" + (f", {kept} à révoquer à la main." if kept else "."),
        error_label="suppression de compte")
    return {"deleted": True, "purge_within_days": DELETE_PURGE_DAYS}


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
    SSO (Google) n'ont pas de mot de passe utilisable (secret aléatoire), il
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
        _send_verify_email(user)
    return {"sent": True}


@router.post("/verify-email/confirm")
async def confirm_email_verification(body: TokenBody, db: AsyncSession = Depends(get_db)):
    """Valide le token de confirmation et passe email_verified=True. Idempotent
    (déjà vérifié -> 200). Le token est lié à l'email courant : rejeté (401) s'il
    a changé depuis l'émission."""
    payload = decode_token(body.token, expected_scope="verify_email")
    user = await db.get(User, int(payload["sub"]))
    if user is None or payload.get("fp") != account_fingerprint(user.email):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Lien de confirmation invalide ou expiré")
    if not user.email_verified:
        user.email_verified = True
        # Adresse prouvée : les invitations d'équipe en attente pour elle deviennent des appartenances.
        await consume_invitations(db, user)
        await db.commit()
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
    # Comptes SSO (Google) : le mot de passe local n'est pas la source de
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
