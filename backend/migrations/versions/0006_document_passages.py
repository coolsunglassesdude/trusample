"""Create document_passages and add project_files.processing_error_code."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("project_files", sa.Column("processing_error_code", sa.String(64)))
    op.create_table(
        "document_passages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "file_id", sa.Uuid(), sa.ForeignKey("project_files.id"), nullable=False
        ),
        sa.Column("file_version", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("page", sa.Integer()),
        sa.Column("line", sa.Integer()),
        sa.Column("section", sa.String(500)),
        sa.Column("text", sa.Text(), nullable=False),
        sa.UniqueConstraint(
            "file_id", "position", name="uq_document_passages_position"
        ),
    )


def downgrade() -> None:
    op.drop_table("document_passages")
    op.drop_column("project_files", "processing_error_code")
