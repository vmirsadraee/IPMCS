# IPMCS Docker Deployment

## 1. Deployment status

Local Docker pilot verified on 2026-12-26.
Public internet deployment is not yet approved.

## 2. Architecture

- Frontend: React production build served by Nginx.
- Backend: FastAPI, Python 3.12 and Uvicorn.
- Database: SQLite at /data/ipmcs.db.
- External volume: ipmcs_ipmcs_data.
- Backend runtime UID/GID: 10001.
- Local application URL: http://localhost:8080.
- Backend port 8000 is not published to the host.
- No database files are intentionally included in images.

## 3. Prerequisites

- Docker Engine or Docker Desktop.
- Docker Compose v2 or later.
- Git repository checkout.

## 4. Initial setup

Run from the repository root:

    docker compose config --quiet
    docker compose build
    docker volume create ipmcs_ipmcs_data

For a new empty database only:

    docker compose run --rm --no-deps backend \
      python database_admin.py init

Create the first administrator using manage_users.py.
Check its CLI help before creating the account.

For existing data, use a verified independent recovery copy.
Never mount or overwrite the original live database.

    docker compose run --rm --no-deps \
      -v "/absolute/path/to/verified-copy.db:/import/source.db:ro" \
      backend python database_admin.py restore-copy \
      /import/source.db /data/ipmcs.db

Initialization and recovery refuse to overwrite existing files.
Choose only one initialization method.

## 5. Start and verify

    docker compose up -d
    docker compose ps
    curl -fsS http://localhost:8080/api/health
    docker compose exec backend python database_admin.py status

Expected API response:

    {"status":"healthy"}

The backend refuses startup if database validation fails.

## 6. Routine operations

    docker compose stop
    docker compose start
    docker compose restart
    docker compose logs --tail=80
    docker compose down

The external volume survives Compose container removal.
Never manually delete the data volume without verified backups.

## 7. Backup

Create a verified SQLite snapshot inside the volume:

    docker compose exec backend \
      python database_admin.py backup /data/pilot-backup.db

Copy the snapshot outside Docker:

    docker compose cp \
      backend:/data/pilot-backup.db ./pilot-backup.db

Use unique backup filenames for subsequent backups.
Keep backups outside Git and preferably outside the server.
Verify copied backups before relying on them.

## 8. Recovery

Use database_admin.py restore-copy to create a new database.
Existing database files must never be overwritten in place.
Previous login sessions are revoked in recovery copies.

Rehearse recovery separately before switching a live service
to a recovered database.

## 9. Update

Create and verify a backup before updating.

    docker compose build
    docker compose up -d
    docker compose ps

If a new version requires a database migration, review and
test that migration separately before restarting the service.

## 10. Verified local acceptance

- Both Docker images built successfully.
- Initial backend automated tests: 47 passed.
- Backend non-root runtime verified.
- Database integrity and foreign-key checks passed.
- Database revision: 35e9c7a2d8b1.
- Nginx to FastAPI health request returned HTTP 200.
- All eight manual application checks passed.
- All four manual persistence checks passed.
- Container removal and recreation preserved project data.
- Original local database remained separate.

## 11. Public deployment requirements

Before internet exposure:

- Configure a domain and HTTPS.
- Set IPMCS_ALLOWED_ORIGINS to the approved HTTPS origin.
- Set IPMCS_SECURE_COOKIE=1.
- Configure a secure reverse proxy and firewall.
- Keep the backend port private.
- Establish off-server backups and recovery procedures.
- Review account security and operational monitoring.
- Decide whether to deploy demonstration or real project data.

The current configuration is a controlled local pilot,
not a completed public production deployment.

## 12. Final release verification

Verified on 2026-12-26:

- Backend automated tests: 47/47 passed.
- Frontend automated tests: 20/20 passed.
- Total automated tests: 67/67 passed.
- Frontend lint: 6 existing warnings, zero errors.
- Production build: PASS.
- Cross-account route checks: 98.
- Viewer write routes denied: 21.
- Docker database backup: PASS.
- Backup export outside Docker: PASS.
- Independent recovery copy: PASS.
- Recovered database integrity: PASS.
- Foreign-key violations: 0.
- Previous recovery-copy sessions revoked.
- Active database and original backup preserved.
- Application remained healthy during backup and recovery.

Remaining limitations:

- Public HTTPS deployment has not been tested.
- Off-server backups have not been established.
- Backup file permissions require production hardening.
- Fresh Docker database initialization remains untested.
- Recovery was verified without switching the live service.
- Existing dependency deprecation warnings remain.
