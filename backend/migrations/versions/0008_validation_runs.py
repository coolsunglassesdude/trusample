"""Create validation_runs and validation_issues."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "validation_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False
        ),
        sa.Column(
            "dataset_id", sa.Uuid(), sa.ForeignKey("datasets.id"), nullable=False
        ),
        sa.Column("trigger", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error_code", sa.String(64)),
        sa.Column("error_message", sa.String(255)),
        sa.Column("rule_set_version", sa.Integer(), nullable=False),
        sa.Column(
            "methodology_version_id", sa.Uuid(), sa.ForeignKey("methodology_versions.id")
        ),
        sa.Column("column_mapping", sa.JSON()),
        sa.Column("checks", sa.JSON()),
        sa.Column("error_count", sa.Integer(), nullable=False),
        sa.Column("warning_count", sa.Integer(), nullable=False),
        sa.Column("information_count", sa.Integer(), nullable=False),
        sa.Column("started_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_validation_runs_dataset_id", "validation_runs", ["dataset_id"])
    op.create_table(
        "validation_issues",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("validation_runs.id"), nullable=False
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("issue_type", sa.String(64), nullable=False),
        sa.Column("severity", sa.String(32), nullable=False),
        sa.Column("source_engine", sa.String(32), nullable=False),
        sa.Column("check_name", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("detection_method", sa.Text(), nullable=False),
        sa.Column("rule", sa.Text(), nullable=False),
        sa.Column("column_position", sa.Integer()),
        sa.Column("column_name", sa.String(255)),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("rows", sa.JSON(), nullable=False),
        sa.Column("examples", sa.JSON(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column(
            "requirement_id", sa.Uuid(), sa.ForeignKey("methodology_requirements.id")
        ),
        sa.UniqueConstraint("run_id", "position", name="uq_validation_issues_position"),
    )


def downgrade() -> None:
    op.drop_table("validation_issues")
    op.drop_table("validation_runs")
