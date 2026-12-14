from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    text,
)

from src.core.database import Base
from src.core.time import utcnow


class BotConfigPayload(BaseModel):
    modules: list[str] = Field(default_factory=list)   # sous-ensemble de MODULE_KEYS
    ai_tier_id: str | None = None                       # ai_free | ai_starter | ...
    ai_byok: bool = False


class BotEntitlement(Base):
    """Droits d'un bot, projetés depuis Stripe (jamais édités via PATCH /api/bots).
    Absence de ligne = socle gratuit. Schéma CANONIQUE."""
    __tablename__ = "bot_entitlements"

    id = Column(Integer, primary_key=True)
    bot_id = Column(Integer, ForeignKey("bots.id", ondelete="CASCADE"),
                    unique=True, nullable=False, index=True)

    modules = Column(JSON, default=list, nullable=False, server_default=text("'[]'"))  # sous-ensemble de MODULE_KEYS
    # Convention D4/B4 : NULL = illimité/non applicable ; 0 = module IA absent ; >=1 = quota mensuel
    ai_monthly_quota = Column(Integer, nullable=True)
    overage_mode = Column(String, nullable=False, default="block",
                          server_default=text("'block'"))  # block (v1) | meter (v2)
    # Plafond de sécurité du dépassement IA métré (v2) : nombre MAX de réponses
    # facturées au-delà du quota par mois. NULL = défaut technique OVERAGE_CAP_DEFAULT
    # (1000). Choix OWNER (toggle UI Facturation) ; préservé au reprojet webhook.
    overage_cap = Column(Integer, nullable=True)
    status = Column(String, nullable=False, default="active",
                    server_default=text("'active'"))        # active | trialing | past_due | canceled | inactive
    # Fin d'essai LEGACY (plus d'essai créé : abonnement actif/payant immédiat).
    # Conservé pour les abonnements antérieurs encore en 'trialing' chez Stripe :
    # au-delà -> GATE (resolver) si non débité. NULL hors d'un 'trialing' résiduel.
    trial_end = Column(DateTime, nullable=True)
    # source : stripe (payé / essai avec carte) | staff (override) | free (billing-OFF)
    source = Column(String, nullable=False, default="free",
                    server_default=text("'free'"))

    # Caps dérivés (null = constante technique par défaut)
    max_kb_sources = Column(Integer, nullable=True)   # def. kb_service.MAX_SOURCES_PER_BOT
    max_actions = Column(Integer, nullable=True)      # def. bots_helpers._MAX_ACTIONS=5
    max_mcp_servers = Column(Integer, nullable=True)  # def. bots_helpers._MAX_MCP_SERVERS=2

    stripe_subscription_id = Column(String, nullable=True, index=True)  # sub_...
    stripe_item_id = Column(String, nullable=True)                      # si_... (item metered v2)
    synced_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class BotStatusHistory(Base):
    __tablename__ = "bot_status_history"

    id = Column(Integer, primary_key=True)
    bot_id = Column(Integer, ForeignKey("bots.id", ondelete="CASCADE"),
                    nullable=False, index=True)
    old_status = Column(String, nullable=True)   # NULL = genèse (1re ligne)
    new_status = Column(String, nullable=False)
    actor_kind = Column(String, nullable=False)  # stripe | staff | owner | system
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"),
                           nullable=True)
    reason = Column(String, nullable=True)
    stripe_event_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class BillingSubscription(Base):
    """Miroir local des subscriptions Stripe (multi-sub sous 1 customer = le User).
    Index Stripe↔scope que le webhook traduit en entitlements. Schéma CANONIQUE."""
    __tablename__ = "billing_subscriptions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"),
                     nullable=False, index=True)             # le payeur (= customer)
    stripe_subscription_id = Column(String, unique=True, nullable=False, index=True)

    # Découpage selon billing_grouping au moment de la création :
    grouping = Column(String, nullable=False)     # total | per_bot | per_org
    scope_kind = Column(String, nullable=False)   # user_all | bot | org | user_personal
    scope_bot_id = Column(Integer, ForeignKey("bots.id", ondelete="SET NULL"),
                          nullable=True, index=True)
    scope_org_id = Column(Integer, ForeignKey("organizations.id", ondelete="SET NULL"),
                          nullable=True, index=True)

    status = Column(String, nullable=False, default="active")  # active|trialing|past_due|canceled|...
    current_period_start = Column(DateTime, nullable=True)
    current_period_end = Column(DateTime, nullable=True)
    cancel_at_period_end = Column(Boolean, nullable=False, default=False,
                                  server_default=text("false"))
    raw_items = Column(JSON, nullable=True)  # [{si_id, price_id, code, bot_id, qty}] (idempotence/resync)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class BillingProduct(Base):
    """Catalogue piloté en base (plus de STRIPE_PRICE_* en .env)."""
    __tablename__ = "billing_products"

    id = Column(Integer, primary_key=True)
    # base, ai_starter/growth/scale, mod_ai_byok, mod_rag, mod_inbox,
    # mod_actions, mod_mcp, mod_ab, mod_whitelabel, mtr_ai
    code = Column(String, unique=True, nullable=False, index=True)
    label = Column(String, nullable=False)
    description = Column(String, nullable=True)  # texte commercial, poussé sur le Product Stripe
    kind = Column(String, nullable=False)   # base | ai_tier | module | metered
    included_replies = Column(Integer, nullable=True)  # quota mensuel des lignes kind='ai_tier' (NULL sinon)
    # Axe IA métré (v2 — Stripe Billing Meters). Posés UNIQUEMENT sur la ligne
    # kind='metered' (mtr_ai), NULL ailleurs.
    # - stripe_meter_id   : id du Meter Stripe (mtr_...) créé au seed métré.
    # - meter_event_name  : event_name unique du Meter (= METER_EVENT_NAME), référencé
    #                       par le Price métré ET par les meter_events rapportés.
    stripe_meter_id = Column(String, nullable=True)
    meter_event_name = Column(String, nullable=True)
    # Remise d'intro 1er mois (éditable admin) : % porté par les paliers IA (ai_*)
    # et par 'base' (= défaut IA off / BYOK) ; coupon Stripe duration:once associé
    # (rotation à chaque changement de %). NULL ailleurs / pas de remise.
    intro_percent = Column(Integer, nullable=True)
    intro_coupon_id = Column(String, nullable=True)
    stripe_product_id = Column(String, nullable=True)
    stripe_price_id = Column(String, nullable=True, index=True)
    unit_amount = Column(Integer, nullable=False)            # centimes
    currency = Column(String, nullable=False, default="eur")
    interval = Column(String, nullable=False, default="month")
    is_active = Column(Boolean, nullable=False, default=True,
                       server_default=text("true"))
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class BillingPreset(Base):
    """Présélections du configurateur (bundles), pilotées en base (éditable admin).
    Le total affiché est recalculé serveur depuis billing_products (aucun prix ici)."""
    __tablename__ = "billing_presets"

    id = Column(Integer, primary_key=True)
    key = Column(String, unique=True, nullable=False, index=True)
    label = Column(String, nullable=False)
    tagline = Column(String, nullable=False, default="", server_default="")
    ai_tier_id = Column(String, nullable=True)    # code du palier IA (ou None)
    modules = Column(JSON, nullable=True)          # liste de clés de module (add-ons)
    recommended = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    sort_order = Column(Integer, nullable=False, default=0, server_default=text("'0'"))
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class BillingWebhookEvent(Base):
    """Idempotence webhook (event.id)."""
    __tablename__ = "billing_webhook_events"

    id = Column(Integer, primary_key=True)
    stripe_event_id = Column(String, unique=True, nullable=False, index=True)  # evt_...
    type = Column(String, nullable=False)
    received_at = Column(DateTime, default=utcnow, nullable=False)
    payload = Column(JSON, nullable=True)


class BotUsageCounter(Base):
    """Report v2 UNIQUEMENT (D7). PAS de ai_replies ici : la conso vit dans Message."""
    __tablename__ = "bot_usage_counters"
    __table_args__ = (UniqueConstraint("bot_id", "period", name="uq_bot_usage_bot_period"),)

    id = Column(Integer, primary_key=True)
    bot_id = Column(Integer, ForeignKey("bots.id", ondelete="CASCADE"), nullable=False, index=True)
    period = Column(String(7), nullable=False)   # "YYYY-MM" UTC (D8)
    reported_overage = Column(Integer, nullable=False, default=0, server_default=text("'0'"))
    period_start = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


# --- Schémas Pydantic (lecture seule, hors BOT_PERMS) ----------------------

class BillingProductOut(BaseModel):
    code: str
    label: str
    description: str | None = None
    kind: str                              # base | ai_tier | module | metered
    included_replies: int | None = None
    unit_amount: int                       # centimes
    currency: str = "eur"
    interval: str = "month"
    is_active: bool = True

    model_config = ConfigDict(from_attributes=True)


# --- Lien bot <-> site WordPress (plugin back-office) ----------------------

class BillingWordPressLink(Base):
    __tablename__ = "billing_wordpress_links"

    id = Column(Integer, primary_key=True)
    bot_id = Column(Integer, ForeignKey("bots.id", ondelete="CASCADE"),
                    unique=True, nullable=False, index=True)
    wordpress_site_url = Column(String, nullable=False, index=True)
    wordpress_post_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class BillingWordPressLinkOut(BaseModel):
    bot_id: int
    wordpress_site_url: str
    wordpress_post_id: int | None = None

    model_config = ConfigDict(from_attributes=True)
