# Email registration (professional development, backend-only)

## Enrollment flow

1. Request a verification link: POST /api/auth/registration/start with email.
2. Return an identical 202 response for accepted, existing, cooldown-limited
   and budget-limited mailboxes. The response never contains the token.
3. Send a random 256-bit proof by configured authenticated TLS SMTP. The
   URL is generated from a fixed approved HTTPS origin, not request headers:
   `https://<public-origin>/register#token=...`. Store only its SHA-256
   digest. The proof expires after 30 minutes; resends rotate it.
4. POST /api/auth/registration/complete with the token, display_name and
   password. Set the password and create the member account only now, with
   an immutable random internal username and a seven-day trial. Completion
   consumes the proof transactionally. Do not silently link another account.
5. Sign in using the verified email or the existing username field of
   POST /api/auth/login. The session/cookie shape remains unchanged.

Existing users and administrator-created accounts retain permanent access.
Registration does not create, expose or send actual project information.
Email comparison is ASCII case-insensitive in the account database. Preserve
the local part for delivery, lowercase the domain, and do not collapse dots or
plus aliases. Additional addresses can receive separate trials; alias and
repeat-registration abuse requires a separate business policy. Internationalized
mailboxes, password recovery, account linking and OAuth are future work.

## Deployment gate (off by default)

Do not enable on the operational site until the separate registration page and
verification-link handling have been completed, real delivery is tested, and
abuse controls at the reverse proxy are configured. Add scoped edge rate limits
for registration and login, monitoring and a bot-control strategy as needed.

Required backend environment when ready (names only; keep real credentials in
private deployment configuration, never Git):

- IPMCS_EMAIL_REGISTRATION_ENABLED=1
- IPMCS_SECURE_COOKIE=1
- IPMCS_ALLOWED_ORIGINS includes the exact approved HTTPS origin.
- IPMCS_PUBLIC_ORIGIN (fixed HTTPS origin, no path or query).
- IPMCS_SMTP_HOST, IPMCS_SMTP_PORT, IPMCS_SMTP_MODE (starttls or ssl).
- IPMCS_SMTP_USERNAME, IPMCS_SMTP_PASSWORD, IPMCS_SMTP_FROM.

Use a validated sender with SPF/DKIM/DMARC appropriate to the provider.
The service applies a two-minute resend cooldown per pending email, a rolling
100-send-attempt hourly global budget and expiration cleanup on start requests.
This global budget is not a substitute for edge protections. Delivery is
best-effort after the database commit, with generic failure logging; a provider
outage may require a resend after the cooldown. Add durable delivery/monitoring
and periodic stale-proof cleanup before broad rollout if needed.
No actual SMTP credentials or delivery were used by the automated tests.

The future frontend must read the URL fragment once, remove it from browser
history promptly, POST it in the request body only, and avoid third-party
scripts on the verification page. Do not make GET requests consume proofs.

## Database

The new revision is `2c8e1a95f7b3`, following `9b7e4c2a61d0`. It adds two
tables only; it does not rewrite user accounts or project tables. Verified
recovery copies revoke outstanding registration proofs as well as sessions.
The active and production databases must not be changed before testing a
separate migration copy.

Run the new standalone test plus all existing backend suites:

    python backend/tests/test_email_registration.py
    python backend/tests/test_account_foundation.py
    python backend/tests/test_authentication.py
    python backend/tests/test_project_access.py
    python backend/tests/test_api_regression.py
    python backend/tests/test_release_workflow.py
