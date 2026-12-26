# TruSample backend

FastAPI service. Currently implements file integration and the common ingestion pipeline.

## Run locally (PowerShell, from `backend/`)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env          # then set TRUSAMPLE_AUTH_MODE=dev_header
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m app.create_dev_project "Plant growth" alice   # prints a project ID
.venv\Scripts\python -m uvicorn app.main:create_app --factory --reload
```

Interactive API docs: http://127.0.0.1:8000/docs

```powershell
curl.exe -H "X-User-Id: alice" -F "files=@plants.csv" http://127.0.0.1:8000/api/projects/PROJECT_ID/files
```

`dev_header` trusts whatever user ID the caller sends. Never deploy with it.

## Test

```powershell
.venv\Scripts\python -m pytest
```

## How ingestion works

`integrations/` turns each source into an `IncomingFile`; `IngestionService.ingest()` then
validates it, stores the original, records it, and runs the matching parser.

- Originals are write-once and read-only. Never write to them; use a separate working copy.
- Uploading the same file again adds a new version. Earlier versions are kept.
- `completed` means the file could be read. It says nothing about data quality.
- To add a source, build an `IncomingFile`. To add a format, see `ingestion/file_types.py`.
- After changing models: `python -m alembic revision --autogenerate -m "description"`.
