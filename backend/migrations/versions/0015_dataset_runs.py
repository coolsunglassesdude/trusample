"""Create dataset_runs, run_findings and finding_reviews.

Only adds tables. The runs of the first endpoints stay where they are.
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

_JOB_KIND = "validate_dataset"


def upgrade() -> None:
    op.create_table(
        "dataset_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column(
            "project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False
        ),
        sa.Column(
            "version_id", sa.Uuid(), sa.ForeignKey("dataset_versions.id"), nullable=False
        ),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id")),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("failure_reason", sa.Text()),
        sa.Column("checks", sa.JSON(), nullable=False),
        sa.Column("mappings", sa.JSON(), nullable=False),
        sa.Column("rule_set_version", sa.Integer(), nullable=False),
        sa.Column("error_count", sa.Integer(), nullable=False),
        sa.Column("warning_count", sa.Integer(), nullable=False),
        sa.Column("information_count", sa.Integer(), nullable=False),
        sa.Column("needs_review_count", sa.Integer(), nullable=False),
        sa.Column("started_by", sa.String(255), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("number", name="uq_dataset_runs_number"),
    )
    for column in ("project_id", "version_id", "document_id"):
        op.create_index(f"ix_dataset_runs_{column}", "dataset_runs", [column])
    op.create_table(
        "run_findings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("dataset_runs.id"), nullable=False
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("check_name", sa.String(64), nullable=False),
        sa.Column("severity", sa.String(32), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("rule", sa.Text(), nullable=False),
        sa.Column("column_name", sa.Text()),
        sa.Column("rows", sa.JSON(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column(
            "requirement_id", sa.Uuid(), sa.ForeignKey("document_requirements.id")
        ),
        sa.UniqueConstraint("run_id", "position", name="uq_run_findings_position"),
    )
    op.create_table(
        "finding_reviews",
        sa.Column(
            "finding_id", sa.Uuid(), sa.ForeignKey("run_findings.id"), primary_key=True
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("reviewed_by", sa.String(255), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    jobs = sa.table("jobs", sa.column("kind", sa.String()))
    op.execute(jobs.delete().where(jobs.c.kind == _JOB_KIND))
    op.drop_table("finding_reviews")
    op.drop_table("run_findings")
    op.drop_table("dataset_runs")
