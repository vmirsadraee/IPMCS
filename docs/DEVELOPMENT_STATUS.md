# IPMCS --- Development Status & Handoff

**Last updated:** 2026-12-21\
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

### Working-day calendar

The simple working-day calendar is implemented and
functionally verified.

- Saturday through Thursday are working days.
- Friday is a non-working day.
- Duration represents a positive integer number of working days.
- The start date counts as the first day if it is a working day.
- A non-working start date is skipped during calculation.
- Planned finish is calculated when planned start and duration
  are both available.
- Manual planned finish remains available when either input
  is missing.
- Backend remains the authoritative calculation source.

### Latest validation --- 2026-12-21

| Check | Result |
|---|---|
| Backend Python syntax | Passed |
| Backend calendar integration tests | 11 of 11 passed |
| Temporary database isolation | Passed |
| Frontend functional calendar tests | Passed |
| Frontend production build | Passed |
| Git diff --check | Passed |

The production build completed successfully with Vite 8.2.2
in 1.98 seconds.

The latest milestone did not include a new full lint run,
health-endpoint check, or complete regression test.

The calendar integration tests were executed against a
temporary SQLite database, which was removed afterward.
The test script has not yet been committed as a permanent
automated test suite.

### Task date persistence

The WBS response includes planned and actual task dates.
The earlier actual_finish persistence test for task 54
passed on 2026-10-27.

The current milestone additionally verifies planned-date
calculation, duration changes, and manual planned finish.

## 3. Current Git Working Tree

The last confirmed committed and pushed checkpoint was:

- Commit: `db11f47`
- Message: Implement working day duration and fix successor
  readiness error.

The current milestone includes changes to:

- `backend/main.py`
- `frontend/src/pages/ProjectDetails.jsx`
- `docs/DEVELOPMENT_STATUS.md`

The current calendar integration milestone is implemented
and tested, but its commit and push are not yet confirmed.

Run `git status --short --branch` before staging.

### Git safety rules

- Do not use `git add .`.
- Stage only explicitly reviewed files.
- Do not stage database files, backups, or temporary files.
- Do not delete backups without explicit review.
- Verify the commit and remote status after pushing.

## 4. Current Implementation Context

### Backend and application

The application uses React on the frontend and FastAPI with SQLAlchemy
and SQLite on the backend. The backend health endpoint has returned
healthy in the latest reported check. Existing execution logic,
dependencies, readiness calculations, progress calculations,
constraints, and execution reports must be preserved unless a focused
investigation proves a change is needed.

### WBS and Task Details

`frontend/src/pages/ProjectDetails.jsx` remains the main
Project Details component.

Task Details supports editing task properties, planned
and actual dates, and working-day duration.

When planned start and a valid positive integer duration
are present, the Planned Finish input is disabled.

Removing duration or planned start enables manual entry.

The backend calculates planned finish after Save.
Live calculation before Save is not implemented.

The Schedule tab remains incomplete and is not a full
schedule-management or CPM interface.

Future component decomposition should be incremental
and preserve existing behavior.

### Working-day calendar implementation

- `backend/calendar_service.py` contains the working-day
  calculation functions.
- `backend/schemas.py` exposes duration through task schemas.
- `backend/main.py` integrates planned-finish calculation
  into task creation, project setup, and task updates.
- `resolve_planned_finish` accepts date objects and ISO
  date strings and returns an ISO date string or None.
- Existing SQLAlchemy date columns remain String(10).
- No database migration was required for this milestone.
- The successor readiness error caused by an undefined
  blocking_reasons variable was fixed in commit db11f47.

The simple calendar does not implement public holidays,
individual task calendars, or CPM network calculations.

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

## 5. Historical Frontend Lint Warnings

The lint run recorded on 2026-10-27 reported six warnings and no errors. Lint was not rerun for the 2026-12-21 milestone:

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

### Immediate objective

Review and commit the completed simple working-day
calendar milestone.

1. Review the final code and documentation diff.
2. Confirm that only intended files are modified.
3. Stage the three reviewed files explicitly.
4. Commit the tested milestone.
5. Push and verify the remote repository status.

### Subsequent development

Select one focused objective after the milestone is
committed and pushed.

Potential future objectives include:

- Permanent automated calendar integration tests.
- Incremental decomposition of ProjectDetails.jsx.
- Further development of the Schedule interface.
- Review of remaining execution and data-integrity issues.

Public holidays, special calendars, and CPM calculations
are deferred. Do not begin these features without agreement
on the next development objective.

Avoid repeating completed calendar tests unless relevant
code changes or a regression is suspected.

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


## 13. Historical Handoff --- 2026-12-21

### Simple working-day calendar

Implemented and functionally verified:

- Working days: Saturday through Thursday.
- Weekly non-working day: Friday.
- Working-day duration exposed through task APIs and WBS.
- Automatic planned-finish calculation.
- Recalculation when scheduling inputs change.
- Manual finish when required calculation inputs are absent.
- ISO date conversion between API schemas and database fields.
- Conditional disabling of Planned Finish in Task Details.

### Backend integration tests

All eleven scenarios passed:

1. Create task.
2. Change duration.
3. Change planned start.
4. Start on Friday.
5. Automatic finish takes precedence over manual finish.
6. Progress-only update.
7. Clear duration.
8. Manual finish without duration.
9. Reject invalid duration.
10. Project setup.
11. Date overflow and transaction rollback.

Database isolation was verified, and the temporary
SQLite database was removed after testing.

### Frontend verification

The user confirmed successful functional testing of
the calendar behavior in Task Details.

Production build passed using Vite 8.2.2 in 1.98 seconds.

### Remaining limitations

- No live finish-date preview before Save.
- No public-holiday calendar.
- No individual task calendar.
- No CPM network calculation.
- No permanent automated calendar test file yet.
- No full regression or new lint run for this milestone.

### Git status at handoff

The preceding confirmed commit was db11f47.

The new calendar integration and documentation changes
are awaiting final review, commit, and push.
