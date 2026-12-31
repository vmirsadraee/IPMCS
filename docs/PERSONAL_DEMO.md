# Personal reservoir example projects

Each authenticated account (including active trial accounts) can add a single,
fully editable personal copy on the dashboard, open it, and remove the copy
with an explicit destructive-action confirmation. Administrators retain their
existing global visibility, as for all projects. The standard account access
checks continue to apply, and expiry does not delete the project.

## Data and trust boundary

Use the original operator-exported `demo-reservoir.json` produced by
`ipmcs_demo_transfer.py export` (format ipmcs-demo-transfer-v1, source revision
35e9c7a2d8b1, project DEMO-RESERVOIR-01). Keep it outside Git and the frontend
public directory. Review project descriptions, notes, report references,
resource rates, and other contents for suitability for public trial users.

Do not upload client-supplied files to the API. The template must be a local
operator-controlled absolute file, approved by its payload SHA256. By default
creation is disabled. Validating the original template makes no DB writes:

    python backend/demo_template.py /absolute/path/demo-reservoir.json

If validation reports a missing historical reference, do not bypass it: the
specific frozen data needs review before publishing. No partial copy, live
template project access, or replacement of an occupied project's IDs occurs.

The clone uses an immediate SQLite write transaction, assigns fresh project and
record IDs, remaps every supported relational reference, recomputes the
hierarchy scopes from the *frozen* schedule, remaps dependency IDs, references
in progress observations (including previous observation and schedule digest),
and cost-budget cell/resource IDs. Original dates, quantities, weights,
versions and amounts remain unchanged. The copied documents have new valid
digests because identities have changed. The exported file is not modified.
The service creates only one owner membership and a dedicated provenance row.
Self-registration, email, subscriptions, sessions, audit provenance, and other
accounts are not copied.

Ordinary project deletion still refuses accepted baselines and budgets;
personal examples must be removed from the dashboard's dedicated action.
Removal is authorized by the signed-in account's explicit provenance and
the exact instance ID, not by a name or code prefix. It deletes the entire
example (including subsequent edits, resource history and frozen snapshots)
in one transaction, preserves account and security audit records, and
refuses unexpected shared membership or cross-project relational references.
Existing shared/project records, including the original reservoir example if
already installed, are not changed. Example membership delegation is disabled
in the UI/API and trusted local membership CLI.

## Migration and isolated trial

Revision ab2e91c74d60 adds only the personal_demo_projects provenance table.
Apply Alembic on an independently backed-up and verified rehearsal copy before
serving. Never replace the live project database or migrate production at
this stage.

After validating the approved template and migrating the rehearsal DB, launch
the existing local backend with explicit environment values:

    IPMCS_DEMO_ENABLED=1 \
    IPMCS_DEMO_TEMPLATE_PATH=/absolute/path/demo-reservoir.json \
    IPMCS_DEMO_TEMPLATE_SHA256=<validated-payload-checksum> \
    python backend/database_admin.py --database /absolute/path/rehearsal.db serve

Do not paste the placeholder literally. Use the SHA256 printed by validation
and compare against the earlier approved export. The production deployment
later needs an operator-managed read-only template mount and explicit flags;
do not enable it by copying real project data to the Git repository.

When template configuration is missing, disabled, or invalid, creation is
unavailable. Existing personal examples can still be opened and removed.
The dashboard refreshes the project list after either action.

## Tests

From repository root with the backend virtual environment:

    python -W ignore backend/tests/test_personal_demo.py
    python -W ignore backend/tests/test_project_access.py
    python -W ignore backend/tests/test_account_foundation.py

Also run the other existing auth/domain/release tests. From frontend:

    npm test
    npm run build

Optional browser test (synthetic API responses only; requires Python
Playwright and Chromium, or set CHROMIUM_PATH to the installed executable):

    npm run preview -- --host 127.0.0.1 --port 4177
    # In a second terminal from frontend:
    python tests/personal_demo_browser.py

Real-template verification is separate: run the validator on the original
private file, then use two existing test accounts against the migrated
rehearsal database. Each must be able to add, edit, open and remove only its
own copy; compare the original and untouched second example. No real
template is bundled in this code patch.
