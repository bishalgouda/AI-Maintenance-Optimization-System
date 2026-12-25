# Phase 9 — PostgreSQL and pgvector integration

## Release and architecture

Base commit `6e17026a129961f9016cdcec61d5920b5fa4db40` on the published Phase 8 main branch. The FastAPI application uses its existing SQLAlchemy models and one selected database per process. SQLite remains the default. PostgreSQL uses Psycopg 3, the same nine application tables and a separate versioned knowledge vector table. Browser requests, JWTs, roles, machine management, review semantics and Gemini generation use their existing API contracts.

| Operation | SQLite | PostgreSQL |
|---|---|---|
| Selection | DATABASE_BACKEND=sqlite or absent, existing DATABASE_PATH | DATABASE_BACKEND=postgresql and private POSTGRES_* settings |
| Duplicate-safe writes | SQLite conflict inserts and existing uniqueness constraints | PostgreSQL conflict inserts and the same uniqueness constraints |
| Schema revision | Transactional upgrade, PRAGMA user_version=9 | Transactional DDL, maintenance_schema revision 9, advisory lock |
| Semantic ranking | Local normalized embeddings and NumPy dot product | Exact SQL cosine distance operator on vector(384) |
| Index source | Existing validated evidence.npz, knowledge and encoder | Same validated artifact, loaded into knowledge_vectors by version at startup |
| Startup and health | Existing health endpoint plus storage diagnostics | Connection pre-ping, five-second connect timeout, extension and index readiness checks |

The existing retriever validates the encoder, document corpus and embedding provenance. It selects candidates by equipment, sensors and assessment flags before ranking. PostgreSQL ranks only these candidate positions using `1 - (embedding <=> query_vector)`. The shared result logic applies the existing minimum cosine similarity of 0.34, selects one chunk per document and limits top-k. Ties use the evidence ID. Exact ranking fits the 20-chunk corpus. Scores can differ from NumPy at floating-point precision. Saved evidence keeps the payload, identifiers, reading link, model revision and index version. A migrated saved snapshot remains available, and repeat requests reuse it. Missing/incomplete vectors produce an unavailable response for a new applicable retrieval. A valid below-threshold result can still yield insufficient evidence. Gemini and its evidence-only fallback consume the same stored snapshots.

## Windows upgrade from the existing Git repository

Use Windows PowerShell in the current project folder. Stop Uvicorn with Ctrl+C. Keep the same working directory, .env and .venv. Before migration, stop other writers and back up the configured SQLite file and adjacent journal, WAL or SHM files together in a private folder. Never place a backup, password or API key in the repository.

1. Save the release ZIP in Downloads. Inspect your checkout. Commit source edits you intend to retain and resolve any in-progress Git operation.
2. Apply the two patches to a new branch. The first adds the backend, migration tool and Compose service. The second adds verification and documentation.

~~~powershell
git status --short --branch
git fetch origin
git switch -c feature/phase-9-storage
$stage = Join-Path $env:TEMP ("maintenance-p9-" + [guid]::NewGuid())
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\AI_Maintenance_Phase9.zip" -DestinationPath $stage
$patches = @(Get-ChildItem "$stage\integration\*.patch" | Sort-Object Name)
git am --3way -- $patches[0].FullName $patches[1].FullName
~~~

Start the branch at your integrated Phase 8 checkout or its descendant. For a conflict, use git status, reconcile the affected files, stage them and run git am --continue. Use git am --abort to abandon the patch series. The maintenance/ directory inside the ZIP is a separate full source snapshot.

### Option A — keep using SQLite

Your existing configuration selects SQLite automatically when DATABASE_BACKEND is absent. To select it explicitly, put DATABASE_BACKEND=sqlite in your private .env. Existing Python dependencies are sufficient.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pytest -q
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

The default test run skips the opt-in PostgreSQL integration cases. Startup migrates the schema revision in the configured SQLite file. Existing machine, reading and review records retain their IDs.

### Option B — use PostgreSQL with Docker Desktop

Use Docker Desktop in Linux containers mode. Run commands in the same checkout so Compose reuses the same named volume. Internet access is required for the first image pull and package install. The dashboard and encoder then run locally.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements-postgres.txt
docker compose version
notepad .env
~~~

Add or edit these keys once in your **private** .env. Keep existing JWT_SECRET, engineer credentials, DATABASE_PATH and Gemini settings. Set POSTGRES_PASSWORD to a new private password, for example a random 32-character alphanumeric value from your password manager. An empty password stops Compose initialization. The application builds the URL from individual fields.

~~~dotenv
DATABASE_BACKEND=postgresql
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
POSTGRES_USER=maintenance
POSTGRES_DB=maintenance
POSTGRES_PASSWORD=
~~~

~~~powershell
docker compose config --quiet
docker compose up -d --wait postgres
docker compose ps
docker compose exec -T postgres pg_isready -U maintenance -d maintenance
~~~

The port binds to loopback only. The database files live in the named maintenance_postgres volume. Use docker compose stop postgres and docker compose start postgres for normal shutdown and restart. The volume persists across ordinary container recreation. A volume-removal command deletes the stored database. Changing the private initialization password after a volume already exists requires updating the database role separately.

**Choose the initial dataset before starting FastAPI.** For a fresh PostgreSQL demonstration, skip the copy and start the app. Startup seeds the engineer account. For an upgrade retaining your existing history, run the copy below **before** starting FastAPI against the destination. A seeded destination already contains records.

### Optional verified transfer from SQLite

Point --source to the actual DATABASE_PATH used by your Windows installation or to a consistent backup. The tool opens the source read-only, holds one read transaction, checks SQLite integrity and foreign keys, validates the expected table/column layout and initializes the destination schema. It refuses a nonempty destination. It copies all nine application tables in dependency order with explicit IDs. While holding destination write locks, it compares SHA-256 digests of canonicalized complete rows in primary-key order, including password hashes and JSON. It adjusts PostgreSQL sequences transactionally. A failed copy rolls back the application data. Empty initialized schema objects can remain. The tool prints per-table verified row counts after commit.

~~~powershell
& $python -m scripts.migrate_postgres --source '.\data\maintenance.sqlite3'
if ($LASTEXITCODE) { throw 'Copy did not complete. Inspect the error before starting the app.' }
~~~

If the destination already contains records, create a different empty database and change POSTGRES_DB, or continue using the populated destination. The utility does not merge independent histories. The schema check expects a Phase 8 or Phase 9 source. Back up and upgrade an earlier database through the appropriate phase first.

~~~powershell
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

In a second project terminal:

~~~powershell
Invoke-RestMethod 'http://127.0.0.1:8000/api/health'
Invoke-RestMethod 'http://127.0.0.1:8000/api/health/storage'
Start-Process 'http://127.0.0.1:8000/'
~~~

Expected detailed health includes backend postgresql, schema_revision 9, retrieval_backend pgvector, retrieval_ready true and the installed extension version. Sign in with your existing account after migration and open a known historical action. Compare its machine, cycle, evidence and review with your SQLite record. For a fresh database only, import the historical demonstration with the existing scripts.replay command.

To return to SQLite, stop Uvicorn, set DATABASE_BACKEND=sqlite in .env and restart. Each database retains its own subsequent writes. There is no continuous synchronization or reverse migration.

### Run the real PostgreSQL integration suite on Windows

Create the dedicated test database once. The examples assume the Compose username maintenance. Substitute your chosen username if different. Tests select a generated schema per case, install the vector extension if needed and clean up their schemas. The explicit switch and a database name ending in _test prevent accidental selection of the application database.

~~~powershell
docker compose exec -T postgres createdb -U maintenance maintenance_test
$env:POSTGRES_DB = 'maintenance_test'
$env:PHASE9_POSTGRES_TEST = '1'
try {
    & .\.venv\Scripts\python.exe -m pytest -q
    if ($LASTEXITCODE) { throw 'Validation failed.' }
} finally {
    Remove-Item Env:PHASE9_POSTGRES_TEST -ErrorAction SilentlyContinue
    Remove-Item Env:POSTGRES_DB -ErrorAction SilentlyContinue
}
~~~

If maintenance_test already exists, skip createdb. Existing subprocess and browser tests use temporary SQLite state. The PostgreSQL cases exercise actual server operations and SQL vector ranking. After reviewing your results, push the feature branch and open a pull request into main.

~~~powershell
git status --short --branch
git log -2 --oneline
git push -u origin feature/phase-9-storage
~~~

## Troubleshooting and scope

| Symptom | What to inspect |
|---|---|
| Server cannot connect | Check Compose status, port mapping, private credentials and correct database name. Keep the same Compose project and named volume. |
| CREATE EXTENSION fails | Use the supplied pgvector image or a PostgreSQL 16 server with pgvector installed and an account permitted to create the extension. |
| Storage health returns 503 | Check the database, schema revision and bundled encoder/index. Restart after restoring matching assets. The ordinary /api/health checks database connectivity only. |
| Changes seem absent after switching backends | Inspect /api/health/storage and confirm the selected DATABASE_PATH or PostgreSQL database. Histories diverge once edited separately. |
| Tests skip PostgreSQL | Enable PHASE9_POSTGRES_TEST and supply a dedicated _test database and driver. |
| Unknown schema revision | Use a release compatible with that database or work from a backup. The initializer refuses unknown revisions. |
| A Compose port is occupied | Set POSTGRES_PORT to another local port and recreate the service. The container continues to use port 5432 internally. |

The Compose configuration is intended for a local demonstration. Its initialized PostgreSQL user owns the database. Hosted credentials, deployment TLS, multi-tenant access, backup scheduling and large-corpus approximate indexing are separate operational decisions. The migration is an offline, one-way copy into an empty application database.

## Executed verification

The final combined suite passed **48 tests in 78.06 seconds** on Linux x64 with Python 3.12.16, PostgreSQL 16.2 and pgvector 0.8.1. This includes all 42 unchanged Phase 8 tests, two additional SQLite/configuration checks and four real PostgreSQL integration tests. Two existing dependency deprecation warnings were reported. PostgreSQL was run directly as a local server.

- All 15 existing retrieval evaluation queries returned the same ordered evidence IDs and similarity scores within absolute tolerance 0.00001 against the local reference retriever. Historical FD001 input produced a persisted assessment, evidence, fallback report, approved review and action on PostgreSQL.
- The migration fixture exercised all nine linked application tables. Verification covered canonical full rows, preserved identities, authentication, review history, refusal of a nonempty destination, a subsequent generated ID and rollback after an injected destination constraint failure.
- PostgreSQL tests exercised operator permissions, machine deactivation, filtered search, API restart, missing vector rows and storage readiness. No live Gemini credentials were used.
- The SQLite admin/operator Chromium walkthrough passed. The engineer playback check initially timed out while the Pause button was being redrawn at 4×. Its timing check now waits for a real cycle change at 1×. Final engineer-browser completion on either backend could not be independently confirmed after the execution environment restarted.
- Docker Compose 2.32.4 validated the configuration with config --quiet. Windows CPython 3.12 x64 driver wheel availability was verified. Windows runtime execution and Docker Desktop container startup remain local checks.
