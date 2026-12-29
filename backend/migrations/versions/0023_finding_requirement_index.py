"""Find the findings of a requirement quickly.

The database looks for them whenever a requirement is deleted. Without the index, it read
every finding of everyone each time, so deleting a large project took seconds.

Only adds an index. Both directions can be run again after an interruption.
"""

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_run_findings_requirement_id",
        "run_findings",
        ["requirement_id"],
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("ix_run_findings_requirement_id", "run_findings", if_exists=True)
