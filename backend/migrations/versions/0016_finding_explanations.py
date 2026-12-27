"""Create explanation_requests and finding_explanations.

Only adds tables. The explanations of the first endpoints stay where they are.
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

_JOB_KIND = "explain_findings"


def upgrade() -> None:
    op.create_table(
        "explanation_requests",
        sa.Column(
            "finding_id", sa.Uuid(), sa.ForeignKey("run_findings.id"), primary_key=True
        ),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("failure_reason", sa.Text()),
        sa.Column("requested_by", sa.String(255), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_explanation_requests_batch_id", "explanation_requests", ["batch_id"]
    )
    op.create_table(
        "finding_explanations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "finding_id", sa.Uuid(), sa.ForeignKey("run_findings.id"), nullable=False
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("passages", sa.JSON(), nullable=False),
        sa.Column("model", sa.String(255), nullable=False),
        sa.Column("prompt_version", sa.Integer(), nullable=False),
        sa.Column("requested_by", sa.String(255), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("feedback_rating", sa.String(32)),
        sa.Column("feedback_note", sa.Text()),
        sa.Column("feedback_by", sa.String(255)),
        sa.Column("feedback_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint(
            "finding_id", "version", name="uq_finding_explanations_version"
        ),
    )


def downgrade() -> None:
    jobs = sa.table("jobs", sa.column("kind", sa.String()))
    op.execute(jobs.delete().where(jobs.c.kind == _JOB_KIND))
    op.drop_table("finding_explanations")
    op.drop_table("explanation_requests")
