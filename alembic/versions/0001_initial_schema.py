"""Create the complete Research and Exploration schema.

Revision ID: 0001_initial_schema
Revises:
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "campaign",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("target_market", sa.String(255)),
        sa.Column("industry", sa.String(255)),
        sa.Column("keywords", postgresql.JSONB(), nullable=False),
        sa.Column("company_size", postgresql.JSONB()),
        sa.Column("target_count", sa.Integer(), nullable=False),
        sa.Column(
            "max_companies_to_research",
            sa.Integer(),
            server_default="15",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("sealed_at", sa.DateTime(timezone=True)),
    )
    op.create_check_constraint(
        "ck_campaign_max_companies_to_research_ge_target_count",
        "campaign",
        "max_companies_to_research >= target_count",
    )
    op.create_table(
        "research_company",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(500), nullable=False),
        sa.Column("website", sa.String(1000)),
        sa.Column("domain", sa.String(255)),
        sa.Column("industry", sa.String(255)),
        sa.Column("country", sa.String(100)),
        sa.Column("state", sa.String(255)),
        sa.Column("city", sa.String(255)),
        sa.Column("employee_number", sa.Integer()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="research_company_pkey"),
    )
    op.create_table(
        "research_run",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "campaign_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("campaign.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("error", sa.Text()),
        sa.Column("companies_found", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_table(
        "campaign_target",
        sa.Column(
            "campaign_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("campaign.id", name="campaign_target_campaign_id_fkey"),
            nullable=False,
        ),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "research_company.id",
                name="campaign_target_research_company_id_fkey",
            ),
            nullable=False,
        ),
        sa.Column("score", sa.Numeric()),
        sa.Column("status", sa.String()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "campaign_id", "company_id", name="campaign_target_pkey"
        ),
    )
    op.create_table(
        "research_evidence",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "research_company.id",
                name="research_evidence_research_company_id_fkey",
            ),
            nullable=False,
        ),
        sa.Column(
            "research_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "research_run.id", name="research_evidence_research_run_id_fkey"
            ),
        ),
        sa.Column("criterion", sa.String(50)),
        sa.Column("subject", sa.String(500)),
        sa.Column("claim", sa.Text(), nullable=False),
        sa.Column("evidence_text", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("source_title", sa.String(500)),
        sa.Column("source_type", sa.String(50)),
        sa.Column("confidence", sa.Numeric(4, 3)),
        sa.Column(
            "observed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="research_evidence_pkey"),
    )
    op.create_index(
        "ix_research_evidence_research_run_id",
        "research_evidence",
        ["research_run_id"],
    )
    op.create_table(
        "research_company_qualification",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "research_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "research_run.id",
                name="research_company_qualification_research_run_id_fkey",
            ),
            nullable=False,
        ),
        sa.Column(
            "campaign_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "campaign.id",
                name="research_company_qualification_campaign_id_fkey",
            ),
            nullable=False,
        ),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "research_company.id",
                name="research_company_qualification_research_company_id_fkey",
            ),
            nullable=False,
        ),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("criteria_results", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "research_run_id",
            "company_id",
            name="uq_research_company_qualification_run_company",
        ),
        sa.PrimaryKeyConstraint("id", name="research_company_qualification_pkey"),
    )
    op.create_table(
        "exploration",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("business_context", sa.Text(), nullable=False),
        sa.Column("max_obligations", sa.Integer(), server_default="10", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="exploration_pkey"),
        sa.CheckConstraint(
            "max_obligations >= 1 AND max_obligations <= 20",
            name="ck_exploration_max_obligations_range",
        ),
    )
    op.create_table(
        "exploration_obligation",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exploration_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["exploration_id"],
            ["exploration.id"],
            name="exploration_obligation_exploration_id_fkey",
        ),
        sa.PrimaryKeyConstraint("id", name="exploration_obligation_pkey"),
    )
    op.create_index(
        "ix_exploration_obligation_exploration_id",
        "exploration_obligation",
        ["exploration_id"],
    )
    op.create_table(
        "exploration_run",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exploration_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("research_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["exploration_id"],
            ["exploration.id"],
            name="exploration_run_exploration_id_fkey",
        ),
        sa.ForeignKeyConstraint(
            ["research_run_id"],
            ["research_run.id"],
            name="exploration_run_research_run_id_fkey",
        ),
        sa.PrimaryKeyConstraint("id", name="exploration_run_pkey"),
    )
    op.create_index(
        "ix_exploration_run_exploration_id", "exploration_run", ["exploration_id"]
    )
    op.create_index(
        "ix_exploration_run_research_run_id", "exploration_run", ["research_run_id"]
    )
    op.create_table(
        "exploration_company",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exploration_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["exploration_run_id"],
            ["exploration_run.id"],
            name="exploration_company_exploration_run_id_fkey",
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["research_company.id"],
            name="exploration_company_company_id_fkey",
        ),
        sa.PrimaryKeyConstraint("id", name="exploration_company_pkey"),
        sa.UniqueConstraint(
            "exploration_run_id",
            "company_id",
            name="uq_exploration_company_run_company",
        ),
    )
    op.create_index(
        "ix_exploration_company_company_id", "exploration_company", ["company_id"]
    )
    op.create_table(
        "exploration_evidence",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "exploration_company_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column(
            "exploration_obligation_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column("claim", sa.Text(), nullable=False),
        sa.Column("supporting_excerpt", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("requested_url", sa.Text()),
        sa.Column("source_title", sa.Text()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["exploration_company_id"],
            ["exploration_company.id"],
            name="exploration_evidence_exploration_company_id_fkey",
        ),
        sa.ForeignKeyConstraint(
            ["exploration_obligation_id"],
            ["exploration_obligation.id"],
            name="exploration_evidence_exploration_obligation_id_fkey",
        ),
        sa.PrimaryKeyConstraint("id", name="exploration_evidence_pkey"),
    )
    op.create_index(
        "ix_exploration_evidence_exploration_company_id",
        "exploration_evidence",
        ["exploration_company_id"],
    )
    op.create_index(
        "ix_exploration_evidence_exploration_obligation_id",
        "exploration_evidence",
        ["exploration_obligation_id"],
    )
    op.create_table(
        "exploration_fact",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "exploration_company_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["exploration_company_id"],
            ["exploration_company.id"],
            name="exploration_fact_exploration_company_id_fkey",
        ),
        sa.PrimaryKeyConstraint("id", name="exploration_fact_pkey"),
    )
    op.create_index(
        "ix_exploration_fact_exploration_company_id",
        "exploration_fact",
        ["exploration_company_id"],
    )
    op.create_table(
        "exploration_hypothesis",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "exploration_company_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["exploration_company_id"],
            ["exploration_company.id"],
            name="exploration_hypothesis_exploration_company_id_fkey",
        ),
        sa.PrimaryKeyConstraint("id", name="exploration_hypothesis_pkey"),
    )
    op.create_index(
        "ix_exploration_hypothesis_exploration_company_id",
        "exploration_hypothesis",
        ["exploration_company_id"],
    )
    op.create_table(
        "exploration_fact_evidence",
        sa.Column("exploration_fact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "exploration_evidence_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["exploration_fact_id"],
            ["exploration_fact.id"],
            name="exploration_fact_evidence_fact_id_fkey",
        ),
        sa.ForeignKeyConstraint(
            ["exploration_evidence_id"],
            ["exploration_evidence.id"],
            name="exploration_fact_evidence_evidence_id_fkey",
        ),
        sa.PrimaryKeyConstraint(
            "exploration_fact_id",
            "exploration_evidence_id",
            name="exploration_fact_evidence_pkey",
        ),
    )
    op.create_index(
        "ix_exploration_fact_evidence_exploration_evidence_id",
        "exploration_fact_evidence",
        ["exploration_evidence_id"],
    )
    op.create_table(
        "exploration_hypothesis_fact",
        sa.Column(
            "exploration_hypothesis_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column("exploration_fact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["exploration_hypothesis_id"],
            ["exploration_hypothesis.id"],
            name="exploration_hypothesis_fact_hypothesis_id_fkey",
        ),
        sa.ForeignKeyConstraint(
            ["exploration_fact_id"],
            ["exploration_fact.id"],
            name="exploration_hypothesis_fact_fact_id_fkey",
        ),
        sa.PrimaryKeyConstraint(
            "exploration_hypothesis_id",
            "exploration_fact_id",
            name="exploration_hypothesis_fact_pkey",
        ),
    )
    op.create_index(
        "ix_exploration_hypothesis_fact_exploration_fact_id",
        "exploration_hypothesis_fact",
        ["exploration_fact_id"],
    )
    op.create_table(
        "engagement",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("exploration_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["exploration_id"],
            ["exploration.id"],
            name="engagement_exploration_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="engagement_pkey"),
    )
    op.create_index(
        "ix_engagement_exploration_id", "engagement", ["exploration_id"]
    )
    op.create_table(
        "engagement_run",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("engagement_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("max_strategies", sa.Integer(), server_default="5", nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error_message", sa.Text()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["engagement_id"],
            ["engagement.id"],
            name="engagement_run_engagement_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="engagement_run_pkey"),
    )
    op.create_index(
        "ix_engagement_run_engagement_id", "engagement_run", ["engagement_id"]
    )
    op.create_table(
        "engagement_target",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("engagement_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "exploration_company_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error_message", sa.Text()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["engagement_run_id"],
            ["engagement_run.id"],
            name="engagement_target_engagement_run_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["exploration_company_id"],
            ["exploration_company.id"],
            name="engagement_target_exploration_company_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="engagement_target_pkey"),
    )
    op.create_index(
        "ix_engagement_target_engagement_run_id",
        "engagement_target",
        ["engagement_run_id"],
    )
    op.create_index(
        "ix_engagement_target_exploration_company_id",
        "engagement_target",
        ["exploration_company_id"],
    )
    op.create_table(
        "engagement_target_hypothesis",
        sa.Column("engagement_target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "exploration_hypothesis_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["engagement_target_id"],
            ["engagement_target.id"],
            name="engagement_target_hypothesis_engagement_target_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["exploration_hypothesis_id"],
            ["exploration_hypothesis.id"],
            name="engagement_target_hypothesis_exploration_hypothesis_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "engagement_target_id",
            "exploration_hypothesis_id",
            name="engagement_target_hypothesis_pkey",
        ),
    )
    op.create_index(
        "ix_engagement_target_hypothesis_exploration_hypothesis_id",
        "engagement_target_hypothesis",
        ["exploration_hypothesis_id"],
    )
    op.create_table(
        "engagement_strategy",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("engagement_target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("value_proposition", sa.Text(), nullable=False),
        sa.Column("outreach_angle", sa.Text(), nullable=False),
        sa.Column("target_roles", postgresql.JSONB(), nullable=False),
        sa.Column("reasoning", sa.Text()),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["engagement_target_id"],
            ["engagement_target.id"],
            name="engagement_strategy_engagement_target_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="engagement_strategy_pkey"),
    )
    op.create_index(
        "ix_engagement_strategy_engagement_target_id",
        "engagement_strategy",
        ["engagement_target_id"],
    )
    op.create_table(
        "engagement_strategy_hypothesis",
        sa.Column(
            "engagement_strategy_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column(
            "exploration_hypothesis_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["engagement_strategy_id"],
            ["engagement_strategy.id"],
            name="engagement_strategy_hypothesis_engagement_strategy_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["exploration_hypothesis_id"],
            ["exploration_hypothesis.id"],
            name="engagement_strategy_hypothesis_exploration_hypothesis_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "engagement_strategy_id",
            "exploration_hypothesis_id",
            name="engagement_strategy_hypothesis_pkey",
        ),
    )
    op.create_index(
        "ix_engagement_strategy_hypothesis_exploration_hypothesis_id",
        "engagement_strategy_hypothesis",
        ["exploration_hypothesis_id"],
    )
    op.create_table(
        "engagement_contact_discovery_run",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "engagement_strategy_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error_message", sa.Text()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["engagement_strategy_id"],
            ["engagement_strategy.id"],
            name="engagement_contact_discovery_run_engagement_strategy_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="engagement_contact_discovery_run_pkey"),
    )
    op.create_index(
        "ix_engagement_contact_discovery_run_engagement_strategy_id",
        "engagement_contact_discovery_run",
        ["engagement_strategy_id"],
    )
    op.create_table(
        "engagement_contact",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("discovery_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("job_title", sa.String(255)),
        sa.Column("company_name", sa.String(255)),
        sa.Column("email", sa.String(320)),
        sa.Column("linkedin_url", sa.Text()),
        sa.Column(
            "source_urls",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("discovery_reason", sa.Text()),
        sa.Column("verification_status", sa.String(32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["discovery_run_id"],
            ["engagement_contact_discovery_run.id"],
            name="engagement_contact_discovery_run_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="engagement_contact_pkey"),
        sa.CheckConstraint(
            "rank IS NULL OR rank > 0",
            name="ck_engagement_contact_rank_positive",
        ),
        sa.UniqueConstraint(
            "discovery_run_id", "rank", name="uq_engagement_contact_run_rank"
        ),
    )
    op.create_index(
        "ix_engagement_contact_discovery_run_id",
        "engagement_contact",
        ["discovery_run_id"],
    )
    op.create_table(
        "engagement_outreach_draft",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("engagement_contact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("message_type", sa.String(32), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("subject", sa.Text()),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["engagement_contact_id"],
            ["engagement_contact.id"],
            name="engagement_outreach_draft_engagement_contact_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="engagement_outreach_draft_pkey"),
    )
    op.create_index(
        "ix_engagement_outreach_draft_engagement_contact_id",
        "engagement_outreach_draft",
        ["engagement_contact_id"],
    )
    op.create_table(
        "workflow_execution",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workflow_type", sa.String(50), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("queued_at", sa.DateTime(timezone=True)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="workflow_execution_pkey"),
        sa.UniqueConstraint(
            "workflow_type", "run_id", name="uq_workflow_execution_type_run"
        ),
        sa.CheckConstraint(
            "workflow_type IN ('research', 'exploration', 'engagement_strategy', 'engagement_contact_discovery')",
            name="ck_workflow_execution_workflow_type",
        ),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'PARTIAL', 'FAILED', 'CANCELLED')",
            name="ck_workflow_execution_status",
        ),
    )
    op.create_index(
        "ix_workflow_execution_status_queued_at",
        "workflow_execution",
        ["status", "queued_at"],
    )
    op.create_index(
        "ix_workflow_execution_status_heartbeat_at",
        "workflow_execution",
        ["status", "heartbeat_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_engagement_outreach_draft_engagement_contact_id",
        table_name="engagement_outreach_draft",
    )
    op.drop_table("engagement_outreach_draft")
    op.drop_index(
        "ix_engagement_contact_discovery_run_id", table_name="engagement_contact"
    )
    op.drop_table("engagement_contact")
    op.drop_index(
        "ix_engagement_contact_discovery_run_engagement_strategy_id",
        table_name="engagement_contact_discovery_run",
    )
    op.drop_table("engagement_contact_discovery_run")
    op.drop_index(
        "ix_engagement_strategy_hypothesis_exploration_hypothesis_id",
        table_name="engagement_strategy_hypothesis",
    )
    op.drop_table("engagement_strategy_hypothesis")
    op.drop_index(
        "ix_engagement_strategy_engagement_target_id",
        table_name="engagement_strategy",
    )
    op.drop_table("engagement_strategy")
    op.drop_index(
        "ix_engagement_target_hypothesis_exploration_hypothesis_id",
        table_name="engagement_target_hypothesis",
    )
    op.drop_table("engagement_target_hypothesis")
    op.drop_index(
        "ix_engagement_target_exploration_company_id",
        table_name="engagement_target",
    )
    op.drop_index(
        "ix_engagement_target_engagement_run_id", table_name="engagement_target"
    )
    op.drop_table("engagement_target")
    op.drop_index(
        "ix_engagement_run_engagement_id", table_name="engagement_run"
    )
    op.drop_table("engagement_run")
    op.drop_index("ix_engagement_exploration_id", table_name="engagement")
    op.drop_table("engagement")
    op.drop_index(
        "ix_workflow_execution_status_heartbeat_at", table_name="workflow_execution"
    )
    op.drop_index(
        "ix_workflow_execution_status_queued_at", table_name="workflow_execution"
    )
    op.drop_table("workflow_execution")
    op.drop_index(
        "ix_exploration_hypothesis_exploration_company_id",
        table_name="exploration_hypothesis",
    )
    op.drop_index(
        "ix_exploration_fact_exploration_company_id",
        table_name="exploration_fact",
    )
    op.drop_index(
        "ix_exploration_hypothesis_fact_exploration_fact_id",
        table_name="exploration_hypothesis_fact",
    )
    op.drop_table("exploration_hypothesis_fact")
    op.drop_index(
        "ix_exploration_fact_evidence_exploration_evidence_id",
        table_name="exploration_fact_evidence",
    )
    op.drop_table("exploration_fact_evidence")
    op.drop_table("exploration_hypothesis")
    op.drop_table("exploration_fact")
    op.drop_index(
        "ix_exploration_evidence_exploration_obligation_id",
        table_name="exploration_evidence",
    )
    op.drop_index(
        "ix_exploration_evidence_exploration_company_id",
        table_name="exploration_evidence",
    )
    op.drop_table("exploration_evidence")
    op.drop_index("ix_exploration_company_company_id", table_name="exploration_company")
    op.drop_table("exploration_company")
    op.drop_index("ix_exploration_run_exploration_id", table_name="exploration_run")
    op.drop_index("ix_exploration_run_research_run_id", table_name="exploration_run")
    op.drop_table("exploration_run")
    op.drop_index(
        "ix_exploration_obligation_exploration_id",
        table_name="exploration_obligation",
    )
    op.drop_table("exploration_obligation")
    op.drop_table("exploration")
    op.drop_table("research_company_qualification")
    op.drop_index(
        "ix_research_evidence_research_run_id", table_name="research_evidence"
    )
    op.drop_table("research_evidence")
    op.drop_table("campaign_target")
    op.drop_table("research_run")
    op.drop_table("research_company")
    op.drop_table("campaign")
