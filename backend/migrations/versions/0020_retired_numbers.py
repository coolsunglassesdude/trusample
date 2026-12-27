"""Remember the numbers of deleted runs and reports, so that none is used again."""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "retired_numbers",
        sa.Column("table_name", sa.String(64), primary_key=True),
        sa.Column("highest", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    # Waiting "delete_project_files" jobs stay. Older code ignores them, and they still
    # have files to delete after another upgrade.
    op.drop_table("retired_numbers")
