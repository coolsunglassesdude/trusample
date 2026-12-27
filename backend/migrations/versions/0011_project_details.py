"""Add project and experiment details.

Only adds columns with a default, so existing rows and older code keep working.
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "projects", sa.Column("description", sa.Text(), nullable=False, server_default="")
    )
    op.add_column(
        "projects",
        sa.Column("category", sa.String(32), nullable=False, server_default="Other"),
    )
    op.add_column(
        "projects",
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
    )
    op.add_column("projects", sa.Column("changed_at", sa.DateTime(timezone=True)))
    op.add_column(
        "experiments",
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("experiments", "description")
    for column in ("changed_at", "status", "category", "description"):
        op.drop_column("projects", column)
