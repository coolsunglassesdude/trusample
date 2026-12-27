"""Create experiments, methodology_versions and methodology_requirements."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "experiments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_experiments_project_id", "experiments", ["project_id"])

    op.create_table(
        "methodology_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "experiment_id", sa.Uuid(), sa.ForeignKey("experiments.id"), nullable=False
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("activated_by", sa.String(255)),
        sa.Column("activated_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint(
            "experiment_id", "version", name="uq_methodology_versions_version"
        ),
    )
    # Partial unique indexes: at most one active and one draft per experiment.
    for status in ("active", "draft"):
        condition = sa.text(f"status = '{status}'")
        op.create_index(
            f"uq_methodology_versions_one_{status}",
            "methodology_versions",
            ["experiment_id"],
            unique=True,
            sqlite_where=condition,
            postgresql_where=condition,
        )

    op.create_table(
        "methodology_requirements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "methodology_version_id",
            sa.Uuid(),
            sa.ForeignKey("methodology_versions.id"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("origin", sa.String(32), nullable=False),
        sa.Column("source_file_id", sa.Uuid(), sa.ForeignKey("project_files.id")),
        sa.Column("source_page", sa.Integer()),
        sa.Column("source_section", sa.String(255)),
        sa.Column("review_status", sa.String(32), nullable=False),
        sa.Column("reviewed_by", sa.String(255)),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_methodology_requirements_methodology_version_id",
        "methodology_requirements",
        ["methodology_version_id"],
    )


def downgrade() -> None:
    op.drop_table("methodology_requirements")
    op.drop_table("methodology_versions")
    op.drop_table("experiments")
