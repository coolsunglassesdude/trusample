"""Create research_items."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False
        ),
        sa.Column("experiment_id", sa.Uuid(), sa.ForeignKey("experiments.id")),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("content", sa.Text()),
        sa.Column("file_id", sa.Uuid(), sa.ForeignKey("project_files.id")),
        sa.Column("file_version", sa.Integer()),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(content IS NULL) <> (file_id IS NULL)",
            name="ck_research_items_text_or_file",
        ),
        sa.CheckConstraint(
            "(file_id IS NULL) = (file_version IS NULL)",
            name="ck_research_items_file_version",
        ),
    )
    op.create_index("ix_research_items_project_id", "research_items", ["project_id"])


def downgrade() -> None:
    op.drop_table("research_items")
