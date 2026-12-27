"""Request and response shapes for datasets."""

import uuid
from collections import defaultdict
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field

from app.api.brain_schemas import SourceFile
from app.api.schemas import UtcDatetime
from app.database.models import ColumnRole
from app.dataset.display import Displayed, displayable, is_shortened
from app.dataset.inspection import MAX_COLUMNS, Inspection
from app.dataset.mapping import Decision, MappingView
from app.dataset.matching import Basis
from app.dataset.preparation import ChangeCode, PreparedKind, Problem, WorkingCopy
from app.dataset.service import DatasetView, Preview
from app.project_brain.requirements import Label


class DatasetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experiment_id: uuid.UUID
    file_id: uuid.UUID
    # Needed only when a workbook has several sheets.
    sheet_name: Annotated[str, Field(min_length=1, max_length=255)] | None = None
    header_row: int = Field(default=1, ge=1, le=1000)
    replaces_dataset_id: uuid.UUID | None = None


class DatasetSummary(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    experiment_id: uuid.UUID
    file: SourceFile
    sheet_name: str | None
    header_row: int
    replaces_dataset_id: uuid.UUID | None
    row_count: int
    column_count: int
    finding_count: int
    created_by: str
    created_at: UtcDatetime

    @classmethod
    def from_view(cls, view: DatasetView) -> Self:
        dataset = view.dataset
        inspection = Inspection.model_validate(dataset.inspection)
        extra = {"inspection": inspection} if "inspection" in cls.model_fields else {}
        return cls(
            id=dataset.id,
            project_id=dataset.project_id,
            experiment_id=dataset.experiment_id,
            file=SourceFile.from_file(view.file, view.latest_file_version),
            sheet_name=dataset.sheet_name,
            header_row=dataset.header_row,
            replaces_dataset_id=dataset.replaces_dataset_id,
            row_count=inspection.row_count,
            column_count=len(inspection.columns),
            finding_count=len(inspection.findings),
            created_by=dataset.created_by,
            created_at=dataset.created_at,
            **extra,
        )


class DatasetRecord(DatasetSummary):
    inspection: Inspection


class DatasetList(BaseModel):
    datasets: list[DatasetSummary]
    total: int


class PreviewRow(BaseModel):
    row_number: int  # as in the original file
    values: list[Displayed]


class DatasetPreview(BaseModel):
    columns: list[str | None]
    rows: list[PreviewRow]
    has_shortened_text: bool

    @classmethod
    def from_preview(cls, preview: Preview) -> Self:
        return cls(
            columns=preview.columns,
            rows=[PreviewRow(row_number=n, values=v) for n, v in preview.rows],
            has_shortened_text=preview.has_shortened_text,
        )


class ColumnDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position: int = Field(ge=1, le=MAX_COLUMNS)
    role: ColumnRole
    variable: Label | None = None
    unit: Label | None = None

    def to_decision(self) -> Decision:
        return Decision(self.position, self.role, self.variable, self.unit)


class MappingUpdate(BaseModel):
    """All confirmed columns. Columns left out become undecided again."""

    model_config = ConfigDict(extra="forbid")

    # From GET, so that a change of methodology in between is noticed.
    methodology_version: int = Field(ge=1)
    columns: list[ColumnDecision] = Field(max_length=MAX_COLUMNS)


class _Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class VariableRecord(_Response):
    name: str
    unit: str | None
    required: bool


class ConfirmedColumn(BaseModel):
    role: ColumnRole
    variable: str | None
    unit: str | None
    methodology_version: int
    confirmed_by: str
    confirmed_at: UtcDatetime
    # True if the methodology has changed so that this no longer fits.
    needs_confirmation: bool


class SuggestionRecord(_Response):
    role: ColumnRole
    variable: str | None
    unit: str | None
    basis: Basis
    uncertain: bool


class ColumnRecord(BaseModel):
    position: int
    name: str | None
    confirmed: ConfirmedColumn | None
    suggestion: SuggestionRecord | None  # only for undecided columns


class IssueRecord(_Response):
    code: str
    message: str
    column_position: int | None
    variable: str | None


class MappingRecord(BaseModel):
    dataset_id: uuid.UUID
    methodology_version: int | None
    variables: list[VariableRecord]
    columns: list[ColumnRecord]
    issues: list[IssueRecord]

    @classmethod
    def from_view(cls, view: MappingView) -> Self:
        columns = []
        for column in view.columns:
            confirmed = None
            if mapping := column.mapping:
                confirmed = ConfirmedColumn(
                    role=mapping.role,
                    variable=mapping.variable_name,
                    unit=mapping.unit,
                    methodology_version=mapping.methodology_version,
                    confirmed_by=mapping.confirmed_by,
                    confirmed_at=mapping.confirmed_at,
                    needs_confirmation=column.needs_confirmation,
                )
            columns.append(
                ColumnRecord(
                    position=column.profile.position,
                    name=column.profile.name,
                    confirmed=confirmed,
                    suggestion=(
                        SuggestionRecord.model_validate(column.suggestion)
                        if column.suggestion
                        else None
                    ),
                )
            )
        return cls(
            dataset_id=view.dataset_id,
            methodology_version=view.methodology_version,
            variables=[VariableRecord.model_validate(v) for v in view.variables],
            columns=columns,
            issues=[IssueRecord.model_validate(issue) for issue in view.issues],
        )


_CHANGE_MESSAGES = {
    ChangeCode.BLANK_ROWS_SKIPPED: "Blank rows between rows of data were skipped.",
    ChangeCode.SHORT_ROWS_FILLED: "Rows shorter than the table were filled with blanks.",
    ChangeCode.COLUMN_LEFT_OUT: "The column was left out because it is ignored.",
    ChangeCode.BLANK_TO_MISSING: "Empty text was read as a missing value.",
    ChangeCode.TEXT_TO_NUMBER: "Text was read as a number.",
    ChangeCode.TEXT_TO_DATE: "Text was read as a date.",
    ChangeCode.DATE_ORDER_APPLIED: (
        "Dates that could be read two ways follow the order of the clear ones."
    ),
    ChangeCode.SHORT_YEAR_EXPANDED: (
        "Two-digit years were read as 1969 to 2068."
    ),
}
_PROBLEM_MESSAGES = {
    Problem.NOT_A_NUMBER: "The value is not a number.",
    Problem.COMMA_NUMBER: "The comma could mark decimals or thousands.",
    Problem.NOT_A_DATE: "The value is not a valid date.",
    Problem.AMBIGUOUS_DATE: "The date could be day/month or month/day.",
    Problem.MIXED_TIME_ZONES: "Only some of the times state a time zone.",
    Problem.FORMULA_WITHOUT_RESULT: "The Excel formula has no saved result.",
}
_ROWS_SHOWN = 10


class RowGroup(BaseModel):
    message: str
    column_position: int | None
    row_count: int
    first_rows: list[int]  # at most 10, numbered as in the original


class ChangeRecord(RowGroup):
    code: ChangeCode


class ProblemRecord(RowGroup):
    code: Problem


class PreparedColumnRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    name: str | None
    role: ColumnRole | None
    variable: str | None
    unit: str | None
    kind: PreparedKind


class PreparedRow(BaseModel):
    row_number: int
    originals: list[Displayed]  # in the order of ``columns``
    values: list[Displayed]


class WorkingCopyRecord(BaseModel):
    dataset_id: uuid.UUID
    row_count: int
    columns: list[PreparedColumnRecord]
    changes: list[ChangeRecord]
    problems: list[ProblemRecord]  # values that were not converted
    rows: list[PreparedRow]
    has_shortened_text: bool

    @classmethod
    def from_working_copy(cls, copy: WorkingCopy, *, rows: int) -> Self:
        problems = []
        for column in copy.columns:
            grouped = defaultdict(list)
            for index in sorted(column.problems):
                grouped[column.problems[index]].append(copy.row_numbers[index])
            problems += [
                ProblemRecord(
                    code=code,
                    message=_PROBLEM_MESSAGES[code],
                    column_position=column.position,
                    row_count=len(affected),
                    first_rows=affected[:_ROWS_SHOWN],
                )
                for code, affected in grouped.items()
            ]
        shown = range(min(rows, len(copy.row_numbers)))
        return cls(
            dataset_id=copy.dataset_id,
            row_count=len(copy.row_numbers),
            columns=[PreparedColumnRecord.model_validate(c) for c in copy.columns],
            changes=[
                ChangeRecord(
                    code=change.code,
                    message=_CHANGE_MESSAGES[change.code],
                    column_position=change.column_position,
                    row_count=len(change.rows),
                    first_rows=change.rows[:_ROWS_SHOWN],
                )
                for change in copy.changes
            ],
            problems=problems,
            rows=[
                PreparedRow(
                    row_number=copy.row_numbers[i],
                    originals=[displayable(c.originals[i]) for c in copy.columns],
                    values=[displayable(c.values[i]) for c in copy.columns],
                )
                for i in shown
            ],
            has_shortened_text=any(
                is_shortened(c.originals[i]) for c in copy.columns for i in shown
            ),
        )
