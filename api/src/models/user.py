"""Multi-tenant : User (personne) <-> Organization (client SaaS) via Membership.

Une personne peut appartenir a PLUSIEURS organisations. Une organisation est
toujours une equipe (la notion de type « perso » a disparu : un bot perso
appartient directement a un user via Bot.owner_user_id, sans org).
Roles : admin (tout gerer) / member (permissions fines PAR BOT : copy, test,
appearance, context, security, inbox). Les superadmins (staff) voient tout.

Invitation : membre invite par email sans compte existant -> rejoint
automatiquement l'organisation a la creation de son compte.
"""
import math
from datetime import date, datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)

from src.core.database import Base
from src.core.time import utcnow

# Permissions par bot accordables aux membres (les admins ont tout).
# 'inbox' (live chat conseiller) volontairement EN FIN de liste : la matrice
# de la page Équipe suit cet ordre (contrainte e2e sur la 1re colonne).
BOT_PERMS = ["copy", "test", "appearance", "context", "security", "inbox"]


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    name = Column(String, nullable=False)
    avatar_url = Column(String, nullable=True)  # photo de profil (SSO Google, hébergée localement)
    nickname = Column(String(40), nullable=True)  # pseudo affiché (boutique music), facultatif
    auth_source = Column(String, default="local", nullable=False)  # local | google | apple
    # Vérification SOUPLE de l'email : le compte est actif dès l'inscription, on
    # affiche juste une bannière non bloquante tant que c'est False (jamais un
    # gate sur le login). Passe True via le lien de confirmation (token signé).
    email_verified = Column(Boolean, default=False, nullable=False,
                            server_default=text("false"))
    # Ancien « superadmin » global : ne donne plus rien par lui-même depuis les adhésions par app (user_apps.role,
    # services/memberships.py) ; gardé pour l'historique et le retour arrière. Repris en « admin de chapote.fr ».
    is_superadmin = Column(Boolean, default=False, nullable=False)
    # Propriétaire de la plateforme : admin de chaque app, y compris les futures, quoi qu'il arrive.
    is_platform_owner = Column(Boolean, default=False, nullable=False, server_default=text("false"))
    # Données communes à toutes les apps (le pseudo est `nickname`) : prénom, nom, date de naissance.
    first_name = Column(String(80), nullable=True)
    last_name = Column(String(80), nullable=True)
    birth_date = Column(Date, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    last_login = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    # Service par lequel le compte a été créé (chapote, music…). NULL = compte antérieur (chapote).
    signup_app = Column(String(30), nullable=True)
    # Accès à cm.chapote.fr pendant la bêta privée (CM_APP_AVAILABLE faux, services/cm_launch.py) :
    # NULL = liste d'attente ; « beta » = bêta-testeur accepté ; « actif » = accès complet (comptes
    # inscrits avant la liste d'attente). Sans effet quand cm est ouvert au public.
    cm_access = Column(String(20), nullable=True)
    # Parcours d'inscription caché par lequel le compte a été créé (services/cm_journeys.py : classique,
    # planifier, discussion). NULL = inscription ordinaire.
    cm_signup_journey = Column(String(20), nullable=True)
    # « Me prévenir » de la future offre de stockage au Go (parcours « discussion », services/cm_discussion.py) :
    # depuis quand la personne veut être prévenue ; NULL = non. Aucun paiement, aucun e-mail envoyé pour l'instant.
    cm_plan_notify_at = Column(DateTime, nullable=True)
    # --- Facturation (le User est le Customer Stripe — spec §1.3) ---
    stripe_customer_id = Column(String, unique=True, nullable=True, index=True)  # cus_...
    billing_grouping = Column(String, nullable=False, default="total",
                              server_default=text("'total'"))  # per_bot | total | per_org
    billing_email = Column(String, nullable=True)              # défaut applicatif = user.email
    # --- 2FA (TOTP authenticator + WebAuthn passkeys) ---
    # totp_secret : secret base32 CHIFFRÉ (Fernet) ; None tant que non enrôlé.
    # totp_enabled passe à True seulement après vérification d'un 1er code.
    totp_secret = Column(String, nullable=True)
    totp_enabled = Column(Boolean, default=False, nullable=False,
                          server_default=text("false"))
    # Codes de secours : liste de hashs (bcrypt), usage unique, consommés à l'emploi.
    twofa_recovery = Column(JSON, nullable=True)
    # Challenge WebAuthn transitoire (base64url) + horodatage pour expiration.
    webauthn_challenge = Column(String, nullable=True)
    webauthn_challenge_at = Column(DateTime, nullable=True)
    # Compte fermé, purgé au ménage horaire : suppression demandée par la personne, ou compte jamais confirmé de la
    # liste d'attente de cm (services/cm_waitlist_purge.py).
    deletion_requested_at = Column(DateTime, nullable=True)
    # Dernier e-mail de repli à l'adresse RGPD pour ce compte (purge en échec) : un par 24 h au plus.
    deletion_alerted_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_users_deletion_requested_at", "deletion_requested_at",
              postgresql_where=text("deletion_requested_at IS NOT NULL")),
    )


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    # Owner d'org = payeur des bots d'équipe (spec §1.1). L'owner est TOUJOURS
    # membre admin (invariant applicatif posé par le mini-volet owner §1.2).
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "organization_id"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    role = Column(String, default="member", nullable=False)  # admin | member
    # Permissions par bot pour les members : {"<bot_id>": ["copy", "test", ...]}
    permissions = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class Invitation(Base):
    """Invitation en attente : email sans compte. Consommee a l'inscription."""
    __tablename__ = "invitations"
    __table_args__ = (UniqueConstraint("email", "organization_id"),)

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    email = Column(String, nullable=False, index=True)
    role = Column(String, default="member", nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class WebAuthnCredential(Base):
    """Passkey (clé WebAuthn) enregistrée par un user — 2nd facteur / sans mdp.

    Stocke l'identifiant public de la credential et sa clé publique COSE
    (base64url), plus le compteur anti-rejeu (sign_count). Aucun secret : la
    clé privée ne quitte jamais l'authenticator (Face ID / clé physique…)."""
    __tablename__ = "webauthn_credentials"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    credential_id = Column(String, unique=True, nullable=False, index=True)  # base64url
    public_key = Column(String, nullable=False)            # COSE, base64url
    sign_count = Column(Integer, nullable=False, default=0)
    transports = Column(JSON, nullable=True)               # ["internal","hybrid",…]
    name = Column(String, nullable=False, default="Passkey")
    created_at = Column(DateTime, default=utcnow, nullable=False)
    last_used_at = Column(DateTime, nullable=True)


# --- Schemas Pydantic ---

class InvitePayload(BaseModel):
    email: EmailStr
    role: str = Field("member", pattern="^(admin|member)$")


_CONTEXT_TEXT_MAX = {"tz": 64, "origin": 16, "select_by": 32}
_LANG_MAX = 35
_LANGS_MAX = 5


class SignupContextIn(BaseModel):
    """Contexte joint à la création d'un compte pour le relevé anti-fraude (services/signup_signals.py) : fuseau IANA de
    l'appareil, langues préférées, page d'origine (register | login | mobile ; une autre valeur n'est pas relevée),
    `select_by` de Google Identity Services. Mêmes bornes que `signupContext` de shared/cm-core/sso.ts."""
    tz: str | None = Field(None, max_length=_CONTEXT_TEXT_MAX["tz"])
    langs: list[Annotated[str, Field(max_length=_LANG_MAX)]] | None = Field(None, max_length=_LANGS_MAX)
    origin: str | None = Field(None, max_length=_CONTEXT_TEXT_MAX["origin"])
    select_by: str | None = Field(None, max_length=_CONTEXT_TEXT_MAX["select_by"])

    @classmethod
    def loose(cls, value: Any) -> "SignupContextIn | None":
        """Le contexte reçu, chaque valeur hors bornes ou d'un autre type ignorée ; None si ce n'est pas un objet."""
        if not isinstance(value, dict):
            return None

        texts = {k: v for k, limit in _CONTEXT_TEXT_MAX.items()
                 if isinstance(v := value.get(k), str) and len(v) <= limit}
        raw = value.get("langs")
        langs = ([x for x in raw if isinstance(x, str) and len(x) <= _LANG_MAX][:_LANGS_MAX]
                 if isinstance(raw, list) else None)
        return cls(langs=langs, **texts)


class SsoSignupExtras(BaseModel):
    """Contexte et jeton Turnstile joints à une connexion Google ou Apple pour le relevé du compte créé : jamais une
    cause d'échec, une valeur invalide est ignorée."""
    context: SignupContextIn | None = None
    turnstile_token: str | None = None

    @field_validator("context", mode="before")
    @classmethod
    def _loose_context(cls, v: Any) -> SignupContextIn | None:
        return v if isinstance(v, SignupContextIn) else SignupContextIn.loose(v)

    @field_validator("turnstile_token", mode="before")
    @classmethod
    def _loose_token(cls, v: Any) -> str | None:
        return v if isinstance(v, str) and len(v) <= 4000 else None


class UserRegister(BaseModel):
    email: EmailStr
    password: str
    name: str
    account_type: str = Field("perso", pattern="^(perso|entreprise)$")
    organization_name: str | None = None                       # requis si entreprise
    invites: list[InvitePayload] = Field(default_factory=list)  # entreprise uniquement
    # Anti-robot de l'inscription (services/signup_guard.py) : jeton Turnstile, champ piège invisible, durée de saisie.
    turnstile_token: str | None = Field(None, max_length=4000)
    website: str | None = Field(None, max_length=200)
    elapsed_ms: float | None = Field(None, ge=0, allow_inf_nan=False)
    context: SignupContextIn | None = None

    @field_validator("elapsed_ms", mode="before")
    @classmethod
    def _non_finite_elapsed_is_absent(cls, v: Any) -> Any:
        # NaN ou infini reçu en nombre JSON : traité comme absent (refus `signup_rejected`), car une erreur de
        # validation recopie la valeur dans la réponse 422, que JSON ne sait pas écrire.
        return None if isinstance(v, float) and not math.isfinite(v) else v


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class OrgOut(BaseModel):
    id: int
    name: str
    role: str = "member"                                  # role du user courant
    permissions: dict[str, Any] = Field(default_factory=dict)  # ses permissions par bot (member)
    is_owner: bool = False                                # org.owner_user_id == current_user.id

    model_config = ConfigDict(from_attributes=True)


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    avatar_url: str | None = None       # photo de profil (SSO Google) ou null
    auth_source: str = "local"          # local | google | apple
    email_verified: bool = False        # vérification souple (bannière non bloquante)
    is_superadmin: bool
    created_at: datetime | None = None
    last_login: datetime | None = None
    organizations: list[OrgOut] = Field(default_factory=list)
    # --- Facturation (lecture seule ; pilote l'affichage front) ---
    billing_grouping: str = "total"     # per_bot | total | per_org
    # Sérialisé sous la clé JSON `is_billing_enabled` (contrat front, spec §5.1 /
    # app/src/types/auth.ts). Reste accessible en `.billing_enabled` côté serveur.
    billing_enabled: bool = Field(False, serialization_alias="is_billing_enabled")
    owned_org_ids: list[int] = Field(default_factory=list)  # orgs où owner_user_id == user.id
    # --- 2FA (pilote l'UI : invite/force l'enrôlement) ---
    twofa_enabled: bool = False    # TOTP actif OU au moins une passkey
    twofa_required: bool = False   # vrai pour l'admin de n'importe quelle app (obligatoire)
    # --- Comptes Chapote (services/memberships.py) ---
    # `is_superadmin` ci-dessus = admin de L'APP de la requête (en-tête X-Chapote-App) : admin de chapote.fr sur
    # chapote.fr, de cm sur cm… (nom gardé pour les fronts).
    app: str = "chapote"                # app de la requête
    is_platform_owner: bool = False
    memberships: list[dict] = Field(default_factory=list)   # [{app, status, role}]
    nickname: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    birth_date: date | None = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class BillingGroupingUpdate(BaseModel):
    """Payload de mutation du format de facture (spec §4.2)."""
    grouping: str = Field(pattern="^(per_bot|total|per_org)$")


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class UserApp(Base):
    """Adhésion d'un compte Chapote à une app (chapote, cm, music, emails) : un compte = une identité commune ;
    chaque app a ses membres, leur état et leur rôle (services/memberships.py). Première et dernière utilisation."""
    __tablename__ = "user_apps"
    __table_args__ = (UniqueConstraint("user_id", "app", name="uq_user_apps_user_app"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    app = Column(String(30), nullable=False)
    first_seen_at = Column(DateTime, default=utcnow, nullable=False)
    last_seen_at = Column(DateTime, default=utcnow, nullable=False)
    # active = membre ; waitlist = liste d'attente (bêta de cm) ; blocked = refusé par un admin de l'app.
    status = Column(String(20), nullable=False, default="active", server_default="active")
    # member | admin | service (compte de la routine)
    role = Column(String(20), nullable=False, default="member", server_default="member")
    joined_at = Column(DateTime, nullable=True)            # passage à « active »
