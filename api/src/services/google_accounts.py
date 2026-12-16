import secrets

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import hash_password
from src.core.time import utcnow
from src.models.signup_signal import KIND_SIGNUP
from src.models.user import SsoSignupExtras, User
from src.services import auth_sessions, avatar, cm_provisional, signup_guard, signup_signals
from src.services.auth_service import adopt_sso_account
from src.services.google_oauth import GoogleAuthError, verify_google_id_token
from src.services.org_service import consume_invitations
from src.services.user_apps import client_ip


async def verified_google_claims(credential: str) -> dict:
    try:
        return await verify_google_id_token(credential)
    except GoogleAuthError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e))


async def google_account(db: AsyncSession, request: Request, body: SsoSignupExtras, claims: dict) -> tuple[User, bool]:
    """Compte d'un jeton Google vérifié, retrouvé par son adresse, adopté ou créé. Renvoie (compte, créé). Partagé par
    la connexion du site et celle des apps qui ont leur propre session."""
    email = claims["email"].lower().strip()
    # Adresse seulement tapée (jamais prouvée) sur un compte provisoire de parcours d'inscription : rendue, Google
    # vient de prouver qu'elle est à l'appelant (sinon n'importe qui bloquerait sa connexion pendant un parcours).
    await cm_provisional.release_unproven_claim(db, email)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    created = user is None
    unproven = False
    if user is None:
        # Pas de mot de passe utilisable : un secret aléatoire remplit la colonne NOT NULL. Google a déjà vérifié
        # l'adresse (verify_google_id_token rejette un email non vérifié).
        name = (claims.get("name") or email.split("@")[0]).strip()[:120] or email
        picture = await avatar.fetch_and_store_avatar(claims.get("picture"))
        record = signup_signals.records_signup(request)
        guard = await signup_guard.check_sso(body.turnstile_token, client_ip(request)) if record else None
        user = User(email=email, hashed_password=hash_password(secrets.token_urlsafe(32)),
                    name=name, auth_source="google", avatar_url=picture, email_verified=True)
        db.add(user)
        await db.flush()
        if record:
            await signup_signals.record(db, user, request, KIND_SIGNUP, "google", guard, body.context, claims)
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
            # Photo récupérée une seule fois, pas à chaque connexion : pas de fichiers orphelins accumulés.
            user.avatar_url = await avatar.fetch_and_store_avatar(claims.get("picture"))

    user.last_login = utcnow()
    # Adoption et fermeture des sessions partent dans le même commit (revoke_others commite tout ce qui est en
    # attente), avant toute ouverture de session : sinon défi 2FA au titulaire, ou sessions de l'auteur gardées si la
    # fermeture échouait seule sans jamais être retentée. request=None : même une session portée par cette requête est
    # fermée.
    if unproven:
        await auth_sessions.revoke_api_grants(db, user.id)
        await auth_sessions.revoke_others(db, user.id, None)
    else:
        await db.commit()
    await db.refresh(user)
    return user, created
