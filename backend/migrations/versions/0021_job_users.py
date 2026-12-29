"""Remember for whom a job is, so that nobody's files keep everyone else's waiting.

Only adds an empty column. Jobs that are already waiting are done as before.
"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("user_id", sa.String(255)))
    op.create_index("ix_jobs_user_id", "jobs", ["user_id", "finished_at"])


def downgrade() -> None:
    op.drop_index("ix_jobs_user_id", "jobs")
    op.drop_column("jobs", "user_id")
