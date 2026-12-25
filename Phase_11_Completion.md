# Phase 11 | Release and verification guide

Based on merged Phase 10 `b64d3cc87474eb4f042db80eb6e3591b4ba8842e`. The ZIP contains maintenance/ for a clean installation and integration/ for an existing Git clone. Choose one path. The three numbered patches cover security and monitoring, deployment and CI, then documentation and screenshots. No push or production migration is required to inspect the release.

## Windows PowerShell upgrade

Use Python 3.12.10 x64 and your existing environment. Stop Uvicorn. Open the repository root in VS Code. Review git status and commit any source changes you intend to keep before applying the series. Keep your private .env, .venv, data directory and Compose project directory in place.

### 1. Back up your selected database

For the existing PostgreSQL installation, start Docker Desktop and run the following from the Phase 10 root. This uses the container’s own configuration and saves the backup outside Git. Check the backup listing before continuing.

~~~powershell
$backup = Join-Path $env:USERPROFILE ("maintenance-backup-" + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $backup | Out-Null
docker compose up -d --wait postgres
docker compose exec -T postgres sh -c 'pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /tmp/before-phase11.dump'
if ($LASTEXITCODE) { throw 'Database backup failed' }
docker compose exec -T postgres pg_restore --list /tmp/before-phase11.dump
if ($LASTEXITCODE) { throw 'Backup listing failed' }
docker compose cp postgres:/tmp/before-phase11.dump "$backup\before-phase11.dump"
if ($LASTEXITCODE) { throw 'Backup transfer failed' }
Get-Item "$backup\before-phase11.dump"
~~~

For SQLite instead, close every writer. Copy the configured database and any associated journal files to a private folder. Adjust the path if your DATABASE_PATH differs.

~~~powershell
$backup = Join-Path $env:USERPROFILE ("maintenance-backup-" + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item '.\data\maintenance.sqlite3*' -Destination $backup
~~~

### 2. Integrate the ordered patches

Save the ZIP in Downloads. Run from your clean Phase 10 checkout. If your main branch contains later work, review any conflicts before accepting the merge.

~~~powershell
git status --short --branch
git switch main
git pull --ff-only origin main
if ($LASTEXITCODE) { throw 'Review your main branch before continuing' }
git switch -c feature/phase-11-release
if ($LASTEXITCODE) { throw 'Check the feature branch name' }
$stage = Join-Path $env:TEMP ("maintenance-p11-" + [guid]::NewGuid())
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\AI_Maintenance_Phase11.zip" -DestinationPath $stage
$patches = @(Get-ChildItem "$stage\integration\*.patch" | Sort-Object Name)
if ($patches.Count -ne 3) { throw 'Expected three Phase 11 patches' }
git am --3way -- $patches[0].FullName $patches[1].FullName $patches[2].FullName
if ($LASTEXITCODE) { throw 'Inspect git status and resolve conflicts before continuing' }
git log -3 --oneline
~~~

Use git status to identify conflicts. After resolving a file, stage it with git add and run git am --continue. To cancel the in-progress series use git am --abort. Preserve any local code when reconciling conflicts.

### 3. Install and verify

Install the revised PyJWT 2.15.1 and pypdf 7.4.2 pins. Clear any prior PHASE9_POSTGRES_TEST override before the SQLite run. The existing CPU encoder, model bundles and default database selection are reused.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE) { throw 'Dependency installation failed' }
& $python -m pytest -q
if ($LASTEXITCODE) { throw 'Review test failures' }
~~~

For PostgreSQL, install its driver and run all cases with a dedicated test database. The following examples use the Phase 9 defaults. Create maintenance_test only if it does not already exist. The test user needs permission to create test schemas and install the vector extension.

~~~powershell
& $python -m pip install -r requirements-postgres.txt
docker compose up -d --wait postgres
docker compose exec -T postgres psql -U maintenance -d maintenance -Atc "SELECT datname FROM pg_database WHERE datname='maintenance_test'"
# Only when the preceding query returned no name
docker compose exec -T postgres createdb -U maintenance maintenance_test
~~~

~~~powershell
$oldDb = $env:POSTGRES_DB
$oldTests = $env:PHASE9_POSTGRES_TEST
try {
    $env:POSTGRES_DB = 'maintenance_test'
    $env:PHASE9_POSTGRES_TEST = '1'
    & $python -m pytest -q
    if ($LASTEXITCODE) { throw 'Review PostgreSQL test failures' }
} finally {
    $env:POSTGRES_DB = $oldDb
    $env:PHASE9_POSTGRES_TEST = $oldTests
}
~~~

### 4. Run and demonstrate

~~~powershell
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
~~~

Open a second terminal for verification.

~~~powershell
Invoke-RestMethod 'http://127.0.0.1:8000/api/health/storage'
Start-Process 'http://127.0.0.1:8000/'
~~~

## Docker Desktop deployment and checks

Use Linux containers on x86-64 with AVX2. Keep the same Compose project name and directory so Docker resolves the existing maintenance_postgres volume. Check the current volume with docker compose volumes if supported or docker volume ls. For a new database only, set POSTGRES_PASSWORD in private .env to a unique randomly generated password. Keep the existing database credentials for an upgrade. Do not print expanded Compose configuration. Stop the host Uvicorn process before using the same port.

~~~powershell
docker compose config --quiet
if ($LASTEXITCODE) { throw 'Check private settings' }
docker compose up -d --build --wait --wait-timeout 240
if ($LASTEXITCODE) { throw 'Inspect docker compose ps and app logs' }
docker compose ps
$base = 'http://127.0.0.1:8000'
'live','health','health/storage','ready' | ForEach-Object { Invoke-RestMethod "$base/api/$_" }
docker compose logs --tail 30 app
Start-Process "$base/"
~~~

Use APP_PORT from .env in the URL if changed. Expect alive, reachable, schema 9 with pgvector and retrieval_ready true, then ready. Readiness checks the ML bundle and storage including retrieval index availability. Gemini is optional. The app always uses PostgreSQL inside Compose. For a local Windows app keep DATABASE_BACKEND=postgresql, POSTGRES_HOST=127.0.0.1 and the host port. SQLite remains available by running the host app with DATABASE_BACKEND=sqlite.

On an empty demo database run `docker compose exec -T app python -m scripts.replay` once. On an existing installation select NASA-FD001-HIST-100 and check earlier saved records first. Note a reading, assessment, snapshot and report ID. After the following commands sign in again and verify those IDs, review and action history. Stop without deleting volumes.

~~~powershell
docker compose restart app
docker compose up -d --wait --wait-timeout 240
Invoke-RestMethod "$base/api/ready"
# After the demonstration
docker compose stop
~~~

Never use down -v on your installation. If data appears missing, stop writes and confirm project name, volume, backend and database before importing anything. To roll back, stop the app and return to the original main branch before merging. Reinstall its requirements, rebuild only the affected service and verify the backed-up data. If recovery is necessary restore into a separate empty database and verify it before switching. The optional admin_audit table is additive. Do not downgrade by dropping tables. After verification push the feature branch with `git push -u origin feature/phase-11-release` and review CI before merging.

## Security operations

Run from the repository root in a private terminal. Confirm the configured backend first. Restrict .env, database and backups to the owner. A host environment variable overrides .env. Run only the command needed.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
# Initial administrator only, after first startup
& $python -m scripts.create_admin
# Reset one existing account using hidden prompts
& $python -m scripts.reset_password
# End all sessions by replacing the local signing key
& $python -m scripts.rotate_jwt
~~~

The reset requires a printable 16–256 character password. Synchronize ENGINEER_PASSWORD privately after resetting the seed account so replay still works. Changing .env alone does not edit existing password hashes. For Compose, interactive account operations can instead use `docker compose exec app python -m scripts.reset_password` or scripts.create_admin. Rotate JWT on the host with one unquoted JWT_SECRET assignment without comments. Rotation refuses an environment override. Recheck Windows file ACLs after atomic replacement. Restart all host processes or run `docker compose up -d --force-recreate --wait app` after configuration changes. Tokens issued before this upgrade require a fresh login.

## Observability and access

- Each HTTP response gets X-Request-ID. JSON api.request and api.error events carry a route template, method, outcome, actor ID when resolved and milliseconds to response headers. This excludes streaming transfer time. Correlate with ml.inference, rag.search and gemini.request. The last event records an outcome including skipped generation and fallback reasons. Reusing saved work need not produce a new inference or provider event.
- Application events omit raw URLs, query values, headers, submitted data, document contents, exception text and provider payloads. Access logging is disabled. Keep database, proxy and SDK debugging off. Restrict logs and rotate them. Compose limits app JSON logs to three 10 MB files. Monitor 429 and 5xx counts, latency and fallback frequency. No alert server is installed.
- Admins can use /docs with their local bearer session to call GET /api/auth/audit?limit=50. Pass before equal to the last returned ID for the next page, up to 200 entries per request. Audit data includes UTC time, action, target ID or version, actor and correlation ID when available. Local CLI actions have no web actor. User administration, admin machine changes, document publication or archive and password resets write audit rows in the change transaction. Reads use request logs. The audit table is created on first use and included in optional SQLite transfer. It is neither tamper-proof nor automatically purged.
- Argon2 verification includes a dummy hash for unknown accounts. The API checks HS256, issuer, subject, issue and expiry times, password-bound session tag and current active database role. Sessions last 30 minutes. Per-process throttling allows five unsuccessful or in-flight attempts per account and 40 per client address in a rolling minute. HTTP 429 supplies Retry-After. Restart clears counters. The bounded 10,000-key cache can evict old entries. Use a shared limiter before multi-worker scaling.
- Operators monitor machines and saved analytics. Engineers and admins can register machines, ingest, assess, retrieve, review and record. Admins control users, machine edits, publications and audit history. No automatic maintenance is performed.
- Validate upload length before and during streaming. Reject malformed filenames, control characters, invalid media and incompatible content. PDF parsing uses a time-limited child process with restricted environment. Untrusted passages stay out of Gemini. A parser subprocess does not provide a full sandbox. Require trusted admins and authorized documents.
- Docker binds both ports to loopback. The app runs as UID 10001 with a read-only root, writable temporary storage and dropped capabilities. PostgreSQL persists on a named volume. Docker administrators can inspect runtime secrets. The local bootstrap database role has elevated rights for extensions and schema creation. Before external exposure separate provisioning privileges, terminate TLS, protect docs and diagnostics, configure managed secrets, audit retention and backups, and disable logging of query strings upstream.

## Verification and limits

| Check | Executed result |
|---|---|
| SQLite only | 53 passed and 8 PostgreSQL cases skipped in 41.43 s. |
| Combined Linux Python 3.12 suite | 61 passed in 51.68 s with PostgreSQL 16.2 and pgvector 0.8.1 enabled. All 54 prior tests retained. Two warnings concern pytest CallSpec2 and Starlette HTTPX TestClient. |
| Additional coverage | Throttle expiry, redacted events and readiness, SQLite and PostgreSQL password resets and audit, JWT rotation, invalid input and legacy tokens, audit migration. |
| Existing coverage | Three roles, historical assessment and health logic, knowledge ingestion, vector retrieval, evidence snapshots, mocked provider and fallback, decisions, history and migration. PostgreSQL integration cases supplement the SQLite suite. |
| Chromium | scripts.browser_check and scripts.browser_management passed on temporary data. Expected negative requests included 401 and 503. Dashboard assets unchanged. |
| Compose | Compose 2.32.4 config --quiet passed. Docker daemon unavailable. The Dockerfile build, Compose networking, volume lifecycle and hosted Actions remain unverified. |
| Independent container check | Ran two Linux namespace containers from manually staged Docker Hub image filesystems with a private loopback network. Python 3.12 non-root app and PostgreSQL 16.12 with pgvector 0.8.1 passed readiness, dashboard HTTP, login, three historical cycles, retrieval and no-key fallback. Recreating the app against the running database preserved report ID 1 and replay inserted zero additional readings or assessments. This checks the runtimes separately from the Docker build. |
| External checks | No Windows execution here, live Gemini call, cloud deployment, private production database access or model retraining. |

CI runs Python 3.12.10 on Windows and Ubuntu with disposable SQLite, a separate Ubuntu PostgreSQL service using maintenance_test and a Compose smoke job using compose_test. The CI volume teardown is only for the temporary runner. Keep real secrets out of test environments.

pip-audit found advisories on the earlier PyJWT and pypdf pins and the staged image's pip 25.0.1. Updated both runtime libraries and pinned the image installer to pip 26.3. Rescans reported no known vulnerabilities across 20 explicit requirements pins and 60 installed staged runtime packages. A separate 76-package resolution including training and browser tools reported Pillow 13.0.0 CVE-2026-137940 without a listed fix. Keep plotting tools isolated, avoid untrusted inputs and recheck before use. Pillow was absent from the staged app runtime. These are point-in-time Python scans. OS packages, JavaScript and future resolver changes require separate review.

## Troubleshooting

- 401 after upgrade or reset means sign in again. For 403 check the current role. For 429 wait for Retry-After.
- For 503 check /api/health/storage, pgvector installation, index versions and the bundled artifacts and encoder. Only load trusted Joblib files. Never retrain solely to resolve a missing file.
- For 413 reduce document size. For rejected PDFs use a text-bearing unencrypted file. For insufficient matches inspect equipment and sources. For evidence-only inspect fallback_reason and local provider configuration. Saved reports remain historical.
- If Docker reports a port conflict stop the duplicate server or adjust APP_PORT. If an old volume rejects login, recover the original credentials. Never reset the volume as a troubleshooting step.
- See TECHNICAL_DOCUMENTATION.md for evaluation, schema, API inventory and attribution. DEMO_GUIDE.md covers the presentation. Historical simulation and human decisions confer no real aircraft maintenance authorization.
