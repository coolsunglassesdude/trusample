"""Records what each dataset column means, as confirmed by a researcher.

Only confirmed decisions are stored. Suggestions, and whether a decision still
fits the active methodology, are worked out whenever the mapping is read.
"""

import logging
import uuid
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace

from sqlalchemy.orm import Session

from app.database.dataset_repositories import DatasetRepository
from app.database.models import ColumnMapping, ColumnRole, Dataset, RequirementKind
from app.dataset.inspection import ColumnProfile, Inspection
from app.dataset.matching import Basis, Suggestion, Variable, same_unit, suggest
from app.project_brain.errors import ConflictError, InvalidError, NotFoundError
from app.project_brain.methodology import MethodologyService
from app.project_brain.transactions import transaction

logger = logging.getLogger(__name__)

_ONE_COLUMN_ROLES = (ColumnRole.SAMPLE_ID, ColumnRole.GROUP, ColumnRole.TIMESTAMP)


@dataclass(frozen=True)
class Decision:
    """What a researcher says a column means."""

    position: int
    role: ColumnRole
    # Which methodology variable the column holds. Required for the "variable"
    # role; optional for the ID, group and time columns.
    variable: str | None = None
    unit: str | None = None  # the unit of the column's values


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    column_position: int | None = None
    variable: str | None = None


@dataclass(frozen=True)
class ColumnView:
    profile: ColumnProfile
    mapping: ColumnMapping | None
    needs_confirmation: bool  # confirmed once, but the methodology has changed
    suggestion: Suggestion | None


@dataclass(frozen=True)
class MappingView:
    dataset_id: uuid.UUID
    methodology_version: int | None
    variables: list[Variable]
    columns: list[ColumnView]
    issues: list[Issue]


@dataclass(frozen=True)
class _Methodology:
    """The parts of the active methodology that matter for mapping."""

    version: int
    variables: dict[str, Variable]  # by case-insensitive name
    needed_roles: dict[ColumnRole, str]  # with the reason


class MappingService:
    """Callers must already have checked access to the project."""

    def __init__(self, session: Session):
        self._session = session
        self._datasets = DatasetRepository(session)
        self._methodology = MethodologyService(session)

    def get(self, project_id: uuid.UUID, dataset_id: uuid.UUID) -> MappingView:
        dataset = self._require(project_id, dataset_id)
        return self._view(dataset, self._active_methodology(dataset))

    def save(
        self,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        decisions: Sequence[Decision],
        *,
        methodology_version: int,
        user_id: str,
    ) -> MappingView:
        """Replace all confirmed decisions for a dataset.

        ``methodology_version`` is the version the researcher was looking at.
        """
        dataset = self._require(project_id, dataset_id)
        with transaction(
            self._session, "edit_conflict", "The mapping changed meanwhile. Try again."
        ):
            self._datasets.lock(dataset.id)
            methodology = self._active_methodology(dataset)
            if methodology is None:
                raise ConflictError(
                    "no_active_methodology",
                    "Activate a methodology before confirming columns.",
                )
            if methodology.version != methodology_version:
                raise ConflictError(
                    "methodology_changed",
                    "A different methodology version is active now. "
                    "Reload the mapping and check it again.",
                )
            decisions = _check(decisions, dataset, methodology)
            self._datasets.replace_mappings(
                dataset.id,
                [
                    ColumnMapping(
                        dataset_id=dataset.id,
                        column_position=decision.position,
                        role=decision.role,
                        variable_name=decision.variable,
                        unit=decision.unit,
                        expected_unit=_expected_unit(decision, methodology),
                        methodology_version=methodology.version,
                        confirmed_by=user_id,
                    )
                    for decision in decisions
                ],
            )
        logger.info("Mapping saved dataset=%s columns=%d", dataset.id, len(decisions))
        return self._view(dataset, methodology)

    def _view(self, dataset: Dataset, methodology: _Methodology | None) -> MappingView:
        profiles = Inspection.model_validate(dataset.inspection).columns
        mappings = {m.column_position: m for m in self._datasets.mappings(dataset.id)}
        outdated = {
            position: issue
            for position, mapping in mappings.items()
            if methodology and (issue := _outdated(mapping, methodology))
        }
        current = [m for p, m in mappings.items() if p not in outdated]
        undecided = [p for p in profiles if p.position not in mappings]
        suggestions = self._suggest(dataset, undecided, current, methodology)
        variables = list(methodology.variables.values()) if methodology else []
        return MappingView(
            dataset_id=dataset.id,
            methodology_version=methodology.version if methodology else None,
            variables=variables,
            columns=[
                ColumnView(
                    profile,
                    mappings.get(profile.position),
                    profile.position in outdated,
                    suggestions.get(profile.position),
                )
                for profile in profiles
            ],
            issues=[*outdated.values(), *_remaining_issues(current, methodology)],
        )

    def _suggest(
        self,
        dataset: Dataset,
        undecided: list[ColumnProfile],
        current: list[ColumnMapping],
        methodology: _Methodology | None,
    ) -> dict[int, Suggestion]:
        taken_roles = {m.role for m in current}
        available = dict(methodology.variables) if methodology else {}
        for mapping in current:
            available.pop(_key(mapping.variable_name), None)

        suggestions = {}
        for position, earlier in self._earlier_decisions(dataset, undecided).items():
            key = _key(earlier.variable_name)
            role_is_free = (
                earlier.role not in _ONE_COLUMN_ROLES or earlier.role not in taken_roles
            )
            if role_is_free and (earlier.variable_name is None or key in available):
                variable = available.pop(key, None)
                taken_roles.add(earlier.role)
                suggestions[position] = Suggestion(
                    earlier.role,
                    variable.name if variable else None,
                    earlier.unit,
                    Basis.PREVIOUS_DATASET,
                )
        rest = [p for p in undecided if p.position not in suggestions]
        return suggestions | suggest(rest, list(available.values()), taken_roles)

    def _earlier_decisions(
        self, dataset: Dataset, columns: list[ColumnProfile]
    ) -> dict[int, ColumnMapping]:
        """Decisions for identically named columns of the dataset this replaces."""
        if dataset.replaces_dataset_id is None:
            return {}
        previous = self._datasets.get(dataset.project_id, dataset.replaces_dataset_id)
        previous_columns = Inspection.model_validate(previous.inspection).columns
        current_columns = Inspection.model_validate(dataset.inspection).columns
        old_names = Counter(c.name for c in previous_columns)
        new_names = Counter(c.name for c in current_columns)
        names = {c.position: c.name for c in previous_columns}
        by_name = {
            names[mapping.column_position]: mapping
            for mapping in self._datasets.mappings(previous.id)
        }
        return {
            column.position: by_name[column.name]
            for column in columns
            if column.name in by_name
            and column.name is not None
            and old_names[column.name] == new_names[column.name] == 1
        }

    def _active_methodology(self, dataset: Dataset) -> _Methodology | None:
        view = self._methodology.find_verified(
            dataset.project_id, dataset.experiment_id
        )
        if view is None:
            return None
        values: dict[RequirementKind, list[dict]] = {kind: [] for kind in RequirementKind}
        for item in view.requirements:
            values[item.requirement.kind].append(item.requirement.value)

        needed = {}
        intervals = values[RequirementKind.MEASUREMENT_INTERVAL]
        sizes = values[RequirementKind.SAMPLE_SIZE]
        if sizes or intervals:
            needed[ColumnRole.SAMPLE_ID] = "sample sizes or measurement intervals"
        if values[RequirementKind.GROUP] or any(size["group"] for size in sizes):
            needed[ColumnRole.GROUP] = "groups"
        if intervals or values[RequirementKind.DURATION]:
            needed[ColumnRole.TIMESTAMP] = "measurement intervals or duration"
        return _Methodology(
            view.version.version,
            {
                _key(value["name"]): Variable(
                    value["name"], value["unit"], value["required"]
                )
                for value in values[RequirementKind.VARIABLE]
            },
            needed,
        )

    def _require(self, project_id: uuid.UUID, dataset_id: uuid.UUID) -> Dataset:
        dataset = self._datasets.get(project_id, dataset_id)
        if dataset is None:
            raise NotFoundError("dataset_not_found", "Dataset not found.")
        return dataset


def _key(name: str | None) -> str:
    return (name or "").casefold()


def _expected_unit(decision: Decision, methodology: _Methodology) -> str | None:
    variable = methodology.variables.get(_key(decision.variable))
    return variable.unit if variable else None


def _check(
    decisions: Sequence[Decision], dataset: Dataset, methodology: _Methodology
) -> list[Decision]:
    """Validate the decisions and use the methodology's spelling of variables."""
    known = {c.position for c in Inspection.model_validate(dataset.inspection).columns}
    checked = []
    for decision in decisions:
        column = f"Column {decision.position}"
        if decision.position not in known:
            raise InvalidError("column_not_found", f"{column} does not exist.")
        if decision.role is ColumnRole.VARIABLE and decision.variable is None:
            raise InvalidError("variable_required", f"{column} needs a variable name.")
        if decision.role is ColumnRole.IGNORED and decision.variable is not None:
            raise InvalidError(
                "variable_not_allowed", f"{column} is ignored, so it has no variable."
            )
        if decision.unit is not None and decision.variable is None:
            raise InvalidError(
                "variable_required", f"{column} has a unit but no variable."
            )
        if decision.variable is not None:
            variable = methodology.variables.get(_key(decision.variable))
            if variable is None:
                raise InvalidError(
                    "variable_not_in_methodology",
                    f"{column} names a variable that the methodology does not have.",
                )
            decision = replace(decision, variable=variable.name)
        checked.append(decision)

    if _has_repeats(d.position for d in checked):
        raise InvalidError("repeated_column", "Each column can be listed only once.")
    if _has_repeats(d.variable for d in checked if d.variable is not None):
        raise InvalidError(
            "repeated_variable", "Each variable can belong to only one column."
        )
    if _has_repeats(d.role for d in checked if d.role in _ONE_COLUMN_ROLES):
        raise InvalidError(
            "repeated_role",
            "Only one column each can be the sample ID, group and timestamp.",
        )
    return checked


def _has_repeats(items) -> bool:
    return any(count > 1 for count in Counter(items).values())


def _outdated(mapping: ColumnMapping, methodology: _Methodology) -> Issue | None:
    """Explain why a confirmed decision no longer fits, if it doesn't."""
    if mapping.variable_name is None:
        return None
    variable = methodology.variables.get(_key(mapping.variable_name))
    if variable is None:
        code = "variable_removed"
        message = "The active methodology no longer has this variable."
    elif not same_unit(variable.unit, mapping.expected_unit):
        code = "expected_unit_changed"
        message = "The methodology's unit has changed since this was confirmed."
    else:
        return None
    return Issue(code, message, mapping.column_position, mapping.variable_name)


def _remaining_issues(
    current: list[ColumnMapping], methodology: _Methodology | None
) -> Iterator[Issue]:
    if methodology is None:
        yield Issue(
            "no_active_methodology", "This experiment has no active methodology."
        )
        return
    mapped = {_key(m.variable_name) for m in current}
    for key, variable in methodology.variables.items():
        if variable.required and key not in mapped:
            yield Issue(
                "required_variable_unmapped",
                "No confirmed column holds this required variable.",
                variable=variable.name,
            )
    roles = {m.role for m in current}
    for role, reason in methodology.needed_roles.items():
        if role not in roles:
            yield Issue(
                f"{role.value}_unmapped", f"This column is needed to check {reason}."
            )
    for mapping in current:
        if mapping.variable_name is None or same_unit(
            mapping.unit, mapping.expected_unit
        ):
            continue
        if mapping.unit is None:
            code, message = "unit_unknown", "The unit of this column is not stated."
        else:
            code = "unit_different"
            message = "The column's unit differs from the methodology's."
        yield Issue(code, message, mapping.column_position, mapping.variable_name)
