"""Gestion des réseaux sociaux (cm.chapote.fr) : comptes Instagram, planning, statistiques.

Mêmes règles de tenant que les modules TikTok et YouTube (organisation XOR espace
perso, CHECK ; accès toujours scopé dans les routeurs cm).

- InstagramAccount : un compte Instagram professionnel du tenant. Deux modes :
  « api » (connexion officielle Instagram, jeton CHIFFRÉ de 60 jours, rafraîchi)
  et « routine » (pas de jeton : la routine Claude publie et envoie les chiffres
  avec CM_SERVICE_TOKEN).
- ThreadsAccount : un profil Threads (API Threads, jeton CHIFFRÉ de 60 jours, rafraîchi).
- FacebookPage : une Page Facebook (Facebook Login for Business : jeton de Page CHIFFRÉ, sans expiration tant
  que la personne qui l'a connectée garde l'accès ; fb_user_id = l'ID « app-scoped » de cette personne, celui
  des rappels de désautorisation et de suppression des données).
- LinkedInAccount : un auteur LinkedIn (`author_type` « person » : profil de la personne connectée, `author_urn`
  = urn:li:person:<sub OpenID> ; « organization » possible sans changer le schéma). Jeton d'accès CHIFFRÉ de
  60 jours ; refresh token chiffré seulement si LinkedIn l'accorde à l'app.
- CmPost : une vidéo à publier sur un ou plusieurs comptes. Le fichier est gardé
  dans CM_MEDIA_DIR jusqu'à ce que toutes ses cibles soient terminées.
- CmTarget : une publication sur UN compte (TikTok, YouTube ou Instagram), avec
  son heure (maintenant ou programmée), ses options et son statut. À l'heure dite,
  une cible TikTok/YouTube crée une publication du module correspondant
  (tiktok_posts / youtube_posts), qui fait l'envoi ; Instagram est publié ici.
- CmVideo : vidéos récentes de chaque compte et leurs chiffres (vues, j'aime…).
- CmRemovedVideo : publication en ligne supprimée du planning par une personne (le relevé ne la recrée plus).
- CmAccountStat : relevé quotidien d'un compte (abonnés, vues, j'aime, vidéos).
- CmExportDay : chiffres jour par jour importés d'un export TikTok Studio (vues, visites du profil,
  abonnés, spectateurs) ; ils remplissent CmAccountStat tant que l'API ne donne pas ces chiffres.
"""
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    SmallInteger,
    String,
    Text,
    text,
)

from src.core.database import Base
from src.core.time import utcnow

# Littéral gardé (contrat du registre, models/cm.py:45) : ce module n'importe jamais src.services.platforms
# (cycle instagram_service -> models.cm). Égalité avec platforms.NAMES vérifiée par tests/test_platforms_registry.py.
PLATFORMS = ("tiktok", "youtube", "instagram", "threads", "facebook", "podcast", "linkedin")

IG_MODE_API = "api"
IG_MODE_ROUTINE = "routine"

# Publication (fichier) : RECEIVING (vidéo en cours d'envoi vers Chapote), READY
# (reçue et validée : ses cibles vivent leur vie), CANCELLED.
POST_RECEIVING = "RECEIVING"
POST_READY = "READY"
POST_CANCELLED = "CANCELLED"

POST_KIND_VIDEO = "video"
POST_KIND_IMAGE = "image"
POST_KIND_TEXT = "text"
POST_KIND_CAROUSEL = "carousel"
# Story (Instagram, Page Facebook) : une photo, ou une vidéo de 3 à 60 s ; visible 24 h, sans légende ni sticker par
# l'API.
POST_KIND_STORY = "story"
# Son seul (MP3 ou M4A) : un épisode de podcast, gardé tel quel.
POST_KIND_AUDIO = "audio"
# Sondage (Threads) : un texte et options.poll_choices, 2 à 4 choix.
POST_KIND_POLL = "poll"
# Texte long (Threads) : un texte et options.long_text, jusqu'à 10 000 caractères joints au post.
POST_KIND_LONG_TEXT = "long_text"
# Fil (Threads) : un premier post (le texte) et options.thread, 1 à 10 suites publiées en réponse l'une à l'autre.
POST_KIND_THREAD = "thread"
# Document (LinkedIn) : un PDF, publié avec le titre de la publication.
POST_KIND_DOCUMENT = "document"
POST_KINDS = (POST_KIND_VIDEO, POST_KIND_IMAGE, POST_KIND_TEXT, POST_KIND_CAROUSEL, POST_KIND_STORY, POST_KIND_AUDIO,
              POST_KIND_POLL, POST_KIND_LONG_TEXT, POST_KIND_THREAD, POST_KIND_DOCUMENT)
# Natures publiées sans fichier.
TEXT_POST_KINDS = (POST_KIND_TEXT, POST_KIND_POLL, POST_KIND_LONG_TEXT, POST_KIND_THREAD)
# Plateformes qui acceptent chaque nature de publication (les autres : vidéo seulement).
# Littéral gardé (même raison que PLATFORMS) ; égalité avec platforms.kind_platforms() vérifiée par les tests.
KIND_PLATFORMS = {
    POST_KIND_VIDEO: ("tiktok", "youtube", "instagram", "threads", "facebook", "podcast", "linkedin"),
    POST_KIND_IMAGE: ("instagram", "threads", "facebook", "linkedin"),
    POST_KIND_TEXT: ("threads", "facebook", "linkedin"),
    POST_KIND_CAROUSEL: ("instagram", "threads", "facebook", "linkedin"),
    POST_KIND_STORY: ("instagram", "facebook"),
    POST_KIND_AUDIO: ("podcast",),
    POST_KIND_POLL: ("threads",),
    POST_KIND_LONG_TEXT: ("threads",),
    POST_KIND_THREAD: ("threads",),
    POST_KIND_DOCUMENT: ("linkedin",),
}

# Cible : DRAFT (vidéo pas encore reçue), SCHEDULED (attend son heure),
# DISPATCHING (envoi en préparation), PUBLISHING (chez la plateforme),
# AWAITING_ROUTINE (Instagram géré par la routine : à publier), ROUTINE_CLAIMED
# (pris en charge par la routine), MANUAL (à publier à la main : la publication programmée de la plateforme est
# coupée dans Administration → Diffusion, services/cm_diffusion.py ; la personne est prévenue à l'heure et publie
# elle-même), PAUSED (en pause : le propriétaire du compte a perdu le réseau ou la nature de la publication,
# services/cm_platform_access.py ; jamais envoyée, reprise au retour du droit). Fins : PUBLISHED, INBOX (brouillon
# TikTok envoyé dans l'app), FAILED, CANCELLED.
T_DRAFT = "DRAFT"
T_SCHEDULED = "SCHEDULED"
T_DISPATCHING = "DISPATCHING"
T_PUBLISHING = "PUBLISHING"
T_AWAITING_ROUTINE = "AWAITING_ROUTINE"
T_ROUTINE_CLAIMED = "ROUTINE_CLAIMED"
T_MANUAL = "MANUAL"
T_PUBLISHED = "PUBLISHED"
T_INBOX = "INBOX"
T_FAILED = "FAILED"
T_CANCELLED = "CANCELLED"
T_PAUSED = "PAUSED"
T_FINAL = (T_PUBLISHED, T_INBOX, T_FAILED, T_CANCELLED)
T_EDITABLE = (T_DRAFT, T_SCHEDULED, T_AWAITING_ROUTINE, T_PAUSED)


def _tenant_check(table: str):
    return CheckConstraint("(owner_user_id IS NULL) <> (organization_id IS NULL)",
                           name=f"ck_{table}_owner_xor_org")


class InstagramAccount(Base):
    __tablename__ = "instagram_accounts"
    __table_args__ = (_tenant_check("instagram_accounts"),)

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    connected_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    mode = Column(String(20), nullable=False, default=IG_MODE_API)
    ig_user_id = Column(String, nullable=True)          # mode api : ID du compte professionnel (/me user_id)
    # ID « app-scoped » (jeton / me.id) : celui que Meta envoie dans les rappels de désautorisation et
    # de suppression des données. Différent de ig_user_id.
    ig_app_user_id = Column(String, nullable=True, index=True)
    username = Column(String, nullable=False)
    name = Column(String, nullable=True)
    profile_picture_url = Column(Text, nullable=True)
    account_type = Column(String, nullable=True)        # BUSINESS | MEDIA_CREATOR
    scopes = Column(Text, nullable=True)                # séparés par des virgules
    access_token_enc = Column(Text, nullable=True)
    access_token_expires_at = Column(DateTime, nullable=True)
    needs_reconnect = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    revoked_at = Column(DateTime, nullable=True)
    # Historique d'avant le 1er relevé (chiffres jour par jour d'Instagram) : récupéré par tranches, fini une fois.
    history_done = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class ThreadsAccount(Base):
    __tablename__ = "threads_accounts"
    __table_args__ = (_tenant_check("threads_accounts"),)

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    connected_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # ID du profil Threads (/me id) : publication, statistiques, et rappels Meta (désautorisation, suppression).
    threads_user_id = Column(String, nullable=False, index=True)
    username = Column(String, nullable=False)
    name = Column(String, nullable=True)
    profile_picture_url = Column(Text, nullable=True)
    scopes = Column(Text, nullable=True)                # séparés par des virgules
    access_token_enc = Column(Text, nullable=True)
    access_token_expires_at = Column(DateTime, nullable=True)
    needs_reconnect = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class FacebookPage(Base):
    __tablename__ = "facebook_pages"
    __table_args__ = (_tenant_check("facebook_pages"),)

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    connected_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    page_id = Column(String, nullable=False, index=True)
    # Personne Facebook qui a donné l'accès (ID « app-scoped ») : celle des rappels Meta.
    fb_user_id = Column(String, nullable=True, index=True)
    name = Column(String, nullable=False)
    username = Column(String, nullable=True)            # nom d'utilisateur de la Page (facebook.com/<username>)
    category = Column(String, nullable=True)
    picture_url = Column(Text, nullable=True)
    scopes = Column(Text, nullable=True)                # permissions accordées par la personne (virgules)
    tasks = Column(Text, nullable=True)                 # rôle sur la Page : CREATE_CONTENT, MODERATE, MESSAGING…
    access_token_enc = Column(Text, nullable=True)      # jeton de Page
    access_token_expires_at = Column(DateTime, nullable=True)   # NULL : jeton de Page sans expiration
    needs_reconnect = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


LINKEDIN_AUTHOR_PERSON = "person"
LINKEDIN_AUTHOR_ORGANIZATION = "organization"


class LinkedInAccount(Base):
    __tablename__ = "linkedin_accounts"
    __table_args__ = (
        _tenant_check("linkedin_accounts"),
        CheckConstraint("author_type IN ('person', 'organization')", name="ck_linkedin_accounts_author_type"),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    connected_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    author_type = Column(String(16), nullable=False, default=LINKEDIN_AUTHOR_PERSON,
                         server_default=LINKEDIN_AUTHOR_PERSON)
    # Auteur des publications (urn:li:person:… ou urn:li:organization:…) : celui de la Posts API.
    author_urn = Column(String, nullable=False, index=True)
    # Membre dont le jeton publie (sub OpenID) : le même que l'auteur pour un profil, l'administrateur pour une page.
    member_sub = Column(String, nullable=False, index=True)
    name = Column(String, nullable=False)
    profile_picture_url = Column(Text, nullable=True)
    scopes = Column(Text, nullable=True)                # séparés par des virgules
    access_token_enc = Column(Text, nullable=True)
    access_token_expires_at = Column(DateTime, nullable=True)
    refresh_token_enc = Column(Text, nullable=True)
    refresh_token_expires_at = Column(DateTime, nullable=True)
    needs_reconnect = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class IgDeletionRequest(Base):
    """Demande de suppression des données reçue de Meta (Instagram, Threads ou Facebook) : suivie par un code
    public (page de statut)."""
    __tablename__ = "ig_deletion_requests"

    id = Column(Integer, primary_key=True)
    platform = Column(String(20), nullable=False, default="instagram", server_default="instagram")
    code = Column(String(32), nullable=False, unique=True, index=True)
    accounts = Column(Integer, nullable=False, default=0)     # comptes trouvés et déconnectés
    status = Column(String(20), nullable=False, default="received")   # received | done
    created_at = Column(DateTime, default=utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)


class CmPost(Base):
    __tablename__ = "cm_posts"
    __table_args__ = (_tenant_check("cm_posts"),)

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = Column(String(200), nullable=False)          # nom interne + titre par défaut
    caption = Column(Text, nullable=True)                # légende par défaut
    file_name = Column(String, nullable=True)
    mime_type = Column(String, nullable=True)
    video_size = Column(BigInteger, nullable=False)
    received_bytes = Column(BigInteger, nullable=False, default=0)
    duration_sec = Column(Float, nullable=True)
    media_path = Column(String, nullable=True)           # supprimé quand tout est terminé
    # Vidéo de la bibliothèque (dossier Drive) : téléchargée à l'heure de la 1re publication.
    asset_id = Column(Integer, ForeignKey("cm_assets.id", ondelete="SET NULL"), nullable=True, index=True)
    cover_path = Column(String(500), nullable=True)
    ref = Column(String(200), nullable=True, index=True)  # référence de l'outil (« compte/id »), dédoublonnage
    # Archivage dans le Drive de l'espace (cm_archive) : pending | ok | error ; null = pas d'archive.
    archive_state = Column(String(12), nullable=True, index=True)
    # Droits d'auteur de l'œuvre jouée : public_domain | protected | unknown (null = pas renseigné), note libre.
    rights = Column(String(16), nullable=True)
    rights_note = Column(String(300), nullable=True)
    # Version d'essai Instagram d'une autre publication (Reels d'essai : plusieurs versions comparées).
    variant_of = Column(Integer, ForeignKey("cm_posts.id", ondelete="SET NULL"), nullable=True, index=True)
    archive = Column(JSON, nullable=True)                 # ids Drive (dossier, vidéo, légende, couverture, infos), conte
    archive_synced_at = Column(DateTime, nullable=True)
    status = Column(String, nullable=False, default=POST_RECEIVING, index=True)
    # Brouillon (page Brouillons) : mise de côté le … ; ses cibles restent DRAFT, rien ne part. Fixé par
    # POST /posts {draft: true} (les cibles restent DRAFT à la fin de l'envoi) ou POST /posts/{id}/hold ; effacé par
    # POST /posts/{id}/schedule. NULL : publication ordinaire.
    draft_at = Column(DateTime, nullable=True)
    # Nature de la publication : video (Reel, Short, TikTok, vidéo Threads / Facebook), image (Instagram, Threads,
    # Facebook), text (Threads, Facebook : texte, lien éventuel dans les options), carousel (Instagram : 2 à 10,
    # Threads : 2 à 20 images / vidéos, Facebook : 2 à 10 photos), story (Instagram, Facebook : une photo, ou une
    # vidéo de 3 à 60 s ; fichier unique, comme image et video : media_path, mime_type et duration_sec disent lequel).
    kind = Column(String(12), nullable=False, default=POST_KIND_VIDEO, server_default=POST_KIND_VIDEO)
    # Carrousel : un fichier par élément, dans l'ordre : [{name, size, received, path, mime, duration}].
    items = Column(JSON(none_as_null=True), nullable=True)
    # Fichiers retirés du magasin de médias alors que la publication reste (couverture, légende, chiffres, liens
    # gardés) ; raison : rotation (quota du tiroir atteint).
    media_removed_at = Column(DateTime, nullable=True)
    media_removed_reason = Column(String(20), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmTarget(Base):
    __tablename__ = "cm_targets"
    __table_args__ = (
        Index("ix_cm_targets_due", "status", "scheduled_at"),
        Index("ix_cm_targets_account_created", "platform", "account_id", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("cm_posts.id", ondelete="CASCADE"), nullable=False, index=True)
    platform = Column(String(20), nullable=False)
    account_id = Column(Integer, nullable=False)         # id dans tiktok_accounts / youtube_accounts / instagram_accounts
    #                                                      / threads_accounts / facebook_pages / cm_podcast_shows
    scheduled_at = Column(DateTime, nullable=False)      # UTC ; = création pour « maintenant »
    options = Column(JSON, nullable=False, default=dict)
    status = Column(String, nullable=False, default=T_DRAFT, index=True)
    tiktok_post_id = Column(Integer, ForeignKey("tiktok_posts.id", ondelete="SET NULL"), nullable=True)
    youtube_post_id = Column(Integer, ForeignKey("youtube_posts.id", ondelete="SET NULL"), nullable=True)
    ig_container_id = Column(String, nullable=True)     # conteneur Instagram / Threads, vidéo Facebook en cours
    external_id = Column(String, nullable=True)          # id de la vidéo publiée
    url = Column(Text, nullable=True)
    fail_reason = Column(String, nullable=True)
    error_message = Column(Text, nullable=True)
    notice = Column(Text, nullable=True)                 # remarque non bloquante (vidéo gardée privée…)
    attempts = Column(Integer, nullable=False, default=0)
    claimed_at = Column(DateTime, nullable=True)
    published_at = Column(DateTime, nullable=True)
    # Retirée par une personne (« Supprimer » du planning, session et pas jeton de service) : définitif. La routine ne
    # la recrée pas (POST /posts/{id}/targets saute la plateforme) et sa référence reste prise, sauf une
    # référence proto-cut/… (_check_ref_free).
    removed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmVideo(Base):
    __tablename__ = "cm_videos"
    __table_args__ = (
        Index("uq_cm_videos_account_external", "platform", "account_id", "external_id", unique=True),
        # Calendrier, statistiques, liste des vidéos : filtre par compte, tri / bornes par date.
        Index("ix_cm_videos_account_published", "platform", "account_id", "published_at"),
    )

    id = Column(Integer, primary_key=True)
    platform = Column(String(20), nullable=False)
    account_id = Column(Integer, nullable=False)
    external_id = Column(String, nullable=False)
    target_id = Column(Integer, ForeignKey("cm_targets.id", ondelete="SET NULL"), nullable=True)
    title = Column(Text, nullable=True)
    url = Column(Text, nullable=True)
    thumbnail_url = Column(Text, nullable=True)
    published_at = Column(DateTime, nullable=True)
    duration_sec = Column(Float, nullable=True)
    views = Column(BigInteger, nullable=True)
    likes = Column(BigInteger, nullable=True)
    comments = Column(BigInteger, nullable=True)
    shares = Column(BigInteger, nullable=True)
    saves = Column(BigInteger, nullable=True)
    # Instagram seulement (Reels, insights) : portée, temps moyen regardé (ms), total des interactions. NULL : pas
    # encore relevé, ou refusé par Instagram pour ce média (lus par les bilans des routines, docs/CM_ROUTINES.md §11).
    reach = Column(BigInteger, nullable=True)
    avg_watch_ms = Column(BigInteger, nullable=True)
    interactions = Column(BigInteger, nullable=True)
    stats_updated_at = Column(DateTime, nullable=True)
    # STATS_EXPORT : chiffres venus d'un export TikTok Studio (le prochain relevé de l'API les remplace).
    # NULL : chiffres de l'API (jamais écrasés par un export).
    stats_source = Column(String(10), nullable=True)
    # Boîte de réception (services/cm_inbox.py) : dernière relecture complète des commentaires de cette vidéo, et son
    # nombre de commentaires (`comments`) à ce moment-là. Une vidéo dont `comments` dépasse les commentaires gardés
    # par cm est relue, quel que soit son âge, tant que ce nombre a changé depuis (NULL : jamais relue entièrement).
    inbox_synced_count = Column(BigInteger, nullable=True)
    inbox_synced_at = Column(DateTime, nullable=True)
    # Passages en échec de suite sur cette vidéo (erreur de la plateforme propre à elle, les autres vidéos du compte
    # lues) : au-delà de cm_inbox.MAX_VIDEO_FAILURES, elle est laissée jusqu'au prochain changement de son nombre de
    # commentaires (une vidéo qui échoue toujours ne bloque pas les autres).
    inbox_sync_failures = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime, default=utcnow, nullable=False)


class CmRemovedVideo(Base):
    """Publication en ligne supprimée du planning par une personne : sa carte (CmVideo) est effacée et le relevé
    des plateformes ne la recrée plus (cm_service.upsert_video). Rien n'est supprimé chez la plateforme."""
    __tablename__ = "cm_removed_videos"
    __table_args__ = (
        Index("uq_cm_removed_videos", "platform", "account_id", "external_id", unique=True),
    )

    id = Column(Integer, primary_key=True)
    platform = Column(String(20), nullable=False)
    account_id = Column(Integer, nullable=False)
    external_id = Column(String, nullable=False)
    removed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    removed_at = Column(DateTime, default=utcnow, nullable=False)


class CmAccountStat(Base):
    __tablename__ = "cm_account_stats"
    __table_args__ = (
        Index("uq_cm_account_stats_day", "platform", "account_id", "day", unique=True),
    )

    id = Column(Integer, primary_key=True)
    platform = Column(String(20), nullable=False)
    account_id = Column(Integer, nullable=False)
    day = Column(Date, nullable=False)
    followers = Column(BigInteger, nullable=True)
    views = Column(BigInteger, nullable=True)            # total du compte (ou des vidéos relevées)
    likes = Column(BigInteger, nullable=True)
    videos = Column(Integer, nullable=True)
    error = Column(Text, nullable=True)                  # dernier relevé en échec
    # STATS_EXPORT : au moins un chiffre du jour vient d'un export TikTok Studio, faute de chiffre de l'API.
    # Un chiffre de l'API remplace toujours celui de l'export ; l'export ne remplace jamais celui de l'API.
    source = Column(String(10), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


STATS_EXPORT = "export"


class CmExportDay(Base):
    """Un jour d'un compte, tel qu'un export TikTok Studio le donne (onglets Vue d'ensemble, Abonnés,
    Spectateurs). Chiffres DU JOUR (pas cumulés), sauf `followers` (total en fin de journée). Un nouvel
    import du même jour remplace les colonnes qu'il fournit. Visites du profil et spectateurs : l'API
    ne les donne pas, ils ne viennent que d'ici."""
    __tablename__ = "cm_export_days"
    __table_args__ = (
        Index("uq_cm_export_days_day", "platform", "account_id", "day", unique=True),
    )

    id = Column(Integer, primary_key=True)
    platform = Column(String(20), nullable=False)
    account_id = Column(Integer, nullable=False)
    day = Column(Date, nullable=False)
    views = Column(BigInteger, nullable=True)             # vues des vidéos ce jour-là
    profile_views = Column(BigInteger, nullable=True)     # visites du profil
    likes = Column(BigInteger, nullable=True)
    comments = Column(BigInteger, nullable=True)
    shares = Column(BigInteger, nullable=True)
    followers = Column(BigInteger, nullable=True)         # abonnés en fin de journée
    followers_gained = Column(BigInteger, nullable=True)  # écart avec la veille (peut être négatif)
    viewers = Column(BigInteger, nullable=True)           # spectateurs uniques
    new_viewers = Column(BigInteger, nullable=True)
    returning_viewers = Column(BigInteger, nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmGroup(Base):
    """Groupe de comptes d'un tenant (ex. « Ghost Hands », « Clients musique »).

    Un groupe contient plusieurs comptes, toutes plateformes confondues, et un
    compte peut appartenir à plusieurs groupes (cm_group_accounts). Les groupes
    servent de filtre (tableau de bord, planning, statistiques) et de sélection
    rapide dans la nouvelle publication.
    """
    __tablename__ = "cm_groups"
    __table_args__ = (_tenant_check("cm_groups"),)

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    name = Column(String(60), nullable=False)
    color = Column(String(20), nullable=True)
    # Photo du groupe : par défaut celle de son premier compte ; une URL https choisie, ou l'image envoyée
    # (rangée dans le volume média, servie par GET /api/cm/groups/{id}/avatar).
    avatar_url = Column(Text, nullable=True)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmGroupAccount(Base):
    __tablename__ = "cm_group_accounts"
    __table_args__ = (
        Index("uq_cm_group_accounts", "group_id", "platform", "account_id", unique=True),
    )

    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, ForeignKey("cm_groups.id", ondelete="CASCADE"), nullable=False, index=True)
    platform = Column(String(20), nullable=False)
    account_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class CmSource(Base):
    """Dossier Google Drive relié à un tenant (bibliothèque de vidéos).

    Le dossier est partagé par l'utilisateur avec le robot de Chapote (compte de service) :
    `role` = rôle du robot sur le dossier (reader | writer). Un dossier n'est relié qu'à un
    seul tenant à la fois. `verified` : la personne qui a partagé (ou le propriétaire) est
    l'utilisateur qui relie, ou un membre de son équipe.
    """
    __tablename__ = "cm_sources"
    __table_args__ = (
        _tenant_check("cm_sources"),
        # Un dossier n'est relié qu'une fois (deux détections simultanées créaient un doublon).
        Index("uq_cm_sources_folder_active", "folder_id", unique=True, postgresql_where=text("revoked_at IS NULL")),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    provider = Column(String(20), nullable=False, default="gdrive")
    folder_id = Column(String(200), nullable=False, index=True)
    name = Column(String(255), nullable=True)
    drive_id = Column(String(200), nullable=True)        # Drive partagé (Workspace)
    role = Column(String(20), nullable=True)             # reader | writer
    shared_by = Column(String(255), nullable=True)       # e-mail de qui a partagé (ou propriétaire)
    verified = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    group_id = Column(Integer, ForeignKey("cm_groups.id", ondelete="SET NULL"), nullable=True)
    move_published = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    published_folder_id = Column(String(200), nullable=True)
    # Le robot peut-il déposer des fichiers ici ? (essai réel une fois : null = pas essayé ; Google refuse
    # en général à un compte de service hors Drive partagé, même Éditeur). Archivage direct si vrai.
    can_upload = Column(Boolean, nullable=True)
    # Brouillons automatiques : « recette » qui lit le rangement du dossier (voir cm_recipe).
    recipe = Column(JSON, nullable=True)
    auto_drafts = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    drafts_since = Column(DateTime, nullable=True)       # vidéos ajoutées après (NULL = toutes)
    last_scan_at = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmAsset(Base):
    """Vidéo d'un dossier relié. Le fichier reste dans le Drive ; cm garde ses informations,
    son titre et sa légende (fichier .txt du même nom, ou saisie dans cm)."""
    __tablename__ = "cm_assets"
    __table_args__ = (
        Index("uq_cm_assets_source_file", "source_id", "file_id", unique=True),
    )

    id = Column(Integer, primary_key=True)
    source_id = Column(Integer, ForeignKey("cm_sources.id", ondelete="CASCADE"), nullable=False, index=True)
    file_id = Column(String(200), nullable=False)
    name = Column(String(500), nullable=False)
    mime_type = Column(String(100), nullable=True)
    size = Column(BigInteger, nullable=True)
    md5 = Column(String(64), nullable=True)
    duration_sec = Column(Float, nullable=True)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    folder_path = Column(String(500), nullable=True)     # sous-dossier dans le dossier relié
    parent_id = Column(String(200), nullable=True)
    thumbnail_link = Column(Text, nullable=True)
    drive_created_at = Column(DateTime, nullable=True)
    drive_modified_at = Column(DateTime, nullable=True)
    title = Column(String(200), nullable=True)
    caption = Column(Text, nullable=True)
    caption_from = Column(String(10), nullable=True)     # txt | user
    sidecar_file_id = Column(String(200), nullable=True)
    sidecar_modified_at = Column(DateTime, nullable=True)
    cover_file_id = Column(String(200), nullable=True)   # image du même dossier (couverture)
    # infos.json posé à côté par l'outil de l'équipe (ex. claude-cloud) : compte, id, statut, liens.
    meta = Column(JSON, nullable=True)
    meta_file_id = Column(String(200), nullable=True)
    meta_modified_at = Column(DateTime, nullable=True)
    origin_ref = Column(String(200), nullable=True, index=True)   # « compte/id » de l'outil
    kind = Column(String(12), nullable=True)             # published | routine | reserve | waiting (jamais « à valider »)
    moved_published_at = Column(DateTime, nullable=True)
    removed_at = Column(DateTime, nullable=True)         # disparue du dossier
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmProposal(Base):
    """Brouillon proposé automatiquement pour une vidéo de la bibliothèque, à valider.

    Rien ne part sans validation : « Valider » ouvre le composeur pré-rempli (mêmes règles qu'une
    publication à la main, dont les choix TikTok faits par l'utilisateur). `accounts` : clés
    "plateforme:id" ; `when_from` : path (date lue dans le nom) | auto (heure par défaut)."""
    __tablename__ = "cm_proposals"
    __table_args__ = (
        _tenant_check("cm_proposals"),
        Index("uq_cm_proposals_asset", "asset_id", unique=True),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    source_id = Column(Integer, ForeignKey("cm_sources.id", ondelete="CASCADE"), nullable=False, index=True)
    asset_id = Column(Integer, ForeignKey("cm_assets.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(200), nullable=True)
    caption = Column(Text, nullable=True)
    scheduled_at = Column(DateTime, nullable=True)        # UTC
    when_from = Column(String(10), nullable=True)
    accounts = Column(JSON, nullable=False, default=list)
    # Réglages par compte (clé "plateforme:id" → options de cible, même format que POST /posts) ;
    # origine : auto (dossier Drive) | assistant (préparé en discutant avec l'Assistant Chapote CM).
    options = Column(JSON, nullable=True)
    origin = Column(String(12), nullable=True)
    status = Column(String(12), nullable=False, default="open", index=True)   # open | used | dismissed
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmComment(Base):
    """Commentaire reçu sous une vidéo (boîte de réception centralisée).

    Rempli par l'API officielle (Instagram avec la permission « commentaires », YouTube) ou remonté par
    la routine (comptes Instagram gérés par la routine). `pending_action` : réponse / masquage / réponse
    privée demandés dans cm et exécutés par la routine pour ses comptes.
    status : new | replied | hidden | ignored | contacted.
    classified_at / classified_by : classé (étiquettes ou « rien à signaler », services/cm_flags.py) ; classified_by =
    human | ai:<client>. NULL = encore « À classer »."""
    __tablename__ = "cm_comments"
    __table_args__ = (
        _tenant_check("cm_comments"),
        Index("uq_cm_comments_ext", "platform", "account_id", "external_id", unique=True),
        Index("ix_cm_comments_inbox", "platform", "account_id", "status", "published_at"),
        Index("ix_cm_comments_unclassified", "platform", "account_id", "published_at",
              postgresql_where=text("classified_at IS NULL")),
        Index("ix_cm_comments_agent_todo", "platform", "account_id", "published_at",
              postgresql_where=text("agent_processed_at IS NULL")),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    platform = Column(String(20), nullable=False)
    account_id = Column(Integer, nullable=False)
    media_id = Column(String(100), nullable=True)
    video_title = Column(String(300), nullable=True)
    video_url = Column(Text, nullable=True)
    external_id = Column(String(100), nullable=False)
    parent_external_id = Column(String(100), nullable=True)
    author = Column(String(150), nullable=True)
    author_id = Column(String(100), nullable=True)
    text = Column(Text, nullable=True)
    like_count = Column(Integer, nullable=True)
    published_at = Column(DateTime, nullable=True)
    status = Column(String(12), nullable=False, default="new", index=True)
    reply_text = Column(Text, nullable=True)
    replied_at = Column(DateTime, nullable=True)
    replied_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    private_replied_at = Column(DateTime, nullable=True)
    pending_action = Column(JSON, nullable=True)
    action_error = Column(Text, nullable=True)
    classified_at = Column(DateTime, nullable=True)
    classified_by = Column(String(48), nullable=True)
    # « Traité MCP » (docs/CM.md, Boîte de réception) : posé par un client du jeton de service ou du MCP (réponse,
    # masquage, réponse privée, étiquettes, « traité » sans action) ; ne touche jamais `status` (« Traité interface »,
    # changé seulement par une personne ou par cm lui-même). NULL = pas encore traité par un agent.
    agent_processed_at = Column(DateTime, nullable=True)
    agent_processed_by = Column(String(48), nullable=True)      # nom du client (CM_SERVICE_CLIENT, client MCP) ou human
    agent_action = Column(String(16), nullable=True)            # flagged | replied | private_replied | hidden | skipped
    agent_note = Column(String(200), nullable=True)             # note libre du dernier « traité » (agent-done)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmFlag(Base):
    """Étiquette de commentaire (docs/CM_FLAGS.md, services/cm_flags.py). Système (fournie par Chapote : sans tiroir,
    `created_by = system`, posée par cm_flags.ensure_system_flags) ou de tiroir (créée par l'utilisateur, ou proposée
    par une routine : `status = proposed` jusqu'à validation). accounts / groups : comptes (« instagram:9 ») et groupes
    visés, vides = tous les comptes du tiroir (comme CmKeywordRule, groupes suivis en direct).
    status : active | proposed | rejected | archived ; reply_mode : never | suggest | auto ;
    kind : intent | tone | moderation | other."""
    __tablename__ = "cm_flags"
    __table_args__ = (
        CheckConstraint("(created_by = 'system' AND owner_user_id IS NULL AND organization_id IS NULL) OR "
                        "(created_by <> 'system' AND (owner_user_id IS NULL) <> (organization_id IS NULL))",
                        name="ck_cm_flags_owner"),
        Index("uq_cm_flags_system_key", "key", unique=True,
              postgresql_where=text("owner_user_id IS NULL AND organization_id IS NULL")),
        Index("uq_cm_flags_owner_key", "owner_user_id", "key", unique=True, postgresql_where=text("owner_user_id IS NOT NULL")),
        Index("uq_cm_flags_org_key", "organization_id", "key", unique=True, postgresql_where=text("organization_id IS NOT NULL")),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    key = Column(String(40), nullable=False)                 # slug [a-z0-9_], stable
    label = Column(String(60), nullable=False)
    color = Column(String(20), nullable=False, default="slate")
    kind = Column(String(12), nullable=False, default="other")
    description = Column(Text, nullable=True)                # consigne pour classer (≤ 500 car.)
    value_label = Column(String(40), nullable=True)          # nom de la valeur (« Morceau ») ; NULL = sans valeur
    reply_mode = Column(String(10), nullable=False, default="suggest")
    moderation_weight = Column(SmallInteger, nullable=False, default=0, server_default=text("0"))   # lot 2
    accounts = Column(JSON, nullable=True)
    groups = Column(JSON, nullable=True)
    position = Column(Integer, nullable=False, default=0, server_default=text("0"))
    status = Column(String(10), nullable=False, default="active")
    created_by = Column(String(10), nullable=False, default="user")     # system | user | ai
    client = Column(String(40), nullable=True)               # client qui l'a proposée (routine)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmCommentFlag(Base):
    """Une étiquette posée sur un commentaire (le tiroir est celui du commentaire). source : human | ai | rule.
    Pose IA non confirmée : `confirmed_at` NULL (affichée « à confirmer »). Retrait humain : `removed_at` posé, la
    ligne reste (pierre tombale : une IA ne la repose jamais). Supprimée avec le commentaire (ON DELETE CASCADE : les
    purges de commentaires sont des delete() SQL en lot)."""
    __tablename__ = "cm_comment_flags"
    __table_args__ = (
        Index("uq_cm_comment_flags_pair", "comment_id", "flag_id", unique=True),
        Index("ix_cm_comment_flags_flag", "flag_id", "comment_id"),
    )

    id = Column(Integer, primary_key=True)
    comment_id = Column(Integer, ForeignKey("cm_comments.id", ondelete="CASCADE"), nullable=False)
    flag_id = Column(Integer, ForeignKey("cm_flags.id", ondelete="CASCADE"), nullable=False)
    source = Column(String(10), nullable=False)
    client = Column(String(40), nullable=True)
    confidence = Column(Float, nullable=True)
    value = Column(String(200), nullable=True)
    value_norm = Column(String(200), nullable=True)          # valeur repliée (minuscules, sans accents) : comptages
    by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    confirmed_at = Column(DateTime, nullable=True)
    confirmed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    removed_at = Column(DateTime, nullable=True)
    removed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    removed_source = Column(String(10), nullable=True)


class CmFlagSettings(Base):
    """Réglages de classement d'un tiroir : défaut (platform / account_id NULL) ou par compte. classify_since : les
    commentaires publiés avant ne sont pas « À classer » (NULL = tout l'historique). Effacé avec le compte
    (services/cm_account_data.erase)."""
    __tablename__ = "cm_flag_settings"
    __table_args__ = (
        _tenant_check("cm_flag_settings"),
        CheckConstraint("(platform IS NULL) = (account_id IS NULL)", name="ck_cm_flag_settings_target"),
        Index("uq_cm_flag_settings_owner_default", "owner_user_id", unique=True,
              postgresql_where=text("owner_user_id IS NOT NULL AND platform IS NULL")),
        Index("uq_cm_flag_settings_org_default", "organization_id", unique=True,
              postgresql_where=text("organization_id IS NOT NULL AND platform IS NULL")),
        Index("uq_cm_flag_settings_owner_account", "owner_user_id", "platform", "account_id", unique=True,
              postgresql_where=text("owner_user_id IS NOT NULL AND platform IS NOT NULL")),
        Index("uq_cm_flag_settings_org_account", "organization_id", "platform", "account_id", unique=True,
              postgresql_where=text("organization_id IS NOT NULL AND platform IS NOT NULL")),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    platform = Column(String(20), nullable=True)
    account_id = Column(Integer, nullable=True)
    classify_since = Column(DateTime, nullable=True)
    updated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmKeywordRule(Base):
    """Réponse automatique par mot-clé (onglet Commentaires → Mot-clé) : qui écrit l'un des mots reçoit l'une des
    variantes de `messages` en message privé quand la plateforme le permet, puis l'une des variantes de
    `public_replies` sous son commentaire (tirées au hasard : les réponses ne se ressemblent pas toutes). Les canaux
    viennent de l'adaptateur de la plateforme (`keyword_replies`, services/cm_keywords.py).
    words : liste de mots (casse et accents ignorés) ; match : « word » (le commentaire contient l'un des mots en mot
    entier) ou « exact » (le commentaire, sans @mentions, émojis, ponctuation ni formules de politesse, EST l'un des
    mots) ; flags : clés d'étiquettes qui déclenchent aussi la règle (mots OU étiquette posée) ; accounts / groups :
    les comptes visés, toujours choisis (jamais « tous les comptes » : un mot banal ne doit pas partir sur un
    compte qui n'a rien à voir) ; per_post : une fois par personne ET par publication (sinon une fois par personne) ;
    auto : envoi dès l'arrivée du commentaire (sinon liste à contacter à la main). Les messages peuvent citer
    {pseudo} et les références de la publication ({url_music}… : services/cm_references.py ; sans valeur, rien
    n'est envoyé)."""
    __tablename__ = "cm_keyword_rules"
    __table_args__ = (_tenant_check("cm_keyword_rules"),)

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    words = Column(JSON, nullable=False)
    match = Column(String(8), nullable=False, default="word", server_default="word")
    flags = Column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    per_post = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    messages = Column(JSON, nullable=False)                 # variantes du message privé (une tirée au hasard)
    public_replies = Column(JSON, nullable=True)            # variantes de la réponse publique ([] ou None : aucune)
    # Premier contact (jamais écrit à cette personne) : le message privé arrive dans ses « demandes de messages ».
    public_replies_new = Column(JSON, nullable=True)
    accounts = Column(JSON, nullable=True)                  # ["instagram:9", …] cochés un par un
    groups = Column(JSON, nullable=True)                    # [id de groupe, …] : leurs comptes, suivis en direct
    # "comment" | "dm" ; un message privé reçu n'est jamais gardé : "dm" ne sert qu'aux règles « Auto ».
    triggers = Column(JSON, nullable=False, default=lambda: ["comment"], server_default=text("'[\"comment\"]'"))
    auto = Column(Boolean, nullable=False, default=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmKeywordSend(Base):
    """Envoi d'une réponse automatique : une ligne par personne, règle et déclencheur (jamais deux messages à la même
    personne pour le même mot-clé et le même déclencheur) ; règle « par publication » (per_post) : une ligne par
    personne, règle ET publication (scope_key = id du média ; '' sinon). error : envoi refusé (la personne reste dans
    la liste à contacter à la main). tracking_code : code ?b=… des liens music.chapote.fr envoyés à cette personne.
    Message privé reçu (trigger "dm") : son texte n'est jamais gardé, comment_id nul, author_key = id de la personne."""
    __tablename__ = "cm_keyword_sends"
    __table_args__ = (Index("uq_cm_keyword_sends_person_scope_trigger", "rule_id", "platform", "account_id",
                            "author_key", "scope_key", "trigger", unique=True),
                      Index("ix_cm_keyword_sends_platform_sent_at", "platform", "sent_at"))

    id = Column(Integer, primary_key=True)
    rule_id = Column(Integer, ForeignKey("cm_keyword_rules.id", ondelete="CASCADE"), nullable=False, index=True)
    comment_id = Column(Integer, ForeignKey("cm_comments.id", ondelete="SET NULL"), nullable=True)
    platform = Column(String(20), nullable=False)
    account_id = Column(Integer, nullable=False)
    author_key = Column(String(150), nullable=False)
    author = Column(String(150), nullable=True)
    scope_key = Column(String(100), nullable=False, default="", server_default="")
    trigger = Column(String(16), nullable=False, default="comment", server_default="comment")   # "comment" | "dm"
    first_contact = Column(Boolean, nullable=True)          # None : inconnu (compte « routine », API indisponible)
    error = Column(Text, nullable=True)
    # Code de suivi propre à cette personne (?b=… des liens music.chapote.fr du message, déclaré dans
    # music_track_links) : posé une fois, réutilisé si l'envoi est repris (jamais deux codes pour un envoi).
    tracking_code = Column(String(16), nullable=True)
    sent_at = Column(DateTime, default=utcnow, nullable=False)


class CmRefKey(Base):
    """Référence d'un tiroir (« url_music », « lien_produit »…) : une valeur par publication, citée dans les messages des
    mots-clés ({url_music}) et lue par les routines (services/cm_references.py). key : [a-z][a-z0-9_]{1,39}, jamais
    « pseudo », immuable (les modèles de messages restent valides) ; kind : url | text."""
    __tablename__ = "cm_ref_keys"
    __table_args__ = (
        _tenant_check("cm_ref_keys"),
        Index("uq_cm_ref_keys_org_key", "organization_id", "key", unique=True,
              postgresql_where=text("organization_id IS NOT NULL")),
        Index("uq_cm_ref_keys_owner_key", "owner_user_id", "key", unique=True,
              postgresql_where=text("owner_user_id IS NOT NULL")),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    key = Column(String(40), nullable=False)
    label = Column(String(80), nullable=False)
    kind = Column(String(8), nullable=False, default="text")
    description = Column(Text, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmRefValue(Base):
    """Valeur d'une référence : sur une publication de cm (post_id ; une version d'essai hérite de celle de sa
    publication principale), OU sur un média publié sans publication cm (platform, account_id, media_id : anciens
    Reels). Une valeur vide n'est jamais gardée (= manquante). set_by : human | ai:<client>."""
    __tablename__ = "cm_ref_values"
    __table_args__ = (
        CheckConstraint("(post_id IS NOT NULL) <> (media_id IS NOT NULL)", name="ck_cm_ref_values_target"),
        Index("uq_cm_ref_values_post", "key_id", "post_id", unique=True, postgresql_where=text("post_id IS NOT NULL")),
        Index("uq_cm_ref_values_media", "key_id", "platform", "account_id", "media_id", unique=True,
              postgresql_where=text("media_id IS NOT NULL")),
        Index("ix_cm_ref_values_post", "post_id"),
        Index("ix_cm_ref_values_media", "platform", "account_id", "media_id"),
    )

    id = Column(Integer, primary_key=True)
    key_id = Column(Integer, ForeignKey("cm_ref_keys.id", ondelete="CASCADE"), nullable=False)
    post_id = Column(Integer, ForeignKey("cm_posts.id", ondelete="CASCADE"), nullable=True)
    platform = Column(String(20), nullable=True)
    account_id = Column(Integer, nullable=True)
    media_id = Column(String(100), nullable=True)
    value = Column(Text, nullable=False)
    set_by = Column(String(48), nullable=True)
    updated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmGoogleIdentity(Base):
    """Adresse Google associée à un compte Chapote, PROUVÉE par une connexion Google (ID token).

    Sert à relier automatiquement les dossiers Drive partagés avec le robot : un dossier
    partagé depuis cette adresse va dans l'espace choisi (`organization_id`, vide = espace
    perso). Une adresse n'est associée qu'à un seul compte Chapote.
    """
    __tablename__ = "cm_google_identities"
    __table_args__ = (
        Index("uq_cm_google_identities_email", "email", unique=True),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String(255), nullable=False)
    google_sub = Column(String(100), nullable=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


CM_ROLES = ("admin", "editor", "viewer")


class CmMemberRole(Base):
    """Ancien rôle cm d'un membre d'équipe (par adresse e-mail). Plus lu ni écrit depuis la fusion « une personne = un
    seul tiroir » (01/12/2026, docs/CM_FUSION.md) : les droits viennent des partages de groupe (cm_group_shares). La
    table, vide après la migration, est gardée (sa suppression est une migration à décider)."""
    __tablename__ = "cm_member_roles"
    __table_args__ = (
        Index("uq_cm_member_roles_org_email", "organization_id", "email", unique=True),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="editor")
    group_ids = Column(JSON, nullable=True)
    # Comptes partagés un par un (« tiktok:12 »). Accès restreint dès que group_ids ou account_keys
    # n'est pas NULL (listes vides = rien) ; NULL partout = tous les comptes de l'espace.
    account_keys = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmTransfer(Base):
    """Transfert d'un compte (TikTok, YouTube, Instagram) vers une autre personne : en attente
    jusqu'à ce qu'elle l'accepte dans un de ses espaces (14 jours)."""
    __tablename__ = "cm_transfers"

    id = Column(Integer, primary_key=True)
    platform = Column(String(20), nullable=False)
    account_id = Column(Integer, nullable=False)
    from_organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True)
    from_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    to_email = Column(String(255), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="pending")   # pending | accepted | declined | cancelled
    expires_at = Column(DateTime, nullable=False)
    resolved_at = Column(DateTime, nullable=True)
    resolved_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class CmDriveLink(Base):
    """Drive de l'espace pour l'archivage (connexion Google au nom de l'utilisateur, droit « drive.file » :
    cm ne voit que les fichiers qu'il a créés). Un seul lien actif par espace."""
    __tablename__ = "cm_drive_links"
    __table_args__ = (_tenant_check("cm_drive_links"),)    # plusieurs stockages par espace (ordre, attribution)

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    connected_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    email = Column(String(255), nullable=True)
    refresh_token_enc = Column(Text, nullable=False)
    root_folder_id = Column(String(200), nullable=True)
    source_id = Column(Integer, ForeignKey("cm_sources.id", ondelete="SET NULL"), nullable=True)
    error = Column(Text, nullable=True)                   # dernière erreur (ex. accès retiré chez Google)
    # Stockage (cm_storage) : Go réservés à Chapote (null = tout l'espace libre du Drive), conservation des fichiers.
    quota_gb = Column(Integer, nullable=True)
    name = Column(String(80), nullable=True)               # nom affiché (« Drive principal », « Kiwi »…)
    position = Column(Integer, nullable=False, default=0, server_default="0")   # ordre de remplissage
    # Attribution : {"accounts": [["instagram", 3], …], "groups": [12, …]} ; null = tous les comptes (dans l'ordre).
    assign = Column(JSON, nullable=True)
    retention = Column(String(24), nullable=False, default="keep", server_default="keep")
    delete_after_days = Column(Integer, nullable=True)
    drive_limit = Column(BigInteger, nullable=True)       # storageQuota du Drive (null = illimité), relu ≤ 10 min
    drive_usage = Column(BigInteger, nullable=True)
    drive_checked_at = Column(DateTime, nullable=True)
    storage_alert = Column(String(16), nullable=True)     # dernier seuil notifié : almost_full | full
    storage_alert_seq = Column(Integer, nullable=False, default=0, server_default="0")
    storage_alert_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    revoked_at = Column(DateTime, nullable=True)


class CmErasedData(Base):
    """« Supprimer les données » d'un compte (services/cm_account_data.py) : ce que Chapote retire de l'interface est
    gardé ici, masqué, la durée légale (`purge_after`, CM_ERASED_RETENTION_DAYS), puis effacé par le ménage horaire.
    Seulement les données de Chapote (compte, publications, légendes, groupes) : jamais les chiffres ni les
    commentaires relevés chez la plateforme (règles Meta, TikTok, Google : effacés à la déconnexion). Une demande
    à rgpd@chapote.fr les efface tout de suite (Administration → RGPD)."""
    __tablename__ = "cm_erased_data"

    id = Column(Integer, primary_key=True)
    platform = Column(String(20), nullable=False)
    account_id = Column(Integer, nullable=False)
    account_name = Column(String(200), nullable=True)
    external_id = Column(String(200), nullable=True, index=True)   # open_id / channel_id / ig_user_id
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    erased_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    purge_after = Column(DateTime, nullable=False, index=True)


class CmGroupShare(Base):
    """Partage d'un groupe de comptes avec une personne (par e-mail), avec son rôle sur ce groupe :
    admin | editor (« Peut publier ») | viewer (« Lecture seule »). En attente jusqu'à ce qu'elle accepte."""
    __tablename__ = "cm_group_shares"
    __table_args__ = (Index("uq_cm_group_shares", "group_id", "email", unique=True),)

    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, ForeignKey("cm_groups.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String(255), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    role = Column(String(20), nullable=False, default="editor")
    # « Peut modifier les mots-clés » (réponses automatiques par mot-clé) sur les comptes du groupe : en plus de
    # « Peut publier » ; toujours vrai pour Admin, jamais pour Lecture seule (services/cm_access.can_keywords).
    keywords = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    status = Column(String(12), nullable=False, default="pending")      # pending | accepted | declined
    invited_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    responded_at = Column(DateTime, nullable=True)


class CmProfile(Base):
    """Préférences cm d'une personne : nom de son espace perso (« Espace perso » par défaut) et apparence,
    partagée par le site et l'app (couleur, clair / sombre). `prefs_rev` augmente à chaque changement
    d'apparence : chaque appareil garde une copie locale et ne relit que si le numéro a changé."""
    __tablename__ = "cm_profiles"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    perso_name = Column(String(80), nullable=True)
    palette = Column(String(10), nullable=True)          # warm (défaut) | ocean | forest
    theme = Column(String(10), nullable=True)            # system (défaut) | light | dark
    language = Column(String(10), nullable=True)         # system (défaut : langue de l'appareil) | fr | en
    prefs_rev = Column(Integer, nullable=False, default=0, server_default=text("0"))
    # Notifications, les mêmes sur tous les appareils (services/cm_notif_prefs.py) : réglages qui diffèrent du
    # défaut {type: {phone|web|email: bool}}, exceptions par compte {"instagram:9": {mode, off}}, langue signalée
    # en dernier par un appareil (langue « Automatique ») et dernière activité sur le site (anti-doublon).
    notif_prefs = Column(JSON, nullable=True)
    notif_accounts = Column(JSON, nullable=True)
    locale = Column(String(10), nullable=True)           # fr | en
    web_seen_at = Column(DateTime, nullable=True)
    # Préférences d'interface : app ouverte au lancement {open: "last" | "portal" | <id d'app>, last, seen: [<id d'app>…],
    # portal_new: bool} et types indisponibles masqués dans Nouvelle publication {hide_unavailable_kinds: bool} ;
    # NULL = {open: "last", last: null, seen: [], portal_new: true, hide_unavailable_kinds: false}.
    apps_prefs = Column(JSON, nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmMigratedTeam(Base):
    """Équipe migrée vers le tiroir de son propriétaire (fusion « une personne = un seul tiroir », 01/12/2026,
    docs/CM_FUSION.md). Son `org_id` (anciens clients, cm.json des routines, modules TikTok / YouTube de l'Espace
    client chapote.fr) désigne pour toujours le tiroir de la personne qui a reçu ses données (`owner_user_id`), même
    si l'équipe change ensuite de propriétaire sur chapote.fr (les comptes, eux, ne bougent pas)."""
    __tablename__ = "cm_migrated_teams"

    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)   # au moment de la migration
    migrated_at = Column(DateTime, default=utcnow, nullable=False)


class CmVideoSnapshot(Base):
    """Chiffres d'une vidéo à un instant (relevé des plateformes) : sert à connaître le vrai chiffre 24 h, 72 h et
    7 jours après la sortie et à noter les prévisions (services/cm_predictions.py). Gardé pour les vidéos de moins de
    31 jours au moment du relevé, au plus un par heure les 2 premiers jours, toutes les 6 h jusqu'à 8 jours, puis un
    par jour ; effacé au bout de SNAPSHOT_RETENTION (cm_predictions.purge)."""
    __tablename__ = "cm_video_snapshots"
    __table_args__ = (
        Index("ix_cm_video_snapshots_video_at", "video_id", "at"),
        Index("ix_cm_video_snapshots_at", "at"),
    )

    id = Column(BigInteger, primary_key=True)
    video_id = Column(Integer, ForeignKey("cm_videos.id", ondelete="CASCADE"), nullable=False)
    at = Column(DateTime, nullable=False)
    views = Column(BigInteger, nullable=True)
    likes = Column(BigInteger, nullable=True)
    comments = Column(BigInteger, nullable=True)
    shares = Column(BigInteger, nullable=True)
    saves = Column(BigInteger, nullable=True)
    reach = Column(BigInteger, nullable=True)


class CmPrediction(Base):
    """Prévision d'une publication (KPI prédictifs, docs/CM_ROUTINES.md §12) : une mesure à un horizon, en fourchette
    (bas, médiane, haut). Écrite seulement par le jeton de service (routines) ou l'assistant MCP, jamais par une page
    du site ou de l'appli ; jamais modifiée ni effacée par une API : une nouvelle prévision s'AJOUTE (la plus récente
    d'une étape fait foi). Cible : une publication cm sur un compte (target_id), sinon une vidéo relevée (video_id :
    anciens Reels sans publication cm). platform / account_id recopiés pour le périmètre.
    stage : pre (avant la sortie), early (révisée après la sortie, avec ses premiers chiffres), backtest (calculée
    après coup pour une vidéo passée, avec seulement les données d'avant `as_of`). observed_* : chiffre réel fourni
    avec un backtest (âge de l'observation en heures, source) ; sinon le réel vient des relevés de cm."""
    __tablename__ = "cm_predictions"
    __table_args__ = (
        CheckConstraint("(target_id IS NOT NULL) OR (video_id IS NOT NULL)", name="ck_cm_predictions_target"),
        Index("ix_cm_predictions_target", "target_id", "made_at"),
        Index("ix_cm_predictions_video", "video_id", "made_at"),
        Index("ix_cm_predictions_account", "platform", "account_id", "made_at"),
    )

    id = Column(BigInteger, primary_key=True)
    target_id = Column(Integer, ForeignKey("cm_targets.id", ondelete="CASCADE"), nullable=True)
    video_id = Column(Integer, ForeignKey("cm_videos.id", ondelete="CASCADE"), nullable=True)
    platform = Column(String(20), nullable=False)
    account_id = Column(Integer, nullable=False)
    stage = Column(String(10), nullable=False)               # pre | early | backtest
    horizon_h = Column(Integer, nullable=False)              # 24 | 72 | 168
    metric = Column(String(12), nullable=False)              # views | likes | comments | shares | saves | reach | followers
    low = Column(Float, nullable=False)
    mid = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    as_of = Column(DateTime, nullable=False)                 # dernières données utilisées par le calcul
    made_at = Column(DateTime, default=utcnow, nullable=False)
    source = Column(String(48), nullable=False)              # routine:<client> | mcp:<prestataire>
    model = Column(String(48), nullable=True)
    note = Column(String(300), nullable=True)
    basis = Column(JSON, nullable=True)                      # bornée : comparables, facteurs…
    observed = Column(Float, nullable=True)
    observed_age_h = Column(Float, nullable=True)
    observed_source = Column(String(24), nullable=True)
