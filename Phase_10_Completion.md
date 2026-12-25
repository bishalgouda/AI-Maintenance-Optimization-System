# Phase 10 — Health analysis, dynamic knowledge and maintenance prioritization

Based on merged Phase 9 main commit `feabb29e88d94793e67d2e589f6d464f3de20689`. The ZIP includes a full maintenance/ checkout and three numbered patches in integration/. Existing Phase 9 users should follow the branch upgrade below.

## Windows PowerShell upgrade

Use Python 3.12.10 x64 and your existing environment. Stop Uvicorn. Open the repository root in VS Code. Review git status and commit any source changes you intend to keep before applying the series. Keep your private .env, .venv, data directory and Compose project directory in place.

### 1. Back up your selected database

For the existing PostgreSQL installation, start Docker Desktop and run the following from the Phase 9 root. This uses the container’s own configuration and saves the backup outside Git. Check the backup listing before continuing.

~~~powershell
$backup = Join-Path $env:USERPROFILE ("maintenance-backup-" + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $backup | Out-Null
docker compose up -d --wait postgres
docker compose exec -T postgres sh -c 'pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /tmp/before-phase10.dump'
if ($LASTEXITCODE) { throw 'Database backup failed' }
docker compose exec -T postgres pg_restore --list /tmp/before-phase10.dump
if ($LASTEXITCODE) { throw 'Backup listing failed' }
docker compose cp postgres:/tmp/before-phase10.dump "$backup\before-phase10.dump"
if ($LASTEXITCODE) { throw 'Backup transfer failed' }
Get-Item "$backup\before-phase10.dump"
~~~

For SQLite instead, close every writer. Copy the configured database and any associated journal files to a private folder. Adjust the path if your DATABASE_PATH differs.

~~~powershell
$backup = Join-Path $env:USERPROFILE ("maintenance-backup-" + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item '.\data\maintenance.sqlite3*' -Destination $backup
~~~

### 2. Integrate the ordered patches

Save the ZIP in Downloads. Run from your clean Phase 9 checkout. If your main branch contains later work, review any conflicts before accepting the merge.

~~~powershell
git status --short --branch
git switch main
git pull --ff-only origin main
if ($LASTEXITCODE) { throw 'Review your main branch before continuing' }
git switch -c feature/phase-10-health-knowledge
if ($LASTEXITCODE) { throw 'Check the feature branch name' }
$stage = Join-Path $env:TEMP ("maintenance-p10-" + [guid]::NewGuid())
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\AI_Maintenance_Phase10.zip" -DestinationPath $stage
$patches = @(Get-ChildItem "$stage\integration\*.patch" | Sort-Object Name)
if ($patches.Count -ne 3) { throw 'Expected three Phase 10 patches' }
git am --3way -- $patches[0].FullName $patches[1].FullName $patches[2].FullName
if ($LASTEXITCODE) { throw 'Inspect git status and resolve conflicts before continuing' }
git log -3 --oneline
~~~

Use git status to identify conflicts. After resolving a file, stage it with git add and run git am --continue. To cancel the in-progress series use git am --abort. Preserve any local code when reconciling conflicts.

### 3. Install and verify

The new direct dependency is pypdf 6.6.0. The existing CPU encoder, model bundles and default database selection are reused.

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
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

In a second terminal:

~~~powershell
Invoke-RestMethod 'http://127.0.0.1:8000/api/health/storage'
Start-Process 'http://127.0.0.1:8000/'
~~~

Use Ctrl+F5 to refresh cached JavaScript. Confirm the expected backend and retrieval_ready. Core schema revision 9 is intentional. The first successful document publication creates the optional knowledge_revisions table transactionally. This keeps the core schema compatible with existing databases and the original schema checks. PostgreSQL also stores each revision in the existing knowledge_vectors table. The SQLite-to-PostgreSQL copy utility now verifies revision rows and rebuilds their pgvector entries. Existing PostgreSQL users upgrade in place. The optional copy remains a one-way transfer into an empty destination as described in Phase_9_Completion.md.

1. Sign in as admin. Open Knowledge and publish a permitted FD001 manual, SOP or troubleshooting reference. Use a short uppercase code such as LAB-01.
2. Search for a phrase from the document. Check the score, file, page, revision and citation ID. Publish an amended file under the same code. The previous revision remains listed as superseded. Archive removes the current revision from future searches. Publishing the same code again creates a new revision.
3. Select NASA-FD001-HIST-100. Compare cycles 1, 150 and 200 in Analytics. Inspect the point deductions, model version, two-window risk comparison and sensor trend table.
4. In Overview, select an active machine in the priority queue. It opens the assistant at that machine’s latest assessed cycle. Retrieve evidence to save the rule-based assessment and its cited review steps. Generate a report, inspect the mode and citations, then approve or reject. Record an educational action only after approval.
5. Revisit History to verify the action, recommendation and original evidence. Sign in as Operator to check monitoring-only access. Admin and Maintenance Engineer can search. Admin alone can publish and archive.
6. After reviewing the branch, push it and create a pull request into main.

~~~powershell
git status --short --branch
git push -u origin feature/phase-10-health-knowledge
~~~

## Health index and prioritization

The existing Logistic Regression, Isolation Forest and early-life deviation baselines supply all measurements. The read-time policy fd001-health-v1 deducts points from 100. It uses the persisted model version and never needs later cycles.

| Component | Deduction |
|---|---|
| Risk | 50 × the uncalibrated 30-cycle risk score |
| Anomaly | 25 when the persisted Isolation Forest flag is true, otherwise 0 |
| Deviation | 5 × the largest absolute valid sensor z-score, capped at 25 points |

The two continuous deductions are rounded to two decimals. The final index is rounded to one decimal. Scores below 40 are critical, 40 to below 75 are watch, and 75 or above are stable. Missing baseline statistics for every channel yield unavailable health. The weights and bands are demonstration heuristics. The index is neither calibrated failure probability nor remaining useful life. These signals may be correlated.

The trend window requires ten consecutive assessed cycles from the same model version. It compares the latest five means against the preceding five. Risk change of at least +0.10 triggers attention. A sensor triggers when the recent absolute mean z-score reaches 2 and its distance from zero increased by at least 0.5. A gap or version change suppresses trend inference until another complete window exists. The API loads preceding context for paginated history.

An elevated risk classification receives elevated review priority. An anomaly or trend trigger receives attention. Other cases are routine. The active fleet queue sorts by priority, then lowest health and machine ID. Review plans expose the reasons and up to two matching curated citations for inspection or preventive review. Without curated support, proposed steps stay empty. A trend indicates statistical movement. Mechanical diagnosis requires further evidence. The workflow records engineer decisions and actions, with no industrial actuation or measured energy-savings claim.

### Measured historical replay examples

Recomputed from the bundled engine 100 trajectory and existing trained artifacts. These are illustrative per-cycle outputs, independent of classifier evaluation metrics.

| Cycle | Health | Status | Priority | Risk score | Flagged trend channels |
|---:|---:|---|---|---:|---|
| 1 | 89.8 | Stable | Routine | 0.00198 | Window unavailable |
| 100 | 89.0 | Stable | Routine | 0.04334 | None |
| 150 | 73.9 | Watch | Attention | 0.21167 | sensor_3, sensor_4 |
| 175 | 19.4 | Critical | Elevated | 0.78241 | sensor_3 |
| 200 | 0.5 | Critical | Elevated | 0.99977 | sensor_7 |

## Knowledge API, provenance and limitations

| Route | Access and contract |
|---|---|
| PUT /api/knowledge/documents/{code} | Admin. Raw bytes with application/pdf or text/plain. Supply title, filename and kind (manual, sop, troubleshooting) as query parameters. Use 1–48 uppercase letters, digits, hyphens or underscores for the code. |
| GET /api/knowledge/documents | Admin or engineer. Revision history, filename, SHA-256, uploader, encoder identity, publication time, chunk count and state. |
| DELETE /api/knowledge/documents/{code}/{revision} | Admin. Use the returned full ID including UPLOAD- and the numeric revision. Soft archive retains history. |
| GET /api/knowledge/search?q=compressor&top_k=3 | Admin or engineer. Query length 2–500, top_k 1–5, returned corpus version, similarity and source citations. |
| Existing assessment endpoints | Include health and trend objects when available. |
| Existing assessment evidence endpoints | Preserve snapshots and add a review plan to newly computed results. Prior snapshots keep their stored payloads. |

The app accepts UTF-8 text and text-bearing PDFs up to 4 MiB, 60 PDF pages, 180,000 extracted characters and 400 page-bounded passages of up to 72 words and 2,000 characters each. PDF extraction runs in a subprocess with a 15-second timeout. Linux additionally limits its address space. Windows has the timeout without the Linux memory limit. Scanned PDFs need external OCR. Encrypted, malformed, empty and unsupported files are rejected. Only authorized admins should submit documents from permitted sources. File validation cannot guarantee hostile PDFs are harmless.

The original file is discarded after extraction. The application stores passages, attribution, checksums and 384-dimensional MiniLM embeddings. SQLite uses normalized local vectors and PostgreSQL uses exact pgvector cosine ranking. Search merges the best matching passage per document at the existing 0.34 cutoff. Uploaded documents are classified as general FD001 references by the admin. Their subject relevance depends on the text and embeddings. Standalone searches return their query and index identity. Assessment retrieval persists the complete trace. No separate user search log is collected.

Revision-specific IDs and the active corpus fingerprint bind evidence to its source. An identical active upload reuses its revision. A new publication supersedes earlier content. Archiving the latest revision does not silently restore an older one. Stored evidence and reports retain their content. The review-plan policy version creates a new retrieval identity when upgrading from Phase 9. Existing saved recommendations and snapshots remain accessible.

Untrusted excerpts are displayed as escaped text. They can inform human review and appear in evidence-only results. The Gemini client receives only eligible curated evidence. An upload-only match produces an explicit uploaded_references_only fallback. Uploaded text cannot directly become a suggested action. The knowledge component is designed for a small local corpus. Search evaluates each current document, and retained historical revisions consume storage. There is no bulk OCR, automatic external document fetching or physical control integration.

## Validation record

The combined pytest run on Linux x64, Python 3.12.16, PostgreSQL 16.2 and pgvector 0.8.1 passed **54 tests in 40.82 seconds**. All 48 Phase 9 tests were retained unchanged. Two dependency deprecation warnings came from the AnyIO pytest plugin and Starlette TestClient. Six new tests cover the following cases.

- SQLite and PostgreSQL revision workflows each used the actual FD001 trajectory, including pagination, admin-only writes, operator denial, duplicate uploads, changed snapshot identity, preserved earlier snapshots, restart, search and archive.
- File validation rejected oversized, empty, binary, mislabelled and malformed inputs, then extracted and embedded a valid text-bearing PDF fixture.
- SQLite migration transferred revision content to PostgreSQL and made that content available through real pgvector retrieval.
- A retrieved upload containing instruction-like text produced an evidence-only report with zero generated actions and zero Gemini SDK client calls.
- The original engine 100 replay exercised the health curve, incomplete windows, gaps, increasing risk and abnormal sensor trends.

The SQLite Chromium walkthroughs exercised the admin upload, search, archive, operator navigation, priority queue link to cycle 200, health visualization, trend window, historical playback, saved evidence, fallback, approval, retry, maintenance history, session expiry and responsive themes. The engineer run produced only the expected simulated 401 and 503 console messages. Browser checks used a temporary database. PostgreSQL was exercised through actual server/API integration tests. The test environment used a native PostgreSQL process. Windows 3.12.10, Docker Desktop startup, PostgreSQL browser operation and a live Gemini call remain local verification items. Provider success cases in automated tests use mocks.

The release is based on the existing trained artifacts. No new health accuracy, calibrated risk probability, maintenance savings or real equipment performance was measured.
