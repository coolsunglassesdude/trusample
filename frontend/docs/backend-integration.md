# Backend integration notes

The frontend currently runs on a simulated backend in the browser. This file records what a real
backend needs to supply. It lists capabilities, not endpoints: no API routes have been agreed yet.

## How to connect

1. Write an adapter that implements `Services` from `src/services/contracts.ts`.
2. Map every failure to a `ServiceError` code from `src/services/errors.ts`.
3. Assign the adapter in `src/services/index.ts`. Screens need no changes.
4. Delete `src/services/mock/` and `src/components/demo/`, and remove `SampleDataButton` from
   `src/components/layout/app-shell.tsx`.

## Capabilities needed so far (Screens 1 and 2)

| Capability | Contract | Notes |
| --- | --- | --- |
| Dashboard overview | `dashboard.getOverview` | Totals, recent projects, activity and runs |
| List projects | `projects.list` | Includes counts and last activity; filtered in the browser |
| Read a project | `projects.get` | Must report a missing project as `not_found` |
| Project overview | `projects.getOverview` | Statistics, experiments, Project Brain status, uploads, runs |
| Create or edit a project | `projects.create`, `projects.update` | Return the saved project |
| Add an experiment | `projects.addExperiment` | |
| List activity | `activity.list` | Paged, filtered by project and type |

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
