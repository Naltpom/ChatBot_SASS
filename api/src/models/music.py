from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)

from src.core.database import Base
from src.core.time import utcnow

# Statuts d'une commande
ORDER_PENDING = "pending"     # Checkout Stripe créé, paiement pas encore confirmé
ORDER_PAID = "paid"           # payée (ou gratuite) : liens de téléchargement actifs
ORDER_EXPIRED = "expired"     # session Checkout expirée sans paiement
ORDER_FAILED = "failed"       # paiement asynchrone refusé
ORDER_REFUNDED = "refunded"   # remboursée par l'admin dans Stripe : liens coupés
SUB_ACTIVE_STATES = ("trialing", "active")
ORDER_DISPUTED = "disputed"   # litige bancaire en cours : accès coupé ; litige gagné -> payée, perdu -> remboursée

# Origine d'une partition : vidéo d'une routine de production, ou morceau libre importé en masse (sans vidéo, à filmer un jour).
ORIGIN_VIDEO = "video"
ORIGIN_IMPORT = "import"

PROMO_PERCENT = "percent"
PROMO_AMOUNT = "amount"
PROMO_TRIAL = "trial"     # essai gratuit de l'abonnement (value = jours), jamais une réduction sur une partition


class MusicSheet(Base):
    __tablename__ = "music_sheets"

    id = Column(Integer, primary_key=True)
    # Référence côté production (« ghost-hands/2026-11-20_12h20 ») : clé d'upsert.
    source_ref = Column(String(200), nullable=False, unique=True)
    # Un morceau regroupe ses instruments (lot) : même piece_slug.
    piece_slug = Column(String(160), nullable=False, index=True)
    piece_title = Column(String(300), nullable=False)
    composer = Column(String(200), nullable=True)
    instrument = Column(String(40), nullable=False)        # clé : piano, violon, guitare, batterie…
    instrument_label = Column(String(60), nullable=False)  # libellé anglais : Piano, Violin…
    title = Column(String(400), nullable=False)            # titre de la vidéo
    rights = Column(String(80), nullable=True)             # « domaine public », « protégé (reprise) »…
    public_domain = Column(Boolean, nullable=False, default=False)
    published = Column(Boolean, nullable=False, default=False)
    published_at = Column(DateTime, nullable=True)
    pages = Column(Integer, nullable=False, default=1)
    reel_url = Column(Text, nullable=True)
    has_cover = Column(Boolean, nullable=False, default=False)
    # Prix propre à cette partition (centimes) ; NULL = prix général.
    price_cents = Column(Integer, nullable=True)
    # Date de sortie de la vidéo (tri « nouveautés »).
    released_at = Column(DateTime, nullable=True)
    # Chiffres publics du Reel (envoyés par la production depuis l'API Instagram).
    instagram_likes = Column(Integer, nullable=True)
    instagram_comments = Column(Integer, nullable=True)
    stats_updated_at = Column(DateTime, nullable=True)
    # Notes horodatées de la vidéo (lecteur « Play ») : MUSIC_DIR/<id>/notes.json.
    has_notes = Column(Boolean, nullable=False, default=False)
    # Niveau 1 à 5 calculé depuis les notes (src/ghosthands/catalog/difficulty.py) ; NULL = à calculer.
    level = Column(Integer, nullable=True)
    # Posts de la vidéo sur les réseaux : [{"platform": "instagram"|"youtube"|"tiktok", "url": …}].
    videos = Column(JSON, nullable=True)
    # Décor de la vidéo parcours du morceau, repris par la glissade de l'app ; NULL = pas de vidéo parcours.
    ride_decor = Column(String(20), nullable=True)
    origin = Column(String(10), nullable=False, default=ORIGIN_VIDEO, server_default=ORIGIN_VIDEO, index=True)
    # Page d'où vient un morceau importé (licence et crédit de l'édition).
    source_url = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class MusicSettings(Base):
    __tablename__ = "music_settings"

    id = Column(Integer, primary_key=True)  # toujours 1
    unit_price_cents = Column(Integer, nullable=False, default=199)
    # Prix de toutes les partitions d'un même morceau (≥ 2 instruments) ; NULL = pas de lot.
    bundle_price_cents = Column(Integer, nullable=True, default=299)
    # Abonnement « toutes les partitions » (test A/B) : trois formules, renouvelées automatiquement.
    sub_weekly_cents = Column(Integer, nullable=False, default=499)
    sub_monthly_cents = Column(Integer, nullable=False, default=799)
    sub_yearly_cents = Column(Integer, nullable=False, default=4999)
    currency = Column(String(3), nullable=False, default="eur")
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class MusicPromoCode(Base):
    __tablename__ = "music_promo_codes"

    id = Column(Integer, primary_key=True)
    code = Column(String(40), nullable=False, unique=True)  # majuscules
    kind = Column(String(10), nullable=False)               # percent | amount | trial (essai de l'abonnement)
    value = Column(Integer, nullable=False)                 # % (1-100), centimes, ou jours d'essai
    active = Column(Boolean, nullable=False, default=True)
    max_uses = Column(Integer, nullable=True)               # NULL = illimité
    uses = Column(Integer, nullable=False, default=0)       # commandes payées
    expires_at = Column(DateTime, nullable=True)
    # Un code de réduction peut aussi ouvrir un essai gratuit de l'abonnement (jours) ; NULL = non.
    trial_days = Column(Integer, nullable=True)
    applies_to = Column(String(10), nullable=False, default="sheet")  # sheet | sub | both
    note = Column(String(200), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class MusicOrder(Base):
    __tablename__ = "music_orders"
    __table_args__ = (
        Index("ix_music_orders_status_created", "status", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(String(40), nullable=False, unique=True)
    status = Column(String(20), nullable=False, default=ORDER_PENDING)
    email = Column(String(320), nullable=True)
    lang = Column(String(5), nullable=False, default="en")
    subtotal_cents = Column(Integer, nullable=False)  # après lot, avant code promo
    discount_cents = Column(Integer, nullable=False, default=0)
    amount_cents = Column(Integer, nullable=False)    # payé
    currency = Column(String(3), nullable=False, default="eur")
    promo_code_id = Column(Integer, ForeignKey("music_promo_codes.id", ondelete="SET NULL"), nullable=True)
    promo_code = Column(String(40), nullable=True)
    stripe_session_id = Column(String(255), nullable=True, unique=True)
    stripe_payment_intent = Column(String(255), nullable=True)
    # Consentement horodaté : exécution immédiate + renonciation au droit de rétractation.
    consent_at = Column(DateTime, nullable=False)
    # Compte de l'acheteur s'il était connecté (facultatif).
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    # Pseudo Instagram facultatif : envoi en plus dans la conversation « SHEET » (fenêtre de 24 h).
    instagram_username = Column(String(60), nullable=True)
    instagram_sent_at = Column(DateTime, nullable=True)
    instagram_status = Column(String(40), nullable=True)  # sent | no_conversation | window_closed | error
    paid_at = Column(DateTime, nullable=True)
    emailed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    # Partition offerte par un administrateur (commande à 0 €, sans paiement).
    granted_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # Code de suivi du lien d'arrivée (?b=…), si le visiteur a accepté le suivi.
    track_code = Column(String(16), nullable=True, index=True)


class MusicOrderItem(Base):
    __tablename__ = "music_order_items"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("music_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="RESTRICT"), nullable=False, index=True)
    label = Column(String(500), nullable=False)
    price_cents = Column(Integer, nullable=False)
    downloads = Column(Integer, nullable=False, default=0)


class MusicReview(Base):
    """Avis d'un acheteur vérifié (compte connecté ayant une commande payée de la partition)."""
    __tablename__ = "music_reviews"
    __table_args__ = (UniqueConstraint("sheet_id", "user_id", name="uq_music_reviews_sheet_user"),)

    id = Column(Integer, primary_key=True)
    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    rating = Column(Integer, nullable=False)          # 1 à 5
    comment = Column(Text, nullable=True)
    hidden = Column(Boolean, nullable=False, default=False)  # retiré par l'admin (règles des CGU)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class MusicTrackLink(Base):
    """Lien suivi envoyé à quelqu'un (ex. réponse à « SHEET ») : son code ?b=… et à qui il a été donné."""
    __tablename__ = "music_track_links"

    code = Column(String(16), primary_key=True)
    instagram_username = Column(String(60), nullable=True)
    source = Column(String(40), nullable=True)            # sheet_dm, merci…
    sheet_ref = Column(String(120), nullable=True)        # source_ref de la partition du lien
    variant = Column(String(10), nullable=True)           # test A/B : sheet (prix par partition) | sub (abonnement)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class MusicTrackEvent(Base):
    """Ce que fait sur le site un visiteur arrivé par un lien suivi, après avoir accepté le suivi."""
    __tablename__ = "music_track_events"
    __table_args__ = (Index("ix_music_track_events_code_at", "code", "created_at"),)

    id = Column(Integer, primary_key=True)
    code = Column(String(16), nullable=False)
    visit = Column(String(16), nullable=False)            # une visite (onglet) : plusieurs par code
    kind = Column(String(40), nullable=False)             # landing, page, play, add_to_cart, checkout, purchase…
    path = Column(String(300), nullable=True)
    data = Column(Text, nullable=True)                    # JSON court (instrument, montant…)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class MusicSubscription(Base):
    """Abonnement « toutes les partitions » (Stripe, chaque semaine), lié à un compte."""
    __tablename__ = "music_subscriptions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    email = Column(String(320), nullable=True)
    stripe_subscription_id = Column(String(255), nullable=True, unique=True)
    stripe_customer_id = Column(String(255), nullable=True)
    stripe_session_id = Column(String(255), nullable=True, unique=True)
    status = Column(String(20), nullable=False, default="incomplete")  # incomplete, trialing, active, past_due, canceled…
    plan = Column(String(10), nullable=False, default="week")  # week | month | year
    weekly_cents = Column(Integer, nullable=False)  # prix de la formule (par semaine, mois ou an selon `plan`)
    trial_end = Column(DateTime, nullable=True)
    current_period_end = Column(DateTime, nullable=True)
    cancel_at_period_end = Column(Boolean, nullable=False, default=False)
    # Offre de rétention (-50 % sur le prochain paiement) : proposée une seule fois par compte
    retention_offered_at = Column(DateTime, nullable=True)
    retention_accepted_at = Column(DateTime, nullable=True)
    # Remise (%) des codes sur le premier paiement ; avec un essai, posée chez Stripe après la création
    first_discount_pct = Column(Integer, nullable=True)
    first_discount_applied = Column(Boolean, nullable=False, default=False)
    trial_requested = Column(Boolean, nullable=False, default=False)
    card_fingerprint = Column(String(64), nullable=True, index=True)
    promo_code = Column(String(40), nullable=True)
    track_code = Column(String(16), nullable=True, index=True)
    consent_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class MusicSubDownload(Base):
    """PDF téléchargé par un abonné (limite pendant l'essai)."""
    __tablename__ = "music_sub_downloads"
    __table_args__ = (UniqueConstraint("subscription_id", "sheet_id", name="uq_music_sub_downloads"),)

    id = Column(Integer, primary_key=True)
    subscription_id = Column(Integer, ForeignKey("music_subscriptions.id", ondelete="CASCADE"), nullable=False, index=True)
    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=False)
    in_trial = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class MusicAppDevice(Base):
    """Téléphone relié à un compte par l'app Ghost Hands (jeton d'appareil haché)."""
    __tablename__ = "music_app_devices"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    platform = Column(String(10), nullable=True)
    # Pays (code ISO) de la dernière activité, déduit de l'adresse IP, qui n'est pas gardée.
    country = Column(String(2), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    # Jeton précédent, encore accepté peu de temps après un renouvellement (réponse perdue en route).
    prev_token_hash = Column(String(64), nullable=True, index=True)
    rotated_at = Column(DateTime, nullable=True)
    # Second facteur franchi sur cet appareil (connexion ou déverrouillage) : condition du mode admin de l'app.
    mfa_at = Column(DateTime, nullable=True)


class MusicAppPurchase(Base):
    """Abonnement acheté dans l'app (Google Play), tel que Google l'a confirmé à la dernière lecture."""
    __tablename__ = "music_app_purchases"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    store = Column(String(10), nullable=False, default="google")
    token_hash = Column(String(64), nullable=False, unique=True)
    purchase_token = Column(Text, nullable=False)
    product_id = Column(String(120), nullable=True)
    order_id = Column(String(120), nullable=True)
    state = Column(String(60), nullable=False)
    expires_at = Column(DateTime, nullable=True)
    acknowledged = Column(Boolean, nullable=False, default=False)
    signed_at = Column(DateTime, nullable=True)  # Apple : date de signature de la transaction qui donne l'état
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)



class MusicProGift(Base):
    """Abonnement de l'app Ghost Hands offert par un admin de music, sans paiement : Joueur ou Créateur, jusqu'à
    `ends_at` (sans date : jusqu'à son retrait)."""
    __tablename__ = "music_pro_gifts"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    granted_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    plan = Column(String(10), nullable=False, default="creator")  # player | creator
    ends_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


OFFER_KINDS = ("downgrade", "winback", "upgrade")


class MusicAppOffer(Base):
    """Remise personnelle proposée dans l'app Ghost Hands, une seule à la fois par compte. `kind` est aussi l'identifiant
    de l'offre dans les boutiques : offre « déterminée par le développeur » de Google Play, offre promotionnelle de
    l'App Store, déclarées sur chaque produit `tier`. Gardée après usage : c'est l'historique qui espace les offres."""
    __tablename__ = "music_app_offers"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(12), nullable=False)
    tier = Column(String(10), nullable=False)  # player | creator : niveau que l'offre fait prendre
    created_at = Column(DateTime, nullable=False, default=utcnow)
    ends_at = Column(DateTime, nullable=False)
    dismissed_at = Column(DateTime, nullable=True)
    accepted_at = Column(DateTime, nullable=True)
    discount_ends_at = Column(DateTime, nullable=True)

BETA_PENDING = "pending"
BETA_INVITED = "invited"
BETA_PLATFORMS = ("android", "ios")


class MusicBetaSignup(Base):
    """Demande d'accès à la bêta de l'app Ghost Hands, une par compte. Sur Android, `play_email` est l'adresse du compte
    Google Play à inviter comme testeur ; `tester_added_at` : ajoutée au groupe Google des testeurs ; `moved_at` :
    e-mail du test fermé reçu (pour un testeur du test interne, celui qui explique le changement) ; `email_failed_at` :
    dernier envoi raté, réessayé au passage suivant."""
    __tablename__ = "music_beta_signups"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    platform = Column(String(10), nullable=False)
    play_email = Column(String(255), nullable=True)
    lang = Column(String(5), nullable=False, default="en")
    status = Column(String(12), nullable=False, default=BETA_PENDING)
    notified_at = Column(DateTime, nullable=True)
    reminded_at = Column(DateTime, nullable=True)
    moved_at = Column(DateTime, nullable=True)
    email_failed_at = Column(DateTime, nullable=True)
    tester_added_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


COMPOSITION_INSTRUMENTS = ("batterie",)
SUBMISSION_PENDING = "pending"
SUBMISSION_SELECTED = "selected"
SUBMISSION_DECLINED = "declined"
SUBMISSION_STATES = (SUBMISSION_PENDING, SUBMISSION_SELECTED, SUBMISSION_DECLINED)


class MusicComposition(Base):
    """Morceau écrit dans l'éditeur de l'app Ghost Hands. `notes` est un ensemble de cases de la grille
    `[pas, piste, vélocité]` : poser ou retirer une case commute, ce qui permettra de fusionner les modifications de
    plusieurs auteurs ; `version` augmente à chaque enregistrement et refuse une écriture faite sur une copie dépassée."""
    __tablename__ = "music_compositions"

    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(80), nullable=False)
    instrument = Column(String(40), nullable=False, default="batterie")
    # Son choisi par l'auteur parmi ceux de l'instrument ; NULL = son par défaut.
    sound = Column(String(20), nullable=True)
    bpm = Column(Integer, nullable=False)
    beats_per_bar = Column(Integer, nullable=False, default=4)
    steps_per_beat = Column(Integer, nullable=False, default=4)
    bars = Column(Integer, nullable=False)
    notes = Column(JSON, nullable=False, default=list)
    # Pistes en plus de la principale (mode orchestre) : [{instrument, sound, notes}] ; NULL = une seule piste.
    tracks = Column(JSON, nullable=True)
    version = Column(Integer, nullable=False, default=1)
    # Lien de partage (lecture pour tous, remix pour un Pro) ; NULL = non partagée.
    share_token = Column(String(32), nullable=True, unique=True)
    remix_of_id = Column(Integer, ForeignKey("music_compositions.id", ondelete="SET NULL"), nullable=True)
    # Image du morceau (fichier de src/ghosthands/images, nouveau nom à chaque envoi).
    image = Column(String(40), nullable=True)
    # Photo de fond verticale du morceau, mêmes règles que l'image.
    background = Column(String(40), nullable=True)
    backdrop = Column(String(16), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class MusicCompositionSubmission(Base):
    """Composition proposée pour les comptes Ghost Hands : copie figée au moment de la proposition (l'auteur peut
    continuer à modifier la sienne), accord de l'auteur daté avec la version du texte accepté, nom sous lequel le
    créditer. Une proposition par composition ; les votes s'y rattacheront par `id`."""
    __tablename__ = "music_composition_submissions"

    id = Column(Integer, primary_key=True)
    composition_id = Column(Integer, ForeignKey("music_compositions.id", ondelete="CASCADE"), nullable=False, unique=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    snapshot = Column(JSON, nullable=False)
    credit_name = Column(String(80), nullable=False)
    consent_terms = Column(String(20), nullable=False)
    consent_at = Column(DateTime, nullable=False, default=utcnow)
    status = Column(String(12), nullable=False, default=SUBMISSION_PENDING, index=True)
    # Niveau 1 à 5 : calculé depuis la copie, ajusté d'un cran au plus par l'auteur ; NULL = à calculer.
    level = Column(Integer, nullable=True, index=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class MusicCompositionVote(Base):
    """Vote d'un compte pour une proposition de la communauté (un par compte et par proposition)."""
    __tablename__ = "music_composition_votes"
    __table_args__ = (UniqueConstraint("submission_id", "user_id", name="uq_music_composition_vote"),)

    id = Column(Integer, primary_key=True)
    submission_id = Column(Integer, ForeignKey("music_composition_submissions.id", ondelete="CASCADE"), nullable=False,
                           index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)
