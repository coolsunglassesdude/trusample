"""Add methodology_requirements.source_quote."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("methodology_requirements", sa.Column("source_quote", sa.Text()))


def downgrade() -> None:
    op.drop_column("methodology_requirements", "source_quote")
