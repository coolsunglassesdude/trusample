# Backend integration notes

The frontend currently runs on a simulated backend in the browser. This file records what a real
backend needs to supply. It lists capabilities, not endpoints: no API routes have been agreed yet.

## How to connect

1. Write an adapter that implements `Services` from `src/services/contracts.ts`.
2. Map every failure to a `ServiceError` code from `src/services/errors.ts`.
3. Assign the adapter to `appServices` in `src/services/index.ts`. Screens need no changes.
4. Remove `mockServices` and `previewStore` from `src/services/mock/`, which are then unused.
5. Once uploaded documents are analysed, reword the two messages that say they are not yet: in
   `src/components/project-brain/requirement-review.tsx` and
   `src/components/datasets/research-set-panel.tsx`.

Keep the rest of `src/services/mock/`: Demo Mode runs on it. See "Demo Mode" below.

Every call for a document, dataset, run, explanation or report includes the project id. An id that
belongs to another project must fail with `not_found`.

## Capabilities needed (Screens 1 to 9 and accounts)

| Capability | Contract | Notes |
| --- | --- | --- |
| Accounts | `auth.*` | Not operational yet; see "Accounts" below |
| Dashboard overview | `dashboard.getOverview` | Totals, recent projects, activity and runs. `issuesRequiringReview` follows the issue rule below |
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
| Read findings | `validation.getResults` | Severity, evidence, rule, affected rows and the verified requirement |
| Show affected rows | `validation.getAffectedRows` | Row numbers and unchanged values from the working copy |
| Record a review status | `validation.setReviewStatus` | Stored apart from the finding, which must never change |
| Read explanations | `explanations.get` | Read-only. Must never start a request to Claude |
| Generate, retry or regenerate | `explanations.generate` | Only on the researcher's click; every success is a new version |
| Give feedback | `explanations.giveFeedback` | Attached to one explanation version |
| List and read reports | `reports.list`, `reports.get` | Every version; details carry the summary and preview content |
| Generate a report | `reports.generate` | Save the exact dataset, methodology and run; a repeat is a new version. Refuse AI report types without explanations |
| Download a report | `reports.download` | The PDF as it was generated, also after later reviews or explanations |

While a document or dataset is processing, a validation run is active, or explanations or a report
are being generated, the frontend reloads them every 1.5 seconds.

Findings are exported as CSV and explanations as Markdown. Both files are built in the browser from
loaded data. An explanation must name the model that wrote it in `generatedBy`.

`fetch` cannot report upload progress in every browser. An adapter that needs a real progress bar can
use `XMLHttpRequest` for the two upload calls.

### What the mock does and does not do

- Outside Demo Mode it starts empty. Its records are in `localStorage` (`trusample.app.*`) and its
  files in IndexedDB (`trusample.app.files`), for everyone who uses the same browser.
- It reads uploaded CSV files up to 5 MB for the preview, column profiles and mapping suggestions.
  It does not read workbooks or documents.
- It never checks data. Runs on the sample datasets replay findings written for those tables in
  `src/services/mock/sample-findings.ts`. Runs on uploaded files, or against methodology without
  sample results, are refused with a reason instead of reporting no findings.
- It never contacts Claude. Explanations are prewritten text chosen by the kind of check, in
  `src/services/mock/sample-explanations.ts`, and each one is labelled as sample text.
- It writes real PDF files from the saved report content in `src/services/mock/pdf.ts`. They use the
  fonts built into PDF readers, so characters outside Western European alphabets print as "?".
- It never invents requirements for an uploaded document or passages for an uploaded paper.
- Google Drive and OneDrive are not simulated.

## Upload rules

| Upload | Accepted types |
| --- | --- |
| Datasets | CSV, XLSX |
| Methodology | PDF, DOCX, TXT |
| Research context | PDF, DOCX, TXT, CSV, XLSX |

Every file must hold at least 1 byte and at most 50 MB, counted as 50 x 1024 x 1024 = 52,428,800
bytes. Unsupported types, empty files and larger files are refused with a reason. `findFileProblem`
in `src/utils/files.ts` holds the rules. The upload controls and the simulated services both call
it, so a direct service call is refused too. The backend must enforce the same rules itself, and
should also check that the content matches the extension, which the frontend does not do.

## Accounts

The Sign In, Sign Up, Forgot Password and Email Verification screens exist, but **authentication is
not operational**. `src/services/mock/auth.ts` refuses every request, keeps nothing and sends no
email. The nine app screens stay open to everyone and do not link to the account screens. The
landing page at `/` does.

To connect it, implement `AuthService` and set `available` to `true`. The notice on the account
screens then disappears.

Still to build with the backend:

- **`/reset-password`**: the page behind the link in the password-reset email, where a new password
  is chosen. Until it exists, a reset cannot be completed.
- Confirming the link in the verification email. Verification uses a link, not a code.
- Sessions, sign-out, protecting the app screens, and a link to `/sign-in` when a request fails
  with `unauthenticated`.
- The final password rule. The frontend asks for at least 8 characters for now.

## Demo Mode

"Try Interactive Demo" on the landing page opens `/demo`, which starts a demo and shows the normal
app screens in it. The demo stays simulated after a backend is connected. It is the only place with
sample data.

- `src/services/index.ts` chooses between `appServices` and the demo's services on every call.
  `auth` always comes from `appServices`, so a demo never signs anyone in.
- The demo belongs to one browser tab. Its records are in `sessionStorage` (`trusample.demo.*`), and
  files added in it are in an IndexedDB database of its own, `trusample.demo.files`.
- The demo's services hold no reference to the application's services or storage. Work that is still
  running when the demo ends is refused.
- `/demo/exit` ends the demo and deletes its data. Opening an account screen ends it too.
- The guided walkthrough (`src/components/demo/walkthrough.tsx`) follows the sample dataset "Pot
  Biomass Harvest" through the normal screens. It reads progress through `services` and never acts
  for the visitor. `data-tour` attributes on a few controls only mark what it outlines.

When the app screens are protected, let a tab in Demo Mode through without a session. The server
cannot see the mode, because it is kept in the tab, so that check belongs in the browser. The
backend must still require a session for every request; the demo sends none.

## Landing page

The landing page describes the intended product, including parts that need the backend. Documentation,
Support, Privacy Policy and Terms of Service in `src/components/landing/landing-footer.tsx` show as
"Coming soon" until they have an `href`.

## Decided

| Question | Decision |
| --- | --- |
| Which project statuses exist? | Active (work is under way), Paused (on hold, expected to continue), Completed (work has ended). A status only informs and never locks a project |
| What counts as an open finding or an issue requiring review? | Errors, warnings and needs-review findings in the latest completed run of each dataset, unless marked Reviewed or Not applicable. Information findings never count, but stay visible in the results |
| Which files are accepted, and how large? | See "Upload rules" |
| Can reports be deleted? | No. Every version is kept, including failed ones |
| Is sign-in part of the MVP? | Only the screens. See "Accounts" |

## Decisions to confirm

The blueprint leaves these open. Each has a working assumption in the frontend.

| Question | Current assumption |
| --- | --- |
| Which research categories exist? | Fixed list in `src/types/project.ts` |
| How is an experiment created? | "Add Experiment" on the project workspace |
| When does Project Brain need review? | Any document failed processing or has unverified requirements |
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
| Which findings are sent to Claude? | All findings without an explanation, or one chosen finding |
| When does an explanation have insufficient evidence? | When no Research Set passage relates to the finding |
| Which feedback counts as needing further investigation? | The newest feedback for the finding, on any version |
| Which explanations does a report include? | The newest version of each. Findings without one are left out of the AI part and counted |
| Do reports carry the researcher's review? | Yes, as it was when the report was generated |
| Can feedback be changed? | Yes. It replaces the earlier feedback on that version |
