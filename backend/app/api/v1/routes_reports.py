"""PDF reports of validation runs: the frontend's ``ReportService``."""

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.api.dependencies import CurrentUserId, OwnProject, ReportDep
from app.api.v1 import files
from app.api.v1.report_schemas import ReportDetails, ReportInput, ReportSummary
from app.database.models import run_code

router = APIRouter(prefix="/projects/{project_id}", tags=["v1 reports"])


@router.get("/reports")
def list_reports(project_id: OwnProject, reports: ReportDep) -> list[ReportSummary]:
    """Every version of every report, the newest first."""
    return [ReportSummary.from_view(view) for view in reports.list(project_id)]


@router.get("/reports/{report_id}")
def get_report(
    project_id: OwnProject, report_id: str, reports: ReportDep
) -> ReportDetails:
    return ReportDetails.from_view(reports.get(project_id, report_id))


@router.post("/validation-runs/{run_id}/reports", status_code=202)
def generate_report(
    project_id: OwnProject,
    run_id: str,
    user_id: CurrentUserId,
    reports: ReportDep,
    body: ReportInput,
) -> ReportSummary:
    """Answers while the PDF is still being written. Repeating it adds a version."""
    return ReportSummary.from_view(
        reports.request(project_id, run_id, body.type, user_id=user_id)
    )


@router.get("/reports/{report_id}/pdf")
def download_report(
    project_id: OwnProject, report_id: str, reports: ReportDep
) -> StreamingResponse:
    """The PDF, always with the content it had when it was requested."""
    view, stream = reports.open_pdf(project_id, report_id)
    report = view.report
    name = (
        f"{run_code(view.run.run.number)}-{report.type.value}-report-v{report.version}"
    )
    return files.send_as(f"{name}.pdf", report.size_bytes, stream)
