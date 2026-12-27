"""The strictly checked value of each kind of methodology requirement."""

from collections.abc import Iterable
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from app.database.models import RequirementKind
from app.ingestion.validation import UNSAFE_NAME_CHARS
from app.project_brain.errors import InvalidError


def _no_control_characters(value: str) -> str:
    if UNSAFE_NAME_CHARS.search(value):
        raise ValueError("must not contain control characters")
    return value


Label = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255),
    AfterValidator(_no_control_characters),
]
# Months and years vary in length. They are stored as written; the validation
# engine must decide how to interpret them.
TimeUnit = Literal["second", "minute", "hour", "day", "week", "month", "year"]


class _Value(BaseModel):
    # Strict: "30" is not silently accepted as 30. Unknown fields are refused.
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class SampleSize(_Value):
    count: int = Field(gt=0, le=1_000_000_000)
    group: Label | None = None  # None means the whole experiment


class Variable(_Value):
    name: Label
    unit: Label | None = None  # stored exactly as written, never converted
    required: bool = True


class MeasurementInterval(_Value):
    # None is the default for every variable without an interval of its own.
    variable: Label | None = None
    every: float = Field(gt=0)
    unit: TimeUnit
    tolerance: float | None = Field(default=None, ge=0)  # same unit; None = unstated


class Duration(_Value):
    amount: float = Field(gt=0)
    unit: TimeUnit


class Group(_Value):
    name: Label


class ExpectedRange(_Value):
    variable: Label
    min: float | None = None
    max: float | None = None
    unit: Label | None = None

    @model_validator(mode="after")
    def _check_bounds(self):
        if self.min is None and self.max is None:
            raise ValueError("min or max is required")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("min must not be greater than max")
        return self


_VALUE_MODELS: dict[RequirementKind, type[_Value]] = {
    RequirementKind.SAMPLE_SIZE: SampleSize,
    RequirementKind.VARIABLE: Variable,
    RequirementKind.MEASUREMENT_INTERVAL: MeasurementInterval,
    RequirementKind.DURATION: Duration,
    RequirementKind.GROUP: Group,
    RequirementKind.EXPECTED_RANGE: ExpectedRange,
}

# Two verified requirements of one kind contradict each other when they describe
# the same subject. Kinds without a subject field may appear only once.
_SUBJECT_FIELDS = {
    RequirementKind.SAMPLE_SIZE: "group",
    RequirementKind.VARIABLE: "name",
    RequirementKind.MEASUREMENT_INTERVAL: "variable",
    RequirementKind.GROUP: "name",
    RequirementKind.EXPECTED_RANGE: "variable",
}


def check_value(kind: RequirementKind, value: object) -> dict:
    """Return the validated value, or raise InvalidError naming the problem."""
    try:
        return _VALUE_MODELS[kind].model_validate(value).model_dump()
    except ValidationError as error:
        problem = error.errors(include_url=False, include_input=False)[0]
        location = ".".join(["value", *(str(part) for part in problem["loc"])])
        raise InvalidError(
            "invalid_requirement_value", f"{location}: {problem['msg']}"
        ) from None


def conflicting_kinds(
    requirements: Iterable[tuple[RequirementKind, dict]],
) -> list[RequirementKind]:
    """Return the kinds in which a subject is described more than once."""
    seen = set()
    conflicts = set()
    for kind, value in requirements:
        subject = value.get(_SUBJECT_FIELDS.get(kind, "")) or ""
        key = (kind, subject.casefold())
        if key in seen:
            conflicts.add(kind)
        seen.add(key)
    return sorted(conflicts, key=lambda kind: kind.value)
