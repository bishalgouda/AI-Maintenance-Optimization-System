# FD001 Maintenance — Phase 1

A local backend for recording historical turbofan sensor readings. This release provides persistence, authentication, validation and replay-safe APIs. Assessments, recommendations and maintenance actions have linked database tables ready for later phases. Phase 1 calculates no scores and sends no readings to external services.

## Windows setup

Install 64-bit Python 3.12 with the Windows Python launcher. From the folder containing the ZIP, run these PowerShell commands once:

~~~powershell
Expand-Archive .\AI_Maintenance_Phase1.zip -DestinationPath .
Set-Location .\maintenance-phase1
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts\init_env.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

Open http://127.0.0.1:8000/docs for interactive documentation. Leave the server running. Stop with Ctrl+C. For subsequent launches run only the final command from the project folder. For runtime-only installation use requirements.txt. There are no Gemini, OpenAI or dataset downloads in Phase 1.

## Configuration and persistence

init_env.py generates separate random signing and login secrets from .env.example and refuses to overwrite an existing .env. The default name is engineer. ENGINEER_USERNAME and ENGINEER_PASSWORD seed the account on first startup. Changing the password setting does not reset an existing account. Keep the .env file private and reuse it on restart. Changing JWT_SECRET invalidates existing tokens. Tokens expire after 30 minutes. DATABASE_PATH defaults to data/maintenance.sqlite3, relative to the project launch directory. Keep the database file for history. The application creates missing tables at startup. Schema changes to existing tables will need migrations in a later phase.

## API and sample requests

Open a second PowerShell window in maintenance-phase1. Use this complete sequence on a fresh database. The timestamps and readings are illustrative fixtures, not samples sourced from NASA.

~~~powershell
$base = 'http://127.0.0.1:8000/api'
Invoke-RestMethod "$base/health"

$config = Get-Content .env -Raw | ConvertFrom-StringData
$login = @{ username = $config.ENGINEER_USERNAME; password = $config.ENGINEER_PASSWORD } | ConvertTo-Json
$token = Invoke-RestMethod "$base/auth/login" -Method Post -ContentType 'application/json' -Body $login
$auth = @{ Authorization = "Bearer $($token.access_token)" }

$machine = Invoke-RestMethod "$base/machines" -Method Post -Headers $auth -ContentType 'application/json' -Body '{"code":"M001","name":"Demo engine","family":"FD001"}'
Invoke-RestMethod "$base/machines" -Headers $auth
Invoke-RestMethod "$base/machines/$($machine.id)" -Headers $auth

$path = "$base/machines/$($machine.id)/readings"
$reading = '{"cycle":1,"observed_at":"2026-12-04T10:00:00Z","sensors":{"sensor_2":642.1,"sensor_3":1590,"sensor_4":1400,"sensor_7":553,"sensor_11":47,"sensor_15":8.4}}'
Invoke-RestMethod $path -Method Post -Headers $auth -ContentType 'application/json' -Body $reading
Invoke-RestMethod $path -Method Post -Headers $auth -ContentType 'application/json' -Body $reading
Invoke-RestMethod ("{0}?after_cycle=0&limit=50" -f $path) -Headers $auth
~~~

| Method and path | Success |
|---|---|
| GET /api/health | 200, database responds to SELECT 1 |
| POST /api/auth/login | 200, bearer access token |
| POST /api/machines | 201, machine including generated ID |
| GET /api/machines | 200, registered machines |
| GET /api/machines/{id} | 200, one machine |
| POST /api/machines/{id}/readings | 201 new, 200 identical replay with original ID |
| GET /api/machines/{id}/readings | 200, ascending cycle history; after_cycle is exclusive, limit defaults to 100 and is capped at 500 |

Machine and reading endpoints require the engineer token. Missing or invalid credentials return 401; an unknown machine returns 404. Duplicate machine codes and conflicting payloads for the same machine/cycle return 409. Invalid request bodies return 422. Database operational failures return 503. On a second run retrieve M001 instead of registering its code again.

## Data contract for future phases

Each machine represents one FD001 engine trajectory. Six raw FD001 columns are required in dataset-native units: sensor_2, sensor_3, sensor_4, sensor_7, sensor_11 and sensor_15. These are the LPC outlet temperature, HPC outlet temperature, LPT outlet temperature, HPC outlet total pressure, HPC outlet static pressure and bypass ratio respectively. Use the same subset and order for later training and inference. Supply finite JSON numbers and a positive integer cycle. Historical FD001 rows have cycle numbers; the replay producer must assign a stable timezone-aware timestamp on first import and reuse it on retry. Ingestion normalizes timestamps to UTC. Numeric validation does not imply physical validation or calibration. Multiple machines can be registered, but each demo replay should stay within one engine's history.

Users are linked to maintenance records as technicians. Machines own readings through a foreign key. Each reading can receive one assessment, which can have recommendations; each maintenance record references a recommendation. SQLite enforces these foreign keys and uniqueness of machine/cycle pairs. Later stages can join a maintenance action back to its original reading. The three downstream tables are schema only.

## Files

| File | Purpose |
|---|---|
| app/__init__.py | Application package marker |
| app/main.py | FastAPI application factory, lifespan, database readiness route and error responses |
| app/config.py | Read and validate local settings |
| app/database.py | SQLite engine, foreign-key enforcement and per-request sessions |
| app/models.py | Six SQLAlchemy models and their links |
| app/schemas.py | Pydantic request, sensor and response contracts |
| app/auth.py | Idempotent engineer seed, Argon2id password verification, JWT issuance and access checks |
| app/machines.py | Machine APIs, transactional reading ingestion and paginated cycle history |
| scripts/init_env.py | Generate local configuration once |
| tests/test_foundation.py | API, authentication, database, concurrent replay and restart checks |
| requirements.txt / requirements-dev.txt | Runtime dependencies and test additions |
| .env.example / .gitignore | Configuration template and exclusions for secrets, runtime DB and caches |

## Limits and attribution

Designed for a local, single-process demonstration. Rate limiting, account management, schema migrations and remote deployment hardening are outside this phase. No real FD001 files, trained artifacts, ML, RAG, LLM or frontend are included. API docs are supplied by FastAPI.

The [Industrial Maintenance and Process Optimization System](https://github.com/Pawan-Chouksey/Industrial-Maintenance-and-Process-Optimization-System) by Pawan-Chouksey and contributors was consulted during requirements analysis. This project independently implements the approved workflow. No reference repository code, documents, assets, datasets or trained models were copied.
