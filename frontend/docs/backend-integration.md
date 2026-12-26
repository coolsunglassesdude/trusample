# Backend integration notes

The frontend currently runs on a simulated backend in the browser. This file records what a real
backend needs to supply. It lists capabilities, not endpoints: no API routes have been agreed yet.

## How to connect

1. Write an adapter that implements `Services` from `src/services/contracts.ts`.
2. Map every failure to a `ServiceError` code from `src/services/errors.ts`.
3. Assign the adapter in `src/services/index.ts`. Screens need no changes.
4. Delete `src/services/mock/` and `src/components/demo/`, and remove `SampleDataButton` from
   `src/components/layout/app-shell.tsx`.

## Capabilities needed so far (Screens 1 to 4)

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

While any document or dataset is processing, the frontend reloads the list every 1.5 seconds.

`fetch` cannot report upload progress in every browser. An adapter that needs a real progress bar can
use `XMLHttpRequest` for the two upload calls.

Not simulated: reading file contents, extracting requirements, Google Drive and OneDrive. The mock
never invents requirements for an uploaded file.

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
