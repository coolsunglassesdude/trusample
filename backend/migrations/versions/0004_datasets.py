"""Create datasets."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "datasets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False
        ),
        sa.Column(
            "experiment_id", sa.Uuid(), sa.ForeignKey("experiments.id"), nullable=False
        ),
        sa.Column(
            "file_id", sa.Uuid(), sa.ForeignKey("project_files.id"), nullable=False
        ),
        sa.Column("file_version", sa.Integer(), nullable=False),
        sa.Column("sheet_name", sa.String(255)),
        sa.Column("header_row", sa.Integer(), nullable=False),
        sa.Column("replaces_dataset_id", sa.Uuid(), sa.ForeignKey("datasets.id")),
        sa.Column("inspection", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_datasets_project_id", "datasets", ["project_id"])


def downgrade() -> None:
    op.drop_table("datasets")
