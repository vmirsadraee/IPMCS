# IPMCS — Local installation, backup and release verification

This runbook covers the supported **local Windows/WSL installation**.
The examples assume the repository is `/mnt/c/react/ipmcs`. The current
release does not require a new migration or a replacement of an existing
database. No command in this guide automatically pushes to Git, replaces
a production database, or exposes the service to other computers.

## 1. Existing installation

Open WSL and activate the existing virtual environment:

```bash
cd /mnt/c/react/ipmcs
source backend/.venv/bin/activate
python backend/database_admin.py status
```

Check that the printed **Database** is
`/mnt/c/react/ipmcs/backend/ipmcs.db` (unless you intentionally selected
a different file), integrity is PASS, foreign-key violations are zero,
required tables/columns are PASS, and the schema revision agrees with the
expected revision. Status only reads the chosen database. It cannot
create a missing one; if any check fails, stop and investigate rather
than stamping the revision or initializing a replacement.

The existing database and accounts are preserved. No password is changed,
no project is automatically created, and no demo is reinstalled.

### Start the local program

Stop the old backend before starting a replacement on port 8000. In
one terminal (venv active):

```bash
python backend/database_admin.py serve
```

The launcher checks the database, sets its absolute path for the backend,
and starts Uvicorn on `127.0.0.1:8000`. It refuses to start when the
database is missing, unrecognized, out of date or fails the checks.
Use `serve --reload` only during development. A non-default port is
possible, but Vite's normal proxy targets 8000.

In another terminal:

```bash
cd /mnt/c/react/ipmcs
npm --prefix frontend run dev
```

Open the URL Vite prints (normally http://localhost:5173).
Do not run two backends on the same port. For production **local**
frontend assets use `npm --prefix frontend run build` then
`npm --prefix frontend run preview`; the preview proxy still requires a
running local API. Vite preview is not an internet deployment server.

For the legacy `uvicorn main:app` command, direct Python imports and
external scripts, the original relative CWD database behavior is
retained when no explicit path is configured for compatibility. Prefer
the checked launcher. The local user-management CLI itself defaults to
the backend directory independent of CWD, and prints its chosen file.

## 2. Verify release (no writes to the real project DB)

From repository root:

```bash
bash tools/check-release.sh
```

The script selects the backend venv (or set `IPMCS_TEST_PYTHON` to an
explicit interpreter). It checks Git whitespace if run in Git, executes
the regression/auth/access/release groups in separate processes using
temporary SQLite files, then runs the frontend tests, lint and build.
The lifecycle test also starts a real localhost backend on an unused
non-default port and shuts it down. It never uses the real database,
even when the current environment has an IPMCS_DB_PATH set.

Expected final line: `ALL AUTOMATED RELEASE CHECKS PASSED`.
Historical Python/Pydantic deprecation and frontend lint warnings are
tracked separately; any failed test or nonzero check must be reviewed.

## 3. Backup with the application running

After confirming the intended path with status:

```bash
python backend/database_admin.py backup
```

The tool uses SQLite's online backup API (committed changes including
WAL data, not uncommitted changes) instead of copying a running database
file with cp. It checks the completed staged snapshot before publishing
it to a NEW name. The default destination is the sibling
`/mnt/c/react/ipmcs-backups/` directory, outside the Git repository.
You can pass a different new destination:

```bash
python backend/database_admin.py backup /mnt/c/react/ipmcs-backups/manual-checkpoint.db
```

The parent directory of an explicit destination must exist. Never give
an existing filename: the tool refuses overwrites and stale SQLite
sidecars. Inspect the printed path and successful checks. A readable
backup with an older schema or foreign-key violations may be preserved
but will be marked not ready for the current version. Do not ignore
that warning.

**Privacy:** copies contain project records, account password hashes,
historical session records and audit data. They are NOT encrypted and
Windows filesystem ACLs may differ from WSL permission bits. Keep them
outside Git, in a private folder with appropriate access, and use a
separate protected/off-device backup for actual disaster recovery. The
tool will not delete or rotate backups, upload them or schedule jobs
automatically. Retention and protected offline storage are operator
decisions. Use the status command to check any backup before relying on
it. A local integrity check is not a guarantee against device loss.

## 4. Rehearse recovery without affecting any existing project

Select an actual backup filename printed by the tool. Use a new destination:

```bash
python backend/database_admin.py restore-copy \
  /mnt/c/react/ipmcs-backups/ACTUAL_BACKUP_NAME.db \
  /mnt/c/react/ipmcs-backups/recovery-test.db

python backend/database_admin.py --database /mnt/c/react/ipmcs-backups/recovery-test.db status
```

The tool reads the source, creates a **separate** recovery file,
invalidates old login sessions in the new copy, and checks its integrity
and foreign keys. User account passwords and project/history data are
retained. The source backup and original database are not overwritten.
Do not reuse a recovery filename. The backup may be older than the
current app; an out-of-date recovery file needs a reviewed migration
before serving.

If a real recovery is necessary, stop the original backend first and
explicitly choose the checked recovery file:

```bash
python backend/database_admin.py --database /absolute/path/recovery-test.db serve
```

The application is then using the selected copy; the original is untouched.
Only perform this when intentionally switching databases. Re-sign in.
If you also need local account or migration commands against that copy,
set the same explicit `IPMCS_DB_PATH` (absolute file path) in the terminal:

```bash
export IPMCS_DB_PATH=/absolute/path/recovery-test.db
python backend/manage_users.py list-users
```

Do not run `alembic upgrade` blindly against an active database; verify
the intended path, create a verified snapshot and use the explicit path,
with the service stopped and the upgrade reviewed. The recovery command
does not auto-migrate or automatically replace the live database. For
normal operation again, unset any recovery override, stop the recovery
backend and run the checked launcher on the intended original database.

## 5. Completely fresh installation (optional; NOT for the existing installation)

For a new environment only:

```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install -r backend/requirements.txt
npm --prefix frontend ci

python backend/database_admin.py init
python backend/database_admin.py status
python backend/manage_users.py create-admin admin --display-name "Administrator"
python backend/database_admin.py serve
```

The dependency manifest pins direct tested versions (including the
TestClient transport). Install into a clean venv; do not casually upgrade
an existing validated venv. The initializer refuses any existing file.
It creates a staged base schema, runs the complete Alembic chain, checks
it, and publishes only a new verified file. The old baseline migration
assumes the original project tables exist; bare alembic upgrade on an
empty SQLite file is not the bootstrap procedure. No starter account
or known password is automatically inserted. Enter a new strong
password interactively (not as a command argument).

## 6. Scope and release gate

The current release is intended for controlled local pilot use. Tests
cover correct calculations, snapshot consistency, user access and backup
rehearsal, not every possible real project or concurrent workload.
Do not infer internet/enterprise security certification, multitenant
hosting readiness or high-availability guarantees. Before a remote
deployment, separately design TLS, cookie/origin configuration, network
routing, server access, credentials, protected off-device backups,
monitoring and appropriate capacity/concurrency validation.

Retain the user-approved DEMO project as the functional visual acceptance
fixture. After a successful release check and real database status/backup,
commit only explicitly reviewed source files. Git restores source code,
not SQLite project data; never stage real databases, snapshots, backups,
password files or temporary install files.
