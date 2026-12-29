# Account foundation (professional development)

This change is backend-only. It does not expose registration, provider login,
email delivery or billing. Do not deploy it before testing a migrated copy
of the operational database.

## Design

- Keep administrator/member roles and project permissions unchanged.
- Add nullable email, verification time and creation time. Existing unknown
  values remain NULL. Email uniqueness uses SQLite NOCASE (ASCII); later
  registration must define canonical email normalization and verify ownership.
- External identities are unique by verified issuer and subject, not email.
  No OAuth tokens are stored in this table. Provider proof, state, nonce,
  callback validation, and explicit account linking are future work.
- One current entitlement per account: permanent or trial. Its effective
  state is derived from UTC epoch seconds, not a separately cached status.
- Migrate every existing account to permanent entitlement without changing
  role, credentials, active status, sessions or project membership.
  CLI and administrator-created accounts retain permanent access.
- The seven-day trial starts when the future verified registration flow
  grants it. No public trial creation route exists yet. Trial accounts
  must be members. Expired or missing entitlements block protected routes
  and password sign-in without deleting projects.
- Authentication response bodies and session format remain unchanged.
  An established session without entitlement is rejected with HTTP 401;
  a valid password with an expired/missing entitlement returns HTTP 403.
  A user-facing expiration/renewal screen is still required.
- Existing password hashing is unchanged. Before exposing external-only
  accounts, design a disabled local-password credential and secure linking.

## Test on a separate copy before touching the local or production DB

Run the new standalone test and existing backend regression suites in the
existing supported virtual environment. From the repository root:

    python backend/tests/test_account_foundation.py
    python backend/tests/test_authentication.py
    python backend/tests/test_project_access.py
    python backend/tests/test_api_regression.py
    python backend/tests/test_release_workflow.py

Use the verified database backup procedure before changing schema. For a
migration rehearsal, select a NEW recovery copy (not the original backup
or active file), set IPMCS_DB_PATH to its absolute path, and run Alembic
from backend. Check database_admin.py status and application access after
the migration. The new head is 9b7e4c2a61d0; downgrade is intentionally
blocked because it would discard account data.
