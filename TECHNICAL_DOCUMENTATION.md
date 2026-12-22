# Technical project documentation

## Abstract

This application turns a historical six-channel engine reading into a persistent, reviewable maintenance case. A healthy-proxy anomaly detector and a supervised 30-cycle risk classifier describe different aspects of the reading. Local semantic retrieval supplies educational context, and optional constrained Gemini selection produces a cited report for human review. The demonstration ends with an attributable inspection record. Every displayed cycle comes from stored history.

## Introduction and problem statement

A sensor alert alone leaves an engineer with three questions: which measurements departed from baseline, what evidence applies to this equipment, and what happened after review? The project joins those steps using persisted identities so that replay, browser refresh and process restart preserve the underlying case.

## Objectives and proposed solution

Ingest six native-unit channels, separate anomaly from failure risk, identify reading-specific deviations, retrieve applicable educational references and record a reproducible engineer decision. A FastAPI server hosts a same-origin dashboard and local SQL database. A historical importer uses the same authenticated reading and assessment APIs as a client. Server-side model inference and evidence retrieval run on CPU. Generation is initiated by an engineer for a specific evidence snapshot.

## Architecture figures

- [System diagram](docs/diagrams/01-system.svg) · [Mermaid source](docs/diagrams/01-system.mmd)
- [Workflow diagram](docs/diagrams/02-workflow.svg) · [Mermaid source](docs/diagrams/02-workflow.mmd)
- [Ml diagram](docs/diagrams/03-ml.svg) · [Mermaid source](docs/diagrams/03-ml.mmd)
- [Evidence diagram](docs/diagrams/04-evidence.svg) · [Mermaid source](docs/diagrams/04-evidence.mmd)
- [Database diagram](docs/diagrams/05-database.svg) · [Mermaid source](docs/diagrams/05-database.mmd)
- [Review diagram](docs/diagrams/06-review.svg) · [Mermaid source](docs/diagrams/06-review.mmd)

## Technology stack

Python 3.12, FastAPI, Uvicorn, SQLAlchemy, SQLite, Pydantic, PyJWT and Argon2 serve the API. NumPy, pandas, scikit-learn, Joblib and Matplotlib implement training and reporting. The local Sentence Transformers encoder runs in ONNX Runtime with the bundled tokenizer. Google Gen AI serves optional generation. HTML, CSS, JavaScript and Chart.js implement the dashboard. Pytest, HTTPX and Playwright exercise backend and browser behavior. Exact package pins are in the four requirements manifests.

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

JWT is held in memory and sessionStorage for this browser tab. Logout clears it. A backend 401 returns the user to sign-in. Only the theme is written to localStorage. A pending action’s UUID and SHA-256 payload fingerprint are kept in sessionStorage for retry after an uncertain network response. Backend secrets, keys and signing settings are never served by the static mount. The login form sends credentials to the existing backend over the same origin. Only frontend/ is mounted, not the project root. A normal browser user can inspect their own JWT and authorized responses. Use the loopback address for this local demonstration.


## Database architecture

Machines own ordered readings. Each reading can have one assessment. Assessments can yield multiple evidence snapshots; each processed snapshot is uniquely associated with a recommendation through its review row. The recommendation also references its assessment. The review carries final status, comment, reviewer identity and time. Each maintenance record references the approved recommendation and authenticated technician. Its UUID receipt protects retries. See the [entity diagram](docs/diagrams/05-database.svg) and ORM declarations in app/models.py for exact relationships.

## API inventory

| Method | Route | Operation |
|---|---|---|
| POST | /api/auth/login | Login |
| GET | /api/machines | Machines |
| POST | /api/machines | Register |
| GET | /api/machines/{machine_id} | Get Machine |
| POST | /api/machines/{machine_id}/readings | Ingest |
| GET | /api/machines/{machine_id}/readings | History |
| POST | /api/readings/{reading_id}/assessment | Generate |
| GET | /api/readings/{reading_id}/assessment | Get Assessment |
| GET | /api/machines/{machine_id}/assessments | History |
| POST | /api/assessments/{assessment_id}/evidence | Retrieve |
| GET | /api/assessments/{assessment_id}/evidence | History |
| POST | /api/assessments/{aid}/evidence/{sid}/recommendation | Create |
| GET | /api/recommendations/{rid} | Retrieve |
| GET | /api/machines/{mid}/recommendations | Recommendations |
| PUT | /api/recommendations/{rid}/review | Review Case |
| PUT | /api/recommendations/{rid}/actions/{request_id} | Record Action |
| GET | /api/machines/{mid}/maintenance | Maintenance |
| GET | /api/health | Health |

Login and health are public. Data operations require an engineer bearer token. The root dashboard serves the login interface before authentication. The interactive schema and request bodies are available at /docs. The database is opened relative to the application working directory unless an absolute DATABASE_PATH is configured.

## Independent project contributions

1. Persistent maintenance decisions. Separate records capture a snapshot-specific report, its final review and any educational action.
2. Reading-specific explanation. Ranked signed deviations compare the selected reading with an early-life baseline in both native and standardized units.
3. Equipment-specific retrieval. Family and applicability checks restrict candidates before cosine ranking; low-relevance results can abstain.
4. Traceability. Persisted identifiers connect a maintenance action to the engineer, report, evidence version, assessment, reading and machine.
5. Interactive simulation. Engineers can pause a recorded engine trajectory, inspect the actual scores, request evidence and review the case within one interface.

These are contributions of this implementation. The evaluation does not establish research priority or global novelty.

## Testing and actual results



| Check | Observed result |
|---|---|
| Pytest on Linux x64, Python 3.12.16 | All 39 previous tests and one new process-restart test passed, 40 total in 24.43 seconds. Two dependency deprecation warnings concerned AnyIO’s pytest plugin and Starlette TestClient. |
| Full process shutdown and restart | Two separate Uvicorn PIDs used one temporary SQLite file. API results compared equal across shutdown for machines, 200 readings, 200 assessments, two evidence snapshots and reports, approved and rejected review details, and one inspection action. A rejected report refused an action. |
| Retry after restart | Replaying the engine created zero additional readings or assessments. Reissuing the approved action UUID returned the existing action. Requesting the same snapshot report returned the existing recommendation. |
| Gemini integration | Real backend validation and storage were exercised with a mocked SDK response and a simulated network failure. The no-key browser run used the real evidence-only route. Live Gemini success on Windows is user-reported from the prior installation. No live provider call was made during this release validation. |
| Browser | Chromium exercised authentication, empty fleet, registration, six sensors, chart data, playback, actual engine 100 evidence, fallback generation, approval, lost-response retry, single saved action, history links, desktop/mobile layout, theme persistence, expiry and sign-out. No unexpected console errors. Two 401s and two 503s were expected negative cases. |
| ML reproducibility | Retrained in a separate temporary project using the checksum-verified original FD001 training file. The generated evaluation JSON matched the packaged result byte for byte. |
| Retrieval reproducibility | Ran the evaluation against the packaged encoder and index in a separate directory. The generated retrieval evaluation JSON matched the packaged result byte for byte. |
| Local installation | The user previously verified all ten dashboard checks on Windows 3.12.10. The final overlay and final process-restart test were independently exercised on Linux only. |


## Practical applications, limitations and future scope

The application supports classroom demonstrations, interpretable model exercises and rehearsal of traceable maintenance decisions. It uses simulated historical monitoring. There is no physical sensor connection, live IoT stream, validated probability of failure, remaining-life prediction, calibrated aircraft limit or authorization to service equipment. The adjacent cycles within an engine are correlated. Held-out cycle metrics cannot establish performance on a fleet in service. A small authored retrieval set cannot measure general diagnostic quality.

Future evaluation could test additional operating conditions and independent retrieval judgments, evaluate probability calibration, add field-specific engineering review and benchmark concurrent operation. Physical telemetry would require a separately validated ingestion, timing and units contract. Production deployment would also require authorization design, secret rotation, transport protection and operational monitoring.

## Conclusion

Engine 100 demonstrates a repeatable path from measured simulated sensor values to a saved inspection record. Held-out testing quantifies the risk classifier, explicit abstention bounds the retrieval workflow, and the independent restart test verifies that the resulting history remains accessible after process replacement.

## References and attribution

- NASA Ames PCoE turbofan simulation, original dataset and CC BY 4.0 adaptation details appear in the dataset section. [NASA dataset record](https://zenodo.org/records/15346912)
- Sentence Transformers all-MiniLM-L6-v2 and its quantized ONNX export. Bundled upstream license, immutable revision and checksums are in encoder/. [Model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
- Google Gen AI SDK and structured output documentation. [Structured output](https://ai.google.dev/gemini-api/docs/structured-output)
- Chart.js 4.4.9 is distributed under MIT; the original license accompanies the local asset in frontend/vendor/. [Chart.js](https://www.chartjs.org/)
- SQLAlchemy, FastAPI, scikit-learn and other installed libraries retain their upstream licenses. Exact direct versions are in requirements*.txt; installed package metadata carries distribution notices. [FastAPI security](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/) · [scikit-learn documentation](https://scikit-learn.org/stable/)
- The seniors’ repository informed requirements. This independent application uses original project code and educational documents. [Reference repository](https://github.com/Pawan-Chouksey/Industrial-Maintenance-and-Process-Optimization-System)
