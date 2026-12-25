# AI Maintenance & Optimization System

[Phase 10 — Windows upgrade, health calculation, knowledge management and validation](Phase_10_Completion.md)


[Phase 9 storage setup, verified migration, Windows commands and Git upgrade](Phase_9_Completion.md)

SQLite is the default for local demonstrations. Optional PostgreSQL 16 stores the same application records and uses pgvector for evidence ranking. Use the Phase 9 guide for upgrading an existing checkout. The earlier phase guides document their respective releases.


[Phase 8 user and machine management — Windows integration, API, permissions and first admin](Phase_8_Completion.md)


A local engineering dashboard follows one simulated turbofan reading from sensor ingestion through ML assessment, evidence retrieval, report generation, engineer review and recorded action. Historical replay navigates the 200 operating cycles of NASA FD001 engine 100. The dashboard, predictive models and evidence index run locally. Only an explicitly requested eligible Gemini report uses the external provider.

**Dashboard** http://127.0.0.1:8000/ · **API explorer** http://127.0.0.1:8000/docs · **Health** http://127.0.0.1:8000/api/health

[Technical documentation](TECHNICAL_DOCUMENTATION.md) · [Demonstration guide](DEMO_GUIDE.md) · [Final validation](Phase_6_Completion.md) · [Architecture figures](docs/diagrams/) · [Evaluation data](results/) · [Dashboard screenshots](screenshots/)

## Upgrade on Windows using the existing Python 3.12.10 installation

Stop the current Uvicorn process with Ctrl+C. Open PowerShell **inside the working Phase 5 project folder**, containing app, .env and .venv. The commands assume the ZIP is in your Downloads folder. Only change the ZIP path if necessary. Use the same working directory and DATABASE_PATH as Phase 5.

~~~powershell
$ErrorActionPreference = 'Stop'
$project = (Get-Location).Path
$python = Join-Path $project '.venv\Scripts\python.exe'
if (!(Test-Path $python) -or !(Test-Path .env) -or !(Test-Path app\workflow.py)) { throw 'Open PowerShell in your working Phase 5 project folder.' }
$stage = Join-Path $env:TEMP ("fd001-final-" + [guid]::NewGuid())
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\AI_Maintenance_Final.zip" -DestinationPath $stage
robocopy "$stage\maintenance" $project /E /XD data .venv __pycache__ .pytest_cache /XF .env *.sqlite *.sqlite3 *.db
if ($LASTEXITCODE -ge 8) { throw 'Dashboard upgrade failed.' }
& $python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE) { throw 'Dependency installation failed.' }
& $python -m pytest -q
if ($LASTEXITCODE) { throw 'Automated tests failed.' }
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~


Keep the original working directory, .env, database path and virtual environment. The overlay copies release files without purging destination files. For a backup, stop every process using the database and copy the configured SQLite file and any adjacent -wal and -shm files together to a private backup folder. Keep your .env backup private. No schema change, initializer, model rebuild or replay is needed for an existing Phase 5 installation. Refresh the dashboard with Ctrl+F5.

## First installation

Use 64-bit Python 3.12 on an x64 AVX2 CPU. Run in a new project directory, after extracting the ZIP and opening its maintenance folder.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts\init_env.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

The initializer creates random local secrets and refuses to overwrite .env. Read the username and password privately from that file. To enable live generation, enter your own GEMINI_API_KEY and optional GEMINI_MODEL there and restart the server. The example lists available settings. The seeded account uses its stored password hash on later starts. In a second PowerShell window in the same project folder, import the historical engine if needed.

~~~powershell
.\.venv\Scripts\python.exe -m scripts.replay
~~~

## Validation and development

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip install -r requirements-browser.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m scripts.browser_check
~~~

The browser check uses port 18651 and a temporary database and refreshes screenshots/. Runtime dependencies are pinned in requirements.txt. requirements-training.txt adds data preparation and plotting, requirements-dev.txt adds testing, and requirements-browser.txt adds Playwright. Training and evaluation reproduction instructions are in the technical documentation.

## Project layout

| Path | Responsibility |
|---|---|
| app/ | FastAPI, validation, SQLAlchemy entities, authentication, inference, retrieval and reviewed reports |
| frontend/ | Dashboard HTML, CSS, JavaScript and locally bundled Chart.js |
| training/, replay/, artifacts/ | Dataset preparation, training, held-out trajectory, trusted model bundles and retrieval artifacts |
| knowledge/, encoder/ | Original educational knowledge and locally runnable MiniLM encoder |
| scripts/, tests/ | Setup, historical import, index build, evaluation, browser checks and regression tests |
| results/, screenshots/, docs/diagrams/ | Evaluation JSON and plots, dashboard captures, editable Mermaid and SVG |
| Phase guides | Version-specific archival reports. Use this README for the final installation. |

## Troubleshooting

| Symptom | Resolution |
|---|---|
| Empty dashboard after upgrade | Confirm the project working directory and DATABASE_PATH match the previous installation. Select the historical engine. On a fresh database run the replay command. |
| Sign-in fails or expires | Use the original seeded credentials and sign in again. Tokens last 30 minutes. Editing a seed password does not reset an existing user. |
| Health works but a prediction or retrieval gives 503 | Restore the packaged artifacts and encoder directories, verify x64 AVX2 compatibility and restart. Health checks SQLite connectivity only. |
| Evidence-only or insufficient evidence | Inspect the saved reason, scores and applicable excerpts. For a fresh live test configure the key privately, restart and select an unprocessed eligible snapshot. |
| A review or action returns 409 | Inspect its saved status. Only a pending review can change, and an action requires approval. Retry an uncertain action without changing its text. |
| Port unavailable or charts stale | Stop the previous server or use matching API and replay port settings. Hard-refresh the page. Use the loopback URL for browser cryptography. |
| Database locked or inaccessible | Stop duplicate processes, check file permissions and start one worker from the original folder. Preserve the database for diagnosis. |

[Third-party attribution and sources](TECHNICAL_DOCUMENTATION.md#references-and-attribution)
