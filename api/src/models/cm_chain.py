"""Chain Maker : automatisations (règles), leurs versions, exécutions, étapes, objets produits, curseurs, webhooks
entrants et secrets du tiroir.

Une règle est rangée dans un tiroir (personne XOR organisation) ; ses exécutions recopient le tiroir pour compter
celles du mois sans jointure. Une règle supprimée laisse ses exécutions (`rule_id` vidé) : elles comptent encore dans
le plafond mensuel du plan. `event_id` n'a pas de clé étrangère : cm_events est purgée (cm_events.purge).
"""
from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, JSON,
                        String, Text, UniqueConstraint, text)

from src.core.database import Base
from src.core.time import utcnow


class CmChainRule(Base):
    __tablename__ = "cm_chain_rules"
    __table_args__ = (
        CheckConstraint("(owner_user_id IS NULL) <> (organization_id IS NULL)", name="ck_cm_chain_rules_owner_xor_org"),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = Column(String(200), nullable=False)
    enabled = Column(Boolean, nullable=False, default=False)
    status = Column(String(10), nullable=False, default="active")          # active | paused | blocked | stopped
    blocked_reason = Column(String(200), nullable=True)
    blocked_notified_at = Column(DateTime, nullable=True)
    definition = Column(JSON, nullable=False, default=dict)
    version = Column(Integer, nullable=False, default=1)
    failures_in_row = Column(Integer, nullable=False, default=0)
    # Événements ignorés parce que le déclencheur est coupé pour la personne.
    muted_count = Column(Integer, nullable=False, default=0)
    muted_at = Column(DateTime, nullable=True)
    last_trial = Column(JSON, nullable=True)
    created_via = Column(String(10), nullable=False, default="site")       # site | app | routine
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class CmChainRuleVersion(Base):
    __tablename__ = "cm_chain_rule_versions"
    __table_args__ = (UniqueConstraint("rule_id", "version", name="uq_cm_chain_rule_versions_rule_version"),)

    id = Column(Integer, primary_key=True)
    rule_id = Column(Integer, ForeignKey("cm_chain_rules.id", ondelete="CASCADE"), nullable=False)
    version = Column(Integer, nullable=False)
    definition = Column(JSON, nullable=False)
    by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    at = Column(DateTime, nullable=False, default=utcnow)


class CmChainRun(Base):
    __tablename__ = "cm_chain_runs"
    __table_args__ = (
        UniqueConstraint("rule_id", "source_key", name="uq_cm_chain_runs_rule_source"),
        Index("ix_cm_chain_runs_owner_started_at", "owner_user_id", "started_at"),
        Index("ix_cm_chain_runs_status_resume_at", "status", "resume_at"),
    )

    id = Column(BigInteger, primary_key=True)
    rule_id = Column(Integer, ForeignKey("cm_chain_rules.id", ondelete="SET NULL"), nullable=True)
    rule_version = Column(Integer, nullable=False)
    organization_id = Column(Integer, nullable=True)
    owner_user_id = Column(Integer, nullable=True)
    trigger_key = Column(String(80), nullable=False)
    event_id = Column(BigInteger, nullable=True)
    source_key = Column(String(200), nullable=False)
    parent_run_id = Column(BigInteger, ForeignKey("cm_chain_runs.id", ondelete="SET NULL"), nullable=True)
    depth = Column(Integer, nullable=False, default=0)
    status = Column(String(10), nullable=False, default="running")  # running | waiting | succeeded | failed | skipped | cancelled
    resume_at = Column(DateTime, nullable=True)
    resume_on = Column(JSON, nullable=True)
    vars = Column(JSON, nullable=False, default=dict)
    error = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=False, default=utcnow)
    finished_at = Column(DateTime, nullable=True)


class CmChainStep(Base):
    __tablename__ = "cm_chain_steps"
    __table_args__ = (Index("ix_cm_chain_steps_run_idx", "run_id", "idx"),)

    id = Column(BigInteger, primary_key=True)
    run_id = Column(BigInteger, ForeignKey("cm_chain_runs.id", ondelete="CASCADE"), nullable=False)
    idx = Column(Integer, nullable=False)
    brick_key = Column(String(80), nullable=False)
    brick_version = Column(Integer, nullable=False)
    status = Column(String(10), nullable=False)                     # ok | skipped | failed | waiting
    reason_code = Column(String(80), nullable=True)
    input = Column(JSON, nullable=True)
    output = Column(JSON, nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    started_at = Column(DateTime, nullable=False, default=utcnow)
    finished_at = Column(DateTime, nullable=True)


class CmChainProduced(Base):
    __tablename__ = "cm_chain_produced"
    __table_args__ = (Index("ix_cm_chain_produced_object", "object_kind", "object_id"),)

    id = Column(BigInteger, primary_key=True)
    object_kind = Column(String(20), nullable=False)
    object_id = Column(BigInteger, nullable=False)
    run_id = Column(BigInteger, ForeignKey("cm_chain_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    rule_id = Column(Integer, ForeignKey("cm_chain_rules.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class CmChainCursor(Base):
    __tablename__ = "cm_chain_cursors"

    source = Column(String(120), primary_key=True)
    cursor = Column(String(200), nullable=True)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class CmChainHook(Base):
    """Webhook entrant d'une automatisation : le jeton n'est gardé que haché (sha256), le secret de signature chiffré
    (crypto.encrypt_secret)."""
    __tablename__ = "cm_chain_hooks"

    id = Column(Integer, primary_key=True)
    rule_id = Column(Integer, ForeignKey("cm_chain_rules.id", ondelete="CASCADE"), nullable=False, unique=True)
    public_id = Column(String(32), nullable=False, unique=True)
    token_hash = Column(String(64), nullable=False)
    secret_enc = Column(Text, nullable=False)
    mode = Column(String(10), nullable=False, default="token")              # token | signed
    enabled = Column(Boolean, nullable=False, default=True)
    rotated_at = Column(DateTime, nullable=True)
    last_called_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class CmChainHookCall(Base):
    """Journal des appels d'un webhook connu : ni jeton, ni secret, ni signature, ni corps. L'unicité de
    (hook_id, nonce) refuse un identifiant d'événement rejoué ; un nonce nul ne se compare pas."""
    __tablename__ = "cm_chain_hook_calls"
    __table_args__ = (
        UniqueConstraint("hook_id", "nonce", name="uq_cm_chain_hook_calls_hook_nonce"),
        Index("ix_cm_chain_hook_calls_hook_at", "hook_id", "at"),
        Index("ix_cm_chain_hook_calls_at", "at"),
    )

    id = Column(BigInteger, primary_key=True)
    hook_id = Column(Integer, ForeignKey("cm_chain_hooks.id", ondelete="CASCADE"), nullable=False)
    at = Column(DateTime, nullable=False, default=utcnow)
    ip_hash = Column(String(64), nullable=True)
    status = Column(Integer, nullable=False)
    bytes = Column(Integer, nullable=False, default=0)
    nonce = Column(String(100), nullable=True)
    run_id = Column(BigInteger, ForeignKey("cm_chain_runs.id", ondelete="SET NULL"), nullable=True)


class CmChainSecret(Base):
    """Secret d'un tiroir (valeur chiffrée par crypto.encrypt_secret), désigné par son nom dans les étapes. Le nom est
    unique par tiroir : deux index partiels, Postgres ne comparant pas les NULL."""
    __tablename__ = "cm_chain_secrets"
    __table_args__ = (
        CheckConstraint("(owner_user_id IS NULL) <> (organization_id IS NULL)", name="ck_cm_chain_secrets_owner_xor_org"),
        Index("uq_cm_chain_secrets_org_name", "organization_id", "name", unique=True,
              postgresql_where=text("organization_id IS NOT NULL")),
        Index("uq_cm_chain_secrets_owner_name", "owner_user_id", "name", unique=True,
              postgresql_where=text("organization_id IS NULL")),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    name = Column(String(40), nullable=False)
    value_enc = Column(Text, nullable=False)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)
