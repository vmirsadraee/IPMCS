# Google sign-in (professional development, backend-only)

## Scope and account policy

- OAuth 2.0 authorization code flow with OpenID Connect, state, a separate
  browser-binding cookie, one-use server-side flow, nonce and S256 PKCE.
- Google's supported Python library validates the signature, issuer,
  audience and expiry. The application also checks nonce, authorized
  presenter, subject and verified email. For this version, accept Gmail and
  Google-hosted Workspace addresses; other Google-account email addresses
  need independent mailbox verification.
- Identify a returning Google account by canonical issuer and subject, never
  by email. No automatic linking to an existing account. A matching existing
  email must use its established sign-in method; explicit linking requires a
  future authenticated account-linking workflow.
- A new Google account is a member with a seven-day trial and no local
  password. The non-hash sentinel external-only cannot authenticate by
  password. A trusted existing CLI/admin password reset can assign a local
  password; self-service password establishment is not implemented. The
  Google button is not available for administrator accounts at this stage.
- Existing local credentials, project access, trial expiry and session
  revocation policies remain in place. A returning Google account does not
  receive a fresh trial. Do not overwrite an account email when Google later
  returns a different address; account change/recovery requires re-verification.
- Request only openid/email/profile. No Gmail mailbox, Drive, contacts or
  offline access. Never persist Google access tokens, ID tokens or refresh
  tokens. An authorization transaction retains its short-lived PKCE verifier
  in the private DB until consumption/expiry cleanup. Recovery copies clear
  all outstanding transactions, email verification proofs and sessions.

## Enable only after acceptance

The backend endpoints are disabled by default. To test later, use a dedicated
Google Cloud OAuth Web application client and an approved **HTTPS staging**
origin; the public origin must exactly match the allowed-origin configuration.

Configuration names (no credentials in Git, chat, frontend or logs):

- IPMCS_GOOGLE_LOGIN_ENABLED=1
- IPMCS_GOOGLE_CLIENT_ID
- IPMCS_GOOGLE_CLIENT_SECRET
- IPMCS_PUBLIC_ORIGIN
- IPMCS_SECURE_COOKIE=1
- IPMCS_ALLOWED_ORIGINS includes the exact public HTTPS origin.

For production at officeapp.ir, register this exact authorized redirect URI:

    https://officeapp.ir/api/auth/google/callback

Google Auth Platform setup: configure Branding, Audience/test users, basic
OIDC scopes and an OAuth Web application client. Use separate test and
production credentials when practical. Configure approved domain and required
privacy/terms information before public use; do not share the client secret.

Before setting the flag, finish the frontend integration, browser/HTTPS
acceptance, scoped reverse-proxy rate limits, callback access-log redaction
(strip query strings in both Uvicorn and all proxy/access logs), and monitoring.
The service uses a ten-minute flow TTL, cleans expired flows on new starts
and caps outstanding flows at 500. This global cap cannot replace edge
rate limits or protect independently against deliberate exhaustion. Review
dependency updates and the operating environment's TLS configuration.

## Frontend protocol (future UI)

- POST /api/auth/google/start from the site's approved origin. Navigate the
  browser to the returned authorization_url only after explicit user action.
- Google's top-level GET callback must carry the short-lived Secure,
  HttpOnly, SameSite=Lax transaction cookie. A successful callback creates
  the normal Secure, HttpOnly, SameSite=Strict IPMCS session and redirects
  to the fixed site origin with a non-sensitive fragment /#google=success.
- Other outcomes: failed, canceled, unavailable, expired, existing-account.
  Remove the fragment promptly; show the corresponding friendly message.
  Login must be verified with /api/auth/me, not by trusting the fragment.
- Authorization codes and state reach the callback query string; never
  forward them to the frontend or third-party analytics. Test actual
  cross-site cookie behavior in supported browsers before public activation.

## Migration and tests

Revision 7f31a8c2d6e4 follows 2c8e1a95f7b3. The new table is empty on
upgrade. The migration does not rewrite accounts/projects. No real Google
credentials or outbound provider traffic were used in the tests; synthetic
RSA signatures and mocked provider HTTP responses exercise token verification
and application behavior. Real consent, browser redirect, TLS/network
connectivity and Google configuration remain to be verified separately.

Install the pinned backend dependencies in the development virtual environment
and run:

    python backend/tests/test_google_signin.py

Then run the six previous backend suites and migrate a separate copy of the
real database, before touching any active or production database.

References:
- https://developers.google.com/identity/openid-connect/openid-connect
- https://developers.google.com/identity/gsi/web/guides/verify-google-id-token
- https://developers.google.com/identity/oauth2/web/guides/get-google-api-clientid
