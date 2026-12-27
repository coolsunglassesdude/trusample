"""Create named_datasets and dataset_versions, and fill them from the existing datasets."""

import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import PurePath

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

_JOB_KIND = "process_dataset_version"


def upgrade() -> None:
    named_datasets = op.create_table(
        "named_datasets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False
        ),
        sa.Column(
            "experiment_id", sa.Uuid(), sa.ForeignKey("experiments.id"), nullable=False
        ),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("name_key", sa.String(300), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "name_key", name="uq_named_datasets_name"),
    )
    dataset_versions = op.create_table(
        "dataset_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "dataset_id", sa.Uuid(), sa.ForeignKey("named_datasets.id"), nullable=False
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "file_id", sa.Uuid(), sa.ForeignKey("project_files.id"), nullable=False
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("failure_reason", sa.Text()),
        sa.Column("table_id", sa.Uuid(), sa.ForeignKey("datasets.id"), unique=True),
        sa.Column("profile", sa.JSON()),
        sa.UniqueConstraint("dataset_id", "version", name="uq_dataset_versions_version"),
    )
    if op.get_context().as_sql:
        return  # there are no rows to read when only the SQL is written
    names, versions = _from_existing_datasets(op.get_bind())
    if versions:
        op.bulk_insert(named_datasets, names)
        op.bulk_insert(dataset_versions, versions)
        now = datetime.now(timezone.utc)
        op.bulk_insert(
            _JOBS,
            [
                {
                    "id": uuid.uuid4(),
                    "kind": _JOB_KIND,
                    "payload": {"version_id": str(version["id"])},
                    "status": "queued",
                    "attempts": 0,
                    "created_at": now,
                }
                for version in versions
            ],
        )


def downgrade() -> None:
    op.execute(_JOBS.delete().where(_JOBS.c.kind == _JOB_KIND))
    op.drop_table("dataset_versions")
    op.drop_table("named_datasets")


def _from_existing_datasets(connection) -> tuple[list[dict], list[dict]]:
    """A dataset that replaces another is its next version. Files are not read here.

    Each dataset keeps the ID of its first record, which /api/v1 already showed.
    """
    rows = connection.execute(
        sa.select(_DATASETS, _FILES.c.original_filename)
        .join(_FILES, _FILES.c.id == _DATASETS.c.file_id)
        .order_by(_DATASETS.c.created_at, _DATASETS.c.id)
    ).all()
    names: list[dict] = []
    versions: list[dict] = []
    dataset_of: dict[uuid.UUID, uuid.UUID] = {}
    counts: Counter[uuid.UUID] = Counter()
    taken: set[tuple[uuid.UUID, str]] = set()
    for row in rows:
        dataset_id = dataset_of.get(row.replaces_dataset_id)
        if dataset_id is None:
            dataset_id = row.id
            base = name = PurePath(row.original_filename).stem
            number = 1
            while (row.project_id, name.lower()) in taken:
                number += 1
                name = f"{base} ({number})"
            taken.add((row.project_id, name.lower()))
            names.append(
                {
                    "id": dataset_id,
                    "project_id": row.project_id,
                    "experiment_id": row.experiment_id,
                    "name": name,
                    "name_key": name.lower(),
                    "description": "",
                    "created_by": row.created_by,
                    "created_at": row.created_at,
                }
            )
        dataset_of[row.id] = dataset_id
        counts[dataset_id] += 1
        versions.append(
            {
                "id": uuid.uuid4(),
                "dataset_id": dataset_id,
                "version": counts[dataset_id],
                "file_id": row.file_id,
                "status": "processing",
                "table_id": row.id,
            }
        )
    return names, versions


# Only the columns that are needed, as they are at this revision.
_DATASETS = sa.table(
    "datasets",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("experiment_id", sa.Uuid()),
    sa.column("file_id", sa.Uuid()),
    sa.column("replaces_dataset_id", sa.Uuid()),
    sa.column("created_by", sa.String()),
    sa.column("created_at", sa.DateTime(timezone=True)),
)
_FILES = sa.table(
    "project_files",
    sa.column("id", sa.Uuid()),
    sa.column("original_filename", sa.String()),
)
_JOBS = sa.table(
    "jobs",
    sa.column("id", sa.Uuid()),
    sa.column("kind", sa.String()),
    sa.column("payload", sa.JSON()),
    sa.column("status", sa.String()),
    sa.column("attempts", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
)
