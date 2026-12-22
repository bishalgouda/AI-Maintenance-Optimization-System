# Phase 2 completion — FD001 predictive maintenance

## Release and scope

Phase 2 extends the existing Phase 1 FastAPI application, login, six-channel reading contract and SQLite model. An engineer can ingest an observation, explicitly assess its reading ID, inspect its two scores and six ranked deviations, and retrieve the saved result after restart. Historical replay performs both API calls for every cycle. Normal Phase 1 ingestion still returns the reading immediately. No credentials, private database, virtual environment or reference-repository assets are shipped.

## Windows upgrade from your working Phase 1 installation

Stop Uvicorn with Ctrl+C and close any other writer to the SQLite file. Open PowerShell in your existing project folder (the one containing .env, .venv and app). The following assumes the download is in Downloads and Python is 64-bit. If your ZIP is elsewhere, change only the ZIP path. The staging directory is fresh on every run. Robocopy overlays release files without deleting existing files.

~~~powershell
$ErrorActionPreference = 'Stop'
$project = (Get-Location).Path
$python = Join-Path $project '.venv\Scripts\python.exe'
if (!(Test-Path $python) -or !(Test-Path .env) -or !(Test-Path app\main.py)) { throw 'Open PowerShell in the existing Phase 1 project folder.' }
& $python --version
$stage = Join-Path $env:TEMP ("fd001-release-" + [guid]::NewGuid())
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\AI_Maintenance_Phase2.zip" -DestinationPath $stage
$src = Join-Path $stage 'maintenance'
robocopy $src $project /E /XD data .venv __pycache__ .pytest_cache /XF .env *.sqlite *.sqlite3 *.db
if ($LASTEXITCODE -ge 8) { throw 'Project overlay failed' }
& $python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE) { throw 'Dependency installation failed' }
& $python -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed' }
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

Preserve the configured DATABASE_PATH (including a custom location), .env and existing .venv. The command reuses the same interpreter, installs the approved additions, and never runs init_env.py. For a fresh installation only, follow the environment creation instructions in Phase_1_Guide.md from the extracted maintenance folder, using the new ZIP and requirements-dev.txt.

## Run the demonstration

From a second PowerShell window in the existing project:

~~~powershell
.\.venv\Scripts\python.exe -m scripts.replay --limit 3
.\.venv\Scripts\python.exe -m scripts.replay
.\.venv\Scripts\python.exe -m scripts.replay
~~~

The first call creates the first three historical readings and assessments. The second completes the trajectory. The third should report 200 processed cycles, zero new readings and zero new assessments. The script logs in through the normal API using the engineer configuration in .env. Use --port if your local server uses another port. Machine code NASA-FD001-HIST-100, with a historical replay display name, is separate from M001. Phase 1 samples are illustrative. The replay CSV is a six-channel extract of NASA engine 100, in ascending cycle order. Replay timestamps are synthetic UTC timestamps starting at 2000-01-01 00:00, one minute per cycle. This interval is a replay convention and conveys no physical cycle duration.

## Dataset, acquisition and labels

NASA Ames Prognostics Center of Excellence, PCoE Turbofan Engine Degradation Simulation, 2008, version v2. Published by NASA Diagnostics and Prognostics Group under CC BY 4.0. The project downloaded the original archive independently. The bundled replay CSV is adapted by selecting one engine and six features, adding column names and converting to CSV. [Dataset record and licence](https://zenodo.org/records/15346912) · [Original archive](https://zenodo.org/records/15346912/files/CMAPSSData.zip?download=1) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

The package includes trained models and the replay CSV, so demonstration needs no download or retraining. To reproduce from the project root:

~~~powershell
.\.venv\Scripts\python.exe -m training.prepare
.\.venv\Scripts\python.exe -m training.train
~~~

Alternatively, download CMAPSSData.zip from the linked record, then run:

~~~powershell
.\.venv\Scripts\python.exe -m training.prepare --archive "$env:USERPROFILE\Downloads\CMAPSSData.zip"
.\.venv\Scripts\python.exe -m training.train
~~~

Preparation verifies the archive MD5 (79a22f36e80606c69d0e9e4da5bb2b7a) and train_FD001.txt SHA-256 (963b5e22825b34d8b21c69e1aeb4af3e647050eb672ee8834ba4b5d91d2de0f8), then stores the latter under data/raw/. The trainer rechecks the raw digest. Retraining regenerates the artifacts, metrics JSON, evaluation plot and replay CSV. Stop the server before retraining and restart afterward.

The source includes FD001–FD004, each with a train file, truncated test trajectories and endpoint RUL labels. Phase 2 uses only the 20,631 complete rows from the 100 FD001 training engines. Each row has 26 whitespace-delimited columns: engine, cycle, three operating settings and 21 sensors. FD001 represents one operating condition and one simulated fault mode. Evaluation uses a held-out subset of complete engines from this file. No official truncated test labels or unknown end-of-life information enter inference.

| Order | FD001 feature | Measurement | Native unit |
|---|---|---|---|
| 1 | sensor_2 | LPC outlet total temperature | °R |
| 2 | sensor_3 | HPC outlet total temperature | °R |
| 3 | sensor_4 | LPT outlet total temperature | °R |
| 4 | sensor_7 | HPC outlet total pressure | psia |
| 5 | sensor_11 | HPC outlet static pressure | psia |
| 6 | sensor_15 | Bypass ratio | dimensionless |

For each complete trajectory RUL = last cycle − current cycle. The positive class includes 0 ≤ RUL ≤ 30, so a complete trajectory contributes 31 positive rows, including its terminal cycle. RUL is an offline label only. No RUL regressor is claimed. Engine ID, cycle, total lifetime, operating settings and labels are excluded from the six model inputs.

## Splits and leakage controls

Engine 100 was reserved for the demo before any fitting. NumPy default_rng(42) permutes IDs 1–99. The first 69 go to training, the next 15 to validation and the last 15 to test. There is no row-random split or overlap. results/evaluation.json records every ID and estimator parameter. Features use the current row only. Standardization and healthy statistics use training engines only; no missing-data imputation is needed for this verified file.

| Partition | Engines | Rows | Positive | Negative |
|---|---:|---:|---:|---:|
| Training | 69 | 14,390 | 2,139 | 12,251 |
| Validation | 15 | 2,977 | 465 | 2,512 |
| Test | 15 | 3,064 | 465 | 2,599 |
| Historical replay | 1 | 200 | 31 | 169 |

## Models and reading-specific explanations

**Anomaly detection.** Isolation Forest uses the first 30 cycles per training engine (2,070 rows). Parameters include 100 trees, 256 rows per tree, all features, no bootstrap, contamination=auto, n_jobs=1 and seed 42. The anomaly score is negative score_samples; larger means more unusual. The independent decision cutoff is the 99th percentile of the same healthy training proxy, 0.570595473005563 (inclusive). Early cycles approximate nominal operation and may already contain degradation or noise. The cutoff describes this proxy; false-alarm rate on new engines and anomaly accuracy are unknown because anomaly ground truth is unavailable.

**Failure risk.** A StandardScaler fitted to all training readings precedes LogisticRegression with balanced class weights, C=1, lbfgs, max_iter=1000 and seed 42. The output is the class-1 model score on a 0–1 scale. Class reweighting changes how this score should be interpreted. Calibration has not been evaluated. The decision cutoff maximizes validation F1 across distinct validation scores, selecting the lowest threshold on a tie. The selected cutoff was 0.7583482220387806, with validation F1 of 0.865342. Predictions use score ≥ cutoff.

**Deviations.** For every sensor, use the mean and population standard deviation of the healthy training proxy. Each assessment includes native-unit actual value, baseline mean, baseline SD, signed difference, absolute difference, direction, and signed z-score. The six sensors are ranked by descending absolute z-score, with feature order breaking ties. A zero baseline SD yields a null z-score and an unranked position after comparable sensors; raw differences are retained. These are statistical comparisons. They do not establish cause, identify a failed part or measure model feature contribution.

## Held-out evaluation

| Metric | Value |
|---|---:|
| Precision | 0.805726 |
| Recall | 0.847312 |
| F1 | 0.825996 |
| Accuracy | 0.945822 |
| ROC-AUC | 0.978105 |
| Average precision | 0.912705 |

| Actual / predicted | Outside horizon | Within 30 cycles |
|---|---:|---:|
| Outside horizon | 2,504 | 95 |
| Within 30 cycles | 71 | 394 |

These are pooled cycle-level metrics across 15 test engines. Consecutive cycles are correlated. The model missed 71 positive cycles and flagged 95 negative cycles. Metrics do not establish an engine-level alarm lead time or performance on real machinery. The test set was used for final reporting only. See results/held_out.png for the confusion matrix and precision–recall curve, and results/evaluation.json for unrounded values.

## Artifact and database integration

artifacts/fd001.joblib contains both fitted estimators, scaler inside the risk pipeline, healthy means and SDs, cutoffs, feature sequence and model version fd001-six-v1. artifacts/manifest.json records artifact digest, source digest, version, ordered features and package versions. Startup checks matching versions/digest, estimator classes, metadata, dimensions and a smoke inference. Install only trusted artifacts. A manifest checksum detects accidental corruption but does not authenticate a malicious replacement of both files.

Phase 1’s unique assessments.reading_id constraint and model_version, failure_score, anomaly and deviations JSON columns already support the assessment. The JSON holds scores, thresholds, horizon, elevated_risk and ranked sensor records alongside the scalar columns. No schema alteration, backfill or migration is required. A committed assessment is immutable on retry, including after changing artifacts. Future comparisons between model versions for the same reading will require a different uniqueness policy. Missing or incompatible artifacts disable new generation with 503. Phase 1 endpoints and already stored assessments remain available. Restore the matching artifacts and restart to resume generation.

## Authenticated assessment APIs

| Route | Behavior |
|---|---|
| POST /api/readings/{reading_id}/assessment | No body. Returns 201 on creation or 200 with the original assessment on retry. |
| GET /api/readings/{reading_id}/assessment | Returns the saved assessment or 404 for unknown or unassessed reading. |
| GET /api/machines/{machine_id}/assessments | Lists stored assessments in cycle order; after_cycle is exclusive, limit defaults to 100 and is capped at 500. Unknown machine returns 404. |

All three require the existing engineer JWT. Generation for an unknown reading returns 404, and measurements beyond the model numeric range return 422. Concurrent generation uses SQLite insert-on-conflict with the unique reading constraint. Existing machine and ingestion APIs keep their Phase 1 behavior.

After running the replay, these PowerShell requests select a real reading ID:

~~~powershell
$api = 'http://127.0.0.1:8000/api'
$config = Get-Content .env -Raw | ConvertFrom-StringData
$body = @{ username=$config.ENGINEER_USERNAME; password=$config.ENGINEER_PASSWORD } | ConvertTo-Json
$login = Invoke-RestMethod "$api/auth/login" -Method Post -ContentType 'application/json' -Body $body
$auth = @{ Authorization="Bearer $($login.access_token)" }
$machine = (Invoke-RestMethod "$api/machines" -Headers $auth) | Where-Object code -eq 'NASA-FD001-HIST-100'
$readings = Invoke-RestMethod "$api/machines/$($machine.id)/readings?limit=1" -Headers $auth
$url = "$api/readings/$($readings[0].id)/assessment"
Invoke-RestMethod $url -Method Post -Headers $auth
Invoke-RestMethod $url -Headers $auth | ConvertTo-Json -Depth 7
Invoke-RestMethod "$api/machines/$($machine.id)/assessments?after_cycle=190&limit=10" -Headers $auth
~~~

## Project layout and dependencies

| Location | Contents |
|---|---|
| app/ | Existing auth, config, database, models, schemas and machines. main.py wires the model at startup. inference.py validates artifacts and scores measurements. assessments.py exposes persistence and history. |
| training/ | prepare.py acquires data and constructs labels/splits. train.py fits, evaluates, plots and exports. |
| scripts/ | Phase 1 environment initializer plus replay.py for authenticated historical import. |
| artifacts/ | Fitted CPU Joblib bundle and manifest. |
| replay/ | Attributed 200-cycle engine_100.csv. |
| results/ | evaluation.json and held_out.png. |
| tests/ | Unchanged test_foundation.py plus test_phase2.py. |
| requirements*.txt | Runtime adds scikit-learn 1.8.0, NumPy 2.3.5 and Joblib 1.5.3. Training adds pandas 2.2.3 and Matplotlib 3.10.8. Dev adds the existing HTTPX/Pytest pins. |
| Root guides | README.md, Phase_1_Guide.md, Phase_2_Completion.md, .env.example and .gitignore. |

## Executed verification and boundaries

Python 3.12.16 on Linux x86-64: **14 passed in 5.73 seconds** (8 existing tests plus 6 new tests). Two dependency deprecation warnings came from the AnyIO pytest plugin and Starlette TestClient/HTTPX. New tests covered feature order, per-engine labels and disjoint splits, ranking under changed inputs, zero baseline variance, missing/corrupt/incompatible artifacts, concurrent assessment requests, access control, unknown readings, out-of-range scoring, repeatable replay, history and restart with unavailable models.

A separate real HTTP upgrade test started the original Phase 1 server, created M001 and an illustrative reading, stopped the process, then started Phase 2 against that database with the same credentials. The first full replay created 200 readings and 200 assessments. Repeating it created zero of each. After another server restart all 200 complete assessment payloads compared equal, the original M001 reading remained, and M001 had no automatic assessments.

Your existing verification used Windows and Python 3.12.10 for Phase 1. Phase 2's execution checks were on Linux; local Windows execution remains to be confirmed. The release is CPU-only. Operational limitations include a single FD001 regime, a current-row classifier, an early-life anomaly proxy, uncalibrated scores and no fleet or field validation. The demonstration uses historical simulated measurements. Equipment-specific retrieval, LLM recommendations, maintenance-action APIs and dashboard work are pending approval for later phases.
