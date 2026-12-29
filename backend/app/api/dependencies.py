"""Shared request dependencies, including the access checks."""

import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.accounts import cookies
from app.accounts.deletion import AccountDeletionService
from app.accounts.limits import Client, network_of
from app.accounts.service import AccountService, account_of
from app.checks.service import DatasetRunService
from app.config import Settings
from app.database.repositories import FileRepository, ProjectRepository
from app.dataset.mapping import MappingService
from app.dataset.overview import DatasetOverviewService
from app.dataset.preparation import PreparationService
from app.dataset.research_set import ResearchSetService
from app.dataset.service import DatasetService
from app.dataset.variable_mapping import VariableMappingService
from app.dataset.versions import DatasetVersionService
from app.documents.service import DocumentService
from app.explanation.consent import ConsentService
from app.explanation.findings import FindingExplanationService
from app.explanation.service import ExplanationService
from app.ingestion.service import IngestionService
from app.issues.service import IssueReportService
from app.project_brain.deletion import ProjectDeletionService
from app.project_brain.errors import NotFoundError
from app.project_brain.experiments import ExperimentService
from app.project_brain.methodology import MethodologyService
from app.project_brain.overview import OverviewService
from app.project_brain.projects import ProjectService
from app.project_brain.research import ResearchService
from app.reports.service import ReportService
from app.usage import UsageLimits
from app.validation.service import ValidationService
from app.workspace.service import WorkspaceService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


SettingsDep = Annotated[Settings, Depends(get_settings)]
# It ends before the answer is sent, so a slow download doesn't keep a connection.
SessionDep = Annotated[Session, Depends(get_session, scope="function")]


def get_current_user_id(
    request: Request,
    settings: SettingsDep,
    x_user_id: Annotated[str | None, Header()] = None,
) -> str:
    """The only place that decides who is asking."""
    if settings.auth_mode == "disabled":
        raise HTTPException(
            503, {"code": "auth_not_configured", "message": "Sign-in is not set up."}
        )
    if settings.auth_mode == "accounts":
        return _signed_in_user_id(request, settings)
    # "dev_header": trusts the caller. Local development only.
    if not x_user_id or len(x_user_id) > 255:
        raise HTTPException(
            401, {"code": "not_authenticated", "message": "Sign-in is required."}
        )
    return x_user_id


def _signed_in_user_id(request: Request, settings: Settings) -> str:
    cookies.check_origin(request, settings)
    account_id = None
    if token := cookies.read_session(request, settings):
        # Not the request's own session, whose transaction must not start here.
        with request.app.state.session_factory() as session:
            account_id = account_of(session, token)
    if account_id is None:
        raise HTTPException(
            401, {"code": "not_authenticated", "message": "Sign-in is required."}
        )
    return str(account_id)


CurrentUserId = Annotated[str, Depends(get_current_user_id)]


def limit_reads(request: Request, user_id: CurrentUserId) -> Iterator[None]:
    """For the routes that answer with rows of a dataset."""
    with request.app.state.reads.one_more(user_id):
        yield


def allow_accounts(request: Request, settings: SettingsDep) -> None:
    """For the routes that need no session."""
    if settings.auth_mode != "accounts":
        raise HTTPException(
            503, {"code": "auth_not_configured", "message": "Sign-in is not set up."}
        )
    cookies.check_origin(request, settings)


def get_client(request: Request, settings: SettingsDep) -> Client:
    return Client(
        address=network_of(request.client and request.client.host),
        device=cookies.read_device(request, settings),
    )


def get_account_service(
    request: Request, settings: SettingsDep, session: SessionDep
) -> AccountService:
    return AccountService(session, settings, request.app.state.jobs)


ClientDep = Annotated[Client, Depends(get_client)]
AccountDep = Annotated[AccountService, Depends(get_account_service)]


def require_project_access(
    project_id: uuid.UUID, user_id: CurrentUserId, session: SessionDep
) -> uuid.UUID:
    """Allow only members of an existing project. Use on every project route."""
    projects = ProjectRepository(session)
    if not projects.exists(project_id):
        raise HTTPException(
            404, {"code": "project_not_found", "message": "Project not found."}
        )
    if not projects.is_member(project_id, user_id):
        raise HTTPException(
            403,
            {"code": "forbidden", "message": "You do not have access to this project."},
        )
    return project_id


def require_own_project(
    project_id: uuid.UUID, user_id: CurrentUserId, session: SessionDep
) -> uuid.UUID:
    """For ``/api/v1``. Use on every project route.

    Someone else's project gives the same answer as one that does not exist, so that
    nobody can find out which projects there are.
    """
    if not ProjectRepository(session).is_member(project_id, user_id):
        raise NotFoundError("project_not_found", "This project does not exist.")
    return project_id


def get_usage_limits(settings: SettingsDep, session: SessionDep) -> UsageLimits:
    return UsageLimits(session, settings)


UsageDep = Annotated[UsageLimits, Depends(get_usage_limits)]


def get_ingestion_service(
    request: Request, settings: SettingsDep, session: SessionDep
) -> IngestionService:
    return IngestionService(
        settings, request.app.state.storage, FileRepository(session)
    )


def get_project_service(
    settings: SettingsDep, session: SessionDep, usage: UsageDep
) -> ProjectService:
    needs_account = settings.auth_mode == "accounts"
    return ProjectService(session, usage, needs_account=needs_account)


def get_project_deletion_service(
    request: Request, session: SessionDep
) -> ProjectDeletionService:
    return ProjectDeletionService(session, request.app.state.jobs)


def get_account_deletion_service(
    session: SessionDep, projects: "ProjectDeletionDep"
) -> AccountDeletionService:
    return AccountDeletionService(session, projects)


def get_experiment_service(session: SessionDep) -> ExperimentService:
    return ExperimentService(session)


def get_methodology_service(session: SessionDep) -> MethodologyService:
    return MethodologyService(session)


def get_research_service(session: SessionDep) -> ResearchService:
    return ResearchService(session)


def get_overview_service(session: SessionDep) -> OverviewService:
    return OverviewService(session)


def get_dataset_service(
    request: Request, settings: SettingsDep, session: SessionDep
) -> DatasetService:
    return DatasetService(session, request.app.state.storage, settings)


def get_mapping_service(session: SessionDep) -> MappingService:
    return MappingService(session)


def get_preparation_service(
    request: Request, settings: SettingsDep, session: SessionDep
) -> PreparationService:
    return PreparationService(session, request.app.state.storage, settings)


def get_validation_service(
    request: Request, settings: SettingsDep, session: SessionDep
) -> ValidationService:
    return ValidationService(session, request.app.state.storage, settings)


def get_issue_report_service(
    request: Request, settings: SettingsDep, session: SessionDep
) -> IssueReportService:
    return IssueReportService(session, request.app.state.storage, settings)


def get_explanation_service(
    request: Request, settings: SettingsDep, session: SessionDep
) -> ExplanationService:
    state = request.app.state
    return ExplanationService(session, state.storage, settings, state.claude)


def get_dataset_version_service(
    request: Request, settings: SettingsDep, session: SessionDep
) -> DatasetVersionService:
    state = request.app.state
    return DatasetVersionService(session, state.storage, settings, state.jobs)


DatasetVersionDep = Annotated[
    DatasetVersionService, Depends(get_dataset_version_service)
]


def get_variable_mapping_service(
    session: SessionDep, versions: DatasetVersionDep
) -> VariableMappingService:
    return VariableMappingService(session, versions)


VariableMappingDep = Annotated[
    VariableMappingService, Depends(get_variable_mapping_service)
]


def get_research_set_service(
    session: SessionDep, versions: DatasetVersionDep, mappings: VariableMappingDep
) -> ResearchSetService:
    return ResearchSetService(session, versions, mappings)


ResearchSetDep = Annotated[ResearchSetService, Depends(get_research_set_service)]


def get_dataset_overview_service(
    versions: DatasetVersionDep,
    mappings: VariableMappingDep,
    research_sets: ResearchSetDep,
) -> DatasetOverviewService:
    return DatasetOverviewService(versions, mappings, research_sets)


def get_dataset_run_service(
    request: Request,
    session: SessionDep,
    versions: DatasetVersionDep,
    mappings: VariableMappingDep,
    research_sets: ResearchSetDep,
    usage: UsageDep,
) -> DatasetRunService:
    return DatasetRunService(
        session, versions, mappings, research_sets, request.app.state.jobs, usage
    )


def get_consent_service(settings: SettingsDep, session: SessionDep) -> ConsentService:
    return ConsentService(session, needs_account=settings.auth_mode == "accounts")


ConsentDep = Annotated[ConsentService, Depends(get_consent_service)]


def get_finding_explanation_service(
    request: Request,
    session: SessionDep,
    runs: Annotated[DatasetRunService, Depends(get_dataset_run_service)],
    research_sets: ResearchSetDep,
    usage: UsageDep,
    consents: ConsentDep,
) -> FindingExplanationService:
    state = request.app.state
    return FindingExplanationService(
        session, runs, research_sets, state.jobs, state.claude, usage, consents
    )


def get_report_service(
    request: Request,
    session: SessionDep,
    versions: DatasetVersionDep,
    runs: Annotated[DatasetRunService, Depends(get_dataset_run_service)],
    explanations: Annotated[
        FindingExplanationService, Depends(get_finding_explanation_service)
    ],
    usage: UsageDep,
) -> ReportService:
    state = request.app.state
    return ReportService(
        session, state.storage, versions, runs, explanations, state.jobs, usage
    )


def get_document_service(
    request: Request, settings: SettingsDep, session: SessionDep
) -> DocumentService:
    state = request.app.state
    return DocumentService(session, state.storage, settings, state.jobs)


def get_workspace_service(session: SessionDep) -> WorkspaceService:
    return WorkspaceService(session)


ProjectAccess = Annotated[uuid.UUID, Depends(require_project_access)]
OwnProject = Annotated[uuid.UUID, Depends(require_own_project)]
IngestionDep = Annotated[IngestionService, Depends(get_ingestion_service)]
ProjectDep = Annotated[ProjectService, Depends(get_project_service)]
ProjectDeletionDep = Annotated[
    ProjectDeletionService, Depends(get_project_deletion_service)
]
AccountDeletionDep = Annotated[
    AccountDeletionService, Depends(get_account_deletion_service)
]
ExperimentDep = Annotated[ExperimentService, Depends(get_experiment_service)]
MethodologyDep = Annotated[MethodologyService, Depends(get_methodology_service)]
ResearchDep = Annotated[ResearchService, Depends(get_research_service)]
OverviewDep = Annotated[OverviewService, Depends(get_overview_service)]
DatasetDep = Annotated[DatasetService, Depends(get_dataset_service)]
MappingDep = Annotated[MappingService, Depends(get_mapping_service)]
PreparationDep = Annotated[PreparationService, Depends(get_preparation_service)]
ValidationDep = Annotated[ValidationService, Depends(get_validation_service)]
IssueReportDep = Annotated[IssueReportService, Depends(get_issue_report_service)]
ExplanationDep = Annotated[ExplanationService, Depends(get_explanation_service)]
DatasetOverviewDep = Annotated[
    DatasetOverviewService, Depends(get_dataset_overview_service)
]
DatasetRunDep = Annotated[DatasetRunService, Depends(get_dataset_run_service)]
FindingExplanationDep = Annotated[
    FindingExplanationService, Depends(get_finding_explanation_service)
]
ReportDep = Annotated[ReportService, Depends(get_report_service)]
DocumentDep = Annotated[DocumentService, Depends(get_document_service)]
WorkspaceDep = Annotated[WorkspaceService, Depends(get_workspace_service)]
