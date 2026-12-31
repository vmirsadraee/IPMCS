# Professional account entrance

This package connects the React entrance to the verified-email and Google
backend enrollment features introduced at 1371d9c. No database schema changes.

## Behavior

- Existing username/password login remains available regardless of enrollment
  settings. Verified email addresses can be used in the same field.
- Public GET /api/auth/options reports two boolean capabilities, independently.
  It never returns provider secrets, account details, session data or URLs.
  A missing capability endpoint or temporary network failure does not prevent
  existing password sign-in.
- New email registration starts with an address only. The response is generic.
  The user follows the verification link within 30 minutes, enters a name and
  password (12–256 characters), confirms it, and signs in explicitly.
- /register#token=... is scrubbed before React Router mounts; the proof is
  held only in memory. Reloading the scrubbed page requires opening the original
  email link again. If a user is already signed in, the link is discarded and
  the current account is preserved; sign out and reopen the link to register.
- Google starts via a same-origin POST and top-level navigation to the fixed
  HTTPS Google authorization endpoint. The callback's result fragment is
  scrubbed and treated as a message only; actual session authentication always
  comes from GET /api/auth/me.
- Both features remain disabled by default; valid server settings are required
  for their buttons. Configuration checks do not test provider reachability.
  Follow EMAIL_REGISTRATION.md and GOOGLE_SIGNIN.md to configure on a separate
  HTTPS staging instance before production. Apple/Microsoft are not implemented
  by this package; no placeholder buttons are exposed.
- Trial expiration is enforced on the server. This page does not change billing
  or project permissions and does not delete account data.

## Local regression

From repository root, with backend venv activated:

    python -W ignore backend/tests/test_auth_options.py
    python -W ignore backend/tests/test_authentication.py
    python -W ignore backend/tests/test_account_foundation.py
    python -W ignore backend/tests/test_email_registration.py
    python -W ignore backend/tests/test_google_signin.py
    python -W ignore backend/tests/test_project_access.py
    python -W ignore backend/tests/test_api_regression.py
    PYTHONUNBUFFERED=1 python -W ignore backend/tests/test_release_workflow.py

From frontend:

    npm ci
    npm test
    npm run build

Optional browser smoke test on the built frontend (requires Python Playwright
and its Chromium, or set CHROMIUM_PATH to an installed Chromium executable):

    npm run preview -- --host 127.0.0.1 --port 4177
    # In a second terminal, from frontend:
    python tests/auth_browser_smoke.py

The browser test intercepts HTTP and Google navigation. It does not contact
any real email service or identity provider. Real delivery and Google sign-in
must be tested on staging with actual operator configuration.
