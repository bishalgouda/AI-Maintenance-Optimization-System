# Phase 6 completion

Final release of the AI Maintenance & Optimization System for historical NASA FD001 simulation. Run one FastAPI worker on loopback. This release preserves the Phase 5 data model, APIs, dashboard design, trained artifacts, knowledge documents and replay. It adds a regression test, release documentation and a small privacy improvement in the maintenance form.

## Executed validation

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

## Engineering and security review

Reviewed application startup, static asset boundaries, inference and retrieval, JWT validation, database constraints, generation and fallback, review transitions, frontend rendering and action retry handling. The maintenance form previously retained the full action draft in session storage for retries. It now stores the request UUID and a SHA-256 fingerprint of the payload. A matching pending Phase 5 draft can still reuse its UUID. The browser’s lost-response test verified exactly one saved action across two submissions.

Passwords are verified against Argon2 hashes. API authorization checks the signed HS256 token, issuer, expiration, subject and persisted engineer role. Only frontend assets are mounted. Sensitive inputs are excluded from validation errors. SQLite foreign keys, unique constraints and transactional writes support the decision chain. Server-side generation validates citations and sensor IDs before report assembly. Existing installation requirements are sufficient. Browser automation and training tools remain optional for runtime.

## Release boundaries

No database migration is required from Phase 5. All release tests used isolated data. No user database, real credentials, raw training archive, installed environment or cache is distributed. Four screenshots in screenshots/ show temporary demonstration records. Protected reports inherit the original generation mode; an existing fallback does not become a live Gemini result on restart.

The checks cover this single-worker local demonstration. They do not establish production security, multi-user isolation between engineers, provider availability, aeronautical validation, performance under load or compatibility across all browsers. A single engineer role can review all registered demonstration machines. Session-scoped JWTs depend on same-origin script integrity. Final Gemini availability and Windows execution depend on the local installation. See README.md for startup and troubleshooting, TECHNICAL_DOCUMENTATION.md for the evaluated methods, DEMO_GUIDE.md for the walkthrough, and docs/diagrams/ for six editable and rendered figures.
