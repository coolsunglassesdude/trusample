"""Database models."""

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class SourceType(str, enum.Enum):
    LOCAL_UPLOAD = "local_upload"
    LOCAL_FOLDER = "local_folder"
    GOOGLE_DRIVE = "google_drive"
    ONEDRIVE = "onedrive"


class ProcessingStatus(str, enum.Enum):
    UPLOADED = "uploaded"  # original stored and recorded
    PENDING = "pending"  # waiting: no parser is registered for this type yet
    PROCESSING = "processing"
    COMPLETED = "completed"  # the file could be read; NOT a data-quality verdict
    FAILED = "failed"  # original kept, but it could not be read


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _string_enum(enum_class: type[enum.Enum]) -> Enum:
    # Stored as plain strings, so adding a value needs no database type change.
    return Enum(
        enum_class,
        native_enum=False,
        length=32,
        values_callable=lambda members: [m.value for m in members],
    )


class ResearchCategory(str, enum.Enum):
    AGRICULTURE = "Agriculture"
    BIOLOGY = "Biology"
    CHEMISTRY = "Chemistry"
    ENVIRONMENTAL_SCIENCE = "Environmental Science"
    MATERIALS_SCIENCE = "Materials Science"
    MEDICINE_AND_HEALTH = "Medicine & Health"
    PHYSICS = "Physics"
    PSYCHOLOGY = "Psychology"
    OTHER = "Other"


class ProjectStatus(str, enum.Enum):
    """Only informs. It never locks a project or hides its data."""

    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    category: Mapped[ResearchCategory] = mapped_column(
        _string_enum(ResearchCategory),
        default=ResearchCategory.OTHER,
        server_default=ResearchCategory.OTHER.value,
    )
    status: Mapped[ProjectStatus] = mapped_column(
        _string_enum(ProjectStatus),
        default=ProjectStatus.ACTIVE,
        server_default=ProjectStatus.ACTIVE.value,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    # When it was last edited, or given an experiment. None if never.
    changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def updated_at(self) -> datetime:
        return self.changed_at or self.created_at


class ProjectMember(Base):
    """Grants a user access to a project.

    ``user_id`` is the opaque ID supplied by whichever auth provider is chosen.
    """

    __tablename__ = "project_members"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(String(255), primary_key=True)


class ProjectFile(Base):
    """The standard record for one exact, immutable version of an original file."""

    __tablename__ = "project_files"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "lineage_key", "version", name="uq_project_files_version"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"))
    original_filename: Mapped[str] = mapped_column(String(255))

    source_type: Mapped[SourceType] = mapped_column(_string_enum(SourceType))
    # Path inside the selected folder, for folder uploads.
    source_path: Mapped[str | None] = mapped_column(String(500))
    # The provider's own file ID, for Google Drive and OneDrive.
    source_file_id: Mapped[str | None] = mapped_column(String(255))

    # Files sharing a lineage key within a project are versions of one another.
    lineage_key: Mapped[str] = mapped_column(String(600))
    version: Mapped[int]

    file_type: Mapped[str] = mapped_column(String(32))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)

    processing_status: Mapped[ProcessingStatus] = mapped_column(
        _string_enum(ProcessingStatus), default=ProcessingStatus.UPLOADED
    )
    processing_error: Mapped[str | None] = mapped_column(String(255))
    processing_error_code: Mapped[str | None] = mapped_column(String(64))
    parse_summary: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))

    uploaded_by: Mapped[str] = mapped_column(String(255))
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class DocumentPassage(Base):
    """Part of a document's extracted text, and where it was found.

    Derived from the original, so it can be deleted and rebuilt at any time.
    """

    __tablename__ = "document_passages"
    __table_args__ = (
        UniqueConstraint(
            "file_id", "position", name="uq_document_passages_position"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project_files.id"))
    file_version: Mapped[int]
    position: Mapped[int]  # order in the document, from 1
    # Counted from the start of the PDF; may differ from the printed page number.
    page: Mapped[int | None]
    line: Mapped[int | None]  # first line, for plain text files
    section: Mapped[str | None] = mapped_column(String(500))  # nearest heading
    text: Mapped[str] = mapped_column(Text)


class Experiment(Base):
    __tablename__ = "experiments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class MethodologyStatus(str, enum.Enum):
    DRAFT = "draft"  # the only editable state
    ACTIVE = "active"  # what validation should use
    ARCHIVED = "archived"  # replaced, kept so old reports stay reproducible


class RequirementKind(str, enum.Enum):
    SAMPLE_SIZE = "sample_size"
    VARIABLE = "variable"
    MEASUREMENT_INTERVAL = "measurement_interval"
    DURATION = "duration"
    GROUP = "group"
    EXPECTED_RANGE = "expected_range"


class RequirementOrigin(str, enum.Enum):
    MANUAL = "manual"  # entered by a researcher
    EXTRACTED = "extracted"  # proposed by software from a document


class ReviewStatus(str, enum.Enum):
    SUGGESTED = "suggested"
    VERIFIED = "verified"
    REJECTED = "rejected"


def _one_per_experiment(status: MethodologyStatus) -> Index:
    condition = text(f"status = '{status.value}'")
    return Index(
        f"uq_methodology_versions_one_{status.value}",
        "experiment_id",
        unique=True,
        sqlite_where=condition,
        postgresql_where=condition,
    )


class MethodologyVersion(Base):
    __tablename__ = "methodology_versions"
    __table_args__ = (
        UniqueConstraint(
            "experiment_id", "version", name="uq_methodology_versions_version"
        ),
        _one_per_experiment(MethodologyStatus.ACTIVE),
        _one_per_experiment(MethodologyStatus.DRAFT),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    experiment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("experiments.id"))
    version: Mapped[int]
    status: Mapped[MethodologyStatus] = mapped_column(
        _string_enum(MethodologyStatus), default=MethodologyStatus.DRAFT
    )
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    activated_by: Mapped[str | None] = mapped_column(String(255))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MethodologyRequirement(Base):
    """One testable requirement. ``value`` is checked by ``project_brain``."""

    __tablename__ = "methodology_requirements"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    methodology_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("methodology_versions.id"), index=True
    )
    kind: Mapped[RequirementKind] = mapped_column(_string_enum(RequirementKind))
    value: Mapped[dict] = mapped_column(JSON)

    origin: Mapped[RequirementOrigin] = mapped_column(_string_enum(RequirementOrigin))
    # Each ProjectFile row is one exact file version, so this never drifts.
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project_files.id")
    )
    source_page: Mapped[int | None]
    source_section: Mapped[str | None] = mapped_column(String(255))
    # The sentence a suggestion was found in. Set by the server only.
    source_quote: Mapped[str | None] = mapped_column(Text)

    review_status: Mapped[ReviewStatus] = mapped_column(_string_enum(ReviewStatus))
    reviewed_by: Mapped[str | None] = mapped_column(String(255))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class ResearchKind(str, enum.Enum):
    NOTE = "note"
    BACKGROUND = "background"
    DOCUMENT = "document"
    RESEARCH_DATA = "research_data"


class ResearchItem(Base):
    """Context for interpreting results. Never a source of validation rules.

    Holds either written text or a reference to one exact uploaded file version.
    """

    __tablename__ = "research_items"
    __table_args__ = (
        CheckConstraint(
            "(content IS NULL) <> (file_id IS NULL)",
            name="ck_research_items_text_or_file",
        ),
        CheckConstraint(
            "(file_id IS NULL) = (file_version IS NULL)",
            name="ck_research_items_file_version",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id"), index=True
    )
    experiment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("experiments.id")
    )
    kind: Mapped[ResearchKind] = mapped_column(_string_enum(ResearchKind))
    title: Mapped[str] = mapped_column(String(255))
    content: Mapped[str | None] = mapped_column(Text)
    # The ID alone identifies the exact version; the number is kept for tracing.
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("project_files.id"))
    file_version: Mapped[int | None]
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DocumentCategory(str, enum.Enum):
    METHODOLOGY = "methodology"
    RESEARCH_CONTEXT = "research_context"  # never a source of validation rules


class DocumentStatus(str, enum.Enum):
    PROCESSING = "processing"
    PROCESSED = "processed"
    NEEDS_REVIEW = "needs_review"  # methodology that is not verified yet
    FAILED = "failed"


class Document(Base):
    """One uploaded version of a document, about one experiment or the whole project.

    The name, version, size and time are those of its file.
    """

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id"), index=True
    )
    experiment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("experiments.id")
    )
    file_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project_files.id"), unique=True
    )
    category: Mapped[DocumentCategory] = mapped_column(_string_enum(DocumentCategory))
    status: Mapped[DocumentStatus] = mapped_column(
        _string_enum(DocumentStatus), default=DocumentStatus.PROCESSING
    )
    failure_reason: Mapped[str | None] = mapped_column(Text)
    # Methodology only. Once verified, nothing about the document can change.
    verified_by: Mapped[str | None] = mapped_column(String(255))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def verified(self) -> bool | None:
        """None for research context, which is never verified."""
        is_methodology = self.category is DocumentCategory.METHODOLOGY
        return self.verified_at is not None if is_methodology else None


class RequirementType(str, enum.Enum):
    """The kinds of requirement a document can state, as the frontend names them."""

    SAMPLE_SIZE = "sample_size"
    REQUIRED_VARIABLES = "required_variables"
    GROUPS_CONDITIONS = "groups_conditions"
    MEASUREMENT_FREQUENCY = "measurement_frequency"
    EXPERIMENT_DURATION = "experiment_duration"
    MEASUREMENT_UNITS = "measurement_units"
    EXPECTED_RANGES = "expected_ranges"


class RequirementDecision(str, enum.Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class DocumentRequirement(Base):
    """A requirement in words. Only a confirmed one may become a validation rule."""

    __tablename__ = "document_requirements"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "position", name="uq_document_requirements_position"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"))
    position: Mapped[int]
    kind: Mapped[RequirementType] = mapped_column(_string_enum(RequirementType))
    statement: Mapped[str] = mapped_column(Text)
    # What ``app/documents/statements.py`` understood. None if it can't be checked
    # automatically: that must be reported, and never counts as met.
    interpretation: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    # Where a suggestion was found. None if a researcher wrote it.
    source: Mapped[str | None] = mapped_column(Text)
    decision: Mapped[RequirementDecision] = mapped_column(
        _string_enum(RequirementDecision)
    )
    decided_by: Mapped[str | None] = mapped_column(String(255))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class NamedDataset(Base):
    """A dataset as researchers know it. Its data is in its versions."""

    __tablename__ = "named_datasets"
    __table_args__ = (
        UniqueConstraint("project_id", "name_key", name="uq_named_datasets_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"))
    experiment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("experiments.id"))
    name: Mapped[str] = mapped_column(String(300))
    name_key: Mapped[str] = mapped_column(String(300))  # the name in lower case
    description: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class DatasetStatus(str, enum.Enum):
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"


class DatasetVersion(Base):
    """One upload of a named dataset. An upload never replaces an earlier one."""

    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "version", name="uq_dataset_versions_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("named_datasets.id"))
    version: Mapped[int]
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project_files.id"))
    status: Mapped[DatasetStatus] = mapped_column(
        _string_enum(DatasetStatus), default=DatasetStatus.PROCESSING
    )
    # Also set if a dataset was read, but its rows could not be prepared again.
    failure_reason: Mapped[str | None] = mapped_column(Text)
    # The table that was found. Mappings and validation runs refer to that record.
    table_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("datasets.id"), unique=True
    )
    # Column names and counts only; never the data itself. See ``app/dataset/profile.py``.
    profile: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class DatasetMapping(Base):
    """What a researcher decided about one column, for one methodology document."""

    __tablename__ = "dataset_mappings"
    __table_args__ = (
        UniqueConstraint(
            "version_id", "document_id", "variable", name="uq_dataset_mappings_variable"
        ),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_versions.id"), primary_key=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id"), primary_key=True, index=True
    )
    # Counted from 1, as in the version's profile, which never changes.
    column_position: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    # None if the researcher decided that the column holds none of the variables.
    variable: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[str] = mapped_column(String(255))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PreparationEntry(Base):
    """Something a researcher did to prepare a dataset version. Never changed."""

    __tablename__ = "preparation_entries"
    __table_args__ = (
        UniqueConstraint(
            "version_id", "position", name="uq_preparation_entries_position"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_versions.id"))
    position: Mapped[int]
    description: Mapped[str] = mapped_column(Text)
    user_id: Mapped[str] = mapped_column(String(255))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ResearchSet(Base):
    """Passages found for a dataset version. Background only, never a rule."""

    __tablename__ = "research_sets"

    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_versions.id"), primary_key=True
    )
    prepared_by: Mapped[str] = mapped_column(String(255))
    prepared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ResearchPassage(Base):
    """A copy, because a document's own passages change when it is read again."""

    __tablename__ = "research_passages"
    __table_args__ = (
        UniqueConstraint("version_id", "position", name="uq_research_passages_position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("research_sets.version_id"))
    position: Mapped[int]  # the most relevant first
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id"), index=True
    )
    source: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    matched_terms: Mapped[list] = mapped_column(JSON)
    relevance: Mapped[float] = mapped_column(Float)  # from 0 to 1


class Dataset(Base):
    """One table in one exact file version, registered for one experiment.

    Revised data becomes a new record, so earlier results stay traceable. Each belongs
    to one ``DatasetVersion``.
    """

    __tablename__ = "datasets"
    __table_args__ = (Index("uq_datasets_rows_key", "rows_key", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id"), index=True
    )
    experiment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("experiments.id"))
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project_files.id"))
    file_version: Mapped[int]
    sheet_name: Mapped[str | None] = mapped_column(String(255))  # Excel only
    header_row: Mapped[int]
    replaces_dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("datasets.id")
    )
    # Structure and counts only; never the data itself.
    inspection: Mapped[dict] = mapped_column(JSON)
    # The prepared copy of the rows, see ``app/dataset/rows.py``. None until it is made.
    rows_key: Mapped[str | None] = mapped_column(String(255))
    rows_bytes: Mapped[int | None] = mapped_column(BigInteger)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class ColumnRole(str, enum.Enum):
    VARIABLE = "variable"  # a measured variable from the methodology
    SAMPLE_ID = "sample_id"
    GROUP = "group"
    TIMESTAMP = "timestamp"
    IGNORED = "ignored"


class ColumnMapping(Base):
    """A researcher's confirmed decision about one dataset column."""

    __tablename__ = "column_mappings"

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id"), primary_key=True
    )
    column_position: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    role: Mapped[ColumnRole] = mapped_column(_string_enum(ColumnRole))
    # Linked by name, because requirement IDs change with every new draft.
    variable_name: Mapped[str | None] = mapped_column(String(255))
    unit: Mapped[str | None] = mapped_column(String(255))
    # The methodology's unit when this was confirmed, to notice later changes.
    expected_unit: Mapped[str | None] = mapped_column(String(255))
    methodology_version: Mapped[int]
    confirmed_by: Mapped[str] = mapped_column(String(255))
    confirmed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class RunTrigger(str, enum.Enum):
    AUTOMATIC = "automatic"  # started when the dataset was registered
    MANUAL = "manual"


class RunStatus(str, enum.Enum):
    QUEUED = "queued"  # not used by the first endpoints
    RUNNING = "running"
    COMPLETED = "completed"  # every check that could run did; NOT "no problems"
    FAILED = "failed"


class ValidationRun(Base):
    """One execution of the checks. Never changed once finished."""

    __tablename__ = "validation_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"))
    # A dataset is one exact file version, so this never drifts.
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id"), index=True)
    trigger: Mapped[RunTrigger] = mapped_column(_string_enum(RunTrigger))
    status: Mapped[RunStatus] = mapped_column(_string_enum(RunStatus))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(255))

    # What the run was based on, so its report stays understandable.
    rule_set_version: Mapped[int]
    methodology_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("methodology_versions.id")
    )
    column_mapping: Mapped[list | None] = mapped_column(JSON(none_as_null=True))
    checks: Mapped[list | None] = mapped_column(JSON(none_as_null=True))

    error_count: Mapped[int] = mapped_column(default=0)
    warning_count: Mapped[int] = mapped_column(default=0)
    information_count: Mapped[int] = mapped_column(default=0)

    started_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Severity(str, enum.Enum):
    ERROR = "error"  # breaks a clear rule
    WARNING = "warning"  # needs the researcher's review
    INFORMATION = "information"
    # Only in ``RunFinding``: the rules can't tell whether something is wrong.
    NEEDS_REVIEW = "needs_review"


class SourceEngine(str, enum.Enum):
    GENERAL = "general"
    METHODOLOGY = "methodology"


class ValidationIssue(Base):
    """One finding of a run, with the evidence for it."""

    __tablename__ = "validation_issues"
    __table_args__ = (
        UniqueConstraint("run_id", "position", name="uq_validation_issues_position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("validation_runs.id"))
    position: Mapped[int]  # order in the report, most severe first
    issue_type: Mapped[str] = mapped_column(String(64))
    severity: Mapped[Severity] = mapped_column(_string_enum(Severity))
    source_engine: Mapped[SourceEngine] = mapped_column(_string_enum(SourceEngine))
    check_name: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text)
    detection_method: Mapped[str] = mapped_column(Text)
    rule: Mapped[str] = mapped_column(Text)
    # Both null when the finding concerns the whole table.
    column_position: Mapped[int | None]
    column_name: Mapped[str | None] = mapped_column(String(255))
    row_count: Mapped[int]
    rows: Mapped[list] = mapped_column(JSON)  # all of them, as in the original
    examples: Mapped[list] = mapped_column(JSON)  # the first values, as written
    evidence: Mapped[dict] = mapped_column(JSON)
    # Requirements of an active or archived version can no longer change.
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("methodology_requirements.id")
    )


class ExplanationStatus(str, enum.Enum):
    PENDING = "pending"  # Claude has been asked
    COMPLETED = "completed"
    FAILED = "failed"  # can be tried again


class IssueExplanation(Base):
    """What Claude wrote about one issue. Never part of the validation result."""

    __tablename__ = "issue_explanations"
    __table_args__ = (
        UniqueConstraint("issue_id", name="uq_issue_explanations_issue"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("validation_runs.id"), index=True
    )
    issue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("validation_issues.id"))
    status: Mapped[ExplanationStatus] = mapped_column(_string_enum(ExplanationStatus))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(255))
    content: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    # Copied, so they stay readable if a research item is later changed or deleted.
    sources: Mapped[list | None] = mapped_column(JSON(none_as_null=True))
    model: Mapped[str | None] = mapped_column(String(255))
    prompt_version: Mapped[int]
    requested_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ValidationType(str, enum.Enum):
    BOTH = "both"
    GENERAL = "general"
    METHODOLOGY = "methodology"


def run_code(number: int) -> str:
    """How researchers see a run, such as VR-0007."""
    return f"VR-{number:04d}"


class DatasetRun(Base):
    """One validation of a dataset version. Never changed once finished.

    ``ValidationRun`` is the same for the first endpoints, whose methodologies and column
    mappings are other records.
    """

    __tablename__ = "dataset_runs"
    __table_args__ = (UniqueConstraint("number", name="uq_dataset_runs_number"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    number: Mapped[int]  # see ``run_code``
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_versions.id"), index=True
    )
    # None if only the data itself was checked. Verified documents never change.
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id"), index=True
    )
    type: Mapped[ValidationType] = mapped_column(_string_enum(ValidationType))
    status: Mapped[RunStatus] = mapped_column(
        _string_enum(RunStatus), default=RunStatus.QUEUED
    )
    failure_reason: Mapped[str | None] = mapped_column(Text)
    # The chosen checks in order, each with its status and the number of findings.
    checks: Mapped[list] = mapped_column(JSON)
    # The confirmed columns as they were at the start, because they can change later.
    mappings: Mapped[list] = mapped_column(JSON)
    rule_set_version: Mapped[int]

    error_count: Mapped[int] = mapped_column(default=0)
    warning_count: Mapped[int] = mapped_column(default=0)
    information_count: Mapped[int] = mapped_column(default=0)
    needs_review_count: Mapped[int] = mapped_column(default=0)

    started_by: Mapped[str] = mapped_column(String(255))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RunFinding(Base):
    """What a check found, with the evidence for it. Never changed."""

    __tablename__ = "run_findings"
    __table_args__ = (
        UniqueConstraint("run_id", "position", name="uq_run_findings_position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_runs.id"))
    position: Mapped[int]
    check_name: Mapped[str] = mapped_column(String(64))
    severity: Mapped[Severity] = mapped_column(_string_enum(Severity))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    rule: Mapped[str] = mapped_column(Text)
    column_name: Mapped[str | None] = mapped_column(Text)
    rows: Mapped[list] = mapped_column(JSON)  # all of them, numbered as in the file
    evidence: Mapped[list] = mapped_column(JSON)  # pairs of a label and a value
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_requirements.id"), index=True
    )


class FindingReviewStatus(str, enum.Enum):
    NOT_REVIEWED = "not_reviewed"
    REVIEWED = "reviewed"
    ACTION_REQUIRED = "action_required"
    NOT_APPLICABLE = "not_applicable"


class FindingReview(Base):
    """What the researcher thinks of a finding. Apart from it, so it can't alter it."""

    __tablename__ = "finding_reviews"

    finding_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("run_findings.id"), primary_key=True
    )
    status: Mapped[FindingReviewStatus] = mapped_column(_string_enum(FindingReviewStatus))
    reviewed_by: Mapped[str] = mapped_column(String(255))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ExplanationRequest(Base):
    """The latest time that Claude was asked about a finding."""

    __tablename__ = "explanation_requests"

    # One per finding, so that nobody pays twice for simultaneous requests.
    finding_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("run_findings.id"), primary_key=True
    )
    # The findings requested together. It is replaced right before a finding is sent to
    # Claude, so that it is never sent again. See ``app/explanation/findings.py``.
    batch_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    status: Mapped[ExplanationStatus] = mapped_column(_string_enum(ExplanationStatus))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[str] = mapped_column(String(255))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FeedbackRating(str, enum.Enum):
    HELPFUL = "helpful"
    INSUFFICIENT = "insufficient"
    INVESTIGATE = "investigate"


class FindingExplanation(Base):
    """One version of what Claude wrote about a finding. Only its feedback can change.

    ``IssueExplanation`` is the same for the first endpoints.
    """

    __tablename__ = "finding_explanations"
    __table_args__ = (
        UniqueConstraint("finding_id", "version", name="uq_finding_explanations_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    finding_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("run_findings.id"))
    version: Mapped[int]
    content: Mapped[dict] = mapped_column(JSON)
    # Copies, because a Research Set can be prepared again.
    passages: Mapped[list] = mapped_column(JSON)
    model: Mapped[str] = mapped_column(String(255))
    prompt_version: Mapped[int]
    requested_by: Mapped[str] = mapped_column(String(255))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    feedback_rating: Mapped[FeedbackRating | None] = mapped_column(
        _string_enum(FeedbackRating)
    )
    feedback_note: Mapped[str | None] = mapped_column(Text)
    feedback_by: Mapped[str | None] = mapped_column(String(255))
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Account(Base):
    """Someone whose email address is confirmed. ``str(id)`` is their user ID."""

    __tablename__ = "accounts"
    __table_args__ = (UniqueConstraint("email", name="uq_accounts_email"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254))  # in lower case
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    last_sign_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Which terms were accepted at sign-up. None for accounts from before there were any.
    terms_version: Mapped[int | None]
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AiConsent(Base):
    """Someone agreed to AI explanations. Kept when it ends, as long as the account."""

    __tablename__ = "ai_consents"
    __table_args__ = (
        Index("ix_ai_consents_user_id", "user_id"),
        Index(
            "uq_ai_consents_current",
            "user_id",
            unique=True,
            sqlite_where=text("ended_at IS NULL"),
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[str] = mapped_column(String(255))
    version: Mapped[int]  # of the text that was agreed to
    given_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # When it was withdrawn, or replaced by consent to a newer text.
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccountEmailKind(str, enum.Enum):
    CONFIRM = "confirm"
    RESET = "reset"
    ALREADY_REGISTERED = "already_registered"


class AccountEmail(Base):
    """An email that was asked for, and its link. Deleted once the link is used."""

    __tablename__ = "account_emails"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_account_emails_token"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[AccountEmailKind] = mapped_column(_string_enum(AccountEmailKind))
    email: Mapped[str] = mapped_column(String(254), index=True)
    # The account that a confirmation will create. None until a repeated one is sent.
    name: Mapped[str | None] = mapped_column(String(120))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    terms_version: Mapped[int | None]
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # None until it is sent.
    token_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccountSession(Base):
    """One browser that is signed in."""

    __tablename__ = "account_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AccountDevice(Base):
    """A browser that an account signed in with. It proves nothing on its own, but keeps
    strangers' failed attempts from counting against it."""

    __tablename__ = "account_devices"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AccountAttempt(Base):
    """A sign-in or a requested email. ``app/accounts/limits.py`` counts them."""

    __tablename__ = "account_attempts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class ReportType(str, enum.Enum):
    VALIDATION = "validation"
    EXPLANATIONS = "explanations"
    COMBINED = "combined"


class ReportStatus(str, enum.Enum):
    GENERATING = "generating"
    READY = "ready"
    FAILED = "failed"


def report_code(number: int) -> str:
    """How researchers see a report, such as RP-0007."""
    return f"RP-{number:04d}"


class Report(Base):
    """What a run and its reviews looked like at one moment. Kept for ever."""

    __tablename__ = "reports"
    __table_args__ = (
        UniqueConstraint("number", name="uq_reports_number"),
        UniqueConstraint("run_id", "type", "version", name="uq_reports_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    number: Mapped[int]  # counts all reports; see ``report_code``
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_runs.id"))
    type: Mapped[ReportType] = mapped_column(_string_enum(ReportType))
    version: Mapped[int]  # among the reports of the same type about the same run
    status: Mapped[ReportStatus] = mapped_column(_string_enum(ReportStatus))
    failure_reason: Mapped[str | None] = mapped_column(Text)

    # Written when the report is requested, and never changed.
    name: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    sections: Mapped[list] = mapped_column(JSON)

    # The PDF. None until it is ready.
    storage_key: Mapped[str | None] = mapped_column(String(255))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)

    requested_by: Mapped[str] = mapped_column(String(255))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UsageKind(str, enum.Enum):
    UPLOAD = "upload"  # also a file that is read again
    ANALYSIS = "analysis"  # a validation run or a report
    EXPLANATION = "explanation"  # its amount is the number of findings


class UsageEvent(Base):
    """Something that is limited per hour or day. ``app/usage.py`` counts and deletes it.

    It refers to no project, so that deleting one doesn't start the count again.
    """

    __tablename__ = "usage_events"
    __table_args__ = (
        Index("ix_usage_events_user_id", "user_id", "kind", "created_at"),
        Index("ix_usage_events_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[str] = mapped_column(String(255))
    kind: Mapped[UsageKind] = mapped_column(_string_enum(UsageKind))
    amount: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class UsageLock(Base):
    """Its only row is locked while usage is counted, so that nobody else counts then."""

    __tablename__ = "usage_lock"

    id: Mapped[int] = mapped_column(primary_key=True)


class RetiredNumber(Base):
    """The highest number that a deleted run or report had. See ``numbers.py``."""

    __tablename__ = "retired_numbers"

    table_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    highest: Mapped[int]


class ActivityType(str, enum.Enum):
    PROJECT_CREATED = "project_created"
    PROJECT_UPDATED = "project_updated"
    EXPERIMENT_ADDED = "experiment_added"
    DOCUMENT_UPLOADED = "document_uploaded"
    DOCUMENT_DELETED = "document_deleted"
    METHODOLOGY_VERIFIED = "methodology_verified"
    DATASET_REGISTERED = "dataset_registered"
    VALIDATION_COMPLETED = "validation_completed"
    VALIDATION_FAILED = "validation_failed"
    EXPLANATIONS_REQUESTED = "explanations_requested"
    REPORT_GENERATED = "report_generated"


class ActivityEvent(Base):
    """Something that happened in a project. Events are never changed."""

    __tablename__ = "activity_events"
    __table_args__ = (
        Index("ix_activity_events_project_id", "project_id", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"))
    type: Mapped[ActivityType] = mapped_column(_string_enum(ActivityType))
    # What it happened to, such as a filename. A copy, because that may be deleted.
    subject: Mapped[str] = mapped_column(Text)
    user_id: Mapped[str] = mapped_column(String(255))
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class Job(Base):
    """Work done outside a request. See ``app/jobs``."""

    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_status", "status", "created_at"),
        Index("ix_jobs_user_id", "user_id", "finished_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(64))
    # Which records to work on. IDs only, never research content.
    payload: Mapped[dict] = mapped_column(JSON)
    # Whose turn it takes. In each lane, one job of the same user runs at a time.
    user_id: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[JobStatus] = mapped_column(
        _string_enum(JobStatus), default=JobStatus.QUEUED
    )
    # How often it was started. Above 1 only if a server stopped during the work.
    attempts: Mapped[int] = mapped_column(default=0)
    # The worker renews this while it works. Once past, the server must have stopped.
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
