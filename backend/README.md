# TruSample backend

FastAPI service. Implements file integration, the common ingestion pipeline,
document text extraction, Project Brain (experimental methodology and research context),
dataset inspection and column mapping, validation, explanations by Claude, PDF reports,
and accounts.

## Run locally (PowerShell, from `backend/`)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env          # then change it as described below
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m uvicorn app.main:create_app --factory --reload
```

In `.env`, set `TRUSAMPLE_ENVIRONMENT=development`. SQLite and the options below need it, and
without it neither the server nor Alembic starts with them. Then set `TRUSAMPLE_EMAIL_MODE=log`, and
`TRUSAMPLE_API_DOCS_ENABLED=true` for the interactive API docs at
http://localhost:8000/docs. Sign up there or in the frontend, and open the link that appears
in the server's log. To send real emails instead, see "Sending emails". Use `localhost`, not `127.0.0.1`: a session only works for the name it
was made with.

To try the first endpoints without an account, set `TRUSAMPLE_AUTH_MODE=dev_header` and
`TRUSAMPLE_LEGACY_API_ENABLED=true`:

```powershell
.venv\Scripts\python -m app.create_dev_project "Plant growth" alice   # prints a project ID
curl.exe -H "X-User-Id: alice" -F "files=@plants.csv" http://127.0.0.1:8000/api/projects/PROJECT_ID/files
```

`dev_header` trusts whatever user ID the caller sends. Never deploy with it. To give the
projects of such a user to an account:
`python -m app.assign_projects alice name@example.org`.

### Sending emails

`TRUSAMPLE_EMAIL_MODE=smtp` sends emails through any provider with SMTP, on your own computer
and when hosted. With [Resend](https://resend.com/docs/send-with-smtp):

```ini
TRUSAMPLE_EMAIL_MODE=smtp
TRUSAMPLE_EMAIL_FROM=TruSample <onboarding@resend.dev>
TRUSAMPLE_SMTP_HOST=smtp.resend.com
TRUSAMPLE_SMTP_PORT=587
TRUSAMPLE_SMTP_SECURITY=starttls
TRUSAMPLE_SMTP_USER=resend
TRUSAMPLE_SMTP_PASSWORD=       # an API key that may only send. Never commit it.
```

- `onboarding@resend.dev` only reaches the address of your own Resend account. To reach
  everyone, verify a domain there and use an address of it in `TRUSAMPLE_EMAIL_FROM`.
- Links in emails open the frontend at `TRUSAMPLE_FRONTEND_URL`.
- Leave click tracking off at the provider. It would send the links through another address.
- When hosted, use a separate key. If the host blocks port 587, Resend also offers 2587.
- Restart the server after a change in `.env`.
- If no email arrives, look for "Email not sent" in the server's log. `code` is the answer of
  the mail server: 535 means a wrong key, and 550 often a sender or recipient that is not
  allowed.

## Test

```powershell
.venv\Scripts\python -m pytest
```

The tests use SQLite. To run them on PostgreSQL, as in production, give them a server on your
own computer whose user may create databases:

```powershell
$env:TRUSAMPLE_TEST_DATABASE_URL = "postgresql://USER:PASSWORD@127.0.0.1:5432/postgres"
.venv\Scripts\python -m pytest
Remove-Item Env:TRUSAMPLE_TEST_DATABASE_URL
```

They create databases named `trusample_test_...` and delete them at the end. If they are
stopped before that, delete those by hand. Tests that need several simultaneous transactions
are skipped on SQLite.

## How ingestion works

`integrations/` turns each source into an `IncomingFile`; `IngestionService.ingest()` then
validates it, stores the original, records it, and runs the matching parser.

- Originals are write-once and read-only. Never write to them; use a separate working copy.
- Uploading the same file again adds a new version. Earlier versions are kept.
- `completed` means the file could be read. It says nothing about data quality.
- To add a source, build an `IncomingFile`. To add a format, see `ingestion/file_types.py`.

## How document text extraction works

Uploading a PDF, Word (.docx) or text file also extracts its text into passages, which
`GET /api/projects/{project_id}/files/{file_id}/passages` returns in order.

- A passage belongs to one exact file version. It has the nearest heading, and a PDF page
  or a text file line. Word files have no fixed pages.
- `page` counts from the start of the PDF. It often differs from the printed number.
- Passages are derived. `python -m app.rebuild_passages` recreates them from the originals,
  and is needed once for text files uploaded before passages existed.
- If nothing could be read, the file is `failed` and `processing_error_code` says why:
  `password_protected`, `scanned_document`, `empty_document`, `document_too_large` or
  `file_unreadable`. The original is kept.
- If only part could be read, the file is `completed` and `issues` says what is missing and
  on which PDF pages. Always show these to the researcher.
- Documents over `TRUSAMPLE_MAX_DOCUMENT_PAGES` or `TRUSAMPLE_MAX_DOCUMENT_CHARACTERS` are
  refused as a whole, never cut short.
- Extraction never creates methodology requirements. A researcher asks for suggestions
  (see below).

Known limits. Do not claim that every scientific PDF is read reliably:

- **Two-column PDFs have not been validated.** Their columns may be mixed together, and
  nothing warns about it.
- PDF tables lose their columns. Headings in PDFs and text files are a best guess.
- Raised text in PDFs and Word files is written as `10^3`. Detecting it in PDFs relies on
  text size and height, and has only been tested on generated files.
- Text inside images is not read (no OCR). Word equations, headers, footers and comments
  are not read, but are flagged. Automatic list numbers in Word are missing.
- A file that takes too long to read is refused as a whole. See the next section.

## How new files are read

A small file can be made so that reading it takes hours. So `ingestion/isolation.py` starts a
process for each reading (`ingestion/reader.py`), and stops it after
`TRUSAMPLE_MAX_FILE_PROCESSING_SECONDS`.

- The process gets the open file and the size limits. It gets no settings, keys, database
  address or path, and answers in JSON. It still runs as the same system user as the server.
- A dataset is read twice, but has one time limit. A file that was too slow fails with an
  explanation, and is not tried again by itself.
- `TRUSAMPLE_MAX_FILE_PROCESSING_MEMORY_BYTES` has no effect on Windows.
- The rows of a dataset are copied on the way, see "Prepared rows". After that, `/api/v1`
  never reads the original again, except to download it. The first endpoints still do, in
  the server itself, which is one reason why they are refused in production.
- 1,000 full PDF pages took about 5 seconds. An Excel file with a million cells took about
  25, and one of 58 MB about 80 while four other files were being read.
- Tests read files without a process, except those marked `real_process`.

## How methodology works

A project has experiments; each experiment has numbered methodology versions made of
structured requirements (`project_brain/requirements.py` defines the allowed values).

- Only a draft can be edited. To change an active version, create a new draft: it starts
  as a copy of the active version's verified requirements.
- Requirements entered by a researcher are verified. Extracted ones are suggestions until
  reviewed, and editing one resets its review.
- A measurement interval may name a variable. One without a variable is the default for
  every variable that has no interval of its own.
- Activating a draft archives the previous active version. Archived versions never change.
- Validation code should call `MethodologyService.get_verified()`.
- Services in `project_brain/` own the transaction; their repositories never commit.

## How requirements are suggested from documents

`POST …/methodology/versions/{version}/suggestions` with a `source_file_id` searches that
document's passages and adds what it finds to a draft.

- Every result is `extracted` and `suggested`. It never counts until a researcher verifies
  it, and a draft can't be activated while any suggestion is unreviewed.
- `source_quote` is the exact sentence it came from. Show it beside the suggestion.
- Fixed Python rules are used (`project_brain/candidates.py`), so nothing leaves the server
  and the same document always gives the same result.
- Searching again adds only what the draft doesn't have. Rejected ones don't come back.
- `skipped_sections` lists what was not searched: introductions, results, discussions and
  references describe other studies or outcomes, not the plan.

Known limits: the rules only know common English wordings. They miss requirements written
in other ways or in tables, and can misread a sentence. Finding nothing does not mean that
the document has no requirements. "15 plants per group" and "twice daily" are not suggested.

## How research context works

A research item belongs to a project, and optionally to one of its experiments. It holds
either written text or a reference to an uploaded file, never both.

- A reference stays on the exact file version chosen, even when a newer one is uploaded.
- Deleting an item never deletes the file.
- Research items are context only. Never use them as validation rules.
- `GET /api/projects/{project_id}/brain` combines experiments, active verified
  methodology and the newest research items.

## How datasets work

A dataset is one table (a CSV, or one Excel sheet) in one exact file version, registered
for one experiment. Registering it inspects it; nothing is saved if that fails.

- Values are read exactly as written: "None", "NA" and "007" are never converted.
- An inspection stores column names, counts and findings, never the data itself.
- Findings are observations. Deciding what is an error belongs to validation.
- Revised data becomes a new dataset that names the one it replaces.
- `TRUSAMPLE_MAX_DATASET_CELLS` limits the size, because the first endpoints inspect it
  during the request. A million cells took about 1 second for CSV and 7 to 13 for Excel.

## How column mapping works

Each dataset column can be given a role: `variable`, `sample_id`, `group`, `timestamp` or
`ignored`. ID, group and timestamp columns may also
hold a methodology variable.

- Only decisions confirmed by a researcher are stored. Suggestions are computed on read,
  and never count until confirmed.
- Mappings refer to variables by name, because requirement IDs change with every draft.
- If the methodology changes so that a decision no longer fits, it is marked
  `needs_confirmation`. Validation must not use it until it is confirmed again.
- Unit differences are reported, never converted.
- Saving replaces the whole mapping, so a validation run must record the mapping it used.

## How the working copy works

`PreparationService.build()` reads the original and returns typed columns in memory. It
is never saved, and validation should use it instead of reading files itself.

- Only confirmed `variable` and `timestamp` columns are converted, to numbers or dates.
  IDs, groups and undecided columns stay exactly as written.
- `changes` lists every change with every affected row. `originals` keeps each value as
  it was.
- A value that can't be converted with certainty is in `problems`, with the reason. In
  `values`, None means blank unless `problems` has the same index.
- Units are never converted.

## How validation works

This is about the first endpoints. For `/api/v1`, see "Validation runs and findings".

A validation run checks one dataset and records what it found. Registering a dataset
starts the first run; `POST .../datasets/{dataset_id}/validation-runs` starts another.
Earlier runs are never changed.

- Runs work on the in-memory working copy. The original is only read, and nothing is
  corrected or converted.
- `app/validation/general.py` checks missing data, duplicates, types and formats,
  outliers and inconsistent labels, whatever the methodology says.
- `app/validation/methodology.py` uses only `find_verified()` and confirmed columns. If
  something it needs is missing or unclear, it reports `requirement_not_checked`
  instead of a failure.
- Severity: `error` breaks a clear rule, `warning` needs the researcher's review and
  `information` is context. An outlier is always a warning, never an error.
- Each issue stores its rule, detection method, evidence and every affected row, plus the
  first 20 values. Issue lists show up to 100 rows; the single-issue endpoint shows all.
- Each run records the methodology version, column mapping and rule set it used. Increase
  `RULE_SET_VERSION` when a rule change can change findings.
- `checks` lists what could not run and why. `completed` does not mean "no problems".
- Runs happen during the request. One interrupted by a server crash stays `running`.

## How issue consolidation works

`GET .../validation-runs/{run_id}/report` combines the findings of both engines into one
list, with totals by severity. `IssueReportService.get()` gives the same report to other
backend code, such as the explanation engine.

- The report is worked out from the stored findings on each read. It never changes them.
- An issue keeps the ID, severity, rule, evidence, rows and requirement of its finding.
- Findings are merged only if everything about them matches. The one exception is a
  missed measurement reported for several variables with the same rows and gaps.
- Merged findings stay listed under `duplicates`, with their own ID and evidence.
- Only completed runs have a report, so a failed run never looks like clean data.
- Damaged findings stop the report instead of being left out.

## How explanations work

This is about the first endpoints. For `/api/v1`, see "Explanations of findings".

`POST .../validation-runs/{run_id}/explain` asks Claude to explain up to 10 issues of the
consolidated report; `GET .../explanations` returns every issue with its explanation.

- Set `TRUSAMPLE_ANTHROPIC_API_KEY` in `.env` to turn this on. Each request costs money,
  and nothing is sent to Anthropic without one.
- The person who asks must have agreed to it, see "Consent to AI explanations".
- Claude receives the names of the project and the experiment, the issues with their first
  20 rows and values, the verified requirements the run used, and matching research notes
  and passages. It never receives the dataset, file names or user IDs.
- Requests have the same maximum length as for `/api/v1`, see "Explanations of findings". If
  the issues alone are too long, fewer are explained at a time.
- Severity, evidence and rows always come from the validation results. Claude is not
  asked for them, so it can't change them.
- `app/explanation/checks.py` refuses an explanation with an unknown source, a number or
  citation that was not supplied, or a claim that data was changed.
- If Claude fails, the issues are marked `failed` and can be tried again. Findings and the
  report are not affected.
- Increase `PROMPT_VERSION` when the instructions change.

## How /api/v1 works

`/api/v1` is the API for the frontend, and uses the frontend's own names and values. The
first endpoints, under `/api/projects`, only exist with `TRUSAMPLE_LEGACY_API_ENABLED=true`,
in local development and tests.

- Base every body on `app/api/v1/schemas.py`: fields are camelCase and times are UTC, such
  as `2026-01-31T09:30:00.000Z`.
- Every error is `{"code": ..., "message": ...}`, with one of the frontend's six codes.
  Raise the usual errors; `app/api/v1/errors.py` translates them.
- Use `OwnProject` on every project route. Someone else's project is `not_found`, exactly
  like one that does not exist.
- To call the API from a browser on another address, set `TRUSAMPLE_CORS_ORIGINS`.

| Frontend method | Endpoint |
| --- | --- |
| `auth.signUp`, `resendVerification` | `POST /auth/sign-up`, `/auth/resend-verification` |
| `auth.confirmEmail`, `resetPassword` | `POST /auth/confirm-email`, `/auth/reset-password` |
| `auth.signIn` | `POST /auth/sign-in` |
| `auth.requestPasswordReset` | `POST /auth/request-password-reset` |
| `auth.signOut` | `POST /auth/sign-out` |
| `dashboard.getOverview` | `GET /dashboard` |
| `projects.list`, `create` | `GET`, `POST /projects` |
| `projects.get`, `update`, `remove` | `GET`, `PUT`, `DELETE /projects/{id}` |
| `projects.getOverview` | `GET /projects/{id}/overview` |
| `projects.listExperiments`, `addExperiment` | `GET`, `POST /projects/{id}/experiments` |
| `activity.list` | `GET /activity?projectId=&type=&page=&pageSize=` |
| `documents.list`, `upload` | `GET`, `POST /projects/{id}/documents` |
| `documents.get`, `remove` | `GET`, `DELETE /projects/{id}/documents/{documentId}` |
| `documents.reprocess` | `POST …/documents/{documentId}/reprocess` |
| `documents.downloadOriginal` | `GET …/documents/{documentId}/original` |
| `documents.addRequirement` | `POST …/documents/{documentId}/requirements` |
| `documents.decideRequirement` | `PUT …/documents/{documentId}/requirements/{requirementId}` |
| `documents.verify` | `POST …/documents/{documentId}/verify` |
| `datasets.list` | `GET /projects/{id}/datasets` |
| `datasets.register`, new dataset | `POST /projects/{id}/datasets` |
| `datasets.register`, new version | `POST …/datasets/{datasetId}/versions` |
| `datasets.getOverview` | `GET …/datasets/{datasetId}/versions/{version}?methodologyId=` |
| `datasets.listRows` | `GET …/versions/{version}/rows?page=&pageSize=` |
| `datasets.downloadOriginal` | `GET …/versions/{version}/original` |
| `datasets.setMapping` | `PUT …/versions/{version}/mappings` |
| `datasets.confirmSuggestedMappings` | `POST …/versions/{version}/mappings/confirm-suggested` |
| `datasets.prepareResearchSet` | `POST …/versions/{version}/research-set` |
| `validation.getSetup` | `GET …/versions/{version}/validation-setup?methodologyId=` |
| `validation.start`, `listRuns` | `POST`, `GET /projects/{id}/validation-runs` |
| `validation.getRun` | `GET …/validation-runs/{runId}` |
| `validation.getResults` | `GET …/validation-runs/{runId}/results` |
| `validation.getAffectedRows` | `GET /projects/{id}/findings/{findingId}/rows` |
| `validation.setReviewStatus` | `PUT /projects/{id}/findings/{findingId}/review` |
| `explanations.getConsent`, `giveConsent`, `withdrawConsent` | `GET`, `PUT`, `DELETE /ai-consent` |
| `explanations.get`, `generate` | `GET`, `POST …/validation-runs/{runId}/explanations` |
| `explanations.giveFeedback` | `PUT /projects/{id}/explanations/{explanationId}/feedback` |
| `reports.list`, `get` | `GET /projects/{id}/reports`, `…/reports/{reportId}` |
| `reports.generate` | `POST …/validation-runs/{runId}/reports` |
| `reports.download` | `GET …/reports/{reportId}/pdf` |

`app/workspace` works out every count from the stored records when it is asked for.

### Connecting the frontend

The frontend's adapter, `frontend/src/services/api/index.ts` on the branch `frontend`,
implements its `Services` with the endpoints above. The answers are exactly the frontend's
types, so the adapter only has to:

- send `credentials: "include"` with every request, and pass on `code` and `message` as a
  `ServiceError`. No answer at all is `unavailable`, and any other text is `unknown`.
- send only the fields that an endpoint knows. Others are refused, so a whole `Project`
  can't be sent back as a `ProjectInput`.
- leave out `experimentId` in an upload when it is null, and `methodologyId` in an address.
- upload with `XMLHttpRequest` and `withCredentials`, which reports progress.
- read the name of a download from `Content-Disposition` (`filename*=UTF-8''...`).

`tests/test_v1_journey.py` goes from the sign-up to the PDF, and tries every project
endpoint as a second person. A new endpoint needs a body there.

### Documents and requirements

An upload is a form with `file`, `category` and, unless it is about the whole project,
`experimentId`. It is stored at once and read by a background job (`app/documents`).

- A file with the same name, category and experiment is a new version. Case is ignored.
- Requirements are sentences. `suggestions.py` finds some with the fixed rules above, and
  the researcher confirms, rejects or adds them. Nothing is sent to Claude.
- `statements.py` works out what a sentence asks for and saves it as `interpretation`. A
  sentence that could mean several things gets none. Report that it was not checked: it
  must never count as met.
- A document can have up to 200 confirmed requirements (`MAX_CONFIRMED_REQUIREMENTS`). This
  is checked when one is added or confirmed, and before verifying. Suggestions are not
  limited, so none is dropped silently. Documents that were verified before stay usable.
- Reading a document again only replaces suggestions that nobody has decided on.
- A verified version never changes. To correct it, upload a new version.
- Deleting a document also deletes its original, unless other records use the file. Column
  decisions made for it and its passages in Research Sets go with it. A document that a
  validation run was made with can't be deleted.
- These documents are separate from the methodology versions and research items of the
  first endpoints, and so are their validation runs.

### Datasets and versions

An upload is a form with `file`, and for a new dataset also `name`, `experimentId` and
`description`. It is stored at once and read by a background job (`app/dataset/versions.py`).

- `NamedDataset` is what researchers call a dataset, and its ID never changes. Each upload
  is a `DatasetVersion`, numbered from 1. No upload replaces an earlier one.
- A name is used once in a project. Case is ignored.
- A version that could be read has a `Dataset` record, the table that mappings and
  validation runs refer to. The first endpoints call that record a dataset, and also add a
  version for it.
- The table starts at the first row that has a value. A workbook with data in several
  sheets fails with an explanation, because choosing one would be a guess.
- A file that can't be read stays stored as a failed version, with the reason.
- `profile.py` counts what the overview shows. "NA", "N/A", "NaN" and "null" count as
  missing there, but are always shown as written.
- Rows come from the prepared copy, so the last page of a large file is as fast as the first.

### Prepared rows

The process that reads a new dataset also copies its rows to
`{project}/rows/{version}/….rows` in the storage directory (`app/dataset/rows.py`): small
compressed blocks of JSON with an index, in which numbers, dates and formulas without a
result keep their type. Pages, previews, affected rows and validation runs read only that.

- The process writes to a file ending in `.part`. The server checks it, and renames it only
  if it is complete. The record is saved after that, under a lock, so that two attempts
  can't both count. Whatever fails deletes its file.
- What a stopped server leaves behind is deleted when its job is repeated. If a file is in
  use then, the daily cleanup tries again.
- A copy counts as storage of whoever uploaded the dataset. If it doesn't fit any more, the
  dataset fails and says so.
- `Dataset.rows_key` is empty until there is a copy. If the file is missing or damaged, the
  next request empties it and adds a job that makes a new one from the original. Until
  then, the dataset says that it is being prepared. A lack of storage never prevents this.
  If it fails, the dataset says why, and the daily cleanup tries again.
- `TRUSAMPLE_MAX_PREPARED_DATASET_BYTES` limits the size in memory, because a small Excel
  file can hold one long text a million times.
- Tables show 500 characters of a text, and the first 200 affected rows of a finding. The
  checks use whole texts, and a finding lists the numbers of all its rows.
- One person can request 3 tables of rows at the same time from each server.
- These endpoints don't start a validation run. The frontend does that itself.

### Column mappings and Research Sets

- `variable_mapping.py` links columns to the variables of one verified methodology
  document. It stores only decisions (`DatasetMapping`). Suggestions are worked out when
  they are shown, and must never count as confirmed.
- The same words are suggested, and sharing some words needs review. When names fit equally
  well, nothing is picked: every candidate needs review, or the column stays unmapped.
- Without a request, the overview uses the methodology used last for the version, then that
  of the dataset's latest run, then the one that matches most columns, then the newest.
  Saving never switches to another one.
- `research_set.py` searches the research context for the column names and the variables
  confirmed for them. It compares words only, and sends nothing to Claude. Passages are
  background for explanations, never a rule.
- `relevance` is higher for more and for rarer matches. It is not a probability.
- What researchers do is added to `PreparationEntry` and never changed. Use
  `DatasetVersionService.preparing()` for every such change.
- The first endpoints keep their own decisions (`ColumnMapping`), because those refer to
  other methodology records.

### Validation runs and findings

`app/checks` validates one version of a dataset. A run is saved at once and done by a
background job, one check after another. Nothing is sent to Claude.

- `general.py` holds General Data Validation, with the frontend's own rules.
  `methodology.py` compares the data with the confirmed requirements of one verified
  document. Increase `RULE_SET_VERSION` when a rule change can change findings.
- Only columns that a researcher confirmed are used, as they were when the run started.
  Undecided columns block the methodology checks.
- If a requirement, a name, a unit or a time column is unclear, the finding is
  `needs_review` and says why. It never counts as met, and never as an error.
- A met requirement is an `information` finding.
- Row numbers are those of the uploaded file, so the first row below the header is usually
  2. Blank rows and rows above the header count too.
- Nothing is corrected. "Suggested correction" in the evidence says what could be done.
- "Related research context" in the evidence names Research Set passages about the same
  column. It never changes a finding.
- Findings are saved only when all checks are done, and never change. Reviews are kept
  apart from them (`FindingReview`).
- One version has one run at a time. Runs are numbered over all projects.
- The dashboard and overviews also count the runs of the first endpoints. Only runs of
  `/api/v1` can be opened there.

### Explanations of findings

`app/explanation/findings.py` asks Claude to explain findings that a researcher chose. It
uses the same key, client and reliability checks as the first endpoints.

- Only `POST …/explanations` asks Claude, and each request costs money. It answers at once;
  background jobs do the work. Each one sends one group of up to five findings, saves the
  result, and adds the job for the next group in the same transaction. So others get a turn
  between the groups.
- The person who asks must have agreed to it, see "Consent to AI explanations".
- Claude receives the names of the project and the experiment, the findings with their
  evidence and first 20 row numbers, the confirmed requirements, and the Research Set
  passages about the same column. The evidence can hold single values. Claude never receives
  the dataset, file names or user IDs, but names written in values or texts are sent too.
- The instructions and the content together have at most 60,000 characters
  (`app/explanation/request_size.py`). The findings go first and are never shortened. Then,
  as long as there is space: the requirements they cite, the related passages (the best one
  of each finding first), and the other requirements. What doesn't fit is left out whole,
  each explanation says how much that was, and answers are only compared with what was sent.
- `ClaudeClient.ask` checks the length again right before sending, for every caller. If a
  request is too long, nothing is sent, its findings fail and are returned to the usage
  limit, and the next group goes on.
- Every success is a new version, with a copy of the passages it could use. A failure
  leaves earlier versions, findings and runs as they are, and can be tried again.
- A finding can only be requested once at a time, so nobody pays twice.
- Right before a group is sent, its findings are marked by replacing their `batch_id`. If
  the server stops then, nobody knows whether Claude got them. So they fail, count as usage
  and are not sent again, and the next group goes on. The researcher can ask again.
- The SDK does not repeat a request that failed, because that would send the same findings
  twice.
- If Claude can't be reached, takes too long or refuses the key, the rest of the request
  fails too, without asking again. An unreliable answer only fails its own finding.
- Feedback belongs to one version, and changes nothing else.
- Increase `RUN_PROMPT_VERSION` when the instructions change.

### Consent to AI explanations

Nothing is sent to Anthropic for someone who has not agreed to it.
`app/explanation/consent.py` enforces this for `/api/v1` and the first endpoints, whatever
the website shows.

- `GET`, `PUT` and `DELETE /ai-consent` read, give and withdraw the consent of the person who
  is signed in. `PUT` names the version of the text that was shown, and is refused if it is
  not the current one.
- It is checked when explanations are requested, in the same transaction, and again before
  each group of findings is sent, in the transaction that marks them. A group that is on its
  way can't be called back. Findings that were not sent fail with a reason and don't count
  as usage. This also ends requests from before if the person then agrees again.
- `ClaudeClient.ask` only accepts a `Consent`, which only that module creates.
- `ai_consents` keeps when each consent was given and ended. It is deleted with the account.
- Consent is personal. In a shared project, each member decides for their own requests.
- Before sending anything new to Anthropic, change the texts and increase `CONSENT_VERSION`
  together with `AI_DISCLOSURE_VERSION` in the frontend. Everyone is then asked again.
  `tests/test_v1_consent.py` fails if the request holds a new kind of data.

### Reports

`app/reports` describes a completed run in a PDF: its findings, its explanations, or both.

- `content.py` writes everything the report says when it is requested, and it is saved with
  the report. Later reviews, explanations and new names never change it.
- A background job prints the saved content with `pdf.py` and stores the file under
  `<project>/reports/` beside the original files. Downloads send that file.
- Repeating a report adds a version. Versions count per run and type. A report is only
  deleted together with its project.
- Reports with explanations use the newest version of each, and need at least one.
- At most 500 row numbers are listed per finding. Times are in UTC.
- The font covers Western European letters, Greek and common symbols. Other characters are
  printed as "?", and the PDF says so. The saved content keeps them.

### Accounts

`app/accounts` holds accounts, sessions and emailed links. `get_current_user_id` in
`app/api/dependencies.py` is the only place that decides who is asking, for every endpoint.

- The session is an HttpOnly cookie. The frontend must send requests with
  `credentials: "include"`, and its address must be in `TRUSAMPLE_CORS_ORIGINS`. Serve both
  from the same site, such as app.example.org and api.example.org.
- Changes that another website asks the browser to make are refused (`check_origin`).
- An account exists once its address is confirmed, with the link and the password from the
  sign-up. Anyone can sign up with any address, so the link alone is not enough. Links work
  once: 24 hours for a confirmation, 1 hour for a new password. A new password ends every
  session.
- These links open `/verify-email` and `/reset-password` of the frontend. The key is behind
  "#", which browsers do not send. `pages.py` still serves the two pages of older links.
- An email that can't be sent is tried up to three times within seconds, if the error is
  temporary. After that it has to be requested again. No account is created meanwhile.
- Passwords, links and sessions are stored as hashes only, and never logged.
- No answer tells whether an address has an account. The job that sends the email decides
  whether there is anything to send, so the time of an answer doesn't tell either.
- Per 15 minutes: 10 failed sign-ins per address and place, 50 per address, 100 per place,
  and 200 sign-ins of any kind per place. Per hour: 5 emails per address and place, 20 per
  address, 50 per place.
- A browser that an account signed in with has limits of its own, so that strangers can't
  lock the owner out. A second cookie recognises it. That cookie signs nobody in.
- At most 12 passwords are checked at once. More are refused with "Try again in a moment".
- Without a session, a request may have 20 KB. With one, 1 MB, and only uploads may be as
  large as `TRUSAMPLE_MAX_REQUEST_SIZE_BYTES`.
- `TRUSAMPLE_ENVIRONMENT` is `production` unless set otherwise. The app then doesn't start
  with `dev_header`, with emails in the log, or with the first endpoints or the API docs
  turned on, even if its addresses still say `localhost`.
- Once the frontend's or the API's address, or one in `TRUSAMPLE_CORS_ORIGINS`, is public,
  the app refuses the same options in `development` too, and in both an API address that is
  missing or without https.
- Behind a proxy, start uvicorn with `--forwarded-allow-ips` and the proxy's address.
  Otherwise everyone seems to come from the same place.

## How usage is limited

`app/usage.py` limits what each person, and everyone together, may use. The numbers are
settings; see `.env.example`.

- Storage and projects are counted as they are now, so deleting something makes room. A
  file belongs to whoever uploaded it, also the prepared rows of a dataset, a report to
  whoever requested it, and a project to each of its members.
- Uploads, runs, reports and explained findings are counted in `usage_events`. It refers to
  no project, so deleting one doesn't start the count again. Rows are deleted after a day.
- "Per hour" and "per day" mean the last 60 minutes and the last 24 hours.
- Reading a document again counts as an upload. Findings that Claude was never asked about,
  or refused because of an outage, are given back, also if the job fails.
- If a request for explanations doesn't fit in what is left, as many findings as fit are
  explained, those without an explanation first. The answer's `leftOut` counts the others.
- Call the `add_` methods last in the transaction that saves the record. They lock the row
  of `usage_lock`, so that simultaneous requests can't exceed a limit together.
- A limit for everyone writes `Limit for everyone reached` to the log as an error. Watch
  for it. Also set a spend limit at Anthropic, because these count findings and not money.
- The first endpoints limit files and projects, but not runs or explanations. They don't
  exist in production.

## How a project is deleted

`DELETE /api/v1/projects/{id}` deletes a project with everything in it, and can't be undone
(`project_brain/deletion.py`). Single runs and activity can't be deleted.

- All records go in one transaction. The tables are found by following foreign keys that
  are never empty, so a new table is included by itself.
- A background job then deletes the project's folder in the storage directory. Keep every
  file of a project in that folder. If a file stays in use, the daily cleanup tries again.
  A single document's file is deleted the same way.
- `retired_numbers` remembers the highest run and report numbers that were deleted, because
  a downloaded PDF may still name them. Get new numbers from `database/numbers.py`.
- A job that is still working on the project finds nothing to save its result to.

## How an account is deleted

`POST /api/v1/auth/delete-account` needs the password again (`accounts/deletion.py`), at most
10 times per 15 minutes and account.

- Projects without another member are deleted as above. Shared ones stay with all their
  files, and only the membership goes. What the person did in them stays marked with an ID
  that leads to nobody.
- The request repeats how many projects the person was told will be deleted and will stay
  (`GET /api/v1/auth/account`). If that is different now, nothing is deleted.
- Everything goes in one transaction, or nothing does. It starts with an UPDATE of the
  account that changes nothing. On SQLite that makes every other change wait, so nothing
  can change between looking and deleting. Creating a project starts the same way, so none
  is made for an account that is gone.
- Records of consent and accepted terms are deleted with the account.
- Usage records stay until they expire, so that signing up again doesn't start the limits
  for everyone again.

## How expired records are cleaned up

`app/cleanup.py` adds a `clean_up` job once per day (UTC). Every server checks for it when
it starts and every hour. The job's ID follows from the date, so the database refuses a
second one.

- It deletes sign-ups after 7 days, expired sessions and known browsers, sign-in attempts
  after 1 hour, and usage records after 1 day. Expired records can't be used in the
  meantime either.
- It starts failed deletions of files again. A file is only deleted if no record refers to
  it any more, and trying again is harmless.
- It deletes finished and failed jobs after 30 days.
- Doing it twice is harmless, which could happen if a server freezes.
- These periods are stated in the Privacy Policy. Change it with them, also when
  `TRUSAMPLE_SESSION_DAYS` is not 14.

## How background jobs work

`app/jobs` runs work that takes longer than a request. Jobs are rows in the `jobs` table,
done by threads inside the application.

- Each kind belongs to a lane with workers of its own: `email`, `files`
  (`TRUSAMPLE_FILE_WORKERS`), `explanations` (`TRUSAMPLE_EXPLANATION_WORKERS`) or `general`
  (`TRUSAMPLE_JOB_WORKERS`). So slow files can't delay a password reset, and waiting for
  Claude delays neither a validation nor a deletion.
- In each lane, of all jobs added with the same `user_id`, one runs at a time, and users
  take turns. Files, validation runs, reports and explanations are added this way.
- With several servers and PostgreSQL, two of them may rarely start jobs of the same person
  at the same moment. So a job must not rely on being the only one.
- Register each kind in `create_app()`. Add a job in the same transaction as the record it
  is about, and call `record_activity()` in the transaction of the change it describes.
- If the server stops during a job, the job is started again about a minute later. Doing it
  twice must therefore be harmless. After three interrupted attempts it fails.
- A job that raises an error fails at once, and `on_failure` marks its record as failed.
- `payload` holds IDs only.

## How PostgreSQL is used

`app/database/connection.py` opens the database. In production, it must be PostgreSQL.

- Each server has up to `TRUSAMPLE_DATABASE_CONNECTIONS` connections. A request waits up to
  10 seconds for one, and gives it back before its answer is sent, so slow downloads don't
  keep any.
- A transaction waits up to 15 seconds for records that another one is changing. The address
  can choose other limits, such as `?options=-c%20lock_timeout%3D30s`.
- If two transactions wait for each other, PostgreSQL undoes one of them (a deadlock).
  Uploading a file and deleting a project try again then.
- Whenever the database stays busy, nothing is saved, and the answer is 503 with "TruSample
  is busy right now. Try again."

## Changing the database

- After changing models: `python -m alembic revision --autogenerate -m "description"`.
