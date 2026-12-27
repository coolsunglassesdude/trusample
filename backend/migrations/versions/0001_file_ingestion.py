"""Create projects, project_members and project_files."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "project_members",
        sa.Column(
            "project_id", sa.Uuid(), sa.ForeignKey("projects.id"), primary_key=True
        ),
        sa.Column("user_id", sa.String(255), primary_key=True),
    )
    op.create_table(
        "project_files",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False
        ),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("source_path", sa.String(500)),
        sa.Column("source_file_id", sa.String(255)),
        sa.Column("lineage_key", sa.String(600), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("file_type", sa.String(32), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False, unique=True),
        sa.Column("processing_status", sa.String(32), nullable=False),
        sa.Column("processing_error", sa.String(255)),
        sa.Column("parse_summary", sa.JSON()),
        sa.Column("uploaded_by", sa.String(255), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "project_id", "lineage_key", "version", name="uq_project_files_version"
        ),
    )


def downgrade() -> None:
    op.drop_table("project_files")
    op.drop_table("project_members")
    op.drop_table("projects")
