# TruSample

### Making Research Data More Reliable.

TruSample is a scientific research data reliability platform designed to help researchers identify data-quality issues, understand potential causes, and improve the reliability of their experimental datasets.

It connects experimental methodology with research data, enabling researchers to validate datasets against both general data-quality rules and experiment-specific requirements.

---

## 1. The Problem

Scientific research depends on accurate and reliable data. However, experimental datasets can contain:

- Missing observations
- Duplicate records
- Invalid measurements
- Inconsistent formats and labels
- Statistical anomalies
- Deviations from experimental methodology

These issues can affect research conclusions, reproducibility, and the overall reliability of scientific findings.

Identifying such problems manually can be time-consuming and difficult, especially when datasets are large or experimental requirements are complex.

## 2. Our Solution

TruSample provides an integrated workflow for checking research data reliability.

Researchers can upload their methodology documents and experimental datasets. TruSample extracts relevant requirements, prepares datasets for analysis, performs automated validation, and provides AI-assisted explanations of detected issues.

Researchers remain in control: TruSample suggests corrective actions rather than modifying original research data automatically.

## 3. Key Features

### Project and Experiment Management
- Create and manage research projects.
- Organize experiments within projects.
- Maintain experiment-specific research context.

### Project Brain
- Upload experimental methodology documents.
- Extract and review experimental requirements.
- Store additional research context.
- Retrieve relevant methodology information during validation.

### Dataset Management
- Upload research datasets.
- Preserve original uploaded files.
- Maintain dataset versions.
- Preview and inspect dataset contents.

### Intelligent Column Mapping
- Suggest mappings between dataset columns and experimental variables.
- Allow researchers to review and confirm mappings.
- Prepare a Research Set for validation.

### Automated Data Validation
- Detect missing values and duplicate records.
- Identify invalid numerical values and incorrect formats.
- Detect statistical anomalies and inconsistent labels.
- Compare datasets against confirmed experimental requirements.
- Check sample sizes, variables, measurement intervals, duration, units, and expected ranges.

### AI-Powered Explanations
- Explain detected data-quality issues.
- Describe why an issue may matter.
- Identify possible causes.
- Recommend further investigations and corrective actions.
- Use relevant experimental context to support explanations.

### Reports and History
- Generate PDF validation reports.
- Generate AI explanation reports.
- Generate combined reports.
- Maintain report and validation history.

## 4. How TruSample Works

1. **Create a Project:** Set up a research project and its experiments.
2. **Upload Methodology:** Add experimental protocols and supporting documents.
3. **Review Requirements:** Examine and confirm extracted experimental requirements.
4. **Upload Research Data:** Import datasets and preserve their original versions.
5. **Map Columns:** Review and confirm suggested column mappings.
6. **Prepare Research Set:** Prepare the dataset and relevant research context.
7. **Run Validation:** Perform general and methodology-based data-quality checks.
8. **Understand Findings:** Generate AI-assisted explanations of detected issues.
9. **Generate Reports:** Create structured PDF reports documenting the results.

## 5. Technology Stack

| Component | Technologies |
|---|---|
| Frontend | Next.js, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI |
| Database | SQLAlchemy, SQLite (development) |
| Database Migrations | Alembic |
| Data Processing | Python, custom validation logic |
| AI Integration | Anthropic Claude API |
| Document Processing | PDF and DOCX text extraction |
| Report Generation | ReportLab |
| Version Control | Git and GitHub |

## 6. Project Architecture

The application consists of two main components.

### Frontend

Located in `frontend/`

Responsible for:
- User interface and navigation.
- Authentication interfaces.
- Project and experiment management screens.
- Dataset upload and visualization.
- Validation results and AI explanations.
- PDF report access.
- Demo Mode.

### Backend

Located in `backend/`

Responsible for:
- REST API endpoints.
- Authentication and authorization.
- Project and experiment management.
- Document processing and requirement extraction.
- Dataset ingestion and version management.
- Column mapping and Research Set preparation.
- Automated validation.
- AI explanation generation.
- PDF report generation.
- Background processing and database persistence.

The frontend communicates with the backend through the versioned API.

## 7. Repository Structure

```text
trusample/
│
├── frontend/
│   ├── src/
│   ├── public/
│   ├── package.json
│   └── README.md
│
├── backend/
│   ├── app/
│   ├── migrations/
│   ├── tests/
│   ├── requirements.txt
│   ├── alembic.ini
│   └── README.md
│
├── docs/
│   └── backend-integration.md
│
└── README.md
```

## 8. Running Locally

### Prerequisites

- Git
- Node.js and npm
- Python 3.11 or compatible version
- An Anthropic API key for live AI explanation functionality

### Step 1: Clone the repository

```bash
git clone https://github.com/coolsunglassesdude/trusample.git
cd trusample
```

### Step 2: Configure the backend

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment.

**Windows PowerShell:**

```powershell
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create your local environment configuration using `.env.example` as a reference. Configure the required database, frontend URL, CORS settings, email mode, and API credentials.

Never commit your actual `.env` file or API keys.

Run database migrations:

```bash
alembic upgrade head
```

Start the backend:

```bash
python -m uvicorn app.main:create_app --factory
```

The backend should be available at:

`http://localhost:8000`

### Step 3: Configure the frontend

Open another terminal:

```bash
cd frontend
npm install
```

Configure the frontend API URL:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
```

Start the frontend:

```bash
npm run dev
```

The frontend should be available at:

`http://localhost:3000`

Keep both development servers running while using the regular application.

For additional configuration details, refer to the README files inside `frontend/` and `backend/`.

## 9. Testing

The project has undergone automated and integration testing.

Recorded testing results include:

- Backend automated test suite: 1,250 tests passed in the latest recorded integration test.
- Frontend TypeScript type checking.
- ESLint checks.
- Production build verification.
- API contract compatibility checks.
- Authentication and user-access isolation testing.
- Dataset upload and validation workflow testing.
- AI explanation workflow testing using a simulated Claude API.
- PDF report generation and inspection.
- Browser testing of the main application workflow.

These results describe the latest recorded test run, not a guarantee that every configuration or deployment environment has been tested.

## 10. Security and Data Integrity

TruSample is designed with researcher control and data integrity in mind.

- Original uploaded datasets are preserved.
- Corrections are suggested rather than automatically applied.
- Researchers review and confirm methodology requirements and column mappings.
- Authentication and project access controls are enforced by the backend.
- API credentials are configured through environment variables.
- AI-generated explanations do not directly modify validation findings or original research data.

## 11. Current Limitations

- PostgreSQL has not been tested end-to-end.
- Live Anthropic API integration has not been fully verified in a production environment.
- Production email delivery requires a configured email provider.
- Production deployment requires appropriate HTTPS, domain, and environment configuration.
- Some document-processing and data-validation scenarios have defined file-size and format limitations.

## 12. Future Scope

Potential areas for further development include:

- Expanded scientific data integrations.
- More advanced methodology retrieval.
- Improved semantic matching of research requirements.
- Broader dataset formats and analysis capabilities.
- Production deployment and scalability improvements.
- Additional validation rules for specialized scientific domains.

## 13. Demo

TruSample includes a Demo Mode with prepared sample research projects and datasets, allowing users to explore the application workflow without using their own research data.

## 14. Acknowledgements

Built as an innovation project focused on improving the reliability, transparency, and quality of scientific research data.

---

**TruSample — Better Data. More Reliable Research.**
