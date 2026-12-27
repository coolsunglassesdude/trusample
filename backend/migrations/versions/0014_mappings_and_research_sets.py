"""Create dataset_mappings, preparation_entries, research_sets and research_passages."""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dataset_mappings",
        sa.Column(
            "version_id",
            sa.Uuid(),
            sa.ForeignKey("dataset_versions.id"),
            primary_key=True,
        ),
        sa.Column(
            "document_id", sa.Uuid(), sa.ForeignKey("documents.id"), primary_key=True
        ),
        sa.Column(
            "column_position", sa.Integer(), primary_key=True, autoincrement=False
        ),
        sa.Column("variable", sa.Text()),
        sa.Column("decided_by", sa.String(255), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "version_id", "document_id", "variable", name="uq_dataset_mappings_variable"
        ),
    )
    op.create_index("ix_dataset_mappings_document_id", "dataset_mappings", ["document_id"])
    op.create_table(
        "preparation_entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "version_id", sa.Uuid(), sa.ForeignKey("dataset_versions.id"), nullable=False
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "version_id", "position", name="uq_preparation_entries_position"
        ),
    )
    op.create_table(
        "research_sets",
        sa.Column(
            "version_id",
            sa.Uuid(),
            sa.ForeignKey("dataset_versions.id"),
            primary_key=True,
        ),
        sa.Column("prepared_by", sa.String(255), nullable=False),
        sa.Column("prepared_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "research_passages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "version_id",
            sa.Uuid(),
            sa.ForeignKey("research_sets.version_id"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "document_id", sa.Uuid(), sa.ForeignKey("documents.id"), nullable=False
        ),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("matched_terms", sa.JSON(), nullable=False),
        sa.Column("relevance", sa.Float(), nullable=False),
        sa.UniqueConstraint(
            "version_id", "position", name="uq_research_passages_position"
        ),
    )
    op.create_index(
        "ix_research_passages_document_id", "research_passages", ["document_id"]
    )


def downgrade() -> None:
    op.drop_table("research_passages")
    op.drop_table("research_sets")
    op.drop_table("preparation_entries")
    op.drop_table("dataset_mappings")
