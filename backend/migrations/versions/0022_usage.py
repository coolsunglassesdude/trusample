"""Count what each person uses per hour and day.

Only adds tables. Storage and projects are counted from the existing records.
"""

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "usage_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_usage_events_user_id", "usage_events", ["user_id", "kind", "created_at"]
    )
    op.create_index("ix_usage_events_created_at", "usage_events", ["created_at"])
    lock = op.create_table("usage_lock", sa.Column("id", sa.Integer(), primary_key=True))
    op.bulk_insert(lock, [{"id": 1}])


def downgrade() -> None:
    op.drop_table("usage_lock")
    op.drop_table("usage_events")
