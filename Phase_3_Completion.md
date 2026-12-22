# Phase 3 completion — FD001 maintenance evidence retrieval

The complete release extends the approved Phase 2 backend. An authenticated engineer can retrieve equipment-specific passages for a persisted assessment and later recover the exact evidence, query, scores, revisions and sources. A snapshot is a record of what the search returned. It contains no generated recommendation. The full project includes the original Phase 1 and Phase 2 guides, trained ML artifacts, replay CSV and evaluation files.

## Upgrade on Windows (Python 3.12.10, 64-bit)

Stop Uvicorn with Ctrl+C and close any other database writer. Open PowerShell in your **working Phase 2 directory**, containing app, .env and .venv. The example assumes AI_Maintenance_Phase3.zip is in Downloads. No login credentials or API keys are included. Keep your local .env private.

~~~powershell
$ErrorActionPreference = 'Stop'
$project = (Get-Location).Path
$python = Join-Path $project '.venv\Scripts\python.exe'
if (!(Test-Path $python) -or !(Test-Path .env) -or !(Test-Path app\assessments.py)) { throw 'Open this window in your working Phase 2 folder.' }
$stage = Join-Path $env:TEMP ("fd001-phase3-" + [guid]::NewGuid())
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\AI_Maintenance_Phase3.zip" -DestinationPath $stage
robocopy "$stage\maintenance" $project /E /XD data .venv __pycache__ .pytest_cache /XF .env *.sqlite *.sqlite3 *.db
if ($LASTEXITCODE -ge 8) { throw 'Project overlay failed' }
& $python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE) { throw 'Installation failed' }
& $python -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed' }
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

The overlay excludes .env, .venv and data/. It does not purge extra files. Use the same working directory and DATABASE_PATH as before. There is no reinitialization, model retraining or replay requirement for an existing database. Startup creates one new empty evidence_snapshots table with a foreign key to assessments. No existing table is rebuilt and no historical row is overwritten. Tests use temporary databases. For a fresh database use the Phase 1 setup and run python -m scripts.replay as described in the Phase 2 guide.

## Retrieve evidence for a real stored assessment

In a second PowerShell window opened in the same project folder:

~~~powershell
$api = 'http://127.0.0.1:8000/api'
$config = Get-Content .env -Raw | ConvertFrom-StringData
$credentials = @{username=$config.ENGINEER_USERNAME; password=$config.ENGINEER_PASSWORD} | ConvertTo-Json
$login = Invoke-RestMethod "$api/auth/login" -Method Post -ContentType 'application/json' -Body $credentials
$auth = @{Authorization="Bearer $($login.access_token)"}
$machines = Invoke-RestMethod "$api/machines" -Headers $auth
$machine = $machines | Where-Object code -eq 'NASA-FD001-HIST-100'
if (!$machine) { throw 'Replay engine 100 first using the Phase 2 instructions.' }
$assessments = Invoke-RestMethod "$api/machines/$($machine.id)/assessments?after_cycle=199&limit=1" -Headers $auth
if (!$assessments) { throw 'Complete the 200-cycle historical replay first.' }
$assessmentId = $assessments[0].id
$url = "$api/assessments/$assessmentId/evidence"
$result = Invoke-RestMethod ("{0}?top_k=3" -f $url) -Method Post -Headers $auth
$result | ConvertTo-Json -Depth 10
Invoke-RestMethod $url -Headers $auth | ConvertTo-Json -Depth 10
~~~

| Endpoint | Result |
|---|---|
| POST /api/assessments/{assessment_id}/evidence?top_k=3 | Generates and saves a snapshot (201), or returns the existing snapshot for the same assessment, index version and k (200). No request body. k ranges from 1 to 5. |
| GET /api/assessments/{assessment_id}/evidence | Saved snapshots in creation-ID order. An empty list means retrieval has never been saved. Works while the encoder/index is unavailable. |

Missing/invalid credentials return 401. An unknown assessment returns 404. Invalid k or unusable assessment metadata returns 422. An unavailable index or model returns 503 on generation. A valid search with no qualifying passage returns a stored insufficient_evidence status and an empty evidence list. Model errors and a successful empty search have distinct meanings.

## Knowledge base and source attribution

The ten original JSON documents are in knowledge/. Each declares a stable ID, title, family, applicable channels, topic, dated revision, educational authority statement, attributed sources and two original sections. Each source provides background for the exhibit. None of the review steps is a manufacturer-approved procedure or service interval.

| ID | Subject | Applicable sensors or status |
|---|---|---|
| TEMP-C | LPC and HPC compressor temperatures | sensor_2, sensor_3 |
| PRESS-C | HPC total and static pressure | sensor_7, sensor_11 |
| TEMP-T | LPT outlet temperature | sensor_4 |
| BYPASS | Bypass-to-core flow ratio | sensor_15 |
| TREND | Degradation across cycles | FD001 general |
| RISK | 30-cycle classifier interpretation | Elevated risk |
| ANOM | Unusual sensor combinations | Anomaly flag |
| VALID | Sensor validation and inspection | FD001 general |
| PREV | Preventive review and recordkeeping | FD001 general |
| ESC | Escalation to a qualified engineer | Either alert flag |

Sources: [NASA Ames FD001 dataset record](https://zenodo.org/records/15346912), [NASA Glenn turbofan background](https://www.grc.nasa.gov/www/k-12/airplane/turbfan.html), and the project's Phase_2_Completion.md for model interpretation. No third-party maintenance manual text, manufacturer limits or reference-repository assets were imported. Deviations are comparisons with an early-life statistical baseline. They cannot establish a component fault.

## Document processing and model provenance

app/knowledge.py validates required metadata, applicable sensor names, sections and unique document IDs. The builder reads files in sorted order, keeps section boundaries, collapses whitespace and splits long sections into non-overlapping windows of 72 words. Each evidence ID combines document ID, revision, section and subchunk. This release contains 20 chunks. Each passage is embedded together with its title.

The release bundles the Sentence Transformers **all-MiniLM-L6-v2** model's quantized ONNX CPU export and upstream tokenizer, revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41. Execution uses onnxruntime==1.23.2 and tokenizers==0.22.1, avoiding PyTorch, GPU setup and an external vector service. The encoder uses the upstream tokenizer, 256-token truncation, attention-mask mean pooling and L2 normalization to produce a 384-element vector. The selected export targets x64 AVX2 CPUs. The Apache 2.0 licence, model attribution and exact asset hashes ship in encoder/. [Upstream model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)

No model download is needed after extracting the ZIP. To restore missing weights, run from the project root:

~~~powershell
$rev = '1110a243fdf4706b3f48f1d95db1a4f5529b4d41'
$base = "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/$rev"
Invoke-WebRequest "$base/onnx/model_quint8_avx2.onnx" -OutFile encoder/model_quint8_avx2.onnx
Invoke-WebRequest "$base/tokenizer.json" -OutFile encoder/tokenizer.json
~~~

To rebuild the index or reproduce the evaluation:

~~~powershell
.\.venv\Scripts\python.exe -m scripts.build_index
.\.venv\Scripts\python.exe -m scripts.evaluate_retrieval
~~~

Restart Uvicorn after rebuilding. Index generation writes a temporary NPZ then replaces the destination. Startup checks encoder hashes, corpus fingerprint, encoder/index revision agreement, matrix shape and unit vector norms. A changed corpus requires a rebuild. Index versioning includes corpus and embedding digests, model revision, policy ID and threshold. Restore missing assets from the release. There is no silent lexical or simulated fallback.

## Assessment-driven ranking and traceability

The service joins the saved assessment to its reading and machine. The query includes family, anomaly classification and score, 30-cycle risk classification and score, and the two leading standardized deviations: names, raw values, units, signed deltas, z-scores and directions. Values, flags and ranking come from the persisted Phase 2 assessment.

1. Select only the same equipment family.
2. Retain sensor documents intersecting the top two deviating channels. Allow general documents, gate anomaly/risk documents by the respective flag, and allow escalation documents when either flag is active.
3. Rank eligible chunks by cosine similarity (dot product of normalized embeddings). Require a minimum cosine of **0.34**, a fixed demonstration operating point. Resolve ties by ascending evidence ID. Return up to k different documents, taking the highest-ranked eligible excerpt for each.
4. Save the selected text and similarity with its document ID, revision, authority, source list, channels and equipment family. The snapshot includes reading, assessment and machine IDs, cycle, model and index versions, full query, status, generation time and k. An empty result is recorded too. SQLite uniqueness prevents duplicate snapshots on retries for the same key. Later index versions can coexist with older records.

## Retrieval evaluation and actual examples

The small, authored evaluation set has ten single-relevant-document queries and five unsupported queries. The script evaluates semantic ranking and thresholding without assessment sensor/flag hints; separate integration tests exercise those filters. Expected IDs are in results/retrieval_cases.json. Exact ranked IDs and cosine values are in results/retrieval_evaluation.json.

| Measure | Executed result |
|---|---|
| Expected document ranked first | 10/10 |
| Expected document present in first three | 10/10 |
| Unsupported queries returning insufficient evidence (zero qualifying passages) | 5/5 |

Unsupported cases include an unrelated tractor hydraulic pump and a request for an approved turbine bolt torque. The set is a development check with deliberately small coverage; these results do not estimate field accuracy. The cosine threshold is neither a probability nor proof of applicability.

| Persisted engine 100 assessment | Ranked document IDs and cosines, k=3 |
|---|---|
| Cycle 1 | TEMP-C 0.4362, PREV 0.3676, VALID 0.3666 |
| Cycle 200 | TEMP-T 0.5403, PRESS-C 0.4518, RISK 0.4062 |

The complete queries, exact scores, actual measurements, excerpt text, sources and identifiers returned by the API for both cases are in results/historical_evidence.json. Scope is the NASA simulation. Retrieval supplies reading material for human review; it cannot validate a diagnosis, authorize work or select a real service procedure.

## Tests and compatibility

Executed on Linux x64, Python 3.12: **18 tests passed in 9.09 seconds**, with dependency deprecation warnings from AnyIO/Pytest and Starlette/HTTPX. All 14 previous test cases were retained and rerun. The original exact table-inventory assertion was extended to include the additive snapshot table. Four new tests cover validation, chunking, real model embeddings, full-index reproduction, cosine ranking, family/sensor/flag applicability, thresholds, irrelevant queries, bearer authentication, API errors, actual FD001 cycles, idempotent snapshots, a stored insufficient-evidence result and readback after restart without evidence assets.

A separate process-level upgrade exercise created a fresh Phase 2 DB with all 200 replay readings and assessments, then opened it with Phase 3. All 200 serialized assessments matched before and after. Retrieval for cycles 1 and 200 used their persisted assessment IDs. Repeating retrieval reused the snapshots, and both complete payloads matched after another process restart. Release packaging excludes .env, all database files and virtual environments. The new dependencies' Windows x64 CPython 3.12 wheels were successfully resolved/downloaded. Windows execution of Phase 3 remains a local verification step.

## New and updated files

| Location | Purpose |
|---|---|
| knowledge/*.json | Ten original, revisioned educational documents |
| encoder/ | Quantized CPU model, tokenizer, digests, licence and attribution |
| artifacts/evidence.npz | Precomputed chunk embedding matrix and compatibility metadata |
| app/knowledge.py, app/evidence.py | Validation, chunking, encoding, ranking, query construction and evidence API |
| app/models.py, app/main.py | Additive evidence table, startup checks and router registration |
| scripts/build_index.py, scripts/evaluate_retrieval.py | Rebuild and evaluate locally |
| results/retrieval_cases.json, results/retrieval_evaluation.json, results/historical_evidence.json | Expected labels, actual evaluation and two end-to-end outputs |
| tests/test_evidence.py, tests/test_foundation.py | New evidence coverage and updated schema inventory |
| requirements.txt | Adds the two pinned CPU inference dependencies; existing dev and training manifests inherit them |

## Remaining limitations and pending work

Single equipment family, small English corpus, short chunks, top-two sensor eligibility and small development evaluation set. Semantic similarity can miss relevant passages or admit weak matches. A third-ranked sensor may be excluded. Other hardware architectures require a compatible encoder export and a rebuilt index. Evidence creation requires a valid Phase 2 assessment; older custom assessments lacking deviation metadata require separate handling. This phase provides no free-text chat or generated recommendations. Gemini integration, recommendation generation, operational maintenance-action APIs and frontend development remain future work pending approval.
