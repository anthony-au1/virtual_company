"""SQLAlchemy models for the research persistence schema."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from virtual_company.db.base import Base

exploration_fact_evidence = Table(
    "exploration_fact_evidence",
    Base.metadata,
    Column(
        "exploration_fact_id",
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_fact.id", name="exploration_fact_evidence_fact_id_fkey"
        ),
        primary_key=True,
    ),
    Column(
        "exploration_evidence_id",
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_evidence.id",
            name="exploration_fact_evidence_evidence_id_fkey",
        ),
        primary_key=True,
    ),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
    Column(
        "updated_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    ),
    Index(
        "ix_exploration_fact_evidence_exploration_evidence_id",
        "exploration_evidence_id",
    ),
)

exploration_hypothesis_fact = Table(
    "exploration_hypothesis_fact",
    Base.metadata,
    Column(
        "exploration_hypothesis_id",
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_hypothesis.id",
            name="exploration_hypothesis_fact_hypothesis_id_fkey",
        ),
        primary_key=True,
    ),
    Column(
        "exploration_fact_id",
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_fact.id", name="exploration_hypothesis_fact_fact_id_fkey"
        ),
        primary_key=True,
    ),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
    Column(
        "updated_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    ),
    Index("ix_exploration_hypothesis_fact_exploration_fact_id", "exploration_fact_id"),
)


class Campaign(Base):
    """A company-research campaign."""

    __tablename__ = "campaign"
    __table_args__ = (
        CheckConstraint(
            "max_companies_to_research >= target_count",
            name="ck_campaign_max_companies_to_research_ge_target_count",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    target_market: Mapped[str | None] = mapped_column(String(255))
    industry: Mapped[str | None] = mapped_column(String(255))
    keywords: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    company_size: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    target_count: Mapped[int] = mapped_column(Integer, nullable=False)
    max_companies_to_research: Mapped[int] = mapped_column(
        Integer, nullable=False, default=15, server_default="15"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    sealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    targets: Mapped[list[CampaignTarget]] = relationship(back_populates="campaign")
    research_runs: Mapped[list[ResearchRun]] = relationship(back_populates="campaign")


class ResearchCompany(Base):
    """A company discovered during research."""

    __tablename__ = "research_company"

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    website: Mapped[str | None] = mapped_column(String(1000))
    domain: Mapped[str | None] = mapped_column(String(255))
    industry: Mapped[str | None] = mapped_column(String(255))
    country: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(255))
    employee_number: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    campaign_targets: Mapped[list[CampaignTarget]] = relationship(
        back_populates="research_company"
    )
    research_evidence: Mapped[list[ResearchEvidence]] = relationship(
        back_populates="research_company"
    )
    exploration_links: Mapped[list[ExplorationCompany]] = relationship(
        back_populates="company"
    )


class CampaignTarget(Base):
    """A candidate company within a campaign, pending future qualification."""

    __tablename__ = "campaign_target"

    campaign_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("campaign.id", name="campaign_target_campaign_id_fkey"),
        primary_key=True,
    )
    company_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "research_company.id",
            name="campaign_target_research_company_id_fkey",
        ),
        primary_key=True,
    )
    score: Mapped[Decimal | None] = mapped_column(Numeric)
    status: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    campaign: Mapped[Campaign] = relationship(back_populates="targets")
    research_company: Mapped[ResearchCompany] = relationship(
        back_populates="campaign_targets"
    )


class ResearchEvidence(Base):
    """A source-backed claim about a company."""

    __tablename__ = "research_evidence"
    __table_args__ = (Index("ix_research_evidence_research_run_id", "research_run_id"),)

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    company_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "research_company.id",
            name="research_evidence_research_company_id_fkey",
        ),
    )
    research_run_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("research_run.id", name="research_evidence_research_run_id_fkey"),
    )
    criterion: Mapped[str | None] = mapped_column(String(50))
    subject: Mapped[str | None] = mapped_column(String(500))
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_title: Mapped[str | None] = mapped_column(String(500))
    source_type: Mapped[str | None] = mapped_column(String(50))
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    research_company: Mapped[ResearchCompany] = relationship(
        back_populates="research_evidence"
    )
    research_run: Mapped[ResearchRun | None] = relationship(
        back_populates="research_evidence"
    )


class ResearchRun(Base):
    """An execution of research for a campaign."""

    __tablename__ = "research_run"

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    campaign_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("campaign.id")
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    companies_found: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    campaign: Mapped[Campaign] = relationship(back_populates="research_runs")
    research_evidence: Mapped[list[ResearchEvidence]] = relationship(
        back_populates="research_run"
    )
    exploration_runs: Mapped[list[ExplorationRun]] = relationship(
        back_populates="research_run"
    )


class ResearchCompanyQualification(Base):
    """One final qualification result per company and research run."""

    __tablename__ = "research_company_qualification"
    __table_args__ = (
        UniqueConstraint(
            "research_run_id",
            "company_id",
            name="uq_research_company_qualification_run_company",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    research_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "research_run.id",
            name="research_company_qualification_research_run_id_fkey",
        ),
        nullable=False,
    )
    campaign_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "campaign.id",
            name="research_company_qualification_campaign_id_fkey",
        ),
        nullable=False,
    )
    company_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "research_company.id",
            name="research_company_qualification_research_company_id_fkey",
        ),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    criteria_results: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Exploration(Base):
    """An Exploration definition and its business context."""

    __tablename__ = "exploration"
    __table_args__ = (
        CheckConstraint(
            "max_obligations >= 1 AND max_obligations <= 20",
            name="ck_exploration_max_obligations_range",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    business_context: Mapped[str] = mapped_column(Text, nullable=False)
    max_obligations: Mapped[int] = mapped_column(
        Integer, nullable=False, default=10, server_default="10"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    obligations: Mapped[list[ExplorationObligation]] = relationship(
        back_populates="exploration"
    )
    runs: Mapped[list[ExplorationRun]] = relationship(back_populates="exploration")
    engagements: Mapped[list[Engagement]] = relationship(
        back_populates="exploration", passive_deletes="all"
    )


class ExplorationObligation(Base):
    """A requirement or question guiding an Exploration."""

    __tablename__ = "exploration_obligation"
    __table_args__ = (
        Index("ix_exploration_obligation_exploration_id", "exploration_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    exploration_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("exploration.id", name="exploration_obligation_exploration_id_fkey"),
        nullable=False,
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    exploration: Mapped[Exploration] = relationship(back_populates="obligations")
    evidence: Mapped[list[ExplorationEvidence]] = relationship(
        back_populates="obligation"
    )


class ExplorationRun(Base):
    """One execution of an Exploration based on a ResearchRun result set."""

    __tablename__ = "exploration_run"
    __table_args__ = (
        Index("ix_exploration_run_exploration_id", "exploration_id"),
        Index("ix_exploration_run_research_run_id", "research_run_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    exploration_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("exploration.id", name="exploration_run_exploration_id_fkey"),
        nullable=False,
    )
    research_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("research_run.id", name="exploration_run_research_run_id_fkey"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    exploration: Mapped[Exploration] = relationship(back_populates="runs")
    research_run: Mapped[ResearchRun] = relationship(back_populates="exploration_runs")
    companies: Mapped[list[ExplorationCompany]] = relationship(back_populates="run")


class WorkflowExecution(Base):
    """Infrastructure ownership record for one business workflow run."""

    __tablename__ = "workflow_execution"
    __table_args__ = (
        UniqueConstraint(
            "workflow_type", "run_id", name="uq_workflow_execution_type_run"
        ),
        Index("ix_workflow_execution_status_queued_at", "status", "queued_at"),
        Index("ix_workflow_execution_status_heartbeat_at", "status", "heartbeat_at"),
        CheckConstraint(
            "workflow_type IN ('research', 'exploration', 'engagement_strategy', 'engagement_contact_discovery')",
            name="ck_workflow_execution_workflow_type",
        ),
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'PARTIAL', 'FAILED', 'CANCELLED')",
            name="ck_workflow_execution_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    workflow_type: Mapped[str] = mapped_column(String(50), nullable=False)
    run_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ExplorationCompany(Base):
    """A research company in the context of an Exploration run."""

    __tablename__ = "exploration_company"
    __table_args__ = (
        UniqueConstraint(
            "exploration_run_id",
            "company_id",
            name="uq_exploration_company_run_company",
        ),
        Index("ix_exploration_company_company_id", "company_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    exploration_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_run.id", name="exploration_company_exploration_run_id_fkey"
        ),
        nullable=False,
    )
    company_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("research_company.id", name="exploration_company_company_id_fkey"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    run: Mapped[ExplorationRun] = relationship(back_populates="companies")
    company: Mapped[ResearchCompany] = relationship(back_populates="exploration_links")
    evidence: Mapped[list[ExplorationEvidence]] = relationship(
        back_populates="exploration_company"
    )
    facts: Mapped[list[ExplorationFact]] = relationship(
        back_populates="exploration_company"
    )
    hypotheses: Mapped[list[ExplorationHypothesis]] = relationship(
        back_populates="exploration_company"
    )
    engagement_targets: Mapped[list[EngagementTarget]] = relationship(
        back_populates="exploration_company", passive_deletes="all"
    )


class ExplorationEvidence(Base):
    """External supporting material collected for an obligation and company."""

    __tablename__ = "exploration_evidence"
    __table_args__ = (
        Index(
            "ix_exploration_evidence_exploration_company_id",
            "exploration_company_id",
        ),
        Index(
            "ix_exploration_evidence_exploration_obligation_id",
            "exploration_obligation_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    exploration_company_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_company.id",
            name="exploration_evidence_exploration_company_id_fkey",
        ),
        nullable=False,
    )
    exploration_obligation_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_obligation.id",
            name="exploration_evidence_exploration_obligation_id_fkey",
        ),
        nullable=False,
    )
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    requested_url: Mapped[str | None] = mapped_column(Text)
    source_title: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    exploration_company: Mapped[ExplorationCompany] = relationship(
        back_populates="evidence"
    )
    obligation: Mapped[ExplorationObligation] = relationship(back_populates="evidence")
    facts: Mapped[list[ExplorationFact]] = relationship(
        secondary=exploration_fact_evidence, back_populates="evidence"
    )


class ExplorationFact(Base):
    """A factual statement derived from supporting Evidence."""

    __tablename__ = "exploration_fact"
    __table_args__ = (
        Index("ix_exploration_fact_exploration_company_id", "exploration_company_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    exploration_company_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_company.id",
            name="exploration_fact_exploration_company_id_fkey",
        ),
        nullable=False,
    )
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    exploration_company: Mapped[ExplorationCompany] = relationship(
        back_populates="facts"
    )
    evidence: Mapped[list[ExplorationEvidence]] = relationship(
        secondary=exploration_fact_evidence, back_populates="facts"
    )
    hypotheses: Mapped[list[ExplorationHypothesis]] = relationship(
        secondary=exploration_hypothesis_fact, back_populates="facts"
    )


class ExplorationHypothesis(Base):
    """A higher-level inference derived from Facts."""

    __tablename__ = "exploration_hypothesis"
    __table_args__ = (
        Index(
            "ix_exploration_hypothesis_exploration_company_id",
            "exploration_company_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    exploration_company_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_company.id",
            name="exploration_hypothesis_exploration_company_id_fkey",
        ),
        nullable=False,
    )
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    exploration_company: Mapped[ExplorationCompany] = relationship(
        back_populates="hypotheses"
    )
    facts: Mapped[list[ExplorationFact]] = relationship(
        secondary=exploration_hypothesis_fact, back_populates="hypotheses"
    )
    engagement_target_associations: Mapped[list[EngagementTargetHypothesis]] = (
        relationship(back_populates="exploration_hypothesis", passive_deletes="all")
    )
    engagement_strategy_associations: Mapped[list[EngagementStrategyHypothesis]] = (
        relationship(back_populates="exploration_hypothesis", passive_deletes="all")
    )


class Engagement(Base):
    """An Engagement Campaign attached to an Exploration."""

    __tablename__ = "engagement"
    __table_args__ = (Index("ix_engagement_exploration_id", "exploration_id"),)

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    exploration_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration.id",
            name="engagement_exploration_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    exploration: Mapped[Exploration] = relationship(back_populates="engagements")
    runs: Mapped[list[EngagementRun]] = relationship(
        back_populates="engagement", passive_deletes="all"
    )


class EngagementRun(Base):
    """One background strategy-generation run for an Engagement Campaign."""

    __tablename__ = "engagement_run"
    __table_args__ = (
        Index("ix_engagement_run_engagement_id", "engagement_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    engagement_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "engagement.id",
            name="engagement_run_engagement_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    max_strategies: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default="5"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    engagement: Mapped[Engagement] = relationship(back_populates="runs")
    targets: Mapped[list[EngagementTarget]] = relationship(
        back_populates="engagement_run", passive_deletes="all"
    )


class EngagementTarget(Base):
    """An Exploration company observation selected for an Engagement Run."""

    __tablename__ = "engagement_target"
    __table_args__ = (
        Index("ix_engagement_target_engagement_run_id", "engagement_run_id"),
        Index(
            "ix_engagement_target_exploration_company_id",
            "exploration_company_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    engagement_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "engagement_run.id",
            name="engagement_target_engagement_run_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    exploration_company_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_company.id",
            name="engagement_target_exploration_company_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    engagement_run: Mapped[EngagementRun] = relationship(back_populates="targets")
    exploration_company: Mapped[ExplorationCompany] = relationship(
        back_populates="engagement_targets"
    )
    hypothesis_associations: Mapped[list[EngagementTargetHypothesis]] = relationship(
        back_populates="engagement_target", passive_deletes="all"
    )
    strategies: Mapped[list[EngagementStrategy]] = relationship(
        back_populates="engagement_target", passive_deletes="all"
    )


class EngagementTargetHypothesis(Base):
    """Associates an Engagement target with a selected Exploration Hypothesis."""

    __tablename__ = "engagement_target_hypothesis"
    __table_args__ = (
        Index(
            "ix_engagement_target_hypothesis_exploration_hypothesis_id",
            "exploration_hypothesis_id",
        ),
    )

    engagement_target_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "engagement_target.id",
            name="engagement_target_hypothesis_engagement_target_id_fkey",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )
    exploration_hypothesis_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_hypothesis.id",
            name="engagement_target_hypothesis_exploration_hypothesis_id_fkey",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    engagement_target: Mapped[EngagementTarget] = relationship(
        back_populates="hypothesis_associations"
    )
    exploration_hypothesis: Mapped[ExplorationHypothesis] = relationship(
        back_populates="engagement_target_associations"
    )


class EngagementStrategy(Base):
    """A proposed, approved, or discarded strategy for an Engagement target."""

    __tablename__ = "engagement_strategy"
    __table_args__ = (
        Index("ix_engagement_strategy_engagement_target_id", "engagement_target_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    engagement_target_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "engagement_target.id",
            name="engagement_strategy_engagement_target_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    value_proposition: Mapped[str] = mapped_column(Text, nullable=False)
    outreach_angle: Mapped[str] = mapped_column(Text, nullable=False)
    target_roles: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False
    )
    reasoning: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    engagement_target: Mapped[EngagementTarget] = relationship(
        back_populates="strategies"
    )
    hypothesis_associations: Mapped[list[EngagementStrategyHypothesis]] = relationship(
        back_populates="engagement_strategy", passive_deletes="all"
    )
    contact_discovery_runs: Mapped[list[EngagementContactDiscoveryRun]] = relationship(
        back_populates="engagement_strategy", passive_deletes="all"
    )


class EngagementStrategyHypothesis(Base):
    """Associates a strategy with an Exploration Hypothesis supporting it."""

    __tablename__ = "engagement_strategy_hypothesis"
    __table_args__ = (
        Index(
            "ix_engagement_strategy_hypothesis_exploration_hypothesis_id",
            "exploration_hypothesis_id",
        ),
    )

    engagement_strategy_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "engagement_strategy.id",
            name="engagement_strategy_hypothesis_engagement_strategy_id_fkey",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )
    exploration_hypothesis_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "exploration_hypothesis.id",
            name="engagement_strategy_hypothesis_exploration_hypothesis_id_fkey",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    engagement_strategy: Mapped[EngagementStrategy] = relationship(
        back_populates="hypothesis_associations"
    )
    exploration_hypothesis: Mapped[ExplorationHypothesis] = relationship(
        back_populates="engagement_strategy_associations"
    )


class EngagementContactDiscoveryRun(Base):
    """One repeatable asynchronous Contact Discovery invocation."""

    __tablename__ = "engagement_contact_discovery_run"
    __table_args__ = (
        Index(
            "ix_engagement_contact_discovery_run_engagement_strategy_id",
            "engagement_strategy_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    engagement_strategy_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "engagement_strategy.id",
            name="engagement_contact_discovery_run_engagement_strategy_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    engagement_strategy: Mapped[EngagementStrategy] = relationship(
        back_populates="contact_discovery_runs"
    )
    contacts: Mapped[list[EngagementContact]] = relationship(
        back_populates="discovery_run", passive_deletes="all"
    )


class EngagementContact(Base):
    """A person discovered during one Contact Discovery Run."""

    __tablename__ = "engagement_contact"
    __table_args__ = (
        Index("ix_engagement_contact_discovery_run_id", "discovery_run_id"),
        CheckConstraint(
            "rank IS NULL OR rank > 0", name="ck_engagement_contact_rank_positive"
        ),
        UniqueConstraint(
            "discovery_run_id", "rank", name="uq_engagement_contact_run_rank"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    rank: Mapped[int | None] = mapped_column(Integer)
    discovery_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "engagement_contact_discovery_run.id",
            name="engagement_contact_discovery_run_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    job_title: Mapped[str | None] = mapped_column(String(255))
    company_name: Mapped[str | None] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(320))
    linkedin_url: Mapped[str | None] = mapped_column(Text)
    source_urls: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    discovery_reason: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    discovery_run: Mapped[EngagementContactDiscoveryRun] = relationship(
        back_populates="contacts"
    )
    outreach_drafts: Mapped[list[EngagementOutreachDraft]] = relationship(
        back_populates="contact", passive_deletes="all"
    )


class EngagementOutreachDraft(Base):
    """An editable outreach message generated for one Engagement Contact."""

    __tablename__ = "engagement_outreach_draft"
    __table_args__ = (
        Index(
            "ix_engagement_outreach_draft_engagement_contact_id",
            "engagement_contact_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    engagement_contact_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "engagement_contact.id",
            name="engagement_outreach_draft_engagement_contact_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    message_type: Mapped[str] = mapped_column(String(32), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    contact: Mapped[EngagementContact] = relationship(back_populates="outreach_drafts")
