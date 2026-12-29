"""Remember where the prepared copy of each dataset's rows is, and how large it is.

Adds empty columns, and one background job for each dataset that was read before. Until
its job is done, a dataset says that it is being prepared. Originals are not touched.

Going back only forgets the copies: the code from before reads the originals again. The
files stay in the folder of their project, and are deleted with it.
"""

import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None

_versions = sa.table(
    "dataset_versions",
    sa.column("id", sa.Uuid()),
    sa.column("status", sa.String()),
    sa.column("table_id", sa.Uuid()),
)
_datasets = sa.table(
    "datasets",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("created_by", sa.String()),
)
_jobs = sa.table(
    "jobs",
    sa.column("id", sa.Uuid()),
    sa.column("kind", sa.String()),
    sa.column("payload", sa.JSON()),
    sa.column("user_id", sa.String()),
    sa.column("status", sa.String()),
    sa.column("attempts", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    op.add_column("datasets", sa.Column("rows_key", sa.String(255)))
    op.add_column("datasets", sa.Column("rows_bytes", sa.BigInteger()))
    op.create_index("uq_datasets_rows_key", "datasets", ["rows_key"], unique=True)
    if op.get_context().as_sql:
        return  # there are no rows to read when only the SQL is written
    found = op.get_bind().execute(
        sa.select(_versions.c.id, _datasets.c.project_id, _datasets.c.created_by)
        .join(_datasets, _datasets.c.id == _versions.c.table_id)
        .where(_versions.c.status == "processed")
    )
    now = datetime.now(timezone.utc)
    jobs = [
        {
            "id": uuid.uuid4(),
            "kind": "process_dataset_version",
            "payload": {
                "version_id": str(version_id),
                "project_id": str(project_id),
            },
            "user_id": user_id,
            "status": "queued",
            "attempts": 0,
            "created_at": now,
        }
        for version_id, project_id, user_id in found
    ]
    if jobs:
        op.bulk_insert(_jobs, jobs)


def downgrade() -> None:
    op.drop_index("uq_datasets_rows_key", "datasets")
    op.drop_column("datasets", "rows_bytes")
    op.drop_column("datasets", "rows_key")
