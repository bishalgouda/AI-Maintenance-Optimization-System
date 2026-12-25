## Live Deployment

- [Live Application](https://ai-maintenance-optimization-system.onrender.com)
- Backend and frontend hosting: Render
- Cloud database: Neon PostgreSQL with pgvector
- AI integration: Google Gemini
- Deployment: Docker
- CI/CD validation: GitHub Actions

The application demonstrates predictive maintenance
using historical NASA C-MAPSS FD001 sensor data.
It is an educational simulation and is not intended
for autonomous industrial maintenance decisions.

# AI Maintenance & Optimization System

**Hosted deployment** — Follow the [Phase 12 Windows, Render and Neon guide](Phase_12_Completion.md) for a fresh hosted database and deployment checks. The local setup below remains separate.

Explore 200 historical cycles from NASA FD001 engine 100. Select a cycle to inspect measured deviations, compare model outputs, retrieve sources and record a human decision. The system simulates a maintenance workflow for education. It has no physical sensor connection or control authority.

**Upgrading an existing clone?** Follow the [Phase 11 PowerShell guide](Phase_11_Completion.md) before changing anything. It covers backups, three ordered patches, dedicated test databases, account recovery, deployment, rollback and troubleshooting. Keep the existing .env, virtual environment and Compose project. Sign in again after upgrading.

![Dashboard overview](screenshots/overview.png)

## New Windows installation

Use Python 3.12.10 x64 on an AVX2 CPU. Extract maintenance/ and open that directory in PowerShell. Run these commands only for a new installation.

~~~powershell
py -3.12 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements-dev.txt
& $python -m scripts.init_env
& $python -m pytest -q
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
~~~

The initializer creates a private .env with unique credentials and SQLite defaults. Open it privately to find ENGINEER_USERNAME and ENGINEER_PASSWORD. Optional GEMINI_API_KEY and GEMINI_MODEL are server settings. Leave the key blank for evidence-only operation. Restart after edits. In another terminal at the same root load historical data.

~~~powershell
.\.venv\Scripts\python.exe -m scripts.replay
Invoke-RestMethod http://127.0.0.1:8000/api/ready
Start-Process http://127.0.0.1:8000/
~~~

[Dashboard](http://127.0.0.1:8000/) · [API documentation](http://127.0.0.1:8000/docs) · [Demonstration](DEMO_GUIDE.md)

## PostgreSQL and pgvector

For the full Docker Desktop stack set POSTGRES_PASSWORD privately before startup. Only initialize an empty volume with new credentials. Stop any host app occupying port 8000. Compose runs its own PostgreSQL database independently of local SQLite. It does not copy records between them. See [verified transfer instructions](Phase_9_Completion.md) for an optional migration to an empty database.

~~~powershell
docker compose config --quiet
docker compose up -d --build --wait --wait-timeout 240
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/api/health/storage
docker compose exec -T app python -m scripts.replay
~~~

Keep ports on loopback. Use docker compose stop to preserve the volume. For native Python with PostgreSQL install requirements-postgres.txt in addition to the native setup and set DATABASE_BACKEND=postgresql. Use a dedicated maintenance_test database for integration testing. See the [release guide](Phase_11_Completion.md) for exact commands.

## Architecture and workflow

![Application components](docs/diagrams/01-system.svg)

1. FastAPI serves a same-origin Chart.js dashboard. JWT sessions use current database permissions. Operators inspect history, engineers handle cases and administrators manage access, equipment and document revisions.
2. SQLAlchemy links readings to versioned Isolation Forest and Logistic Regression assessments. Compare the heuristic health index with the raw risk trend. A high risk score is uncalibrated. A deviation cannot establish a specific fault.
3. MiniLM retrieves relevant passages using local NumPy or pgvector. Historical snapshots retain their citations. Gemini can select from curated matches. Uploaded passages remain local. A labeled evidence-only report remains available without a provider.
4. An engineer reviews the saved report and can record an educational action after approval. Administrative changes have a separate audit history. Use the response request ID to find timing and outcome events.

![Historical predictive analytics](screenshots/analytics.png)
![Assessment assistant](screenshots/assistant.png)

[Mobile light theme](screenshots/mobile-light.png) · [Technical documentation, data licences, model metrics and all API routes](TECHNICAL_DOCUMENTATION.md) · [Evaluation plot](results/held_out.png)

## Validation and scope

The combined suite passed 61 tests. Chromium exercised the dashboard and management views. Independent Linux container checks passed. Docker Compose startup and GitHub-hosted CI await verification. See the release guide for security limits and an unresolved optional plotting dependency advisory. Use this build locally. The existing models and UI are unchanged.

NASA Ames provided C-MAPSS under CC BY 4.0. The replay is an adapted subset. See encoder/ for MiniLM licensing and frontend/vendor/ for Chart.js MIT terms. The [reference project](https://github.com/Pawan-Chouksey/Industrial-Maintenance-and-Process-Optimization-System) informed requirements. This implementation and its educational knowledge documents were developed independently.
