"""Podcasts de cm.chapote.fr : une émission = un flux RSS hébergé par cm, inscrit une fois à la main
sur Spotify, Apple Podcasts, Deezer, Amazon Music, YouTube Music et Podcast Index ; chaque épisode y paraît tout seul
à sa date de publication.

L'émission est le compte de la plateforme « podcast » du registre (services/platforms/podcast.py) : elle se connecte
par un formulaire (pas d'OAuth ni de jeton), reçoit des cibles de publication comme les autres comptes, et chaque
cible publiée devient un épisode. Règles dans services/cm_podcast.py, flux dans cm_podcast_feed.py, écoutes dans
cm_podcast_stats.py.

- CmPodcastShow : une émission, rangée dans un tiroir comme les autres comptes (personne XOR organisation).
  `slug` = adresse publique du flux (/podcast/<slug>.xml), `guid` = `podcast:guid` (UUID v5 de l'adresse du flux,
  fixé à la création, recalculé seulement si le slug change avant la 1re publication). `revoked_at` : émission
  déconnectée (flux toujours servi) ; `needs_reconnect` reste faux, il existe pour le code commun des comptes.
- CmPodcastEpisode : un épisode. L'audio est gardé sur le serveur (CM_MEDIA_DIR/podcasts/<émission>/) tant que
  l'épisode existe : le flux doit le servir pour toujours. `guid` unique dans tout cm et jamais réutilisé : un épisode
  supprimé garde sa ligne (`deleted_at`), il sort seulement du flux. Dans le flux : audio prêt et `publish_at` passée.
  `target_id` : la cible de publication qui l'a créé (un épisode au plus par cible).
- CmPodcastDownload : une écoute comptée (téléchargement dédoublonné par IP + navigateur sur 24 h, robots exclus).
  `visitor` = empreinte de l'IP et du navigateur avec le sel du jour (CmPodcastSalt) ; vidée au bout de 48 h.
- CmPodcastSalt : sel aléatoire d'un jour (UTC), effacé au bout de 2 jours : une empreinte ne peut plus être
  recalculée ensuite, l'IP n'est jamais gardée en clair.
"""
from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Column, Date, DateTime, Float, ForeignKey, Index, Integer,
                        JSON, String, Text, text)
from sqlalchemy.orm import synonym

from src.core.database import Base
from src.core.time import utcnow

# Audio d'un épisode : RECEIVING (envoi en cours), PROCESSING (extraction / vérification), READY, ERROR.
AUDIO_RECEIVING = "receiving"
AUDIO_PROCESSING = "processing"
AUDIO_READY = "ready"
AUDIO_ERROR = "error"


class CmPodcastShow(Base):
    __tablename__ = "cm_podcast_shows"
    __table_args__ = (
        CheckConstraint("(owner_user_id IS NULL) <> (organization_id IS NULL)", name="ck_cm_podcast_shows_owner_xor_org"),
        Index("uq_cm_podcast_shows_slug", "slug", unique=True),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    slug = Column(String(60), nullable=False)
    guid = Column(String(36), nullable=False)
    title = Column(String(255), nullable=False)
    subtitle = Column(String(255), nullable=True)
    description = Column(Text, nullable=False)
    author = Column(String(255), nullable=False)
    owner_name = Column(String(255), nullable=True)          # itunes:owner (défaut : l'auteur)
    owner_email = Column(String(255), nullable=False)        # itunes:owner et podcast:locked (vérification par code)
    language = Column(String(16), nullable=False, default="fr")
    categories = Column(JSON, nullable=False, default=list)  # [[catégorie, sous-catégorie | null], …] (1 à 3)
    explicit = Column(Boolean, nullable=False, default=False)
    show_type = Column(String(10), nullable=False, default="episodic")   # episodic | serial
    website = Column(String(500), nullable=True)
    copyright = Column(String(255), nullable=True)
    locked = Column(Boolean, nullable=False, default=True)
    image_path = Column(String(500), nullable=True)
    image_mime = Column(String(20), nullable=True)
    image_size = Column(Integer, nullable=True)              # côté du carré, en pixels
    image_at = Column(DateTime, nullable=True)               # change l'adresse de l'image (caches des plateformes)
    # Adresse publique de l'émission sur chaque plateforme, notée à la main une fois acceptée : {spotify: url, …}.
    listings = Column(JSON, nullable=False, default=dict)
    revoked_at = Column(DateTime, nullable=True)
    needs_reconnect = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    # Nom commun aux comptes des plateformes (propriétaire du compte : cm_access.owns_account) ; ici, qui a créé
    # l'émission.
    connected_by_user_id = synonym("user_id")


class CmPodcastEpisode(Base):
    __tablename__ = "cm_podcast_episodes"
    __table_args__ = (
        Index("uq_cm_podcast_episodes_guid", "guid", unique=True),
        Index("ix_cm_podcast_episodes_show_publish", "show_id", "publish_at"),
        Index("uq_cm_podcast_episodes_target", "target_id", unique=True,
              postgresql_where=text("target_id IS NOT NULL")),
    )

    id = Column(Integer, primary_key=True)
    show_id = Column(Integer, ForeignKey("cm_podcast_shows.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    target_id = Column(Integer, ForeignKey("cm_targets.id", ondelete="SET NULL",
                                           name="fk_cm_podcast_episodes_target_id"), nullable=True)
    guid = Column(String(64), nullable=False)
    ref = Column(String(200), nullable=True, index=True)     # référence de l'outil (« contes/khm-040 »), dédoublonnage
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)               # texte
    description_html = Column(Text, nullable=True)           # HTML court (content:encoded), balises sûres seulement
    publish_at = Column(DateTime, nullable=True)             # UTC ; null = brouillon (jamais dans le flux)
    episode_number = Column(Integer, nullable=True)
    season_number = Column(Integer, nullable=True)
    episode_type = Column(String(8), nullable=False, default="full")    # full | trailer | bonus
    explicit = Column(Boolean, nullable=True)                # null : celui de l'émission
    audio_state = Column(String(12), nullable=False, default=AUDIO_RECEIVING)
    audio_error = Column(Text, nullable=True)
    audio_path = Column(String(500), nullable=True)
    audio_mime = Column(String(40), nullable=True)
    audio_size = Column(BigInteger, nullable=True)
    duration_sec = Column(Float, nullable=True)
    # D'où vient l'audio : {kind: upload | asset | post, file_name?, id?} ; fichier reçu par morceaux.
    source = Column(JSON, nullable=True)
    upload_path = Column(String(500), nullable=True)
    upload_size = Column(BigInteger, nullable=True)
    received_bytes = Column(BigInteger, nullable=False, default=0)
    image_path = Column(String(500), nullable=True)
    image_mime = Column(String(20), nullable=True)
    image_at = Column(DateTime, nullable=True)
    transcript_path = Column(String(500), nullable=True)
    transcript_mime = Column(String(40), nullable=True)
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmPodcastDownload(Base):
    __tablename__ = "cm_podcast_downloads"
    __table_args__ = (
        Index("ix_cm_podcast_downloads_seen", "episode_id", "visitor", "at"),
        Index("ix_cm_podcast_downloads_show_day", "show_id", "day"),
    )

    id = Column(BigInteger, primary_key=True)
    episode_id = Column(Integer, ForeignKey("cm_podcast_episodes.id", ondelete="CASCADE"), nullable=False)
    show_id = Column(Integer, ForeignKey("cm_podcast_shows.id", ondelete="CASCADE"), nullable=False)
    at = Column(DateTime, nullable=False)
    day = Column(Date, nullable=False)
    visitor = Column(String(64), nullable=True)
    client = Column(String(24), nullable=True)               # appli reconnue (Spotify, Apple Podcasts…) ou « autre »


class CmPodcastSalt(Base):
    __tablename__ = "cm_podcast_salts"

    day = Column(Date, primary_key=True)
    salt = Column(String(64), nullable=False)
