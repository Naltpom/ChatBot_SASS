"""Administration de la plateforme Chapote CM (superadmin) : niveaux des notifications, versions des textes
légaux et acceptations, « Quoi de neuf ».

- `CmNotifLevel` : niveau d'importance choisi par l'admin pour un type de notification (il remplace celui du
  catalogue services/cm_notif_catalog.py ; sans ligne : le niveau du catalogue).
- `CmLegalVersion` : une version d'un texte légal (conditions d'utilisation, confidentialité, conditions de
  vente). Brouillon (une seule par texte, `version` vide), puis publiée avec un numéro (1, 2…) : jamais modifiée
  ensuite, une correction = une nouvelle version. `requires_acceptance` : un bandeau demande l'accord de chaque
  personne inscrite avant la publication. `notify` : e-mail à chacune (envoi par lots, services/cm_legal.py).
- `CmLegalAcceptance` : l'accord d'une personne à une version.
- `CmLegalEmail` : l'e-mail d'une version envoyé (ou en cours d'envoi) à une personne ; la ligne est posée AVANT
  l'envoi (une seule par personne et version) : un nouvel essai ou un deuxième serveur n'envoie jamais deux fois.
- `CmChangelogEntry` : une nouveauté de « Quoi de neuf » (site, app ou les deux), visible à partir de sa date si
  elle est publiée.
- `CmChangelogSeen` : dernière ouverture de « Quoi de neuf » par une personne (pastille « nouveau »).
- `CmUserStory` : une fonctionnalité imaginée mais pas encore faite (carnet d'idées de /admin/user-stories) :
  titre, récit « En tant que…, je veux…, afin de… », détails en Markdown (contexte, solution, limites), domaine
  (tiktok, planning…), état (idée → prévue → en cours → faite, ou abandonnée) et priorité.
- `CmUserStoryEvent` : historique des tickets (création, état, priorité, champ modifié, commentaire, média,
  suppression), écrit par services/cm_user_stories.py dans la même transaction que le changement, que l'auteur
  soit une personne (session superadmin) ou la routine (jeton de service). `story_id` est vidé (SET NULL) quand la
  story est supprimée, `story_ref` garde son numéro : l'historique d'une story supprimée reste lisible, avec un
  dernier événement « deleted » dont `old_value` est son titre.
- `CmUserStoryComment` : un commentaire Markdown sur un ticket (personne ou jeton de service).
- `CmUserStoryMedia` : un fichier joint à un ticket (image, SVG, PDF, source Mermaid), rangé sous
  `<CM_MEDIA_DIR>/user_stories/<story>/` (volume privé, jamais servi publiquement), éventuellement lié à un
  commentaire.
- `CmPlatformSetting` : diffusion d'une plateforme (Administration → Diffusion) : `scheduled` faux = cm n'envoie
  plus rien à cette plateforme à l'heure prévue, la cible passe « à publier à la main » (services/cm_diffusion.py).
  Sans ligne : publication programmée active.
- `CmFeatureDefaultMcp`, `CmUserFeatureMcp` : réglage global et exceptions d'une fonctionnalité pour le canal « mcp »
  (MCP utilisateur), à part du canal de l'app ; sans ligne, le canal mcp suit l'état de l'app (services/cm_features.py).
- `CmMcpAccess` : interrupteur « MCP disponible » d'une personne, allumé à l'activation de son compte cm s'il n'a pas de
  ligne, réglé ensuite par un admin de cm ; sans ligne : éteint.
- `CmMcpSettings` : interrupteur global du MCP utilisateur (une seule ligne, `id` = 1), posé par un admin de cm ;
  sans ligne : éteint. Lu par services/cm_ai_connections.py.
- `CmQuota` : nombre de publications permises par 24 h glissantes sur chaque compte cible, pour une plateforme et
  une nature (`'*'` : toutes), règle d'une personne ou globale (`user_id` vide). Lu par services/cm_quotas.py.
- `CmVisionEntry` : une ligne de la feuille de route des réseaux (page publique /vision, Administration → Vision) :
  réseau, rang (`position`), état, audience, ce qu'en font les concurrents, accès à l'API, effort, user story,
  note interne, et `public` (affichée ou non sur la page publique). Textes publics en français et en anglais
  (`*_en`, vide : le français). Écrite seulement par l'administration (services/cm_vision.py).
"""
from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, false, text,
)

from src.core.database import Base
from src.core.time import utcnow


class CmNotifLevel(Base):
    __tablename__ = "cm_admin_notif_levels"

    key = Column(String(40), primary_key=True)          # cm_notif_catalog.TYPES
    level = Column(String(12), nullable=False)          # critique | important | info
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, nullable=False)


class CmLegalVersion(Base):
    __tablename__ = "cm_legal_versions"
    __table_args__ = (
        UniqueConstraint("kind", "version", name="uq_cm_legal_versions_kind_version"),
        # Un seul brouillon par texte.
        Index("uq_cm_legal_versions_draft", "kind", unique=True, postgresql_where=text("version IS NULL")),
    )

    id = Column(Integer, primary_key=True)
    kind = Column(String(20), nullable=False)           # terms | privacy | sales
    version = Column(Integer, nullable=True)            # vide tant que c'est un brouillon
    content = Column(Text, nullable=False)              # Markdown, français
    content_en = Column(Text, nullable=True)            # Markdown, anglais (vide : le français)
    summary = Column(Text, nullable=True)               # ce qui change (e-mail, bandeau), français
    summary_en = Column(Text, nullable=True)
    effective_at = Column(DateTime, nullable=True)      # date d'entrée en vigueur (UTC)
    requires_acceptance = Column(Boolean, nullable=False, default=False, server_default=false())
    notify = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, nullable=False)
    published_at = Column(DateTime, nullable=True)
    published_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # E-mails de la publication : nombre de personnes à prévenir (figé à la publication), fin des envois.
    emails_total = Column(Integer, nullable=False, default=0, server_default=text("0"))
    emails_done_at = Column(DateTime, nullable=True)


class CmLegalAcceptance(Base):
    __tablename__ = "cm_legal_acceptances"
    __table_args__ = (UniqueConstraint("user_id", "version_id", name="uq_cm_legal_acceptances_user_version"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    version_id = Column(Integer, ForeignKey("cm_legal_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    accepted_at = Column(DateTime, default=utcnow, nullable=False)
    via = Column(String(12), nullable=True)             # web | app


class CmLegalEmail(Base):
    __tablename__ = "cm_legal_emails"
    __table_args__ = (UniqueConstraint("version_id", "user_id", name="uq_cm_legal_emails_version_user"),)

    id = Column(Integer, primary_key=True)
    version_id = Column(Integer, ForeignKey("cm_legal_versions.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status = Column(String(10), nullable=False, default="reserved")   # reserved | sent | failed
    created_at = Column(DateTime, default=utcnow, nullable=False)
    sent_at = Column(DateTime, nullable=True)


class CmChangelogEntry(Base):
    __tablename__ = "cm_changelog_entries"
    __table_args__ = (Index("ix_cm_changelog_entries_published", "published", "published_at"),)

    id = Column(Integer, primary_key=True)
    title = Column(String(160), nullable=False)
    title_en = Column(String(160), nullable=True)
    body = Column(Text, nullable=False)
    body_en = Column(Text, nullable=True)
    platform = Column(String(8), nullable=False, default="all")       # all | web | app
    published = Column(Boolean, nullable=False, default=False, server_default=false())
    published_at = Column(DateTime, nullable=False, default=utcnow)   # date affichée ; visible à partir d'elle
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, nullable=False)


class CmChangelogSeen(Base):
    __tablename__ = "cm_changelog_seen"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    seen_at = Column(DateTime, nullable=False, default=utcnow)


class CmUserStory(Base):
    __tablename__ = "cm_user_stories"

    id = Column(Integer, primary_key=True)
    title = Column(String(200), nullable=False)
    story = Column(Text, nullable=False)                               # « En tant que…, je veux…, afin de… »
    details = Column(Text, nullable=True)                              # Markdown : contexte, solution, limites
    area = Column(String(40), nullable=True)                           # tiktok, instagram, planning… (libre)
    status = Column(String(12), nullable=False, default="idea")        # idea | planned | in_progress | done | dropped
    priority = Column(String(8), nullable=False, default="medium")     # low | medium | high
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, nullable=False)


class CmUserStoryEvent(Base):
    __tablename__ = "cm_user_story_events"
    __table_args__ = (
        Index("ix_cm_user_story_events_created_at", "created_at"),
        Index("ix_cm_user_story_events_story", "story_id", "created_at"),
        Index("ix_cm_user_story_events_ref", "story_ref", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    # Vidé quand la story est supprimée ; story_ref garde son numéro (filtre ?story_id= de l'historique).
    story_id = Column(Integer, ForeignKey("cm_user_stories.id", ondelete="SET NULL"), nullable=True)
    story_ref = Column(Integer, nullable=False)
    kind = Column(String(12), nullable=False)          # created | status | edited | priority | comment | media | deleted
    field = Column(String(40), nullable=True)          # champ modifié (edited) ; added | removed (media)
    old_value = Column(Text, nullable=True)            # tronqués (services/cm_user_stories.MAX_EVENT_VALUE)
    new_value = Column(Text, nullable=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_kind = Column(String(10), nullable=False)    # human | service
    actor_client = Column(String(48), nullable=True)   # jeton de service : CM_SERVICE_CLIENT (sinon « claude-cloud »)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class CmUserStoryComment(Base):
    __tablename__ = "cm_user_story_comments"
    __table_args__ = (Index("ix_cm_user_story_comments_story", "story_id", "created_at"),)

    id = Column(Integer, primary_key=True)
    story_id = Column(Integer, ForeignKey("cm_user_stories.id", ondelete="CASCADE"), nullable=False)
    body = Column(Text, nullable=False)                # Markdown
    author_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    author_kind = Column(String(10), nullable=False)   # human | service
    author_client = Column(String(48), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    edited_at = Column(DateTime, nullable=True)


class CmUserStoryMedia(Base):
    __tablename__ = "cm_user_story_media"
    __table_args__ = (Index("ix_cm_user_story_media_story", "story_id", "created_at"),)

    id = Column(Integer, primary_key=True)
    story_id = Column(Integer, ForeignKey("cm_user_stories.id", ondelete="CASCADE"), nullable=False)
    comment_id = Column(Integer, ForeignKey("cm_user_story_comments.id", ondelete="SET NULL"), nullable=True)
    filename = Column(String(255), nullable=False)     # nom d'origine, nettoyé
    content_type = Column(String(100), nullable=False)
    size = Column(Integer, nullable=False)
    storage_key = Column(String(255), nullable=False)  # chemin relatif à CM_MEDIA_DIR : user_stories/<story>/<hex>.<ext>
    caption = Column(String(500), nullable=True)
    uploaded_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    uploaded_kind = Column(String(10), nullable=False)    # human | service
    uploaded_client = Column(String(48), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class CmPlatformSetting(Base):
    __tablename__ = "cm_platform_settings"

    platform = Column(String(20), primary_key=True)     # services/platforms (tiktok, instagram…)
    scheduled = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, nullable=False)


class CmFeatureDefault(Base):
    """Réglage global d'une fonctionnalité (Administration → Utilisateurs) : activée ou désactivée pour tous.
    Sans ligne : règle automatique du registre (services/cm_features.py)."""
    __tablename__ = "cm_feature_defaults"

    key = Column(String(40), primary_key=True)
    enabled = Column(Boolean, nullable=False)
    set_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmUserFeature(Base):
    """Exception d'une personne pour une fonctionnalité (Administration → Utilisateurs) : activée ou désactivée
    pour elle, quel que soit le réglage global ou son plan (services/cm_features.py)."""
    __tablename__ = "cm_user_features"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    key = Column(String(40), primary_key=True)
    enabled = Column(Boolean, nullable=False)
    note = Column(String(300), nullable=True)
    set_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmFeatureDefaultMcp(Base):
    """Réglage global d'une fonctionnalité pour le canal mcp. Sans ligne : l'état de l'app."""
    __tablename__ = "cm_feature_defaults_mcp"

    key = Column(String(40), primary_key=True)
    enabled = Column(Boolean, nullable=False)
    set_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmUserFeatureMcp(Base):
    """Exception d'une personne pour le canal mcp ; ne rouvre jamais une fonctionnalité fermée dans l'app."""
    __tablename__ = "cm_user_features_mcp"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    key = Column(String(40), primary_key=True)
    enabled = Column(Boolean, nullable=False)
    note = Column(String(300), nullable=True)
    set_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmMcpAccess(Base):
    """« MCP disponible » d'une personne. Une ligne éteinte garde qui l'a éteinte et quand."""
    __tablename__ = "cm_mcp_access"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    enabled = Column(Boolean, nullable=False)
    set_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmMcpSettings(Base):
    """Interrupteur global du MCP utilisateur. Une ligne éteinte garde qui l'a éteinte, quand et pourquoi."""
    __tablename__ = "cm_mcp_settings"
    __table_args__ = (CheckConstraint("id = 1", name="ck_cm_mcp_settings_single_row"),)

    id = Column(Integer, primary_key=True, default=1)
    enabled = Column(Boolean, nullable=False)
    note = Column(String(300), nullable=True)
    set_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmQuota(Base):
    __tablename__ = "cm_quotas"
    __table_args__ = (
        Index("uq_cm_quotas_user", "user_id", "platform", "kind", unique=True,
              postgresql_where=text("user_id IS NOT NULL")),
        Index("uq_cm_quotas_global", "platform", "kind", unique=True, postgresql_where=text("user_id IS NULL")),
        CheckConstraint("max_posts >= 0", name="ck_cm_quotas_max_posts"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    platform = Column(String(20), nullable=False)
    kind = Column(String(12), nullable=False)
    max_posts = Column(Integer, nullable=False)
    set_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmVisionEntry(Base):
    """Un réseau de la feuille de route (« Notre vision », /vision) : l'ordre de priorité des réseaux que cm va
    ajouter. `position` = rang (1, 2…, renuméroté à chaque changement) ; seules les lignes `public` sont lues par
    tout le monde, sans les champs internes (effort, user story, note, auteur)."""
    __tablename__ = "cm_vision_entries"
    __table_args__ = (Index("ix_cm_vision_entries_position", "position", "id"),)

    id = Column(Integer, primary_key=True)
    position = Column(Integer, nullable=False)
    network = Column(String(120), nullable=False)          # « Pinterest », « Podcasts »…
    network_en = Column(String(120), nullable=True)
    detail = Column(String(300), nullable=True)            # précision sous le nom (services couverts, formats…)
    detail_en = Column(String(300), nullable=True)
    status = Column(String(12), nullable=False, default="idea")   # idea | planned | in_progress | done | dropped
    audience = Column(String(200), nullable=True)          # ordre de grandeur
    audience_en = Column(String(200), nullable=True)
    competitors = Column(String(300), nullable=True)       # ce qu'en font les concurrents
    competitors_en = Column(String(300), nullable=True)
    api_access = Column(String(400), nullable=True)        # accès à l'API (audit, coût, partenaires…)
    api_access_en = Column(String(400), nullable=True)
    effort = Column(String(80), nullable=True)             # interne : faible, moyen + attente…
    story_ref = Column(Integer, nullable=True)             # interne : numéro de la user story (/admin/user-stories)
    note = Column(Text, nullable=True)                     # interne
    public = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, nullable=False)
    updated_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_via = Column(String(10), nullable=True)        # human (session) | service (jeton de la routine)
