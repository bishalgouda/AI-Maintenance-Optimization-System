# Phase 12 | Render and Neon deployment runbook

**Status — release candidate tested locally.** The owner performs cloud deployment. No hosted database, service, credentials, billing enrollment or cloud URL was created. No changes were pushed. This is a low-traffic educational demonstration of historical FD001 records. Keep your existing local installation for offline use.

## 1. Integrate on Windows

Base commit cbce936f55d25f8f4ba69e7e51e6f92c7c1956f7 includes the corrected Phase 11 workflow. The release contains maintenance/ for inspection or clean extraction and integration/ with three ordered mail patches. Use the patches only for your existing checkout. Leave .env, .venv, local database and Docker volumes in place. Never use the SQLite migration utility against the cloud database. The hosted app generates its own records.

Use Windows PowerShell from the existing repository root. Keep the downloaded ZIP in Downloads. Close any local server before the optional Docker smoke test. Commit intended local changes first. Do not add private files. If Git asks for identity, configure your own Git name and email locally.

~~~powershell
if (git status --porcelain) { throw 'Review local changes first' }
git switch main
if ($LASTEXITCODE) { throw 'Check branch' }
git pull --ff-only origin main
if ($LASTEXITCODE) { throw 'Review main divergence' }
git merge-base --is-ancestor cbce936f55d25f8f4ba69e7e51e6f92c7c1956f7 HEAD
if ($LASTEXITCODE) { throw 'Verify the Phase 11 base' }
git switch -c feature/phase-12-render-neon
if ($LASTEXITCODE) { throw 'Check existing branches' }
$stage = Join-Path $env:TEMP ("phase12-" + [guid]::NewGuid())
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\AI_Maintenance_Phase12.zip" -DestinationPath $stage
$p = @(Get-ChildItem "$stage\integration\*.patch" | Sort-Object Name)
if ($p.Count -ne 3) { throw 'Expected three patches' }
git am --3way -- $p[0].FullName $p[1].FullName $p[2].FullName
if ($LASTEXITCODE) { throw 'Inspect git status before continuing' }
git diff --exit-code main HEAD -- .github/workflows/ci.yml frontend artifacts encoder results
if ($LASTEXITCODE) { throw 'Review unexpected differences' }
git log -3 --oneline
~~~

Resolve conflicts deliberately, git add only the resolved files and use git am --continue. To cancel an unfinished series use git am --abort. Do not overwrite the corrected CI file.

### Local acceptance tests

Use a clean, local-only PowerShell session. Keep hosted settings exclusively in Render. Never place a cloud URL in the working .env or test environment. Only run PostgreSQL tests against a disposable local database ending in _test. The commands assume your existing Phase 11 Compose database user and database are both maintenance. Adjust these names if customized.

~~~powershell
if ($env:DATABASE_URL -or $env:RENDER -or $env:APP_ENV) { throw 'Use a clean local terminal' }
$py = '.\.venv\Scripts\python.exe'
& $py --version
& $py -m pip install -r requirements-dev.txt -r requirements-postgres.txt
if ($LASTEXITCODE) { throw 'Install failed' }
& $py -m pip check
if ($LASTEXITCODE) { throw 'Review dependency conflicts' }
Remove-Item Env:PHASE9_POSTGRES_TEST -ErrorAction SilentlyContinue
& $py -m pytest -q
if ($LASTEXITCODE) { throw 'Review SQLite tests' }
docker compose config --quiet
if ($LASTEXITCODE) { throw 'Check private local settings' }
docker compose up -d --wait postgres
if ($LASTEXITCODE) { throw 'Check Docker Desktop' }
$db = docker compose exec -T postgres psql -U maintenance -d maintenance -Atc "SELECT datname FROM pg_database WHERE datname='maintenance_test'"
if ($LASTEXITCODE) { throw 'Check local Postgres' }
if (-not $db) {
  docker compose exec -T postgres createdb -U maintenance maintenance_test
  if ($LASTEXITCODE) { throw 'Test database creation failed' }
}
$previous = $env:POSTGRES_DB
$hostBefore = $env:POSTGRES_HOST
try {
  $env:POSTGRES_HOST='127.0.0.1'
  $env:POSTGRES_DB='maintenance_test'
  $env:PHASE9_POSTGRES_TEST='1'
  & $py -m pytest -q
  if ($LASTEXITCODE) { throw 'Review PostgreSQL tests' }
} finally {
  $env:POSTGRES_DB=$previous
  $env:POSTGRES_HOST=$hostBefore
  Remove-Item Env:PHASE9_POSTGRES_TEST -ErrorAction SilentlyContinue
}
docker compose up -d --build --wait --wait-timeout 300
if ($LASTEXITCODE) { throw 'Review Docker logs' }
Invoke-RestMethod http://127.0.0.1:8000/api/ready
docker compose ps
~~~

Adjust port 8000 if you changed APP_PORT. The local app keeps its existing records and Swagger. Do not delete volumes. Once satisfied, run the following.

~~~powershell
git status --short
git push -u origin feature/phase-12-render-neon
~~~

Open the [repository](https://github.com/bishalgouda/AI-Maintenance-Optimization-System), choose Pull requests → New pull request. Compare feature/phase-12-render-neon into main. Review changes and wait for Windows, Ubuntu, PostgreSQL and Compose checks before merging. Note the merged commit SHA. Deploy that commit only.

## 2. Create an isolated Neon database

1. Open [Neon Console](https://console.neon.tech/). Choose a Free organization and New project. Choose a dedicated project such as maintenance-fd001-demo, PostgreSQL 17 if available, and a region near your Render service. Keep scale-to-zero enabled. Stop if a paid plan or upgrade is required.
2. Select the new project and its default branch. In SQL Editor select the intended database, usually neondb, and its owner. Confirm this is an empty project with no private records. Run the following on that database only.

~~~sql
SELECT current_database(), current_user;
SELECT table_name FROM information_schema.tables
WHERE table_schema='public' AND table_type='BASE TABLE';
~~~

If any application table exists, stop and use a fresh project. Then enable pgvector.

~~~sql
CREATE EXTENSION IF NOT EXISTS vector;
SELECT extversion FROM pg_extension WHERE extname='vector';
~~~

3. Select Connect. Choose the same branch, compute, database and dedicated project role. Turn connection pooling **off**. Copy the direct PostgreSQL URI into a password manager. Keep the supplied percent encoding. Use the actual DNS hostname, never an IP or a psql command. Do not copy the URI into Git, screenshots, PowerShell history or this chat.
4. The expected shape is postgresql://ROLE:ENCODED_PASSWORD@HOST/DATABASE?sslmode=require&channel_binding=require. The app reconstructs the connection with sslmode=verify-full, sslrootcert=system and channel_binding=require. It rejects arbitrary driver options. It uses psycopg binary with libpq 17 and the Linux trust store. Do not disable verification to bypass errors.

Use this isolated project only for the demo. The bootstrap role requires DDL, table ownership, advisory locks and read/write privileges. A narrowly scoped runtime role with separate migration credentials is future work. Never use a role shared with unrelated systems.

## 3. Prepare fresh secrets

Generate unrelated random values in a password manager. Store a separate copy of the admin login before deployment. For example, generate 64 random hexadecimal characters for JWT_SECRET and 40 independently random hexadecimal characters for the initial password. Do not reuse any local credential. No production secret file is included.

| Render environment variable | Value | Retention |
|---|---|---|
| APP_ENV | production | Keep |
| DATABASE_URL | Direct URI from the new Neon database | Keep private |
| JWT_SECRET | Fresh random signing secret, minimum 32 bytes | Keep private |
| BOOTSTRAP_ADMIN_USERNAME | New login of 1–64 letters, digits, dots, underscores or hyphens | Remove after first login |
| BOOTSTRAP_ADMIN_PASSWORD | Fresh printable 20–256 character password | Remove after first login |
| SEED_FD001 | 1 | Remove after confirming 200 rows |
| GEMINI_API_KEY | Omit initially for evidence-only operation | Optional private setting |
| GEMINI_MODEL | Omit for the existing default or supply a model available to your key | Optional |

Do not set PORT, RENDER, ENGINEER_PASSWORD, local POSTGRES_* values or DATABASE_PATH on Render. Avoid a paid Gemini key. If enabling Gemini later, check free quota and provider data policies first. A request can transmit case information and curated references. Use only demonstration data.

## 4. Deploy the Docker web service

1. Open [Render Dashboard](https://dashboard.render.com/). Select New → Web Service → Git Provider. Authorize only the intended GitHub repository and connect bishalgouda/AI-Maintenance-Optimization-System.
2. Choose an available service name, the nearest suitable region to Neon, branch main and runtime Docker. Leave Root Directory blank. Set Dockerfile Path to ./Dockerfile and Docker Build Context Directory to . if shown. Leave Docker Command and pre-deploy commands blank. The container uses python -m scripts.serve, one Uvicorn worker on 0.0.0.0 and the injected PORT. Default local port is 8000.
3. Select the **Free** instance. Do not add Render Postgres, disks, workers, cron, paid plans or extra instances. Prefer manual deployment by disabling Auto-Deploy until acceptance. Review current usage and billing limits. Stop if Free is unavailable.
4. Under Environment add each variable above separately. Do not upload the local .env. Under Advanced set Health Check Path to /api/live. This endpoint becomes available after startup. It avoids a PostgreSQL query every few seconds and lets Neon suspend during idle periods. Use /api/ready for an explicit deep check after deploy and after wake. The Dockerfile health check uses /api/ready for local containers.
5. Select Create Web Service or Deploy Web Service. Watch Events and Logs for the correct commit and successful startup. Copy the assigned HTTPS onrender.com URL. No hosting shell, registration endpoint or manual import is needed.
6. Open the URL. Sign in as the new admin. Confirm NASA-FD001-HIST-100, cycles 1–200 and analytics. Create a separate maintenance engineer and an operator through user management. For recovery create a second administrator with a separate strong password, verify that login and store it privately.
7. In Render → Service → Environment remove BOOTSTRAP_ADMIN_USERNAME, BOOTSTRAP_ADMIN_PASSWORD and SEED_FD001. Save and deploy the same commit again. Leave DATABASE_URL and JWT_SECRET unchanged. Sign in with the existing admin. The password hash is in PostgreSQL. Changing bootstrap values later cannot reset an account or promote an existing user.

## 5. Acceptance checks from Windows

Replace the placeholder with the exact service URL. No secrets are needed for these checks. Allow time for idle services to wake.

~~~powershell
$base = 'https://YOUR-SERVICE.onrender.com'
Invoke-RestMethod "$base/api/live" -TimeoutSec 180
Invoke-RestMethod "$base/api/ready" -TimeoutSec 60
Invoke-RestMethod "$base/api/health/storage" -TimeoutSec 60
curl.exe -sS -o NUL -w "%{http_code}" "$base/api/auth/audit"
curl.exe -sS -o NUL -w "%{http_code}" "$base/docs"
Start-Process "$base/"
~~~

Expect alive, ready, retrieval_ready true, 401 for unauthenticated audit and 404 for hosted Swagger. On cold startup retry readiness once after 15 seconds. Verify actual data in Neon SQL Editor using aggregate queries only.

~~~sql
SELECT version FROM maintenance_schema;
SELECT m.code, count(r.id) AS readings, count(a.id) AS assessments,
       min(r.cycle) AS first_cycle, max(r.cycle) AS last_cycle
FROM machines m LEFT JOIN readings r ON r.machine_id=m.id
LEFT JOIN assessments a ON a.reading_id=r.id
WHERE m.code='NASA-FD001-HIST-100' GROUP BY m.code;
SELECT count(*) AS vectors FROM knowledge_vectors;
SELECT count(*) AS snapshots FROM evidence_snapshots;
SELECT count(*) AS reports FROM recommendations;
SELECT count(*) AS actions FROM maintenance_records;
~~~

Expected schema 9, 200 readings and assessments, cycles 1 through 200 and 20 bundled vectors on a fresh database. Uploaded revisions can add vectors. The SQL editor uses its own connection. It cannot attest to the application's TLS session.

- Operator — inspect machine history. Confirm management actions are unavailable.
- Engineer — compare early and late readings. Retrieve evidence for a late assessment. Generate a report with no key and verify the evidence-only label. Review and record one educational inspection if appropriate. Note the IDs.
- Admin — publish a short non-sensitive UTF-8 test reference, then search for its subject and check revision attribution. Confirm user and machine controls. Never paste credentials into search or upload metadata.
- Redeploy the same commit. Confirm account access, document search, historical evidence, decision, action ID and unchanged 200-cycle counts. A different assessment is needed for an optional fresh Gemini request because saved reports are reused.
- In Render Metrics inspect memory during login, playback, search and upload. Check Neon usage and active compute. Avoid external keep-alive pings. Monitor both dashboards and suspend/delete unused test services only after retaining needed data.

## 6. Engineering notes

- Hosted mode activates with APP_ENV=production, RENDER=true or a nonempty process DATABASE_URL. Hosted startup skips dotenv and local account seeding and fails closed without a valid database URL. Windows and Compose keep the previous configuration when those variables are absent.
- Existing revision 9 initialization is retained. A PostgreSQL transaction advisory lock coordinates provisioning. On an empty users table the first admin is created with Argon2 and an audit record. If accounts exist without an active admin, startup refuses automatic elevation. The seed transaction inserts one new named historical machine and computes its 200 assessments using the original trained bundle. A matching machine code is skipped entirely, including a partial existing trajectory. Investigate incomplete data manually. Schema setup and bundled vector synchronization are separate transactions.
- The single process uses a small SQLAlchemy pool of two plus one overflow connection, pre-ping and recycling. Hosted documentation is disabled, storage diagnostics are reduced, access logging is off and security headers limit embedding and caching. Existing role checks, password-bound JWTs and throttling continue. The reverse proxy is not trusted for client IPs. Shared proxy addresses can share the throttle. App events exclude content and query parameters. Provider log policies are external. Do not place sensitive data in URLs.
- The process limits numerical library threads and reduces embedding batches to two. Hosted requests with declared excessive lengths are rejected, with 64 KiB for normal writes and 4 MiB for documents. Upload streaming checks remain. Login, account creation and document ingestion share a busy guard. This is a small demonstration service, not comprehensive denial-of-service protection. Avoid concurrent heavy operations. PDF extraction is a separate process. Use small text files first.
- Linux checks /proc/cpuinfo for AVX2 before loading the quantized model. A successful boot with this check and a successful semantic query are practical host checks. Render CPU features were not independently confirmed. No fallback encoder, synthetic results or automatic paid upgrades are used.

## 7. Troubleshooting and rollback

| Symptom | Check |
|---|---|
| Build or port failure | Confirm Docker runtime, repository root, correct merged SHA, no command override and no manual PORT. Check image downloads and build logs. |
| Initialization fails | Confirm the direct Neon URI, exact project, extension, DDL privileges, strong distinct secrets and both bootstrap fields on first run. Verify the branch is awake and artifacts are tracked. Startup errors intentionally omit raw database details. |
| TLS or channel binding fails | Re-copy the direct DNS URL from Connect. Check root certificates, current image and password encoding. Never use disable, trust-all or an IP substitution. |
| AVX2 error or illegal instruction | Stop deployment and use the verified local x64 AVX2 environment until compatible hosting is available. |
| 502, timeout or 503 | Allow cold start, check /api/live then /api/ready and Neon activity. Inspect CPU and memory. Do not force repeated deployment loops. |
| Memory pressure or exit 137 | Use one session, small text documents and evidence-only generation. Check Render Metrics. If still over budget use local Compose. |
| 401, 403 or 429 | Sign in again, check active role, wait for Retry-After and avoid simultaneous expensive requests. Changing JWT_SECRET invalidates sessions. |
| Admin login lost | Use the verified backup administrator. If all access is lost, an authorized owner can use scripts.reset_password locally with the hosted connection and signing configuration supplied securely to a temporary environment. Never add public reset routes or replace the database. |
| Missing data | Verify project, branch and database. Stop writes before recovery. Never import local credentials or delete tables to retrigger initialization. |
| Unexpected billing prompt | Cancel and use local Compose. Review Free eligibility and quotas with each provider. |

For rollback, keep Neon intact and redeploy a known-good **hosted-compatible** commit. Do not point unmodified Phase 11 at Neon. If this is the first hosted build, suspend the service and use the independent local Phase 11 installation. Before destructive changes make a private database backup. Never commit dumps.

## 8. Local verification record

Linux x86-64, Python 3.12.16, PostgreSQL 17.12 and pgvector 0.8.0, isolated test databases and a separate clean runtime virtual environment. No production data or real provider keys used.

| Check | Result |
|---|---|
| SQLite-only run | 56 passed, 9 PostgreSQL cases skipped, 2 warnings in 42.41 seconds. |
| Combined automated suite | 65 passed in 50.65 seconds. All original 61 retained plus URL policy, fail-closed mode, port and hosted bootstrap tests. Two deprecation warnings from pytest/AnyIO and Starlette HTTPX. |
| TLS tests with disposable PostgreSQL | Untrusted root rejected. Trusted root with wrong hostname rejected. Trusted localhost certificate passed with channel binding required and pg_stat_ssl.ssl true. |
| Hosted settings and Docker startup command on Linux | Port 10201. Readiness, dashboard, admin login, hidden docs, 200 real FD001 cycles and assessments, pgvector evidence, missing-key fallback, approval and action passed. |
| New process without bootstrap credentials | Same database, report ID 1 and action ID 1, exactly 200 assessments. Measured startup 3.83 s then 2.81 s locally. |
| Process memory | Peak RSS 348152 KiB then 347088 KiB, about 340 and 339 MiB. Measured from Linux VmHWM for the app process, without a 512 MB cgroup. Excludes child peaks, Docker overhead, concurrent load, live Gemini and large PDFs. |
| Local compatibility | Local PostgreSQL settings on port 8000 served /docs and readiness. Two three-cycle imports added 3 then 0 readings and assessments. Clean runtime pip check passed. |
| Scope | No Docker daemon build or Compose launch in this phase, Windows run, hosted Actions, live Neon or Render deployment, platform AVX2 check, live Gemini, browser automation or paid service. Prior user-reported Phase 11 checks are separate. |

An initial integration attempt started the database and test client in separate isolated networks and produced eight connection errors. Running the database and tests in the same disposable network resolved them. The final combined run above completed without failures. The existing model, embeddings, evaluation results, frontend and corrected CI workflow are unchanged.

## Provider references

- [Render Docker](https://render.com/docs/docker), [web services and port binding](https://render.com/docs/web-services), [health checks](https://render.com/docs/health-checks), [Free limitations](https://render.com/docs/free), [pricing](https://render.com/pricing)
- [Neon Connect](https://neon.com/docs/connect/connect-from-any-app), [TLS verification](https://neon.com/docs/connect/connect-securely), [pgvector](https://neon.com/docs/extensions/pgvector), [plans](https://neon.com/docs/introduction/plans)
- For dataset, licences and original measurements see TECHNICAL_DOCUMENTATION.md. Use Phase_11_Completion.md for local backups and administration. Hosted setup instructions here take precedence over local-only configuration examples.
