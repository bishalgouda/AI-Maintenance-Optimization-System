# Phase 5 completion — interactive engineering dashboard

**Application:** AI Maintenance & Optimization System  
**Dashboard:** http://127.0.0.1:8000/ (also /dashboard/)  
**API documentation:** http://127.0.0.1:8000/docs

The FastAPI process now serves a same-origin, responsive dashboard for the existing FD001 workflow. Its data comes from the authenticated backend. The release retains the Phase 4 API, SQLite schema, trained models, evidence index, knowledge documents and historical replay. The frontend uses original HTML, CSS and JavaScript with the MIT-licensed Chart.js 4.4.9 library bundled locally. No Node, build step or CDN is required to run it.

## Upgrade on Windows using the existing Python 3.12.10 installation

Stop the current Uvicorn process with Ctrl+C. Open PowerShell **inside the working Phase 4 project folder**, containing app, .env and .venv. The commands assume the ZIP is in your Downloads folder. Only change the ZIP path if necessary. Use the same working directory and DATABASE_PATH as Phase 4.

~~~powershell
$ErrorActionPreference = 'Stop'
$project = (Get-Location).Path
$python = Join-Path $project '.venv\Scripts\python.exe'
if (!(Test-Path $python) -or !(Test-Path .env) -or !(Test-Path app\workflow.py)) { throw 'Open PowerShell in your working Phase 4 project folder.' }
$stage = Join-Path $env:TEMP ("fd001-phase5-" + [guid]::NewGuid())
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\AI_Maintenance_Phase5.zip" -DestinationPath $stage
robocopy "$stage\maintenance" $project /E /XD data .venv __pycache__ .pytest_cache /XF .env *.sqlite *.sqlite3 *.db
if ($LASTEXITCODE -ge 8) { throw 'Dashboard upgrade failed.' }
& $python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE) { throw 'Dependency installation failed.' }
& $python -m pytest -q
if ($LASTEXITCODE) { throw 'Automated tests failed.' }
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

Open the dashboard URL at the top of this report. Keep the terminal running. Use your existing engineer credentials. Existing .env, .venv, database and Gemini settings stay in place. No environment initializer, training, index rebuild or schema migration is needed. If the dashboard shows a stale stylesheet or script after an overlay, use Ctrl+F5. On a fresh installation, use the Phase 1 setup and Phase 2 replay instructions. A new empty database intentionally has no machines or readings.

## Presentation walkthrough

1. Sign in and select **NASA-FD001-HIST-100**. Overview shows fleet counts and the selected cycle. Refresh pulls changes made in another client.
2. Open **Monitoring**. Reset to the first cycle, select a sensor, choose a playback speed and press **Play**. Chart values and sensor tiles follow the selected historical cycle. Pause or use the slider, Previous and Next. At the final cycle, Play starts again from the beginning.
3. Open **Analytics** and choose a late cycle. Inspect the two scores, threshold lines, flags and ranked sensor deviations. The trend plot has separate series for risk and anomaly scores and their cutoffs.
4. Open **AI assistant** for that cycle. Click **Retrieve evidence**. Inspect the saved excerpts, IDs, cosine scores and source references. Select an existing snapshot when appropriate.
5. Click **Generate recommendation** if that snapshot has no saved report. Gemini generation is explicit. A saved report appears directly for an already processed snapshot. An evidence-only report displays its fallback reason and no generated action list. A valid empty retrieval explicitly displays insufficient evidence. To demonstrate a new live generation use a previously unprocessed snapshot and a configured local key.
6. Open the engineer review. Enter a comment and choose **Approve** or **Reject**. After approval, select inspection, preventive or corrective, describe the educational action and record it. Existing final decisions are shown with reviewer ID and time.
7. In **History**, follow the action’s recommendation link to its original assessment, cycle and evidence. The review queue shows the final decision. Reading and assessment tables also let you open cases without a maintenance action.

## Views, semantics and integration

| View | Data and controls |
|---|---|
| Overview | Registered machines; attention count from each machine’s latest available assessment (anomaly or elevated risk); assessed machine denominator; pending reviews across machines; selected cycle; historical sensor chart, current-cycle classifications and most recent fleet actions. |
| Monitoring | Native FD001 measurements, sensor selector, six-channel reading table with original IDs/timestamps, chart hover and historical playback at 0.5×, 1×, 2× or 4×. |
| Analytics | Isolation Forest anomaly score, flag and threshold; logistic regression 30-cycle risk score, flag and threshold; trends and assessment history; ranked per-reading baselines, signed differences, direction and standardized z-scores. |
| AI assistant | Current assessment context, explicit evidence retrieval and generation, snapshot selection, original source references, review priority, saved model mode, requested and provider-reported model, prompt version, uncertainty and human-review requirement. |
| Reviews | Selected machine’s queue, pending-first default, final review comments, review IDs/identity via recommendation and reviewer fields, review time, and action form for approved reports. |
| History | Persisted action, reading, assessment, snapshot and recommendation identifiers; reading, snapshot, generation, review and maintenance times where available. The review is identified by its recommendation ID in the Phase 4 schema. |

The application shows an unassessed reading as “No saved assessment”; it does not substitute a healthy result. Fleet attention uses the latest available assessment, which can predate a machine’s latest reading. The playback clock changes only the displayed historical cycle. It performs no telemetry insertion, assessment writes, evidence generation or Gemini requests. The dashboard provides neither RUL estimates nor synthetic health percentages. Uncalibrated risk scores, nominal deviations and flags carry the same limitations as in Phase 2.

| API integration | Purpose |
|---|---|
| POST /api/auth/login | Acquire an engineer JWT. |
| GET, POST /api/machines | Fleet selection and registration. |
| GET /api/machines/{id}/readings and /assessments | Paginated historical readings and assessments; match by persisted reading ID. |
| GET, POST /api/assessments/{id}/evidence | Load saved snapshots or explicitly retrieve evidence. |
| POST /api/assessments/{aid}/evidence/{sid}/recommendation | Explicit snapshot-bound recommendation. |
| GET /api/machines/{id}/recommendations | Saved reports, review queue, fleet pending count and history. |
| PUT /api/recommendations/{id}/review | Authenticated final engineer decision and comment. |
| PUT /api/recommendations/{id}/actions/{uuid} | Record an educational action. Identical retries reuse the same UUID. |
| GET /api/machines/{id}/maintenance | Recent activity, recorded actions and traceability. |

JWT is held in memory and sessionStorage for this browser tab. Logout clears it. A backend 401 returns the user to sign-in. Only the theme is written to localStorage. A pending action’s UUID and payload are kept in sessionStorage for retry after an uncertain network response. Backend secrets, keys and signing settings are never served by the static mount. The login form sends credentials to the existing backend over the same origin. Only frontend/ is mounted, not the project root. A normal browser user can inspect their own JWT and authorized responses. Use the loopback address for this local demonstration.

## Release files and dependencies

| Path | Purpose |
|---|---|
| frontend/index.html | Sign-in, navigation, registration dialog and dashboard shell. |
| frontend/style.css | Responsive layout, local system typography, dark/light design and accessible focus states. |
| frontend/dashboard.js | Authenticated requests, pagination, replay, charts, workflow forms, error states, theme handling and record navigation. |
| frontend/vendor/chart.js and Chart-LICENSE.md | Local Chart.js 4.4.9 distribution and licence. |
| app/main.py | New dashboard URLs and narrowly scoped static mount; existing API routers and Swagger preserved. |
| tests/test_frontend.py | Static serving, private-file exclusions, authenticated API boundary and Swagger checks. |
| scripts/browser_check.py, requirements-browser.txt | Optional browser regression test and isolated tooling requirement. Runtime and backend dependency pins remain those of Phase 4; the dashboard requires no extra Python runtime package. |
| screenshots/ | Actual overview, analytics, expanded evidence-only assistant and mobile light-theme captures from a temporary demonstration DB. |
| Earlier phase guides and artifacts | Model, data, retrieval, API and review details, reproducibility files and attribution. |

## Executed checks

**39 automated tests passed in 11.85 seconds** on Linux Python 3.12, including all 38 existing backend cases. Two dependency deprecation warnings came from AnyIO/Pytest and Starlette TestClient/HTTPX.

A separate Playwright-driven Chromium browser used a real Uvicorn server, a temporary SQLite file, random temporary engineer credentials and independently acquired engine 100 data via the existing replay script. The test checked:

- Bad login, successful login, no-machine empty state, registration and unassessed-machine state.
- All 200 cycles, six sensor tiles, Chart.js dataset length, sensor switching, both predictive series and their thresholds.
- Playback reset/previous/next, slider, speed, play and pause. No POSTs occurred during playback.
- Explicit retrieval, saved evidence-only generation without a Gemini key, source details, approval and a recorded inspection.
- A simulated lost response **after the backend committed** the action. The UI retried the identical UUID and maintenance history contained one record.
- Navigation from the saved action back to the original recommendation and evidence; saved report visible after reload.
- Dark desktop and light mobile views, persistent theme across refresh, mobile sidebar controls and no page-level horizontal overflow at 390px.
- Error messaging for an injected 503, expiry using an actually expired signed token, subsequent login and logout.
- Browser request log showed only local-origin requests. No unexpected JavaScript or console errors; intentional 401 and 503 cases produced expected browser network-console entries.

The desktop viewport was 1440×980 and mobile viewport 390×844. Screenshots capture full page content. Browser tests used headless Chromium on Linux, with a supplied local browser executable. Live Gemini was not invoked during this phase. The 38 earlier tests exercise the Gemini response branch with mocks; live provider workflow success on Windows was reported by the user for Phase 4. A live Gemini success displayed through this new frontend is a separate local verification item. The browser test exercised approval and fallback; rejection and insufficient evidence are covered by the backend suite, not a separate browser test.

### Optional browser check on your Windows laptop

The browser runner creates its own temporary database and local test server on port 18651. It may regenerate the four demonstration screenshots. No API key or production data is required. From the project root:

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-browser.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m scripts.browser_check
~~~

## Limits and handoff

The app eagerly fetches paginated fleet histories for accurate counts. This is suitable for the approved demonstration dataset; large fleets would benefit from aggregated server queries and virtualized tables. No live telemetry stream or automatic refresh is implied. Persisted records are refreshed after an explicit operation or with Refresh. A submitted recommendation for the same snapshot remains immutable as in Phase 4. The dashboard inherits the local single-worker backend and educational FD001 scope. Windows Phase 5 execution, user acceptance and Phase 6 final restart/process-persistence verification remain pending.
