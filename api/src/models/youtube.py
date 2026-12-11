"""Module YouTube « Chapote Publisher » (Espace client) : chaînes et Shorts.

Même modèle que le module TikTok (models/tiktok.py) : ownership polymorphe
(organisation XOR espace perso, CHECK), accès toujours scopé par tenant dans
routers/youtube.py.

- YouTubeAccount : une chaîne YouTube connectée par un tenant (unique par
  tenant + channel_id). Jetons OAuth Google CHIFFRÉS (Fernet) : ils ne sortent
  jamais de l'API. Déconnexion = révocation Google + jetons effacés +
  `revoked_at` (la ligne reste pour l'historique).
- YouTubePost : une vidéo (Short) envoyée par l'upload « resumable » de
  l'API YouTube Data v3. Garde le fichier temporaire le temps de l'envoi,
  puis suit le traitement de YouTube (uploadStatus).
"""
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)

from src.core.database import Base
from src.core.time import utcnow

# Statuts d'une publication. Côté Chapote : RECEIVING (vidéo en cours d'envoi
# vers Chapote), QUEUED (validée, envoi YouTube planifié), UPLOADING (envoi
# vers YouTube). Ensuite : PROCESSING (YouTube traite la vidéo), PUBLISHED
# (uploadStatus « processed »), FAILED.
POST_RECEIVING = "RECEIVING"
POST_QUEUED = "QUEUED"
POST_UPLOADING = "UPLOADING"
POST_PROCESSING = "PROCESSING"
POST_PUBLISHED = "PUBLISHED"
POST_FAILED = "FAILED"
POST_ACTIVE = (POST_RECEIVING, POST_QUEUED, POST_UPLOADING)

PRIVACY_STATUSES = ("public", "unlisted", "private")


class YouTubeAccount(Base):
    __tablename__ = "youtube_accounts"
    __table_args__ = (
        CheckConstraint("(owner_user_id IS NULL) <> (organization_id IS NULL)",
                        name="ck_youtube_accounts_owner_xor_org"),
        Index("uq_youtube_accounts_org_channel", "organization_id", "channel_id", unique=True,
              postgresql_where=text("organization_id IS NOT NULL")),
        Index("uq_youtube_accounts_user_channel", "owner_user_id", "channel_id", unique=True,
              postgresql_where=text("owner_user_id IS NOT NULL")),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    connected_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    channel_id = Column(String, nullable=False)
    title = Column(String, nullable=True)
    handle = Column(String, nullable=True)            # @pseudo (snippet.customUrl)
    thumbnail_url = Column(Text, nullable=True)
    scopes = Column(Text, nullable=True)              # séparés par des espaces (format Google)
    access_token_enc = Column(Text, nullable=True)
    refresh_token_enc = Column(Text, nullable=True)
    access_token_expires_at = Column(DateTime, nullable=True)
    # Refresh refusé (invalid_grant : révoqué, mot de passe changé, app « en
    # test » au-delà de 7 jours…) : l'UI affiche « À reconnecter ».
    needs_reconnect = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    # cm : n'accepter que des œuvres du domaine public sur cette chaîne (refus 422 rights_protected sinon).
    public_domain_only = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    # status.longUploadsStatus relu à chaque relevé (allowed | eligible | disallowed) ; null : pas encore relevé.
    long_uploads = Column(String(20), nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class YouTubePost(Base):
    __tablename__ = "youtube_posts"
    __table_args__ = (
        CheckConstraint("(owner_user_id IS NULL) <> (organization_id IS NULL)",
                        name="ck_youtube_posts_owner_xor_org"),
        CheckConstraint("privacy_status IN ('public', 'unlisted', 'private')",
                        name="ck_youtube_posts_privacy"),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    youtube_account_id = Column(Integer, ForeignKey("youtube_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # Métadonnées YouTube (snippet + status)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    tags = Column(JSON, nullable=True)
    category_id = Column(String, nullable=True)
    default_language = Column(String, nullable=True)
    privacy_status = Column(String, nullable=False)
    publish_at = Column(DateTime, nullable=True)       # mise en ligne programmée (privée jusque-là)
    made_for_kids = Column(Boolean, nullable=False, default=False)
    synthetic_media = Column(Boolean, nullable=False, default=False)   # contenu modifié ou synthétique
    notify_subscribers = Column(Boolean, nullable=False, default=True)
    # Réglages de YouTube Studio. Langue de l'audio vide : celle de la vidéo ; licence vide : « youtube ».
    default_audio_language = Column(String, nullable=True)
    license = Column(String(20), nullable=True)
    embeddable = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    public_stats_viewable = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    recording_date = Column(String(10), nullable=True)               # AAAA-MM-JJ
    paid_product_placement = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    # Vidéo (fichier temporaire, supprimé après l'envoi à YouTube)
    file_name = Column(String, nullable=True)
    mime_type = Column(String, nullable=True)
    video_size = Column(BigInteger, nullable=False)
    received_bytes = Column(BigInteger, nullable=False, default=0)
    duration_sec = Column(Float, nullable=True)
    tmp_path = Column(String, nullable=True)
    # Tâche d'envoi qui a la ligne : augmenté par youtube_jobs.resume_stale à chaque relance. Une tâche dont le numéro
    # n'est plus celui-ci n'écrit plus rien et supprime la vidéo qu'elle a créée chez YouTube.
    upload_run = Column(Integer, nullable=False, default=0, server_default=text("0"))
    # YouTube
    video_id = Column(String, nullable=True, index=True)
    status = Column(String, nullable=False, default=POST_RECEIVING, index=True)
    upload_status = Column(String, nullable=True)      # uploaded | processed | failed | rejected | deleted
    final_privacy = Column(String, nullable=True)      # privacyStatus relu chez YouTube
    fail_reason = Column(String, nullable=True)        # code YouTube ou interne
    error_message = Column(Text, nullable=True)        # message FR affiché
    # Miniature personnalisée d'une vidéo longue cm (couverture du post) : set | refused ; posée ou refusée le.
    thumbnail_status = Column(String(20), nullable=True)
    thumbnail_set_at = Column(DateTime, nullable=True)
    # Champs lus chez YouTube à la dernière relecture (services/youtube_sync.py) : un champ qui n'y a plus la même
    # valeur a été changé dans YouTube Studio depuis.
    remote = Column(JSON, nullable=True)
    remote_read_at = Column(DateTime, nullable=True)
    # Vidéo ajoutée aux playlists de la cible par cm (services/youtube_playlists.py) : {id de la playlist : id de
    # l'élément} ; premier commentaire posté à la sortie.
    playlist_items = Column(JSON(none_as_null=True), nullable=True)
    first_comment_id = Column(String, nullable=True)
    # Cible ou couverture changée dans cm après la sortie, pas encore reportée chez YouTube (services/youtube_sync.py).
    push_due_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


CAPTION_PENDING = "pending"
CAPTION_SENT = "sent"
CAPTION_FAILED = "failed"


class YouTubeCaption(Base):
    """Fichier de sous-titres d'une cible YouTube de cm, un par langue (services/youtube_captions.py). `video_id` :
    vidéo qui a reçu la piste `caption_id` ; une autre vidéo (remplacement, nouvel essai) la reçoit de nouveau."""
    __tablename__ = "youtube_captions"
    __table_args__ = (
        UniqueConstraint("target_id", "language", name="uq_youtube_captions_target_language"),
    )

    id = Column(Integer, primary_key=True)
    target_id = Column(Integer, ForeignKey("cm_targets.id", ondelete="CASCADE"), nullable=False)
    language = Column(String(20), nullable=False)
    name = Column(String(150), nullable=True)
    path = Column(String, nullable=True)
    caption_id = Column(String, nullable=True)
    video_id = Column(String, nullable=True)
    status = Column(String(20), nullable=False, default=CAPTION_PENDING, index=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
