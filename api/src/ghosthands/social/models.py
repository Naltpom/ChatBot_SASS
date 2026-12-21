"""Tables du réseau social de l'app Ghost Hands. Une publication est une proposition de composition
(`music_composition_submissions`) ; ses likes sont ses votes (`music_composition_votes`). Une paire de comptes est
rangée `(low, high)` pour qu'une seule ligne la décrive, quel que soit celui qui agit."""
from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, SmallInteger, String, UniqueConstraint

from src.core.database import Base
from src.core.time import utcnow

USERS = "users.id"
SUBMISSIONS = "music_composition_submissions.id"


class GhProfile(Base):
    __tablename__ = "gh_profiles"

    user_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), primary_key=True)
    handle = Column(String(24), nullable=False, unique=True)
    display_name = Column(String(40), nullable=False, default="")
    bio = Column(String(160), nullable=False, default="")
    allow_requests = Column(Boolean, nullable=False, default=True)
    hidden_at = Column(DateTime, nullable=True)
    # Dernière version de l'accueil guidé de l'app vue par le compte : une nouvelle version le remontre.
    onboarding_version = Column(SmallInteger, nullable=False, default=0, server_default="0")
    ring = Column(String(12), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class GhPostPiece(Base):
    """Morceau d'origine d'une publication (une reprise) : la relie à la fiche du catalogue et l'empêche d'être élue
    une deuxième fois."""
    __tablename__ = "gh_post_pieces"

    submission_id = Column(Integer, ForeignKey(SUBMISSIONS, ondelete="CASCADE"), primary_key=True)
    piece_slug = Column(String(160), nullable=False, index=True)


class GhComment(Base):
    """Commentaire d'une publication de la communauté ou d'un morceau du catalogue (l'un des deux)."""
    __tablename__ = "gh_comments"

    id = Column(Integer, primary_key=True)
    submission_id = Column(Integer, ForeignKey(SUBMISSIONS, ondelete="CASCADE"), nullable=True, index=True)
    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), nullable=False, index=True)
    body = Column(String(500), nullable=False)
    hidden_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class GhReport(Base):
    __tablename__ = "gh_reports"
    __table_args__ = (UniqueConstraint("reporter_id", "kind", "target_id", name="uq_gh_report"),)

    id = Column(Integer, primary_key=True)
    reporter_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), nullable=False)
    kind = Column(String(12), nullable=False)
    target_id = Column(Integer, nullable=False)
    motive = Column(String(16), nullable=False, default="other", server_default="other")
    reason = Column(String(300), nullable=False, default="")
    status = Column(String(12), nullable=False, default="open", index=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    resolved_at = Column(DateTime, nullable=True)


class GhBlock(Base):
    __tablename__ = "gh_blocks"

    blocker_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), primary_key=True)
    blocked_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), primary_key=True, index=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class GhFriendship(Base):
    __tablename__ = "gh_friendships"
    __table_args__ = (UniqueConstraint("low_id", "high_id", name="uq_gh_friendship"),)

    id = Column(Integer, primary_key=True)
    low_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), nullable=False, index=True)
    high_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), nullable=False, index=True)
    requester_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), nullable=False)
    status = Column(String(10), nullable=False, default="pending")
    created_at = Column(DateTime, nullable=False, default=utcnow)
    accepted_at = Column(DateTime, nullable=True)


class GhThread(Base):
    """Conversation privée entre deux comptes : `open`, ou `request` (un seul message d'un inconnu, masqué au
    destinataire tant qu'il n'a pas accepté), ou `declined`."""
    __tablename__ = "gh_threads"
    __table_args__ = (UniqueConstraint("low_id", "high_id", name="uq_gh_thread"),)

    id = Column(Integer, primary_key=True)
    low_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), nullable=False, index=True)
    high_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(10), nullable=False, default="open")
    requested_by = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), nullable=True)
    low_read_at = Column(DateTime, nullable=True)
    high_read_at = Column(DateTime, nullable=True)
    last_message_at = Column(DateTime, nullable=False, default=utcnow, index=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class GhMessage(Base):
    __tablename__ = "gh_messages"

    id = Column(Integer, primary_key=True)
    thread_id = Column(Integer, ForeignKey("gh_threads.id", ondelete="CASCADE"), nullable=False, index=True)
    sender_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), nullable=False)
    body = Column(String(1000), nullable=False, default="")
    submission_id = Column(Integer, ForeignKey(SUBMISSIONS, ondelete="SET NULL"), nullable=True)
    hidden_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class GhDailyPick(Base):
    """Morceau élu par la communauté un jour donné (heure de Paris), et les liens des vidéos une fois publiées."""
    __tablename__ = "gh_daily_picks"

    day = Column(Date, primary_key=True)
    submission_id = Column(Integer, ForeignKey(SUBMISSIONS, ondelete="CASCADE"), nullable=False, unique=True)
    piece_slug = Column(String(160), nullable=True, unique=True)
    auto = Column(Boolean, nullable=False, default=False)
    videos = Column(JSON, nullable=False, default=list)
    picked_at = Column(DateTime, nullable=False, default=utcnow)


class GhSettings(Base):
    __tablename__ = "gh_settings"

    id = Column(Integer, primary_key=True)
    daily_auto = Column(Boolean, nullable=False, default=False)
    daily_hour = Column(Integer, nullable=False, default=18)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class GhPostCheck(Base):
    """Dernière vérification d'une publication par un admin : la version de la partition (et de l'image) vue. Une
    publication dont la version ou l'image a changé depuis revient dans la file de vérification."""
    __tablename__ = "gh_post_checks"

    submission_id = Column(Integer, ForeignKey(SUBMISSIONS, ondelete="CASCADE"), primary_key=True)
    version = Column(Integer, nullable=False)
    image = Column(String(200), nullable=True)
    snapshot = Column(JSON, nullable=False)
    checked_by = Column(Integer, ForeignKey(USERS, ondelete="SET NULL"), nullable=True)
    checked_at = Column(DateTime, nullable=False, default=utcnow)


class GhSanction(Base):
    """Contenu d'un compte masqué par la modération, que son auteur voit dans l'app et peut contester une fois.
    `preview` garde ce qui a été masqué tel qu'il était."""
    __tablename__ = "gh_sanctions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(12), nullable=False)
    target_id = Column(Integer, nullable=False)
    motive = Column(String(16), nullable=False, default="other")
    preview = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    seen_at = Column(DateTime, nullable=True)
    appeal = Column(String(500), nullable=True)
    appeal_at = Column(DateTime, nullable=True)
    appeal_status = Column(String(10), nullable=True, index=True)
    decided_at = Column(DateTime, nullable=True)


class GhPrivatePost(Base):
    """Publication visible des seuls amis de l'auteur (et de lui) : hors du fil, de la communauté et du vote du jour."""
    __tablename__ = "gh_private_posts"

    submission_id = Column(Integer, ForeignKey("music_composition_submissions.id", ondelete="CASCADE"), primary_key=True)
