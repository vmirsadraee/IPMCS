# IPMCS --- Development Status & Handoff

**Last updated:** 2026-12-25\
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

### Local release readiness and verified recovery --- 2026-12-25

The user confirmed the previous workspace/visual polish on the actual
installation. This milestone focuses on a controlled local pilot release,
not further feature expansion or public hosting.

- `backend/database_admin.py status` selects the backend database
  independently of CWD (or the explicit absolute `IPMCS_DB_PATH`),
  reads SQLite integrity, foreign keys, current/expected revision and
  required model tables/columns. `serve` refuses invalid/missing/outdated
  databases and starts the checked DB on localhost. No automatic live
  migration or replacement.
- `backup` uses the SQLite online backup API and stages/checks before
  publication; default destination outside Git in `ipmcs-backups`.
  `restore-copy` creates a new checked recovery file only, revoking login
  sessions in the copy but retaining original accounts/history/projects.
  Existing files and SQLite sidecars cannot be overwritten. Older readable
  backups may be preserved but are flagged not ready. Backups are not
  encrypted or automatically rotated; Windows ACLs and off-device backup
  policy remain operator responsibilities.
- Explicit `init` refuses existing files, creates a staged base schema
  and runs all ten actual migrations to head. The existing relative CWD
  behavior of direct imports and historical external scripts remains for
  compatibility; use the checked launcher. The account CLI selects the
  canonical database when invoked directly and refuses missing files.
- Runtime/test direct dependencies recorded in `backend/requirements.txt`;
  do not needlessly upgrade an existing working environment. Clean Python
  3.12 venv install, pip check and direct dependency imports passed.
- `tools/check-release.sh` runs all four independent backend suites,
  frontend unit tests/lint/build and Git whitespace checks if applicable.
  The new lifecycle suite tests a real freshly migrated temporary DB,
  nested WBS, CPM, immutable schedule/budget baselines, quantity-driven
  progress (64%), forecast, budget 3000/current plan 3200/actual 2000,
  report and Excel, viewer grant/denial/revocation, WAL backup excluding
  an uncommitted change, and restored report/re-login after invalidating
  copied sessions. It checks overwrite/missing/corruption refusal and
  starts/stops the explicit-path launcher over real local HTTP.
- Verification: 33 API regression + 6 auth + 4 access + 4 release groups
  passed (including 98 direct cross-account checks and 21 viewer write
  denials); 20 frontend tests passed, production build successful,
  lint 0 errors and the same six prior warnings. All test databases are
  independently allocated temporary files. Actual installation status and
  backup verification are the remaining user checks. No new migration,
  calculation/interface change, live database modification or remote push.
- See `docs/OPERATIONS.md` for install, backup, recovery rehearsal, safe
  startup commands and the local pilot scope. Public/network deployment,
  capacity/security audit and organizational rollout remain distinct future
  work; tests alone are not production security certification.

### Workspace polish and operational dashboard --- 2026-12-25

Frontend-only usability milestone on top of the account-lifecycle patch.
No database migration, new npm/Python dependency, permission change,
API contract change, or change to scheduling/progress/cost calculations.

- Dashboard: clickable status totals and normalized project search.
  The selected visible project loads a single existing management-report
  endpoint, not one request per project. It shows live physical progress,
  frozen-weight baseline comparison, planned finish comparison, recorded
  resource costs, approved budget and allocation coverage. Missing values
  remain unknown; partial costs are explicitly marked. The selected
  project is reset to a visible match after filtering or access changes.
  Refresh and window focus reload the allowed project list and preview.
- WBS: code/name and status/execution/data-review filters operate on the
  actual hierarchy with ancestor context and retain open editors/forms.
  The filters do not alter project totals, weights, dates or statuses.
  The original expanded branches are preserved; matching paths open
  during filtering. A data-review filter uses API progress/schedule
  validation states rather than inferring status from a percentage.
- Compact navigation preference is local to the browser. The desktop
  project tabs remain visible during scrolling. Non-overview views
  show a compact live progress, execution-cell and root-weight strip.
- Gantt: jump to today's UTC calendar date (when inside the actual
  calendar domain) or the selected visible activity's start. No
  artificial conversion from relative working days or extension of
  the schedule domain. A teal line identifies today.
- Reports: long exact decimal strings stay on one line with local
  scrolling on screens; printing retains the existing print rules.
- Route-level lazy loading reduces the primary production JavaScript
  from 531.60 kB to 339.45 kB (uncompressed; about 36%). CSS is loaded
  in the original order to preserve the established workspace overrides.

Validation in isolated working copies: 20/20 frontend unit tests;
Vite production build successful; lint 0 errors and the same six
existing warnings. Backend regression/auth/access suites: 33 + 6 + 4
groups passed, including 98 cross-account direct route checks and 21
viewer write denials. Temporary SQLite only. Real-browser visual and
functional review on the user's actual installation remains required
because this environment does not have a usable Chromium executable.

### Account lifecycle and security history --- 2026-12-25

The user confirmed that the integrated Excel and browser PDF outputs work
and asked to complete practical user management before final polish.
Existing project-level roles (owner, manager, member with approval,
editor, viewer), global administrator, and all project authorization
rules remain unchanged.

- Every signed-in user can open **My account** from the header, correct
  their display name, and change their password using the current password
  and a new 12–256 character password. A successful password change
  terminates the current server session and requires sign-in again.
  Wrong current-password attempts use the existing bounded lockout
  counters; the old session is not mistaken for an expired session.
  Account IDs, usernames and role are not editable by this endpoint.
- Global administrators can search ordinary accounts and open Account
  details & access. View active/inactive state, temporary login lock,
  whether a nonexpired session exists (not online presence), and all
  explicit memberships. Edit display names, unlock login, force sign-out,
  assign/change/revoke project permissions either user-first or
  project-first. Existing create, password reset and activate/deactivate
  actions remain. Admin-only account details and history revalidate the
  session in the same DB transaction. A logout revokes the session, not
  the account; the user may sign in again. Account deactivation retains
  ownership, memberships and project/history records.
- Additive migration `35e9c7a2d8b1` on top of `6c2f91b8e4a0` adds
  `account_audit_events` only. Transactional history records successful
  account creation, display-name changes, password change/reset, unlock,
  sign-out by administrator, activation/deactivation, explicit membership
  grant/change/revoke (including delegated managers and local CLI), and
  automatic owner membership on project creation. Actor, target, UTC,
  action and relevant project/role snapshots are retained. The API offers
  administrator-only, bounded cursor pagination and exact target filtering.
  No password, hash, token, or request body is stored in this history.
  Auditing starts at deployment; it is not reconstructed retroactively,
  does not record ordinary login/logout or project-edit activity, and
  is not a tamper-proof external compliance log.
- Global administrator creation/recovery remains a trusted local CLI
  operation. No self-service role elevation, permanent account deletion,
  owner reassignment, custom role builder or general organization tree.
  This is the deliberately complete core workflow for the current
  project-based access model; enterprise enhancements remain future work.
- Validated: 33 API regression groups, 6 authentication groups, 4
  access/permissions groups, 98 cross-account direct route checks and 21
  viewer write-route denials; 15 frontend tests, production build and
  lint (six existing warnings, no errors), plus a real Vite proxy smoke
  for the new account workflow. A migration rehearsal from the preceding
  DB preserved all 21 existing domain table schemas and rows exactly,
  including sessions, passwords, WBS and project ownership; SQLite
  integrity and foreign-key checks passed. New history starts empty.
  Browser UI verification by the user remains; no live DB or GitHub
  remote has been changed in this session.

### Integrated management report and Excel / PDF output --- 2026-12-25

The user confirmed that browser user management works, but prefers to
finish the core application before further specialized refinements.
This milestone deliberately stops expanding roles and adds reporting.

- Reports is now a bilingual integrated project management report. It
  reads live cellular progress, recorded dates, the latest accepted
  schedule baseline and frozen-weight physical variance, current resource
  allocation/usage costs, the latest immutable cost budget and its
  matching-scope variance, and coverage diagnostics.
- The API builds one coherent SQLite read snapshot. Existing cell,
  variance, and cost-budget engines remain authoritative. The current WBS
  table can show top-level cells, all levels, or execution cells. Frozen
  comparison details remain available in the specialized pages and
  separately in the workbook. Forecast assumptions are temporary and
  are not presented as saved facts. Missing values are not invented.
- GET /api/projects/{project_id}/management-report returns the report and
  its digest. GET /api/projects/{project_id}/management-report/excel
  only exports the identical reviewed snapshot (409 if the data or latest
  version changed). Both require the existing project read permission;
  the workbook is never written to server disk. All text is written as
  spreadsheet data, not formulas. Currency/quantity values beyond Excel's
  precision are stored as exact decimal text. Worksheets include Summary,
  Current WBS, Resources, optional Frozen physical variance and Frozen
  budget scope, and Notes. English workbook headers, Persian data intact.
- Print / Save PDF invokes the browser print dialog for the currently
  visible report level, with navigation/actions removed and repeated
  table headers. This is native print-to-PDF, not a server-generated PDF.
  No workbook or PDF is automatically stored in the project's database.
- No new DB migration; openpyxl==3.1.5 added as a runtime dependency.
  Use the previous user-management migration head 6c2f91b8e4a0.
- Tests in isolated temporary databases: 33 API regression groups,
  5 authentication groups, 3 access/permissions groups, 98 cross-account
  direct route checks, 21 viewer write denials. Workbook open/reconciliation,
  stale export rejection, blank scope, formula-like names, Persian content,
  exact large decimals, and viewer/foreign account checks passed.
  Frontend 15 tests, production build and lint (6 existing warnings,
  no errors) passed. Vite still warns about the existing large bundle.
  Real Vite preview proxy login, report API, valid XLSX and cache control
  passed. Browser visual print-preview/PDF verification remains for the
  user. No live database or remote repository was changed.
- Next: verify on DEMO-RESERVOIR-01, then focus on final usability and
  integrated release checks rather than new specialized feature expansion.

### Browser account management and delegated project permissions --- 2026-12-25

The user confirmed the multi-user milestone, including practical grant/revoke
and hard refresh in independent browser profiles, and pushed `e475ea9`.
This milestone builds on that checkpoint and removes the normal need for CLI
account and project-access operations.

- Administrators see a bilingual **User management** navigation item. The
  panel creates ordinary accounts, resets their passwords, activates or
  deactivates them, and selects a project to administer membership.
  Deactivation revokes all sessions and prevents login, but preserves
  memberships and historical records. Reactivation requires a fresh login.
  Password reset preserves roles and invalidates prior sessions. Global
  administrator creation/reset is still a trusted local CLI operation;
  the panel cannot modify or disable global administrators. No account
  deletion, privilege escalation, or public signup.
- Project-level roles are separate from system roles. The API permission
  matrix in `access_service.py` is authoritative:
  - Administrator: full global access.
  - Owner: full access to the project, including delete subject to the
    existing baseline/resource history protections.
  - Manager: read, edit and approve baselines/budgets, plus scoped
    administration of editor/viewer membership; no project deletion.
  - Member (label **Editor + approval**): existing prior grant, unchanged.
    Can edit and approve, cannot manage memberships or delete projects.
  - Editor: edit plans and execution data, cannot approve baseline/budget
    versions or manage access.
  - Viewer: read-only on the assigned project (including read-only forecast).
  Owners and managers may grant/revoke only editor/viewer roles using an
  exact existing active member username. Only global administrators may
  assign manager or editor-with-approval; owners cannot be revoked. A
  manager may be assigned multiple projects, but cannot administer other
  projects, accounts, owners, other managers or approval-level grants.
  An ordinary account may still create its own projects, regardless of its
  access on another project. Role editing is limited to these predefined
  project capabilities; general custom organizational hierarchy and an
  approval workflow with designated reviewers are future work.
- Backend management API lives in `user_admin_routes.py`. Account identity
  and active status are protected, responses never include password hashes
  or tokens, and validation responses do not echo raw submitted values.
  Project authorization revalidates the session in the same SQLite snapshot/
  mutation lock as its scope check; membership changes are serialized.
  In-flight authorized requests may complete before revocation. Previously
  displayed data is not remotely erased; future API requests are scoped.
- Frontend hides unavailable mutation and approval controls in project
  lists, details, WBS, network, baselines, progress curves, resource and
  cost screens. Project access is opened from the project header by authorized
  managers/owners. Focus rechecks project visibility and permissions.
  Backend authorization, not hidden buttons, protects data.
- Additive migration `6c2f91b8e4a0` on top of `4f9a2c81d605` adds
  `is_active` (true for all existing accounts), extends membership check
  constraint via SQLite table rebuild, and refuses downgrade. Existing
  members' approval rights and all previous project records are retained.
  In an isolated migration rehearsal all 21 legacy tables and rows survived
  (only account status column added), including membership and administrator;
  SQLite integrity and foreign-key checks passed.
- Validation: 32 existing regression groups, five authentication groups,
  three access groups (40 total); 94 foreign-project URL checks rejected,
  21 viewer ID-scoped write operations rejected plus body-only write
  probes. Editor approval denied, manager approval of revised schedule
  and cost budget succeeded. Scoped delegation and privilege-escalation
  denial, role change on live session, disable/reactivate/reset, validation
  without password echo, and original rights verified. 15 frontend model
  tests passed; build successful, six pre-existing lint warnings and a
  bundle-size warning (main JS just over 500 kB). Real HTTP through Vite
  proxy verified accounts, scope, role changes and session revocation.
  Visual and browser interaction acceptance on the user's actual app
  is still pending (Chromium executable unavailable locally).
- Limits: no security audit log, account self-service password change,
  custom role definitions, organization/department tree, separation of
  duties for approval, password recovery, or release security certification.
  Account listing only for administrator; assigned managers can test an
  exact account username while granting. Existing project codes remain
  globally unique. OS access to the database is a trusted boundary.

### Multi-user project isolation and extensible project roles --- 2026-12-25

The user confirmed the login/workspace checkpoint was committed and
pushed as `75ee612`, requested an important multi-user isolation test,
and explicitly wants future middle-management roles without overbuilding.

- The account's system role is separate from project membership.
  System roles today: `administrator` and `member`. Administrators
  intentionally see all projects. Members see only projects they own
  or are explicitly granted. Creation (including the setup wizard)
  makes the creator an owner in the same transaction. Existing
  administrators retain access; legacy projects are not automatically
  shared with newly created members.
- `ProjectMembership` uses project/user keys and a distinct
  `access_level` (owner or member). Both levels currently edit their
  assigned project, including scheduling, execution and budget
  acceptance; whole-project deletion remains owner/admin only,
  subject to existing history safeguards. The model supports later
  extension with project manager, middle manager, execution and
  read-only roles via an additive role/permission migration. They are
  **not** implemented yet. Do not equate middle management with global
  administrator or WBS hierarchy with an authorization hierarchy.
- `access_service.py` centralizes project visibility and API scope.
  Authentication alone is insufficient. Every registered domain
  route checks the owning project: list/dashboard scopes, direct
  task and indirect execution/quantity/constraint/dependency IDs,
  body references, resource and budget scope. Missing or inaccessible
  direct IDs use the same 404. Unknown unscoped collections fail
  closed. Authorization and member writes use the same SQLite
  transaction; membership changes are serialized with writes.
  Review every new route for nested object scope and future permissions.
- Local trusted operator CLI: `create-user`, `list-users`,
  `grant-project`, `revoke-project`, `list-access` in addition to
  `create-admin` and `reset-password`. Revocation changes the next
  protected request; an owner cannot be revoked. Password reset
  does not elevate roles. No publicly accessible account admin API.
- One active server session per account: a second successful login
  invalidates the first session; other identities stay signed in.
  Multiple tabs sharing the same browser cookie are one session,
  not independent users. UI checks on focus and every 30 seconds.
  Project requests carry the tab's expected identity to reject
  stale-tab actions after switching users. A 401 clears the workspace.
- Additive migration `4f9a2c81d605` on top of `3c5a9e71b842`
  adds a constrained account role and project_memberships table.
  It preserves old administrators, checks legacy cross-project
  parent/dependency/resource references, and refuses downgrade
  (which would remove the security boundary). Back up first;
  never delete/recreate the database.
- Verification: 32 existing API regression groups, five authentication
  groups and two project-access integration groups passed (39 groups
  total). The access test uses distinct logged-in member cookie jars,
  tests all 47 ID-scoped domain operations in both directions
  (94 direct cross-account requests denied), forged body and nested
  IDs, project setup ownership, scoped global lists/dashboard, sharing,
  immediate revocation, owner deletion, reset without privilege
  escalation, concurrent account sessions and stale-tab rejection.
  Migration on a copied reservoir DB preserved all 20 legacy tables
  and rows other than the intentional new role; integrity and foreign
  keys passed. Existing admin logged in and could view old projects;
  a new member could not. All 14 frontend model tests and build
  passed; six historical lint warnings, no errors.
- Remaining limits: local CLI account management, no audit log or
  role-specific read-only/approval controls yet, globally unique
  project codes (duplicate-code conflicts can disclose that a code
  is in use, not project contents), and no protection against trusted
  OS operators reading the SQLite file. Not a public deployment
  security certification. The user's independent browser acceptance
  and migration are pending. No remote commit or user DB has changed.

### Local administrator login and Forecast usability --- 2026-12-25

User noticed the previous header's user identifier was missing and that
the Forecast tab initially had no result. Inspection confirmed the old
header contained only static VM/System Administrator text; no account
table, login endpoint or authenticated session existed. No user record
was deleted. The user had already applied the workspace UX patch; its
local commit status was not yet confirmed.

- Add local administrator accounts and revocable server-side sessions.
  Account creation and password reset require local access to
  `backend/manage_users.py`; no default password or public registration.
  Passwords are salted and hashed using PBKDF2-HMAC-SHA256 (600,000
  iterations). Session tokens are random, only their SHA-256 digests are
  stored, and the browser receives an HttpOnly, SameSite=Strict cookie.
  Sessions expire after 12 hours. Failed attempts on known accounts are
  temporarily locked after five failures; password reset revokes sessions.
- All existing domain API routers require authentication. The root and
  health endpoints remain public, as do the authentication endpoints
  needed to sign in or out. Mutating requests reject unexpected browser
  origins. API responses use no-store. Frontend project requests use
  relative /api paths via Vite dev/preview proxy to 127.0.0.1:8000;
  unauthorized responses return the workspace to the login form.
- Login and logout are bilingual, the real account display name appears
  in the header, and the workspace is not shown until the session check
  succeeds. At this historical checkpoint all CLI-created accounts were
  administrators; the multi-user milestone above supersedes this.
  This is a local-use login, not a production
  identity/authorization solution; public deployment requires TLS,
  Secure cookies, a deployment proxy, security review, stronger abuse
  controls and explicit role/project authorization requirements.
- Additive migration `3c5a9e71b842` on top of `91d6f7a20c43` creates
  user_accounts and user_sessions only. Existing projects, tasks,
  resource ledgers and accepted versions are preserved. Back up the DB
  and stop both services before applying/migrating; restart both after
  configuring an account. Old standalone unauthenticated API scripts
  must be adapted before reuse. No need to reinstall the reservoir demo.
- Forecast was blocked, not disabled: the demo requires remaining work
  for 02.2.1 (6 working days) and a release estimate for 03.1
  (2027-01-17). The UI now automatically shows outstanding input rows
  when blocked. Entered assumptions and selected baseline remain in
  memory while navigating within the current project's tabs. On return
  the backend recalculates rather than displaying a stale result. A new
  project, full reload, sign-out or reset clears the in-memory draft;
  no estimate is automatically saved as a project record.

Isolated validation: five authentication test groups passed, including
unauthenticated requests to all domain routes, cookie restrictions,
wrong credentials, temporary lockout, password reset and revocation,
session expiry, origin rejection, and authentication-required access.
All 32 prior API regression groups passed using real login. The fixed
authentication query is measured separately in domain query-scaling
tests. Fourteen frontend model tests and the production build passed;
lint has the six pre-existing warnings and no errors. An upgrade from
91d6f7a20c43 on a copied demo preserved all 18 existing non-version
tables and their 112 rows, with integrity and foreign-key checks passing.
HTTP smoke test through actual Vite and FastAPI passed: sign in, read
project list, compute demo forecast (2027-04-20 as of 2026-12-25 UTC),
sign out, then reject project access. Browser visual/interactive
verification remains pending because the local Chromium executable
is unavailable. No user database or remote repository was changed.

### Project workspace and usability --- 2026-12-25

The user confirmed the approved budget V1 remained fixed at
87,111,000,000 IRR after the current resource plan rose to
87,411,000,000 IRR. Actual cost remained 13,869,200,000 IRR.
The resource/budget milestone is committed and pushed as d46e64f.

This frontend-only milestone focuses on management access and readability:

- The portfolio dashboard links to actual projects and displays API
  status counts, rather than decorative statistics or inactive actions.
- Project Overview shows live cellular physical progress, top-level
  cells, and independent schedule and cost comparisons using the latest
  accepted versions. Partial coverage, comparison diagnostics, and
  outside-budget lines remain visible. Missing data is not zero.
  The overall live WBS and frozen baseline comparison may use different
  weights. Refresh comparisons rereads the schedule/cost comparisons.
- Tab and schedule/cost view URLs support direct access and back/forward
  navigation. Reports provides shortcuts to existing analyses, not a new
  reporting engine. The project edit button opens the existing form in
  place, and the workspace reloads after save.
- WBS starts with top-level branches open. Search by code or task name
  (including Persian character normalization) finds hidden descendants;
  selection opens its ancestors. Expand/collapse controls and keyboard
  access improve navigation. Resource usage and allocation editing
  scroll/focus the relevant form.
- A shared workspace stylesheet improves the responsive layout, Arabic/
  Persian right-to-left direction, monetary digit readability and
  focus indication. Newly added interface labels have English and
  Persian translations. Older screens and server error messages can
  still contain English. All calculations, existing API contracts and
  database rules are unchanged; no migration is needed.

Verification on an isolated copy: 32 existing backend regression
groups passed, all 13 frontend model tests passed (five new workspace
tests), the production build passed, and lint reported the same six
existing warnings and no errors. Demo API responses confirmed the
frozen/current/actual cost figures above and 30 execution cells with
9 allocated cells. A browser runtime was unavailable in the test
environment, so interactive and visual checks on the user's actual
application remain pending, including desktop/mobile layout, RTL,
search, edit/save, back/forward navigation and resource form focus.
No user database or remote repository was changed in this milestone.

### Immutable cellular resource budgets --- 2026-12-24

Built on confirmed clean, pushed checkpoint `351176f` (resource
allocation and consumption cost control). User verified usage entry
and voiding in the reservoir demo. This milestone adds one independent
cost-budget version table plus a focused API and Costs subview.

- Review the current resource plan, then explicitly accept a uniquely
  versioned snapshot with a title and reason. Freeze the currency,
  cellular hierarchy, resource identities, quantities, rates and exact
  line costs. Usage and physical progress do not affect the approval
  digest. The current plan remains editable. Stale reviews, concurrent
  version changes and duplicate latest versions are rejected.
- Empty plans cannot be accepted. A budget missing execution-cell
  allocations or containing empty weighted placeholders is partial and
  requires explicit acknowledgement. Allocation coverage is not proof
  that all resource quantities/rates or indirect costs are complete.
- Comparison matches stable cell/resource pairs, preserves the accepted
  hierarchy even after reparenting, and reports removed allocations,
  changed/new cells, and current allocation lines outside the accepted
  scope separately. Current full plan and actual reconcile exactly to
  the matched plus outside-scope amounts. Budget-minus-matched-actual
  is only an unspent recorded-budget balance, not savings, final cost
  forecast or earned-value cost variance. No cost is derived from
  physical progress, and no transaction is rewritten. Voided usage is
  excluded by the existing ledger.
- Accepted budgets are immutable through the API. Resource identity
  and currency remain protected even if current allocations are later
  removed. Project deletion is blocked when approved budget history
  exists. Resource labels may still be corrected; frozen labels persist.
- `GET /api/projects/{id}/cost-budgets` lists versions, `GET .../preview`
  reviews the current plan, `POST .../cost-budgets` accepts a version
  with expected digest/latest version and partial acknowledgement, and
  `GET .../{version}` shows the frozen document and live comparison.
  All reads and acceptance use a coherent SQLite transaction.
- Additive migration `91d6f7a20c43` from `ab41c72f0e29` creates
  only `project_cost_baselines`; its downgrade refuses accepted
  budget data. No automatic budget is accepted in the user's DB.
- Costs has Current costs and Approved budgets views, review and
  acceptance form, selected-version metrics, drilldown in the frozen
  hierarchy, leaf resource details and outside-budget lines.

Verification in isolated databases: 32 API regression groups passed
(30 existing plus two for budget acceptance, review integrity, concurrent
acceptance, exact arithmetic, version scope, reparenting, catalog and
currency guards, and reconciliation after voiding). Eight frontend
model tests and the production build passed; lint retained the six
pre-existing warnings, with no new warnings or errors. Migration from
a copy of the resource demo preserved every row in the 17 existing
non-version tables; SQLite integrity and FK checks passed. Downgrade
with an accepted budget correctly refused. The local browser workflow
still requires user confirmation.

Synthetic demo check: V1 recorded partial budget 87,111,000,000 IRR,
9/30 execution leaves and 11 allocation lines; actual 13,869,200,000 IRR.
Revising the planned floor rebar rate from 340,000,000 to 345,000,000
IRR/t at 60 t increases the current plan by 300,000,000 IRR; the
accepted budget and actual remain fixed. This change was performed only
on the isolated test database and restored there. No user DB change.

Deferred: time-phased budgets, earned value, resource/capacity leveling,
commitments, payments, indirect cost accounting, and legal/contractual
approval or multi-user authorization. Prioritize user experience and
display after review and commit, rather than adding specialist modules.

### Cellular resource and consumption-cost foundation --- 2026-12-24

Built on confirmed clean, pushed checkpoint `bedb7d4`. Priority agreed
with user: verify the existing engineering core, develop resources and
costs next, then focus on display and ease of use. No extra decision
support module or broad UI redesign in this milestone.

- Project-level catalog: resource code, name, category (labor, equipment,
  material, subcontract or other direct cost), and measurement unit.
  Explicit three-letter project cost currency, fixed once allocations
  exist. No exchange-rate conversion. Catalog code/unit/category become
  fixed when assigned; label corrections remain permitted.
- One editable current total quantity and unit-rate plan per
  resource/execution leaf. Summary cells and weighted placeholders
  cannot receive direct allocations. Different resources and units
  are never added into one quantity total. Costs roll up independently
  of physical progress weights, including progress-excluded cells.
  Coverage counts distinguish allocated leaves and recorded usage
  leaves; an unallocated cell is not assumed to be free.
- Actual consumption entries record a date (not in the future in UTC),
  reference unique within the allocation, quantity, independent actual
  unit rate and optional note. No physical progress or task dates are
  written. Correction voids the existing entry with a timestamp and
  mandatory reason; original values remain available and a replacement
  can use a new reference. Active entries alone contribute actual cost.
  A plan with any usage history cannot be deleted. Unused allocations
  and resources can be removed. Projects with resource records cannot
  be deleted through the ordinary deletion endpoint.
- Exact arithmetic uses quantity scaled by 1000 and currency amounts
  and unit rates scaled by 100, persisted as bounded integers. Each
  planned/actual line amount is rounded half-up to 0.01; rollups sum
  these exact integers in Python and return decimal strings to avoid JS
  floating-point corruption on large rial amounts. Inputs accept exact
  integer or decimal-string values, not JSON float literals. No mixed
  currency values, negative quantities/rates or future actual entries.
- `GET /api/projects/{id}/resources` uses a coherent read transaction,
  bounded query count and streams scalar history fields for exact
  aggregation. Actual detail is requested only for the selected
  allocation with paginated `GET .../plans/{id}/usage` (50 by default,
  max 200). Writes are serialized with leaf-to-composite checks via
  SQLite BEGIN IMMEDIATE. Existing execution-history transition
  protections now include resource allocations.
- Resources and Costs tabs share a single compact component; users may
  enter catalog, leaf plans and usage, inspect resource totals and drill
  through hierarchical costs. Actual minus full current plan is NOT a
  time-phased cost variance, a savings figure, earned value, payment,
  commitment or approved cost baseline. No period loading, capacity
  leveling, purchase ledger, cost baseline, EVM or accounting integration
  yet. Current resource plans remain editable and no actual cost is
  silently inferred from physical progress.
- Additive migration `ab41c72f0e29` creates four tables; existing tables
  are unchanged. Stop the backend, back up using SQLite backup, apply
  upgrade, then optionally run standalone demo seeder. Downgrade checks
  all four tables first and refuses destructive data loss.

Validation in isolated DBs:
- All 30 API regression groups passed (27 previous plus three covering
  resource lifecycle, hierarchical rollup, excluded leaves, exact
  large-number amounts, scope/duplicates/currency, corrections,
  bounded pagination, and concurrent allocation vs hierarchy change).
- Migration from the prior demo database succeeded. All existing rows
  in 13 original tables compared equal in both directions. SQLite
  integrity and FK checks passed. Downgrade with resource data refused
  safely. A second demo seed was a no-op.
- Synthetic DEMO-RESERVOIR-01 resource seed: IRR, 7 resource types,
  11 allocations on 9 of 30 leaves, 6 usage records on 4 leaves.
  Partial allocated plan 87,111,000,000 IRR; recorded actual
  13,869,200,000 IRR. Floor rebar 60 t planned / 24 t recorded,
  20,400,000,000 IRR planned / 8,400,000,000 IRR actual.
  Prior demo progress remains 34.23% baseline, 30.51% current, 29.77%
  actual at data date 2026-12-24 UTC. These are synthetic data, not
  whole-project estimates or real costs.
- Eight frontend tests, production build and lint (six existing warnings,
  no new ones) passed. Browser runtime unavailable locally; user-local
  UI check still required.

### Cellular variance analysis and scenario sensitivity --- 2026-12-24

Built on the installed and functionally verified Forecast milestone. No
new schema, migration, dependency or persisted scenario is required.

- New `Schedule / Variance analysis` and read-only
  `GET /api/projects/{id}/schedule-baselines/{version}/cellular-variance`
  use the same frozen weights, working-day linear loading and live
  physical observations as the Progress curve. A positive deficit
  means behind. Leaf contribution is effective project weight times
  (baseline percent minus actual percent) / 100, expressed in project
  percentage points. Plan shift (baseline minus recorded plan) and
  execution gap (recorded plan minus actual) reconcile to the net
  deficit. Gross deficit and gross surplus are summed separately so an
  ahead leaf cannot conceal gross deficits in its parent. Share is
  gross deficit divided by total project gross deficit, not net deficit;
  it is undefined when gross deficit is zero.
- Leaf contributions are rolled up once to each ancestor without
  double counting. View one sibling group, drill down, or rank all
  execution leaves; do not add a parent to its descendants. Original
  precision is retained in computation; displayed rounding can differ
  slightly. Excluded/zero-weight cells remain in date diagnostics, but
  do not contribute physical progress. Current weight/inclusion changes
  use frozen weights, and current scope/method/quantity problems retain
  existing Progress curve comparability warnings. An invalid current
  plan suppresses the split, not an independently valid baseline
  versus actual result.
- Recorded and forecast finish slips are signed calendar days compared
  with the frozen finish. They cannot be added across cells or treated
  as causal contribution to project delay. Actual finish slips require
  a valid completed recorded interval with finish no later than today.
- In Forecast, `Analyze time sensitivity` optionally reruns the same
  solver against one changed explicit assumption at a time: an entered
  remaining duration shortened by one working day (minimum one), or
  an entered release hypothetically moved to tomorrow (calendar floor
  still applies). Other inputs, links, actuals and holds are unchanged.
  Project release is also eligible. The gain is original forecast
  finish minus alternative finish in calendar days; positive = earlier.
  These are conditional marginal changes, NOT allocations that can be
  added up or proof of root cause. At most 20 eligible assumptions are
  tested (task-ID order, project release last); truncation is disclosed.
  The same coherent read transaction loads data once. No alternative
  is persisted. An invalid forecast does not produce sensitivity.
- The demo reservoir `DEMO-RESERVOIR-01` was installed locally by the
  user as project 7 with 43 cells, 30 execution leaves and 30 links.
  Forecast confirmed by the user's screenshot: baseline finish
  2027-04-10, recorded finish 2027-04-14, forecast 2027-04-20 with 16
  critical remaining leaves. The same synthetic demo on isolated test
  DB at 2026-12-24 UTC gives 34.23% baseline, 30.51% current and
  29.77% actual. Net deficit 4.455 pp, plan shift 3.7125 pp, execution
  gap 0.7425 pp; all gross deficit comes from leaf 02.2.1 (floor rebar).
  Reducing its entered remaining duration 6 to 5 working days alone
  leaves finish unchanged. Moving cell 03.1 wall release estimate from
  2027-01-17 to 2026-12-25 (effective next working day 2026-12-26)
  gives 2027-04-17, a conditional gain of 3 calendar days.
- Verified on isolated databases: 27 backend regression groups passed,
  including multilevel reconciliation, mixed deficits/surpluses,
  frozen weights, unavailable comparisons, parallel critical paths,
  bounded sensitivity, and read-only checks. Demo DB checksum remained
  identical. Eight frontend model tests and production build passed;
  lint reported only the six prior warnings. Full browser smoke was
  attempted but the Chromium executable was unavailable in this
  environment; user-local UI verification is pending.

### Execution-driven cellular schedule forecast --- 2026-12-24

The new Schedule / Forecast mode is a read-only scenario on pushed
commit `5ea5ec2`. It predicts the earliest feasible completion of the
**remaining** network using the live hierarchy, actual dates, explicit
remaining durations and assumed release dates. The existing recorded
schedule, CPM preview, baseline and progress history are independent.

- Data date is the current UTC calendar date; future work is scheduled
  no earlier than the first working day after it, or project day zero
  for a future project. Unstarted cells also respect their recorded
  planned start, if present. A release date is a calendar lower bound;
  if it is non-working, the next working day is used. Friday remains
  non-working. There is no historical as-of forecast from live records.
- Completed leaves have fixed actual start/finish and no remaining
  work or float. Started but unfinished leaves keep their actual
  start and require a positive explicit estimate of remaining working
  days. Unstarted leaves default to the planned duration or valid
  date-span duration; a scenario estimate may override that. A physical
  percent, including quantity-based progress or 100% without a finish,
  is not converted into duration or an invented actual date. Missing
  or future actuals, reversed/malformed dates, progress without a
  start, or completed status without an actual finish block the
  calculation. Actual dates must be working days on or after the
  project reference in the current simple calendar; atypical actual
  working days require a later calendar enhancement, not silent shifts.
- Project/cell on-hold status or unfinished cells with open execution
  constraints require an assumed future release date on that project/
  cell. An optional release may be entered even without a hold.
  Composite/project release bounds apply to all descendant remaining
  work, never to historical dates. Assumptions are explicitly shown
  as conditional warnings; the actual constraint status is unchanged.
- Retained-logic FS, SS, FF and SF with nonnegative working-day lag
  use fixed actual events, future work variables and exclusive finish
  events, with entry/exit gates for composite FS. FF/SF may delay a
  future finish by moving the remaining-work block; no discontinuous
  resource-leveling or multiple work blocks are simulated. A link
  inconsistent with an actual boundary blocks the result rather
  than rescheduling history. The same expanded structural cycle and
  summary-link validation as CPM applies. Completed projects retain
  their final actual finish even if earlier than today.
- The forward/backward pass gives forecast finish, remaining work
  start/resume and remaining-network total float for each execution
  leaf, with zero float identifying a critical remaining activity.
  Composite date envelopes and contains-critical flags roll up
  hierarchically. Summary cells have no independent remaining duration
  or float. Zero-weight and progress-excluded execution cells still
  participate in schedule calculations.
- The selected baseline is optional; the project-level finish variance
  is signed absolute calendar days (positive = later). WBS ID/parent
  scope changes suppress the baseline variance, not the forecast.
  A changed project reference is warned. Neither baseline nor current
  recorded dates are silently updated.
- `POST /api/projects/{id}/schedule-forecast` carries a bounded list of
  validated scenario inputs and optional baseline version. It holds a
  coherent SQLite read snapshot and does not commit any change.
  There is no new table, migration, dependency or automatic forecast
  history. Scenario inputs are temporary client state; changing
  them invalidates the displayed result until recalculation.
  Reset clears estimates; leaving the mode loses them.
- No automatic productivity-rate prediction, probabilistic completion,
  historical data-date reconstruction, resource leveling, custom
  calendars/negative lags, persistent forecast approval or Gantt forecast
  overlay is implemented yet.

| Check | Result |
|---|---|
| Backend API regression | 25 groups passed (three new forecast groups) |
| Numerical verification | 100 randomized mixed-actual networks compared with exhaustive feasible schedules for finish and remaining float |
| Cellular scale | 1,011-cell forecast, at most seven SELECT queries |
| Frontend model tests | Existing eight groups passed |
| Frontend production build | Passed (51 modules) |
| Frontend lint | Six pre-existing warnings, zero errors |
| Chromium smoke test | Required inputs, release scenarios, recalculation/reset, critical filter, baseline comparison, no writes, and Persian narrow-screen layout |

Backend and browser checks used temporary, isolated SQLite databases.
User-local Forecast and variance functional review on the demo project
are confirmed by screenshots and pushed checkpoint bedb7d4. The prior progress-observation migration is already complete;
this patch does not change the database schema.

### Cellular physical-progress curves and Gantt baseline overlay --- 2026-12-23

This milestone builds on pushed baseline commit `d487466`. It adds a
read-only project-level comparison and explicit, append-only recording
of actual observations for each selected baseline version.

- The planned curves use **uniform progress per working day** within
  each execution leaf's inclusive date interval. The frozen baseline
  hierarchy determines effective project weights: relative weights
  multiply across levels; excluded and zero-weight branches contribute
  nothing. Participating sibling totals must equal 100% within the
  existing weight tolerance. An incomplete weight structure blocks
  the curves rather than inventing missing progress.
- Both planned curves retain the same frozen weights and baseline
  working weekdays. One uses the frozen baseline dates, the other uses
  current **recorded** plan dates, not a new CPM calculation. Fridays
  contribute no planned increment. Chart points are end-of-day values;
  long date ranges are sampled with an exact data-date calculation.
  This is a linear per-leaf loading assumption, not a contractual
  time-phased physical progress profile.
- Live actual progress uses the current manual leaf progress or the
  current cumulative actual/planned quantity ratio (capped at 100%).
  Quantity targets are live, not frozen; missing/invalid quantities
  or a changed progress method block the actual comparison. Changing
  current weights or inclusion does not change the frozen weights.
  A changed WBS ID/parent structure blocks current-plan and actual
  comparisons while retaining the frozen plan and observations.
  The live review includes effective leaf weights, physical progress,
  quantity values if applicable, and contributions in percentage points.
- The data date is the current UTC calendar date. There is deliberately
  no fabricated historical actual curve or automatic backfilling.
  The hollow ring is live and may coincide with a saved observation. The user reviews
  values and explicitly records them with a note. Each observation
  freezes the leaf inputs, weighted total, selected baseline digest,
  and UTC timestamp. A digest bound to the latest observation prevents
  stale or duplicate capture; genuine same-day corrections append new
  records. The chart uses the latest observation for each day, and the
  full history is retained. The API provides individual snapshot detail.
  This is not a formal authenticated approval or tamper-proof archive.
- An optional baseline version overlays a separate frozen bar on the
  Gantt calendar axis for matching scopes (recorded or CPM mode). Changed
  or unavailable rows are omitted and counted. On the relative working-
  day axis the overlay is hidden, avoiding false alignment of different
  project reference dates. The overlay never writes dates into tasks.
- Migration `8d0b43620e17` adds only
  `project_baseline_progress_observations`. Stop the application and
  back up SQLite before upgrade. Existing project/task/baseline records
  remain unchanged; downgrade refuses to discard existing observations.
  No new runtime dependencies.

| Check | Result |
|---|---|
| Backend API regression | 22 groups passed; three new groups cover numerical cross-checks, bounded sampling, history, stale/duplicate requests, frozen weights, missing quantities, scope and isolation |
| Scale | 1,011-cell curve comparison at most five SELECT queries |
| Migration | Populated DB preserved project/task/baseline records; fresh create_all plus upgrade passed; nonempty downgrade blocked |
| Frontend model tests | 8 groups passed |
| Frontend production build | Passed |
| Frontend lint | Six pre-existing warnings, zero errors |
| Chromium smoke test | Review and record actual, correction history, recorded/CPM Gantt overlay, relative-axis hiding, changed-scope protection, Persian mobile chart |

The backend/API tests use temporary SQLite databases. Targeted browser
and migration tests were run independently. The user subsequently reported
successful backup, migration, all 22 backend and eight frontend tests,
production build, and commit/push `5ea5ec2`. The 14 changed-file blob SHAs
were verified against the committed GitHub version.

Scope at this milestone: explicit project-level curves only; no historical
backdating, automatic capture, custom time-phased loading, execution-
driven forecast, frozen quantity targets, or resource/cost leveling.

### Versioned cellular schedule baselines --- 2026-12-22

Prepared on the confirmed pushed Gantt checkpoint `682195f`. The user
reported all seven frontend model tests and a successful production
build, then committed and pushed the Gantt milestone. The new fourth
Schedule mode, Baselines, supports deliberate local acceptance.

- A version captures the selected complete source (recorded calendar
  plan or earliest CPM projection), project reference and effective
  working weekdays, absolute dates and zero-based working-day offsets,
  hierarchy/identity, derived cell envelopes, durations, frozen weights,
  progress methods and inclusion, relationships and CPM critical/float
  metadata where applicable. Actual dates and progress are NOT frozen as
  planned values. The recorded plan and CPM preview remain independent;
  acceptance never writes projected dates into tasks.
- Both sources require a project calendar reference and valid date
  boundaries. Empty/incomplete/invalid graphs, non-working or
  pre-reference recorded boundaries, missing dates and recorded link
  violations block acceptance. Recorded dates must satisfy the exact
  FS/SS/FF/SF working-day lag and composite FS semantics of the network.
  Existing legacy stored offsets are not overwritten or treated as
  authoritative; mismatches are warned. No-links and stored-plan
  conflicts are visible in the review. Progress-weight completeness
  is not a prerequisite for this **time** baseline.
- The user must review a candidate, provide a title and reason, and
  explicitly acknowledge acceptance. The API hashes canonical snapshot
  contents, checks the reviewed digest and latest version under a
  SQLite write transaction, and rejects stale or duplicate requests.
  Version numbers are project-scoped and sequential. Read previews and
  details use a coherent SQLite read transaction. No update/delete
  endpoints exist; even project deletion is blocked when accepted
  versions exist. These are local accepted versions, not an authenticated
  contractual approval/signature or tamper-proof external audit log.
- The new `project_schedule_baselines` table stores a compact
  self-contained JSON document per version with indexed project/version
  metadata (unique constraint). Task and link references are frozen IDs,
  not foreign keys to mutable live rows. Existing supported operations
  do not delete/reuse individual task IDs; before adding a task deletion
  feature, implement durable task identity. The history list defers JSON
  retrieval; preview and detail batch-load the project and its tasks/
  links, with iterative hierarchy rollups and a subtree shape digest.
- Selecting any historical version compares it to **current recorded**
  dates, not a fresh CPM result. Finish variance is signed calendar
  days (positive = later), distinct from working-day float. Unavailable
  dates and changed parent/subtree scope suppress misleading variance.
  Renames, newly added/missing cells and changed project calendar
  reference are made visible. Old versions stay fixed after later
  edits/acceptance. The baseline table preserves its own hierarchy and
  expand/collapse, independent of the current WBS shape.
- Migration `71bc942fe6d1` adds only the new baseline table. Back up
  the existing SQLite database before `alembic upgrade head`, using
  the application backend directory as the working directory. Existing
  project/task tables are not rebuilt or changed. Downgrade refuses to
  discard a nonempty baseline table. Startup create_all and migration
  are compatible. No new runtime dependency was added.

| Check | Result |
|---|---|
| Backend API regression | All 19 groups passed; three new groups cover versions, stale/double acceptance, dependency/date diagnostics, cross-project isolation, actual/plan variance, changed scope and snapshot integrity |
| Scale | 1,011-cell preview and historical comparison each required at most four SELECT queries |
| Migration | Existing populated DB upgrade preserved project/task rows; fresh create_all plus upgrade passed; nonempty downgrade blocked |
| Frontend model tests | All seven existing Gantt groups passed |
| Frontend production build | Passed |
| Frontend lint | Six pre-existing warnings, zero errors |
| Chromium smoke test | Review/collapse/confirm, version creation and selection, stale review failure, variance refresh, Persian mobile table and no task writes |

All backend, migration and browser checks ran against temporary SQLite
databases. Browser/migration checks are targeted ad-hoc scripts;
permanent API coverage is in `backend/tests/test_api_regression.py`.
The user subsequently reported successful local migration, regression (19 backend groups and seven frontend groups) and production build. Baseline commit `d487466` was verified on GitHub.

Current scope: no active-version pointer, restore-to-current-plan action,
baseline overlay on Gantt, time-phased physical progress baseline,
execution-driven forecast, public holidays, formal approval roles or
automated contractual acceptance. Older accepted versions are selectable;
the newest is initially shown, without changing any stored plan.

### Interactive cellular Gantt --- 2026-12-22

Prepared against the verified GitHub main checkpoint `043e497`, after
the user confirmed all sixteen API regression groups and the production
build for the CPM milestone. The Schedule tab has a third Gantt mode,
alongside the unchanged recorded-plan table and CPM relationship
editor. The Gantt is read-only and shares WBS expansion state.

- Choose recorded calendar dates or the CPM earliest-schedule preview.
  Neither source overwrites the other. The recorded chart uses valid
  stored/derived absolute dates, never assumes that unanchored stored
  relative offsets are calendar dates. Unplottable rows remain in the
  hierarchy with a diagnostic; the recorded table retains the offsets.
- A calendar axis shows inclusive date spans including Fridays (marked
  when zoom permits); duration remains working-day duration. CPM also
  supports a zero-based working-day axis and automatically falls back
  to it when projected calendar dates are unavailable. Calendar actuals
  are not drawn on this relative axis.
- Planned and actual date spans have separate lanes. A single valid
  boundary is a diamond marker, not a guessed duration. Invalid/partial
  ranges are not silently extrapolated. Physical progress remains a
  separate percentage and indicator in the activity label, including
  unavailable progress where appropriate.
- Composite rows show derived envelopes; critical execution cells are
  red, and composites containing critical leaves are identified. Optional
  dependency arrows use actual endpoint rows and inclusive-to-exclusive
  finish boundaries. Collapsed endpoints do not create synthetic links.
  More than 300 visible arrows are suppressed with a notice.
- Fit/week/day zoom, sticky activity labels and timeline header, scroll
  to start/end, and selectable task/bar details are available in English
  and Persian. The time axis proceeds chronologically left to right in
  both languages. Zoom width and tick count are bounded; the chart does
  not create one DOM node per calendar day. Very long ranges may be
  visually compressed. Collapsing a cell does not change the date domain.
- No migration, new backend endpoint, baseline acceptance, automatic
  actual finish, scheduling edits, or new runtime dependency is included.

Verification against the exact CPM checkpoint text:

| Check | Result |
|---|---|
| Backend API regression | All sixteen groups passed on a temporary SQLite database |
| Frontend model tests (`npm --prefix frontend test`) | Seven groups passed: Gregorian dates, markers, inclusive intervals, recorded and CPM domains, zoom/tick bounds, arrow semantics and 2,000-row scale |
| Frontend build | Passed |
| Frontend lint | Six pre-existing warnings, zero errors |
| Chromium smoke test | Recorded/CPM sources, collapse/expand, actual toggle, progress, details, zoom/sticky labels, critical links, working-day axis, missing reference, blocked network, Persian mobile scroll |
| Persistence | No task rows changed and no write request issued during Gantt interaction |

Browser checks used a temporary database and an ad-hoc smoke script;
the browser screenshots were visually reviewed. The seven permanent
model tests use Node's built-in test runner, not an added dependency.
User confirmed seven frontend tests, production build and commit/push
as `682195f`. Broad user-local functional regression was not reported.

### Cellular precedence network and CPM preview --- 2026-12-22

Prepared on the confirmed pushed checkpoint 56582ba. The Schedule tab
now has separate Recorded plan and Network / CPM modes. The new
`GET /api/projects/{project_id}/network-schedule` endpoint calculates
a read-only network projection; it never replaces the authoritative
stored plan or actual dates.

- The network uses the WBS's execution cells, regardless of progress
  weights or inclusion in progress. Entered positive working duration
  is authoritative for the projection. A leaf without duration may
  derive it from a complete, valid stored date span; an empty legacy
  weighted placeholder must first receive children. Stored plan
  inconsistencies are warned when an entered duration is used.
- All activities may start at project day zero. Existing absolute dates,
  relative offsets, task progress, actual dates, readiness constraints
  and resource limits are **not** release dates or other network time
  constraints in this preview. The calendar reference only converts
  offsets into calendar dates (Saturday through Thursday working).
- FS, SS, FF and SF are supported between execution cells, with
  nonnegative integer working-day lag. For start s and positive duration
  d the finish event is s+d (exclusive); the displayed last occupied
  working day is s+d-1. Thus FS0 starts the next working day; FF0 aligns
  finish boundaries and SF0 uses the predecessor start / successor
  finish boundary, not the same displayed inclusive day.
- FS may also connect a composite to a leaf, a leaf to a composite or
  two composites: all predecessor descendant leaves must finish plus
  the lag before any successor descendant leaf starts. Start/finish
  gates encode the exact constraint in linear space rather than creating
  the Cartesian product of both sets of leaves.
- A composite SS, FF or SF relation is not silently flattened: the
  preview reports it as unsupported and produces no partial CPM result.
  The previous execution-readiness API still accepts these historical
  relationship types; the new UI deliberately prevents creating them.
  The existing readiness semantics and stored task statuses remain
  separate; parent execution status is not automatically rolled up.
- A forward/backward pass calculates ES, EF, LS, LF, total float and
  critical leaves (zero total float), with the earliest overall network
  finish as the common finish deadline. Multiple critical branches
  are valid; critical dependency IDs mark tight constraints with
  zero-float endpoints. Summary early/late envelopes are based on
  children, not independent summary floats or critical activities.
  This is the critical network, not an arbitrarily selected single path.
- Missing durations, unsupported links, invalid legacy links/hierarchy,
  and cycles block calculation. The dependency creation API also
  rejects hidden cycles in the supported expanded cellular graph
  before saving. Existing readiness-only relations are not removed.
- Relative offsets remain available without a project reference and
  when projected calendar dates exceed the representable date range.
  No dependencies means all valid leaves can start on day zero; this is
  explicitly warned, not presented as an approved baseline.
- The Network screen permits adding and explicitly confirming deletion
  of relationships using the existing API; these deliberate writes
  preserve existing execution-readiness refresh behavior. Recalculation
  itself makes no DB changes. Recorded plan is a separate view and
  receives no projected dates. Existing dependencies may require
  deliberate cleanup before the network can be computed.

Verification against the exact 56582ba text baseline:

| Check | Result |
|---|---|
| Python syntax | Passed |
| Permanent API regression suite | All sixteen test groups passed |
| Generalized CPM | FS/SS/FF/SF lag, early/late dates, zero float, parallel critical branches |
| Exhaustive cross-check | 60 randomized three-leaf networks and 20 composite FS networks compared with exhaustive feasible schedules |
| Cellular graph | Leaf-to-summary, summary-to-leaf, summary-to-summary; hidden cycle rejected, legacy cycle diagnosed |
| Draft safety | Incomplete, invalid dates, unsupported summary relations, cross-project and invalid hierarchy, no reference/date overflow |
| Query scaling | 1,011 activity rows; summary FS between two groups with 100 leaves each; at most 3 SELECT queries for CPM preview |
| Read-only persistence | Stored task rows unchanged by CPM projection |
| Frontend production build | Passed |
| Frontend lint | Six pre-existing warnings, zero errors |
| Chromium smoke test | Add link with lag, composite FS, critical rows, prevent unsupported UI link, reject cycle, delete confirmation and recalculation, draft recovery, preserved recorded plan, Persian mobile scroll |

Tests used temporary databases; browser tests are targeted ad-hoc
checks and screenshots were visually reviewed. No real-project
data has been accessed. The new patch remains unconfirmed applied or
pushed. Actual-driven forecast, release constraints, a committed
baseline/apply-plan workflow, free float, milestones of zero duration,
negative lag, resource leveling, holiday/custom calendars and Gantt
remain outside this milestone.

### Cellular schedule rollup --- 2026-12-22

Prepared on the confirmed pushed checkpoint 43f0e5e. The same project
snapshot now serves both authoritative cellular progress and schedule.

- Composite planned start is the earliest child start and composite
  planned finish the latest child finish. Each boundary is only returned
  if that boundary is known for every child. No complete duration is
  returned until the entire descendant plan is complete and valid.
- Composite duration counts working days across the inclusive calendar
  envelope, excluding Fridays. Concurrent tasks are not counted twice;
  idle gaps inside that envelope count as scheduled span. This is not
  total effort or a critical-path calculation. The helper uses full weeks
  and at most six remaining days rather than iterating the entire range.
- The partial-plan state is explicit, and invalid leaf dates, reversed
  intervals, zero-working-day plans or mismatched stored duration/date
  spans propagate invalid plan status. Leaf date entry/calculation
  behavior itself remains unchanged. Manual date-only leaves can
  contribute to a complete composite, even if their own duration is null.
- Actual start is the earliest valid recorded child start. Actual finish
  requires every descendant to have both actual dates and a valid
  chronological interval. A missing actual start with an actual finish
  is incomplete; invalid actual dates suppress the composite actual
  envelope. Actual dates use calendar dates as recorded, not estimates
  from progress or reports. Status and readiness remain separate.
- Include all children independently of progress weights, including
  excluded or zero-weight activities. Existing stored relative days
  remain separate from calendar date projections; they are not yet
  authoritative scheduling inputs.
- Composite dates/duration are read-only in Task Details and direct
  writes are rejected (HTTP 409). Legacy values are preserved as
  stored_schedule, visible in the expandable Task Details history.
  Legacy relative offsets of composites are not displayed as effective
  offsets. Removing the last child of a composite with old stored
  schedule or execution data is blocked pending explicit reconciliation.
- Leaf stored values are not rewritten when another property is edited.
  Stored malformed calendar strings remain available as history and
  make the corresponding schedule status invalid.
- The API changes the meaning of existing composite date and duration
  fields to effective rollups and adds planned_schedule_status,
  actual_schedule_status and stored_schedule. The frontend is updated
  with the backend. There is no new DB column, migration or endpoint.
- No CPM, resource leveling, relative scheduling editor, summary task
  status aggregation or actual-duration metric is included yet.

Verified against the exact 43f0e5e text baseline:

| Check | Result |
|---|---|
| Python syntax | Passed |
| Permanent API regression suite | All twelve test groups passed |
| Working-day count | Inclusive spans, Friday, custom workweeks, reversed/large-boundary dates, inverse finish calculation |
| Nested schedule | Overlap, gaps, incomplete/invalid propagation, actual completion, zero-weight/excluded activities |
| Data integrity | Read-only observation and rejected writes preserve raw rows; safe restructuring, legacy offset preservation |
| WBS scaling | 1,011 activities with planned dates and progress; no more than four SELECT queries |
| Frontend production build | Passed |
| Frontend lint | Six existing warnings, zero errors |
| Chromium smoke test | Derived parent date/offset/duration, disabled fields, preserved stored record on rename, leaf editing and refresh, incomplete plan, Persian mobile display |

Browser checks are targeted ad-hoc tests, not a permanent UI suite.
The Persian mobile screenshot was visually reviewed. Tests used temporary
databases. The user subsequently confirmed all twelve regression tests
and a successful production build, and pushed as 56582ba. Broad real-
data regression coverage remains unconfirmed.

### Cellular progress and structural safety --- 2026-12-22

The WBS is now an enforced cellular progress model. A task with children
is a composite cell; the remaining tasks are leaf cells. The effective
method of every composite is weighted progress, regardless of the
legacy method stored on its row. Manual or quantity progress belongs
to leaf cells. An empty legacy weighted task awaits children.

- Each group of included siblings has local weights totaling 100%.
  Each composite calculates its own weighted result; its own weight
  determines its contribution to the next level. The project is the
  top aggregation level. Excluded children do not contribute and
  zero-weight children do not block calculation.
- Incomplete or excessive effective weights return unavailable progress
  (`null` in the API, a dash and explanation in the UI), rather than 0%,
  an invented normalized result, or a failed WBS request. Unavailable
  positive-weight children propagate that state to their ancestors.
  Draft weights can be edited until they total 100%.
- Composite cells reject independent progress, quantity and execution
  report writes. Previously stored manual progress, quantities and
  execution history are not deleted or counted again. Historical quantity
  data remains readable; reports for a legacy quantity parent are shown
  read-only in Task Details.
- Adding the first child to a leaf with recorded execution is rejected
  pending an explicit data reconciliation workflow. Moving the last
  child away from a legacy composite with its own execution is also
  rejected, so old execution cannot unexpectedly reappear in rollups.
- WBS, individual task details, progress APIs and project progress use
  the same backend snapshot and effective calculation. One grouped
  quantity read and one task read per project replace per-child reads.
- The API now permits null calculated progress and contributions.
  It exposes effective cell/method and calculation status, and preserves
  stored values separately. The frontend understands the new response.
  Existing API clients that assume every progress value is numeric
  need to handle null. No database or Alembic migration is required.
- Existing calendar, readiness and task status rules are unchanged.
  Summary planned/actual dates, working duration, dependency network,
  baseline and CPM calculations are not rolled up in this milestone.

Verification in the isolated Schedule baseline:

| Check | Result |
|---|---|
| Python syntax | Passed |
| Permanent API regression suite | All ten test groups passed |
| Multi-level foundation/shell/building rollup | Exact weighted results, null draft states and recovery passed |
| Structural safety and legacy records | Direct composite writes rejected; prior records preserved; safe moves passed |
| WBS scaling check | 1,011 activity rows, correct result, no more than four SELECT queries |
| Frontend production build | Passed |
| Frontend lint | Six pre-existing warnings, zero errors |
| Chromium smoke test | Draft weights, child creation, leaf progress edit, composite field lock, quantity reporting refresh, Schedule refresh, legacy read-only reports, blocked transition and Persian mobile display |

All API and browser tests used temporary databases. Browser tests are
targeted ad-hoc checks, not a permanent UI regression suite. The scaling
check measures query counts, not a full large-project performance
benchmark. The user subsequently confirmed all ten API tests and the
production build locally and pushed the milestone as 43f0e5e. Broader
real-data regression testing remains unconfirmed.

### Read-only Schedule table --- 2026-12-22

Implemented a dedicated `ScheduleSection.jsx` inside the Project Details
control center. The table shows WBS code and name, working duration,
relative planned start and finish days, planned and actual calendar
dates, and authoritative WBS progress (including zero values).
Expansion state is shared with the WBS tab. The table uses the existing
WBS response and refresh flow; no additional API request or write is
needed to open Schedule. Its activity column and header remain visible
during internal scrolling. The active project tab is visibly marked.

The WBS response adds five nullable properties only:
`schedule_reference_date` at project level, and the stored
`planned_start_day` / `planned_finish_day` plus separate read-only
`planned_start_day_from_date` / `planned_finish_day_from_date` values
at task level. No database changes, migrations, new endpoints or
changes to task write APIs are needed.

Scheduling rules for this display:

- Use the existing simple calendar (Saturday–Thursday working;
  Friday non-working), identical to the planned-finish calculation.
- Day 0 is the first working day on or after the project reference.
  Missing references, dates earlier than the reference, and
  non-working dates have no calculated offset.
- A stored day always remains visible. A calculated day is marked with
  an asterisk when no stored day exists. Disagreement or an invalid
  offset from an existing date is explicitly shown.
- Previously stored dates, duration, relative offsets, and progress
  remain unchanged when the table is observed. Do not silently align
  a Friday start, replace relative-day data, or invent missing dates.
- Summary rows show their own stored dates and duration, not a new
  min/max aggregation. Progress still uses the existing WBS rules.
- This is not yet a relative scheduling editor, network calculation,
  Gantt chart or baseline. Custom calendars, holidays and Jalali dates
  remain outside the scope.

Verified in an isolated copy of main at da5c4c2:

| Check | Result |
|---|---|
| Python syntax | Passed |
| Permanent API regression suite | All seven tests passed |
| OpenAPI compatibility | Identical routes; only five nullable WBS properties added |
| Project data preservation | Raw database snapshots unchanged by Schedule observation |
| Frontend production build | Passed |
| Frontend lint | Six pre-existing warnings, zero errors |
| Chromium smoke test | Table values, conflict/invalid/zero handling, shared expansion, WBS edit refresh, no extra WBS requests, no unexpected writes or JS errors |
| Responsive browser checks | Desktop English and mobile English/Persian; table scrolls internally and sticky activity column remains visible |
| Visual review | Desktop and mobile Persian screenshots inspected |

API and browser testing used fresh temporary SQLite databases. The
browser script is an ad-hoc smoke test, not a committed automated UI
test. Large-project performance and other browsers have not been
benchmarked. The table was subsequently pushed with the cellular
progress milestone as 43f0e5e.

### Project calendar reference --- 2026-12-22

Project start_date is optional and now available in the project API,
setup wizard (including review), edit form and Overview. The database
column already exists in the model; no new migration is needed for an
up-to-date schema. The local user's actual database schema has not been
independently inspected.

- A project may be prepared without an actual start date.
- Setting, changing or clearing the reference does not change legacy
  planned/actual activity dates or stored relative-day fields.
- Day 0 means the first working day on or after the recorded reference
  date. The reference itself remains the date entered, even on Friday.
- calendar_service.py now provides both zero-based working-day offset
  conversion and its inverse; the reverse conversion rejects dates
  before the reference or on a non-working day.
- Conversion helpers accept a working-week definition, but special
  calendars, holiday exceptions, relative task scheduling, and CPM
  are not activated in this milestone.
- Project date display and entry use the existing Gregorian/ISO date
  convention. Jalali entry/display is not part of this milestone.
- Legacy clients omitting start_date in a project update retain the
  previous value; explicit null clears it.
- A wizard Next click now prevents implicit form submission when it
  becomes the final Create Project button.

Validation in an isolated copy of the confirmed base 4c24baa:

| Check | Result |
|---|---|
| Backend Python syntax | Passed |
| Permanent API regression suite | All six tests passed |
| Relative day conversion | Round trips across working weeks and offsets, invalid dates/offsets and overflow passed |
| Project reference API | Create, update, omit, clear, invalid date, setup and preservation of task dates passed |
| Frontend production build | Passed |
| Frontend lint | Six existing warnings, no errors or new warnings |
| Browser smoke test | Edit/reopen/clear, wizard review and explicit create, Overview, Persian label and task date preservation passed |

Both API and browser tests used temporary SQLite databases. The user
subsequently confirmed six passing tests, a successful production
build, six existing lint warnings, and successful local functional
testing. The milestone was committed and pushed as da5c4c2.
These are targeted tests, not exhaustive regression coverage.

### Modularization validation --- 2026-12-21

| Check | Result |
|---|---|
| Backend Python syntax | Passed |
| OpenAPI contract | Identical to a30f528 (33 operations) |
| API regression suite | All four tests passed before and after |
| Temporary SQLite database isolation | Passed |
| Frontend production build | Passed before and after |
| Frontend lint | Six existing warnings, no errors or new warnings |
| Browser functional comparison | Passed; identical visible text at nine checkpoints |

The regression suite exercises all 33 API operations, including
calendar scenarios, WBS and progress, readiness/dependencies and
constraints, quantities, execution reports and correction history.
The original and refactored implementations were tested in independent
temporary SQLite databases; no real project data was used.

Run the permanent test suite with the existing backend environment:

```bash
cd /mnt/c/react/ipmcs/backend
source .venv/bin/activate
python tests/test_api_regression.py
```

The FastAPI TestClient requires its compatible HTTP client package
(httpx2 for the environment used in this milestone).

The browser smoke test covered tab navigation, WBS expansion/collapse,
task details, duration editing and finish calculation, canceling edits,
creating/resolving constraints, and creating a child task. It compared
visible text before and after the refactor. The CSS build output was
unchanged. This is targeted regression coverage, not exhaustive testing
of every workflow, browser, or viewport.

### Task date persistence

The WBS response includes planned and actual task dates.
The earlier actual_finish persistence test for task 54
passed on 2026-10-27.

The current milestone additionally verifies planned-date
calculation, duration changes, and manual planned finish.

## 3. Current Git Working Tree

The last confirmed pushed checkpoint in the conversation is `e475ea9`
(project isolation). Later UI management, reporting, account lifecycle
and workspace polish patches are applied and user-confirmed; verify
actual Git history rather than assuming a commit hash. The current local
release-readiness patch is incremental on the user-approved workspace
polish source; prior migration `35e9c7a2d8b1` must be installed. No new
migration is added. No actual user DB or remote repository was changed in
this session. Commit preceding reviewed work first if still uncommitted.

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

The Schedule tab includes a read-only recorded hierarchical plan,
a separate CPM network projection with explicit relationship controls,
an interactive read-only Gantt over either data source, and versioned
local schedule acceptance/comparison, and baseline-weighted physical progress
curves with explicit actual observations, and a distinct read-only
remaining-network execution forecast.
Composite dates and duration are derived in the backend. Legacy summary
schedules are preserved separately; network results do not overwrite
recorded dates. Forecast scenarios are temporary; this is not yet a full forecast versioning
or resource management interface.

The page is now a coordinator for shared project data, navigation,
selection, expansion state and refresh callbacks. Related UI is grouped
in `frontend/src/pages/project-details/`:

- `WBSSection.jsx`: WBS section, recursive task rows and child-task form.
- `TaskDetails.jsx`: task details, edit/save behavior and execution constraints.
- `ProjectSummaryTabs.jsx`: Overview and remaining placeholder tabs.
- `ScheduleSection.jsx`: recorded plan table, shared schedule mode switch.
- `NetworkSchedule.jsx`: CPM preview, diagnostics and relationship controls.
- `GanttSchedule.jsx` and `GanttSchedule.css`: cohesive interactive chart and its scoped styling.
- `ganttModel.js`: pure temporal projection, interval geometry and link layout, tested by `frontend/tests/gantt-model.test.js`.
- `BaselineSchedule.jsx` and `BaselineSchedule.css`: version history, review/acceptance, and hierarchical variance table.
- `ProgressCurve.jsx` and `ProgressCurve.css`: planned/actual curve, cell contribution review and observation capture/history.
- `ForecastSchedule.jsx` and `ForecastSchedule.css`: temporary scenario inputs, diagnostics and cellular forecast results.
- `utils.js`: shared translation, progress and schedule-display helpers.

`ProjectDetails.css` contains the new table and active-tab styles.
`TaskExecutionReports.jsx` now supports historical read-only reports and
refreshes shared project data on a successful report save. No one-file-per-field split is
needed. The largest module remains roughly 1,000 physical lines, with
about 800 nonblank lines, to keep closely related WBS behavior together.

### Backend module boundaries

- `main.py`: app initialization, CORS, table initialization, root/health
  endpoints, and APIRouter registration.
- `project_routes.py`: projects, setup, dashboard, project progress and WBS.
- `task_routes.py`: task listing, creation, editing, progress history and structural validation.
- `readiness_routes.py`: task dependencies, readiness and execution constraints.
- `execution_routes.py`: quantities, quantity history and execution reporting.
- `task_service.py`: shared task helpers, readiness, dependency cycles
  and planned finish.
- `cell_service.py`: structural safety, effective progress and schedule
  calculation using a shared cached per-project snapshot.
- `network_service.py`: project network load, cellular precedence gates,
  expanded cycle validation and read-only CPM forward/backward pass.
- `baseline_service.py`: pure candidate construction, frozen cellular scope and variance comparison.
- `baseline_routes.py`: consistent review/read, serialized acceptance, version history, physical-progress observation capture and integrity checks.
- `progress_curve_service.py`: frozen hierarchical weights, working-day progress functions, and actual observation inputs.
- `forecast_service.py`: fixed actual events, remaining-work variables, conditional release bounds, and retained-logic future-network analysis.
- `database.py`: existing engine and session factory, plus the shared
  `get_db` dependency; `main.get_db` remains available for test overrides.

The modularization preserved the startup command (`uvicorn main:app`),
API URLs, request and response schemas, models, migrations, and database
URL. The subsequent calendar-reference milestone adds only the optional
project start_date field to API schemas; existing models and migrations
are unchanged.

### Working-day calendar implementation

- `backend/calendar_service.py` contains the working-day
  calculation functions.
- `backend/schemas.py` exposes duration through task schemas.
- `backend/task_service.py` provides the planned-finish adapter.
  `project_routes.py` and `task_routes.py` use it in the same API workflows.
- `resolve_planned_finish` accepts date objects and ISO
  date strings and returns an ISO date string or None.
- Existing SQLAlchemy date columns remain String(10).
- No database migration was required for this milestone.
- The successor readiness error caused by an undefined
  blocking_reasons variable was fixed in commit db11f47.

The simple calendar now supports CPM date projections; public holidays
and individual task calendars are not implemented.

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

The lint run recorded on 2026-10-27 reported six warnings and no errors. The modularization milestone reran lint and confirmed the same six warnings; two now point to project-details/TaskDetails.jsx:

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

1. Confirm the already user-approved workspace polish and preceding
   milestones are committed/pushed; verify actual Git history.
2. Apply the local release-readiness patch only after its check passes.
   Run `bash tools/check-release.sh`, verify the installed database using
   `python backend/database_admin.py status`, create a verified backup
   outside Git, and rehearse recovery into a separate new file (never
   replace the live database during a test).
3. Confirm local sign-in and the DEMO project with the checked launcher
   after stopping any existing backend. Review and commit only intended
   source files; verify remote status.
4. Treat the result as a controlled local pilot. Continue with real
   project acceptance, user feedback and only justified defect fixes.
   Discuss remote deployment/security and any specialist additions
   separately instead of expanding scope automatically.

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

The implemented cellular progress model is hierarchical:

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
-   Draft sibling weights may be incomplete while constructing the WBS.
    Their effective total must equal 100% before progress is authoritative.
-   Validation prevents duplicate reports, invalid quantities and unsafe
    structural transitions or overwriting of historical information.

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


## 14. Historical Handoff --- 2026-12-21

### Balanced frontend and backend modularization

Base: a30f528. The refactor is a single coherent change on a separate
review branch. No new user-facing feature or database change is included.

Before: main.py (3,309 lines) and ProjectDetails.jsx (3,031 lines).
After: main.py (63 lines) and ProjectDetails.jsx (814 lines), supported
by five backend modules and four project-details frontend modules.
All 43 functions from the original main.py have identical Python ASTs
after normalizing only the app/router decorator name.

Verified: the OpenAPI document is identical; the permanent API tests
passed on both versions; both production builds and lint runs passed
with the same six existing warnings; Chromium smoke tests passed on
both versions with matching visible text at nine checkpoints.

Limitations: some pre-existing Python deprecation warnings, the six
frontend lint warnings, and existing scheduling/legacy date behavior
are intentionally unchanged. No complete visual comparison across
all devices or exhaustive regression test was performed.

## 15. Docker Local Pilot --- 2026-12-26

Branch: deployment/docker.

Implemented:

- Backend and frontend Dockerfiles and build exclusions.
- Multi-stage React production build served by Nginx.
- Internal API reverse proxy.
- Non-root backend execution with UID/GID 10001.
- Database validation before API startup.
- External persistent SQLite volume.
- Backend health check and frontend startup dependency.
- Local-only access through port 8080.

Verified by the user:

- Both Docker images built successfully.
- Initial backend automated suite: 47 tests passed.
- Database integrity and schema validation passed.
- Eight manual application checks passed.
- Four manual persistence checks passed.
- Container removal and recreation preserved stored data.
- Original local database was not replaced.

No application feature or database migration was introduced.

See docs/DOCKER_DEPLOYMENT.md for operational instructions.

Remaining work:

- Final release regression checks.
- Review, commit and push Docker deployment files.
- Public server configuration, HTTPS and secure cookies.
- Off-server backup and recovery verification.
- Controlled online pilot acceptance.

### Docker final verification

- All 67 automated release tests passed.
- Production build passed with zero lint errors.
- Docker backup and external export passed.
- Independent recovery and integrity checks passed.
- Original and active databases were preserved.
- Application remained healthy throughout the procedure.

Local Docker pilot validation is complete.
Git publication and public deployment remain separate steps.
