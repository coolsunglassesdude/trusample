"""Create column_mappings."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "column_mappings",
        sa.Column(
            "dataset_id", sa.Uuid(), sa.ForeignKey("datasets.id"), primary_key=True
        ),
        sa.Column(
            "column_position", sa.Integer(), primary_key=True, autoincrement=False
        ),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("variable_name", sa.String(255)),
        sa.Column("unit", sa.String(255)),
        sa.Column("expected_unit", sa.String(255)),
        sa.Column("methodology_version", sa.Integer(), nullable=False),
        sa.Column("confirmed_by", sa.String(255), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("column_mappings")
