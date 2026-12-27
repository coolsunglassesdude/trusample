"""Create issue_explanations."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "issue_explanations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("validation_runs.id"), nullable=False
        ),
        sa.Column(
            "issue_id", sa.Uuid(), sa.ForeignKey("validation_issues.id"), nullable=False
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error_code", sa.String(64)),
        sa.Column("error_message", sa.String(255)),
        sa.Column("content", sa.JSON()),
        sa.Column("sources", sa.JSON()),
        sa.Column("model", sa.String(255)),
        sa.Column("prompt_version", sa.Integer(), nullable=False),
        sa.Column("requested_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("issue_id", name="uq_issue_explanations_issue"),
    )
    op.create_index("ix_issue_explanations_run_id", "issue_explanations", ["run_id"])


def downgrade() -> None:
    op.drop_table("issue_explanations")
