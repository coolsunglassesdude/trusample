# Backend integration notes

The frontend currently runs on a simulated backend in the browser. This file records what a real
backend needs to supply. It lists capabilities, not endpoints: no API routes have been agreed yet.

## How to connect

1. Write an adapter that implements `Services` from `src/services/contracts.ts`.
2. Map every failure to a `ServiceError` code from `src/services/errors.ts`.
3. Assign the adapter in `src/services/index.ts`. Screens need no changes.
4. Delete `src/services/mock/` and `src/components/demo/`, and remove `SampleDataButton` from
   `src/components/layout/app-shell.tsx`.

## Capabilities needed so far (Screens 1 to 6)

| Capability | Contract | Notes |
| --- | --- | --- |
| Dashboard overview | `dashboard.getOverview` | Totals, recent projects, activity and runs |
| List projects | `projects.list` | Includes counts and last activity; filtered in the browser |
| Read a project | `projects.get` | Must report a missing project as `not_found` |
| Project overview | `projects.getOverview` | Statistics, experiments, Project Brain status, uploads, runs |
| Create or edit a project | `projects.create`, `projects.update` | Return the saved project |
| List and add experiments | `projects.listExperiments`, `projects.addExperiment` | |
| List and read documents | `documents.list`, `documents.get` | Details include extracted requirements |
| Upload a document | `documents.upload` | Reports progress; processing continues after it resolves |
| Reprocess or delete a document | `documents.reprocess`, `documents.remove` | Keep earlier decisions; refuse to delete documents that runs refer to |
| Review methodology | `documents.addRequirement`, `documents.decideRequirement`, `documents.verify` | Verifying locks that version |
| List dataset versions | `datasets.list` | Every version, not only the latest |
| Register a dataset | `datasets.register` | New dataset or new version; never overwrites |
| Download an original file | `documents.downloadOriginal`, `datasets.downloadOriginal` | Must return the exact bytes uploaded |
| List activity | `activity.list` | Paged, filtered by project and type |
| Inspect a dataset version | `datasets.getOverview` | Summary, preview, column profiles, mappings, log, Research Set, readiness |
| Page through the working copy | `datasets.listRows` | Read-only, in file order |
| Map columns to methodology variables | `datasets.setMapping`, `datasets.confirmSuggestedMappings` | Log every decision; return the updated overview |
| Prepare the Research Set | `datasets.prepareResearchSet` | Passages with document, version, page and retrieval details |
| Validation settings | `validation.getSetup` | Applicable methodology, covered requirements, and why an engine cannot run |
| Start a run | `validation.start` | Save the run before returning; record versions, checks and mappings |
| Follow and list runs | `validation.getRun`, `validation.listRuns` | Status and finding counts per check while running |

While a document or dataset is processing, or a validation run is active, the frontend reloads it
every 1.5 seconds.

`fetch` cannot report upload progress in every browser. An adapter that needs a real progress bar can
use `XMLHttpRequest` for the two upload calls.

### What the mock does and does not do

- It reads uploaded CSV files up to 5 MB for the preview, column profiles and mapping suggestions.
  It does not read workbooks or documents.
- It never checks data. Runs on the sample datasets replay findings written for those tables in
  `src/services/mock/sample-findings.ts`. Runs on uploaded files, or against methodology without
  sample results, are refused with a reason instead of reporting no findings.
- It never invents requirements for an uploaded document or passages for an uploaded paper.
- Google Drive and OneDrive are not simulated.

## Decisions to confirm

The blueprint leaves these open. Each has a working assumption in the frontend.

| Question | Current assumption |
| --- | --- |
| Which project statuses exist? | Active, Paused, Completed |
| Which research categories exist? | Fixed list in `src/types/project.ts` |
| How is an experiment created? | "Add Experiment" on the project workspace |
| What counts as an open finding or an issue requiring review? | Unresolved findings in the latest completed run of each dataset |
| When does Project Brain need review? | Any document failed processing or has unverified requirements |
| Is sign-in part of the MVP? | No. The app opens on the Dashboard |
| Which document formats are accepted? | Methodology: PDF, DOCX, TXT. Research context: also CSV, XLSX |
| How large can a file be? | 50 MB, set in `src/utils/files.ts` |
| What happens when a file with the same name is uploaded again? | Same category and experiment: a new document version. Datasets: the researcher chooses |
| Can a researcher add requirements by hand? | Yes, while the document awaits review |
| Can verified methodology change? | No. Upload a new version |
| How are workbooks with several sheets represented? | Open in the blueprint. One workbook is one dataset for now |
| Which rules decide a mapping status? | Same name, ignoring case, separators and units: Suggested. One shared word: Needs review |
| Must every column be mapped? | No. Suggested and Needs review columns must be decided; the rest may stay unmapped |
| Can methodology checks run with undecided mappings? | No. General Data Validation still can |
| Where do methodology variables come from? | Confirmed "Required variables" requirements, split at commas and "and" |
| Which methodology is preselected? | The one used last with the dataset, otherwise the closest match by column names |
| Do mappings carry over to a new dataset version? | No. Each version is confirmed again |
| Which values count as missing? | Blank cells, NA, N/A, NaN and null. They are shown as written |
| Which preparation steps are required? | Only creating the working copy. Nothing is standardised or converted yet |
| Can one dataset version have two runs at once? | No |
