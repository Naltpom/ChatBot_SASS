"""« Se connecter avec Apple » : vérification du jeton d'identité et compte qu'il désigne (retrouvé, adopté ou créé),
pour la connexion du site (/api/auth/apple) et pour celle des apps qui ouvrent leur propre session."""
import secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, Request, status
from pydantic import Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import hash_password
from src.core.time import utcnow
from src.models.apple_identity import AppleIdentity, AppleUsedToken
from src.models.signup_signal import KIND_SIGNUP
from src.models.user import SsoSignupExtras, User
from src.services import auth_sessions, cm_provisional, signup_guard, signup_signals
from src.services.apple_oauth import (
    AppleAuthError,
    AppleNotConfigured,
    keep_refresh_token,
    token_digest,
    verify_apple_id_token,
)
from src.services.auth_service import adopt_sso_account
from src.services.org_service import consume_invitations
from src.services.user_apps import client_ip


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
SSO_SOURCES = ("google", "apple")
APPLE_CONFLICT = "Connexion déjà en cours : réessayez."
APPLE_NO_EMAIL = "Apple n'a pas transmis d'adresse e-mail vérifiée : connectez-vous avec votre e-mail."
APPLE_NEW_ACCOUNT_NAME = "Nouveau compte"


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
    return APPLE_NEW_ACCOUNT_NAME if private else email.split("@")[0][:120]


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
    unproven = user.auth_source not in SSO_SOURCES and await adopt_sso_account(db, user, "apple")
    return user, False, unproven


async def verified_apple_claims(body: AppleAuthPayload, accepted: Optional[list[str]] = None) -> dict:
    try:
        if accepted:
            return await verify_apple_id_token(body.id_token, body.nonce, accepted)
        return await verify_apple_id_token(body.id_token, body.nonce)
    except AppleNotConfigured as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    except AppleAuthError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e))


async def apple_account(db: AsyncSession, request: Request, body: AppleAuthPayload, claims: dict) -> tuple[User, bool]:
    """Compte d'un jeton Apple vérifié : retrouvé par son `sub`, sinon par l'adresse prouvée (adopté ou créé).
    Renvoie (compte, créé). Partagé par la connexion du site et celle des apps qui ont leur propre session."""
    email = (claims.get("email") or "").lower().strip()
    proven = email if email and claims["email_verified"] else None
    private = claims["is_private_email"]
    sub = str(claims["sub"])
    ident = (await db.execute(select(AppleIdentity).where(AppleIdentity.sub == sub))).scalar_one_or_none()
    if ident is None and proven is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, APPLE_NO_EMAIL)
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
        raise HTTPException(status.HTTP_409_CONFLICT, APPLE_CONFLICT)
    if exchange:
        await keep_refresh_token(db, ident.id, body.authorization_code, claims["aud"], request.headers.get("origin"))
    await db.refresh(user)
    return user, created
