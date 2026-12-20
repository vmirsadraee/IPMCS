# IPMCS --- Development Status & Handoff

**Last updated:** 2026-10-27\
**Project root:** `/mnt/c/react/ipmcs`\
**Git branch:** `main`\
**Remote status:** `main` tracks `origin/main`

## 1. Purpose and Working Principles

This document is the handoff point for continuing IPMCS development.
Continue from the repository's actual state; do not restart completed
work, repeat diagnostics whose results are already known, or make
unrelated changes.

IPMCS is intended to become a professional, resume-worthy Project
Management Control System informed by established project-control
practices and NASA handbooks. Priorities are correctness,
maintainability, data integrity, traceability, reliable execution logic,
and sound engineering---not speed at the expense of quality.

Keep work incremental. State one clear next objective, inspect only
relevant code, preserve working functionality, test the changed
behavior, and update this document at meaningful milestones. Distinguish
clearly between implemented, functionally verified, committed, and
planned work.

## 2. Current Verified Status

### Diagnostics

The latest run of `tools/check-project.sh` completed without failures.

  Check                         Latest result
  ----------------------------- -------------------------------------
  `git diff --check`            Passed
  Frontend lint                 Passed with 6 warnings and 0 errors
  Frontend production build     Passed
  Backend Python syntax check   Passed
  Backend health endpoint       Healthy

Frontend production build was successful with Vite 8.2.2. These checks
do not prove that every runtime workflow, API integration, or business
rule is correct.

### Task date persistence

The WBS response previously omitted task date fields. The response
schema and WBS response builder have been updated to include
`planned_start`, `planned_finish`, `actual_start`, and `actual_finish`.

A functional test passed for one case: - Project ID: `3` - Task ID:
`54` - Task code: `t-002-3-concreet` - Task name: `concreet` -
`actual_finish` was set to `2026-10-30`. - The WBS API returned the
updated value. - After closing and reopening Task Details, the date
remained visible.

This verifies that specific date workflow only. Other date combinations,
clearing an existing date, and broader Schedule behavior have not been
verified.

## 3. Current Git Working Tree

The latest known working-tree state contains these modified tracked
files:

-   `backend/main.py`
-   `backend/schemas.py`
-   `docs/DEVELOPMENT_STATUS.md`
-   `frontend/src/pages/ProjectDetails.css`
-   `frontend/src/pages/ProjectDetails.jsx`

Known untracked paths:

-   `backend/backups/`
-   `backend/main.py.save`
-   `backend/schemas.py.save`
-   `tools/` (includes `tools/check-project.sh`)

This is the last reported state; run `git status --short --branch`
before any staging or commit because the repository may have changed
since this document was updated.

**Git safety rules:** - Do not use `git add .`. - Do not stage backup
files or `.save` files. - Do not delete backups or restore tracked files
without explicit review. - No new commit or push has been confirmed for
the current changes. - The previously recorded commit was `352988a`
(`Add task execution constraints`); verify current history rather than
assuming it is still `HEAD`.

## 4. Current Implementation Context

### Backend and application

The application uses React on the frontend and FastAPI with SQLAlchemy
and SQLite on the backend. The backend health endpoint has returned
healthy in the latest reported check. Existing execution logic,
dependencies, readiness calculations, progress calculations,
constraints, and execution reports must be preserved unless a focused
investigation proves a change is needed.

### WBS and Task Details

`frontend/src/pages/ProjectDetails.jsx` is the main current review
target. The current diff is large and requires a focused review for
accidental deletions, duplicated logic, and regressions before
committing. `frontend/src/pages/ProjectDetails.css` also has a
substantial associated diff.

Task Details includes editable task properties, including status,
progress type, weight, notes, and planned/actual dates. The frontend
saves through `PUT /api/tasks/{task_id}` and refreshes WBS/project
progress after a successful update.

The Schedule tab is still a placeholder for a fuller schedule-management
workflow. Date fields currently appear in Task Details; do not describe
the Schedule tab as fully implemented.

### Execution constraints

The frontend integrates the following endpoints:

-   `POST /api/tasks/{task_id}/execution-constraints`
-   `GET /api/tasks/{task_id}/execution-constraints`
-   `PUT /api/execution-constraints/{constraint_id}`

The constraint workflow supports loading constraints, adding one,
changing its status, and refreshing execution state. Earlier testing
reported that adding a constraint and resolving it worked. Review
current behavior if the relevant code changes; do not assume every
recent UI change has been tested.

### Dependencies and readiness

The backend has previously implemented task dependencies with
predecessor/successor relationships and dependency types `FS`, `SS`,
`FF`, and `SF`, plus non-negative lag days. The dependency model
enforces same-project and circular-dependency validation and refreshes
task execution/readiness state after changes. Preserve this logic when
working on the UI.

### Execution reports

Quantity-based tasks use execution reports and an as-of-date summary.
The implementation supports creating reports, correction with a reason,
history, duplicate task/date validation, and retention of the opening
baseline, as recorded in earlier development checkpoints. Verify current
integration before changing this area.

## 5. Latest Frontend Lint Warnings

The latest lint run reported six warnings and no errors:

1.  `src/pages/Projects.jsx:45` --- state update initiated by an effect.
2.  `src/context/LanguageContext.jsx:204` --- mixed component and
    non-component exports.
3.  `src/components/ProjectForm.jsx:25` --- state update initiated by an
    effect.
4.  `src/pages/TaskExecutionReports.jsx:102` --- state update initiated
    by an effect.
5.  `src/pages/ProjectDetails.jsx:397` --- state update initiated by an
    effect in `TaskDetails`.
6.  `src/pages/ProjectDetails.jsx:126` --- missing `translate`
    dependency in a `useEffect`.

These are warnings, not lint errors. Do not make unrelated refactors
solely to eliminate them. During the focused `ProjectDetails` review,
determine whether its two warnings indicate a real correctness issue;
fix only if justified and keep the change narrow.

## 6. Next Steps

### Step 1 --- Review the frontend diff

Review `frontend/src/pages/ProjectDetails.jsx` and
`frontend/src/pages/ProjectDetails.css`. Focus on: - Accidental deletion
or duplication of JSX and handlers. - Task edit/save behavior and
selected-task refresh. - Child-task creation and WBS branch expansion. -
WBS and project-progress refresh after relevant operations. -
Execution-constraint creation and status updates. - Whether the large
diff includes unrelated changes. - The two `ProjectDetails.jsx` lint
warnings, without unrelated refactoring.

Do not rewrite the whole component. Compare the diff with the current
implementation and Git history where useful, and preserve known working
behavior.

### Step 2 --- Run targeted functional tests

After reviewing the diff, test the affected workflows in the running
application: - Edit and save ordinary task fields. - Edit and save
planned and actual dates. - Reopen Task Details and verify the saved
values. - Create a child task and verify the WBS selection/expansion
behavior. - Add an execution constraint and change its status. - Confirm
WBS and project progress refresh appropriately.

The `actual_finish` persistence case for task `54` has already passed;
do not repeat it unless the code changes or a regression is suspected.
Record untested cases honestly.

### Step 3 --- Re-run checks when justified

Use `bash tools/check-project.sh` after relevant code changes or after
the focused review. The latest run passed all checks with six lint
warnings and no errors. Avoid repeating the same diagnostics without a
code change or a specific reason.

### Step 4 --- Review and commit a stable milestone

Only after code review and relevant functional tests: 1. Review
`git diff --check` and `git diff --stat`. 2. Inspect the final diff. 3.
Stage explicitly selected intended files. 4. Exclude `backend/backups/`,
`backend/main.py.save`, and `backend/schemas.py.save`. 5. Commit only if
the selected changes form a coherent, tested milestone. 6. Verify the
commit, then push only when appropriate.

Do not commit or push prematurely.

## 7. Development Direction

IPMCS execution control should not center on Priority. The core model
should prioritize:

-   WBS hierarchy.
-   Task status and weighted progress.
-   Quantity tracking and progress history.
-   Multiple predecessors and dependency types.
-   Execution constraints.
-   Readiness states such as Ready and Blocked.
-   Traceable execution reports and corrections.

Priority may remain a task attribute, but it is not a substitute for
dependency logic or execution readiness.

The Project Details interface is intended to become a Project Control
Center with Overview, WBS, Schedule, Resources, Costs, and Reports.
Desktop and mobile layouts should support their respective workflows
rather than merely compressing the desktop UI.

## 8. Progress and Data-Integrity Principles

The intended execution model is hierarchical:

-   Leaf tasks are the execution cells where actual progress is
    recorded.
-   Leaf-task progress comes from a defined method, such as manual
    percentage or quantity-based calculation.
-   Parent-task progress is derived from children using approved
    weighting rules.
-   A parent must not accept independent progress entry when its
    authoritative value is calculated from its children.
-   Project progress follows the approved WBS roll-up rules.
-   Quantity, weight, baseline, actual progress, and execution reports
    must have explicit meanings.
-   Corrections must preserve the required audit history.
-   Validation must prevent inconsistent weights, duplicate reports,
    invalid quantities, and unintended overwriting of historical
    information.

Before changing calculation behavior, inspect the current models,
schemas, endpoints, calculation functions, and tests. Document any gap
between intended rules and actual implementation.

## 9. Data Architecture and Performance Direction

The system should be designed to support future growth to many projects,
each potentially containing several thousand WBS activities. Keep these
concepts logically distinct:

-   Project and WBS master data.
-   Planned quantities and approved execution baseline.
-   Actual execution reports and report corrections.
-   Progress and readiness calculations.
-   Historical records and dashboard summaries.

Use appropriate indexes, transactions, batch processing, and incremental
recalculation where justified. Avoid recalculating every task in every
project when only a limited part of the execution network has changed.

SQLite remains the current development database. Evaluate PostgreSQL for
production-scale multi-user workloads when supported by requirements and
performance tests. Do not migrate prematurely.

Future nightly processing should include validation, duplicate
detection, consistent transactions, recalculation of affected tasks and
successors, and reliable publication of updated summaries. Failed or
partial processing must not silently produce misleading project
progress. Establish performance targets and verify them with
representative load tests rather than theoretical record counts.

## 10. Collaboration and Tooling Rules

1.  Start from this handoff and the actual repository state.
2.  Give one clear next action at a time.
3.  Do not repeatedly request checks whose results are already known.
4.  Use `tools/check-project.sh` for routine validation when relevant.
5.  Separate verified facts from assumptions and planned work.
6.  For code changes, provide complete updated files when appropriate,
    explain changes, identify relevant line numbers, and give concise
    test steps.
7.  Avoid unrelated refactors and rushed edits.
8.  Preserve stable milestones in Git, but commit only after review and
    testing.
9.  Keep terminal commands short and avoid unnecessarily large outputs.
10. Never assume a planned feature is implemented merely because it
    appears in a handoff.

## 11. Historical Handoff --- 2026-10-21

This section records the investigation as it stood on 2026-10-21. Its
statements describe the state at that time and are retained for
historical context.

### Focus at that time

Task Details editing workflow: planned and actual dates appeared not to
behave correctly in the UI after saving.

### Findings recorded then

-   Frontend file: `frontend/src/pages/ProjectDetails.jsx`.
-   Backend file: `backend/main.py`.
-   Schema file: `backend/schemas.py`.
-   Task update endpoint: `PUT /api/tasks/{task_id}`.
-   Project WBS endpoint: `GET /api/projects/{project_id}/wbs`.
-   The frontend form initialized the four date fields and sent them
    using expected API field names.
-   `TaskUpdate` defined the date fields.
-   The update endpoint assigned non-null date values and committed the
    transaction.
-   A direct Swagger test updated `planned_start` for the target task.

Target task recorded: - Project ID: `3` - Task ID: `54` - Task code:
`t-002-3-concreet` - Task name: `concreet` - Parent task ID: `51`

The Swagger test used `PUT /api/tasks/54` with
`{"planned_start": "2026-10-21"}` and returned HTTP 200. The response
returned the updated date, confirming that the endpoint accepted and
persisted that value.

An earlier test using `parent_task_id: 0` returned
`404 Parent task not found`; that test was invalid and did not establish
a date-storage failure.

At the time, the WBS response was found to omit the four date fields.
The next task then was to add those fields to `WBSTaskResponse`,
populate them in the WBS response, and retest the UI. This work has
since been completed and is described in the 2026-10-27 handoff below.

## 12. Historical Handoff --- 2026-10-27

### Task date persistence --- implemented and verified for one case

The WBS response had been missing planned and actual task date fields.

Changes made: - `backend/schemas.py`: added `planned_start`,
`planned_finish`, `actual_start`, and `actual_finish` to
`WBSTaskResponse`, each nullable with a default of `None`. -
`backend/main.py`: populated these four fields in the `get_project_wbs`
response.

Functional verification: - Project ID: `3`. - Task ID: `54`
(`concreet`). - Changed `actual_finish` to `2026-10-30`. - The WBS API
returned the updated date. - After closing and reopening Task Details,
the updated date remained visible.

This confirms that date workflow for that test case only. Other date
combinations and clearing an existing date remain untested.

### Validation completed after the change

-   Backend health endpoint: healthy.
-   Python syntax check for `backend/schemas.py` and `backend/main.py`:
    passed.
-   `git diff --check`: passed.
-   Frontend production build: passed.
-   Frontend lint: six warnings, zero errors.
-   `tools/check-project.sh` was executed after the date-field changes;
    all checks passed with six lint warnings and no errors.

### Git and handoff status

The latest reported working tree includes modified backend, frontend,
and documentation files, plus untracked backup files and
`tools/check-project.sh`. The exact state must be rechecked before
staging because it can change.

No new commit or push has been confirmed.

### Next action from this handoff

Review the large `ProjectDetails.jsx` and CSS diffs for unintended
deletions or unrelated changes, then test the affected workflows.
Preserve all working changes, keep backups out of Git, and update this
document only with verified outcomes.
