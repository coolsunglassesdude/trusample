"""Numbers that people see, such as the 1 in VR-0001. None is ever used twice."""

import uuid

from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from app.database.models import DatasetRun, Report, RetiredNumber

_Numbered = type[DatasetRun] | type[Report]


def next_number(session: Session, model: _Numbered) -> int:
    """Another request may take it first; the unique constraint then refuses this one."""
    # Read by one statement, so that a deletion is seen completely or not at all.
    row = session.execute(
        select(
            select(func.max(model.number)).scalar_subquery(),
            select(RetiredNumber.highest)
            .where(RetiredNumber.table_name == model.__tablename__)
            .scalar_subquery(),
        )
    ).one()
    return max(number or 0 for number in row) + 1


def retire_numbers(session: Session, project_id: uuid.UUID) -> None:
    """Call this before deleting a project, in the same transaction."""
    for model in (DatasetRun, Report):
        highest = session.scalar(
            select(func.max(model.number)).where(model.project_id == project_id)
        )
        if highest is None:
            continue
        kept = case(
            (RetiredNumber.highest < highest, highest), else_=RetiredNumber.highest
        )
        changed = session.execute(
            update(RetiredNumber)
            .where(RetiredNumber.table_name == model.__tablename__)
            .values(highest=kept)
            .execution_options(synchronize_session=False)
        )
        if not changed.rowcount:
            session.add(RetiredNumber(table_name=model.__tablename__, highest=highest))
            session.flush()
