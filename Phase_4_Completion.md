# Phase 4 completion — evidence-grounded review and maintenance history

This release extends the approved Phase 3 project. The backend links a persisted reading, assessment and evidence snapshot to a recommendation, a final engineer review and one or more recorded educational actions. Generation runs only on an authenticated explicit request. The dashboard and frontend remain pending.

## Windows upgrade — run in your working Phase 3 folder

Stop Uvicorn (Ctrl+C) and close other writers. Use the directory containing your live .env, .venv and app, keeping the same DATABASE_PATH. If making a backup, copy the SQLite database with the server stopped. These commands stage the release separately and overlay project files. They exclude your existing environment, virtual environment and data. No environment initialization, retraining, reindexing or replay is needed for an existing installation.

~~~powershell
$ErrorActionPreference = 'Stop'
$project = (Get-Location).Path
$python = Join-Path $project '.venv\Scripts\python.exe'
if (!(Test-Path $python) -or !(Test-Path .env) -or !(Test-Path app\evidence.py)) { throw 'Open the working Phase 3 project folder first.' }
$stage = Join-Path $env:TEMP ("fd001-phase4-" + [guid]::NewGuid())
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\AI_Maintenance_Phase4.zip" -DestinationPath $stage
robocopy "$stage\maintenance" $project /E /XD data .venv __pycache__ .pytest_cache /XF .env *.sqlite *.sqlite3 *.db
if ($LASTEXITCODE -ge 8) { throw 'Upgrade overlay failed' }
& $python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE) { throw 'Dependency installation failed' }
& $python -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed' }
notepad .env
~~~

In the existing .env file add or update the following lines. Paste your Google AI Studio key after the first equals sign in the local editor, save and close. Leaving that value empty enables the offline demonstration. Keep the key out of PowerShell commands, screenshots, Git, chat and shared ZIPs. The model name is configurable. Use an AI Studio project with the intended free-tier/billing settings; the application cannot enforce an account spending limit.

~~~dotenv
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.1-flash-lite
~~~

Start the server from the same PowerShell window:

~~~powershell
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

Restart after changing .env. Existing shell environment variables take precedence over dotenv values. API docs are at http://127.0.0.1:8000/docs. For a new installation, use the earlier phase guides for initial engineer setup and replay.

## Live verification on your Windows machine

This first block uses the already replayed engine's final assessment, generates or retrieves its three-passage snapshot, then requests the recommendation. Run it in a second PowerShell window in the project folder. The payload sent to Google includes the selected machine code/name/family, measurements, cycle, ML scores, deviations and retrieved passages with attribution. Login details, JWT, review comments and technician records are excluded. Use demonstration machine names.

~~~powershell
$api = 'http://127.0.0.1:8000/api'
$config = Get-Content .env -Raw | ConvertFrom-StringData
$loginBody = @{ username=$config.ENGINEER_USERNAME; password=$config.ENGINEER_PASSWORD } | ConvertTo-Json
$login = Invoke-RestMethod "$api/auth/login" -Method Post -ContentType 'application/json' -Body $loginBody
$auth = @{ Authorization="Bearer $($login.access_token)" }
$m = (Invoke-RestMethod "$api/machines" -Headers $auth) | Where-Object code -eq 'NASA-FD001-HIST-100'
if (!$m) { throw 'Complete the Phase 2 historical replay first.' }
$a = (Invoke-RestMethod "$api/machines/$($m.id)/assessments?after_cycle=199&limit=1" -Headers $auth)[0]
if (!$a) { throw 'Expected saved cycle 200 assessment.' }
$s = Invoke-RestMethod "$api/assessments/$($a.id)/evidence?top_k=3" -Method Post -Headers $auth
$r = Invoke-RestMethod "$api/assessments/$($a.id)/evidence/$($s.snapshot_id)/recommendation" -Method Post -Headers $auth
$r | Select-Object id,mode,requested_model,provider_version,prompt_version,created_at,status
$r.report | ConvertTo-Json -Depth 12
~~~

**Live success criterion:** for a previously unprocessed snapshot on your real server, mode is gemini, fallback_reason is null, and every cited ID appears in the saved snapshot. provider_version is recorded when supplied by Google. Repeating the same request returns the original recommendation without calling Google. A fallback has mode evidence_only and a machine-readable fallback_reason. Existing reports stay immutable: after fixing configuration, test with another unprocessed assessment/snapshot (for example cycle 199 using after_cycle=198) to obtain a fresh generation attempt. A cached response is evidence of the original generation only.

### Review, record an action and read history

Read the brief and sources before approving. The following example records an educational review; adjust the comment and action to describe what you actually examined. To reject a new case use decision=rejected. Approval and rejection are final for that recommendation; rejection blocks action creation. Approval alone never creates or executes an action.

~~~powershell
$base = "$api/recommendations/$($r.id)"
Invoke-RestMethod $base -Headers $auth
$review = @{decision='approved'; comment='Reviewed the historical measurements and cited excerpts.'} | ConvertTo-Json
Invoke-RestMethod "$base/review" -Method Put -Headers $auth -ContentType 'application/json' -Body $review
$requestId = [guid]::NewGuid().ToString()
$action = @{kind='inspection'; action='Compared the simulated cycle with its recorded baseline.'} | ConvertTo-Json
$actionUrl = "$base/actions/$requestId"
Invoke-RestMethod $actionUrl -Method Put -Headers $auth -ContentType 'application/json' -Body $action
# Reuse exactly the same URL and body to retry the same logical action.
Invoke-RestMethod $actionUrl -Method Put -Headers $auth -ContentType 'application/json' -Body $action
Invoke-RestMethod "$api/machines/$($m.id)/recommendations" -Headers $auth
Invoke-RestMethod "$api/machines/$($m.id)/maintenance" -Headers $auth
~~~

For a genuinely new action generate a new UUID. Retain the original UUID when retrying after a timeout or reconnect. After restarting the server, use the same GET routes to recover the records. Renew the JWT if it has expired.

## Gemini integration, grounding and fallback

Official google-genai Python SDK pinned to 1.68.0; CPU-only. The lightweight configurable default is gemini-3.1-flash-lite. Model access, quotas, regional eligibility and tier depend on the Google project. No paid fallback model, additional provider, tool execution or indexing call is configured. [Google model documentation](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite) · [Pricing and free-tier information](https://ai.google.dev/gemini-api/docs/pricing) · [Structured output](https://ai.google.dev/gemini-api/docs/structured-output)

A provider client is instantiated only during a new eligible generation. The synchronous SDK uses a 10-second HTTP timeout setting and at most two attempts, with a short backoff for 500/502/503/504. Quota and credential errors do not trigger a paid-model switch or a retry loop. Possible fallback reasons include missing_key, invalid_request_or_key, invalid_key, access_denied, quota_or_rate_limit, model_unavailable, timeout, network_error, provider_error, invalid_response and insufficient_evidence. Raw SDK error text and keys are excluded from stored reports.

**Generation design.** The system instruction labels case fields and retrieved text as untrusted data. The JSON input comes from linked, persisted records. Gemini chooses and orders up to three applicable evidence IDs and up to two supplied sensor IDs, and returns the required review priority. It has no action tools. A strict Pydantic schema checks types, allowed keys, lengths and priority. Runtime checks enforce membership, uniqueness, actual snapshot applicability and the deterministic minimum review policy. New prose, unknown citations, unsupported sensor IDs or a contradictory priority invalidate the output. This constrained design gives Gemini editorial selection while keeping numbers and action text traceable.

The server assembles the final structured report using verified selections, stored sensor values, baseline differences, anomaly and 30-cycle failure-risk scores/flags, and verbatim educational excerpts. Priority is elevated for an elevated failure-risk flag, attention for anomaly alone, otherwise routine. The report includes scope, condition summary, assessment explanation, significant deviations, suggested review steps, references, source attribution, uncertainty and a human-review flag. The score is uncalibrated and a deviation cannot establish a particular mechanical fault. None of these results constitutes approved aircraft maintenance instructions.

**Evidence-only mode.** With a missing key, failed request or invalid result, the report retains the actual ML findings and available evidence as reference material. Its suggested action list is empty and its mode and fallback reason are persisted. Insufficient evidence bypasses Gemini and has an empty citation list as well. An engineer may acknowledge such a report and manually document their own educational observation after review. The system never attributes that action to the model.

## API, storage and traceability

| Authenticated endpoint | Behavior |
|---|---|
| POST /api/assessments/{aid}/evidence/{sid}/recommendation | New snapshot-specific report 201; existing report 200. A mismatched assessment/snapshot returns 404. |
| GET /api/recommendations/{rid} | Full case, generation metadata, citations and review status. |
| GET /api/machines/{mid}/recommendations | Phase 4 recommendation reports in ascending ID order. |
| PUT /api/recommendations/{rid}/review | Body includes decision and nonblank comment. Pending to approved/rejected. Same author, decision and comment can be replayed. Conflicting final review returns 409. |
| PUT /api/recommendations/{rid}/actions/{uuid} | Approved review required. Body includes kind (inspection, preventive or corrective) and nonblank action. First write 201, identical retry 200, conflicting UUID or unapproved review 409. |
| GET /api/machines/{mid}/maintenance | Recorded action ID, recommendation ID, authenticated technician ID, type, action, recorded status and UTC timestamp. |

Both machine histories support exclusive after_id (default 0) and limit (default 100, maximum 500). Existing engineer JWT is required. Unknown resources return 404. Invalid payloads and invalid UUID formats return 422. Comments and action text are limited to 1,500 characters. Engineer identity always comes from authentication.

Startup adds recommendation_reviews and action_requests using create_all. Existing recommendation and maintenance tables are reused for actual outputs and actions. No existing table or historical row is rewritten. The review table links recommendation to snapshot and stores generation time, requested/reported model, prompt version, decision, reviewer, comment and timestamp. The existing recommendation links to its assessment, which links to its reading and machine. The request receipt links a globally unique client action UUID to its maintenance record. Writes of records and corresponding metadata are transactional. A process lock deduplicates concurrent provider calls in the supported single-worker configuration; database uniqueness also prevents duplicate saved reports across workers. Multi-worker simultaneous requests could still invoke the provider twice. A final review cannot be silently replaced. The records are local application history, not a certified audit system.

## Files changed

- app/generation.py — SDK client, structured system prompt, selection schema, citation and priority validation, report assembly and labelled fallback.
- app/workflow.py — authenticated generation, lookup, machine histories, review state transitions and idempotent action recording.
- app/models.py — two additive tables. app/config.py and .env.example — optional Gemini settings. app/main.py — Phase 4 router and application configuration.
- requirements.txt — official SDK pin. Existing training/dev manifests inherit it. tests/test_workflow.py — provider, persistence, validation and workflow tests. Existing exact table inventory updated for the two new tables.
- Earlier phase guides, knowledge documents, model binaries, index, replay CSV and evaluation outputs accompany the release.

## Verification and limitations

**38 tests passed in 13.80 seconds** (18 earlier cases and 20 Phase 4 cases). Two dependency warnings came from AnyIO/Pytest and Starlette/HTTPX.

The SDK transport was exercised with mocked HTTP, including serialized prompt/schema, 503 followed by success, and quota failure without a second attempt. Other cases cover valid JSON, fabricated IDs, extra fields, wrong priority, invalid sensors, malformed/empty selections, missing key, provider failures and timeouts. Integration tests use historical engine 100 cases, verify authentication, idempotency, approval/rejection, action conflicts and readback after restart. Concurrent requests test one stored report and one stored action per idempotency key. All 18 prior tests reran, including their expanded schema inventory assertion.

A separate upgrade exercise started the original Phase 3 application and replayed engine 100 into a new SQLite database. It saved snapshots for cycles 1 and 200 and then started Phase 4 against the same file. All 200 assessment payloads and both snapshots matched before/after. Without a Gemini key, Phase 4 produced a labelled fallback for cycle 200. The engineer approved that report, recorded an inspection and recovered the same maintenance record after restarting in another process.

No live Gemini inference was performed. Mocked responses verify integration behavior, not provider availability or generation quality. The Windows x64 CPython 3.12 dependency wheels were resolved/downloaded; Phase 4 execution was on Linux with Python 3.12.16. Live verification on your own Windows installation remains pending. The system is for a local single-worker educational FD001 demo. Frontend development has not started.
