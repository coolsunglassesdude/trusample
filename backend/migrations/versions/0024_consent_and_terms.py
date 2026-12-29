"""Record who agreed to AI explanations, and to which terms.

Only adds a table and empty columns. Nobody has agreed to AI explanations yet, so everyone
is asked before their next one. Going back deletes these records, and the code from before
sends findings to Anthropic without asking.
"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

_TABLES = ("account_emails", "accounts")


def upgrade() -> None:
    op.create_table(
        "ai_consents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("given_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_ai_consents_user_id", "ai_consents", ["user_id"])
    condition = sa.text("ended_at IS NULL")
    op.create_index(
        "uq_ai_consents_current",
        "ai_consents",
        ["user_id"],
        unique=True,
        sqlite_where=condition,
        postgresql_where=condition,
    )
    for table in _TABLES:
        op.add_column(table, sa.Column("terms_version", sa.Integer()))
        op.add_column(
            table, sa.Column("terms_accepted_at", sa.DateTime(timezone=True))
        )


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_column(table, "terms_accepted_at")
        op.drop_column(table, "terms_version")
    op.drop_table("ai_consents")
