# Phase 8 — User and machine management

## Release baseline

Built against the published main branch of bishalgouda/AI-Maintenance-Optimization-System at commit `03c319151eb4eef897984a876a4c59b898d67031`. The GitHub commit is titled “Initial release: AI Maintenance system Phase 1-6 MVP”. Phase 7 completion is user-reported. Local-only or unpushed changes must be integrated on your branch. Phase 8 includes the earlier Phase 8A role patch. The full source lives under maintenance/ in the ZIP. Two ordered Git patches live under integration/.

## Access matrix

| Capability | Admin | Maintenance Engineer | Operator |
|---|---|---|---|
| Sign in and view own identity | Yes | Yes | Yes |
| Search machines, read sensor history, replay stored cycles and view assessments | Yes | Yes | Yes |
| Register machine, ingest readings and generate assessments | Yes | Yes | — |
| Retrieve evidence, generate reports, review and record maintenance | Yes | Yes | — |
| Edit machine metadata, deactivate or reactivate | Yes | — | — |
| Create users, list accounts, change roles, disable or restore access | Yes | — | — |

Existing engineer accounts retain registration and ingestion so the established replay CLI and dashboard keep working. Database role values are admin, engineer and operator. Identity and active status are loaded from the database on authenticated requests. Disabled accounts cannot log in. A change of role takes effect on the next API request. Sign in again to rebuild the navigation after a role change. An administrator cannot disable or demote their own account. Review attribution and historical user IDs survive deactivation.

## Machine lifecycle

The machine ID, equipment family and unique code remain stable across edits. Name, type, location, operational status and active registration are editable. Operational status can be unknown, operational, under_maintenance or offline. A deactivated machine remains searchable with its readings and maintenance history. It rejects new readings with HTTP 409. An exact retry of an already stored reading still returns 200. Reactivation permits ingestion again. Editable type is descriptive metadata. The model and evidence family remains FD001.

Startup adds missing columns inside a SQLite write transaction. Old machines receive type Turbofan, location Unspecified, operational status unknown and active registration. These defaults avoid inventing a physical location or asserting healthy operation. Existing users start active. The migration can run again safely. No data import, model training, package additions or private database are required for the upgrade.

## Dashboard

Sign in and check the username and role in the header. Open **Machines** to search across code, name, location and type, or combine exact filters with operational status and registration state. Admins can expand **Edit machine** to change fields. Admins and engineers can use **+ Register**. Open **Users** as an administrator to create an account or change another account's role and access. Operators see monitoring, analytics and the machine directory. Backend authorization applies independently of the visible controls.

## API examples

All data endpoints require the JWT from the existing login route. These examples assume the server is running and an admin is signed in. In PowerShell enter credentials interactively.

~~~powershell
$base = 'http://127.0.0.1:8000/api'
$credential = Get-Credential -Message 'Application admin login'
$login = @{username=$credential.UserName; password=$credential.GetNetworkCredential().Password} | ConvertTo-Json
$jwt = (Invoke-RestMethod "$base/auth/login" -Method Post -ContentType 'application/json' -Body $login).access_token
$headers = @{Authorization="Bearer $jwt"}
Invoke-RestMethod "$base/auth/me" -Headers $headers
Invoke-RestMethod "$base/auth/users" -Headers $headers
Invoke-RestMethod "$base/machines?q=NASA&active=true" -Headers $headers
~~~

| Method and route | Contract |
|---|---|
| GET /api/auth/me | Current id, username and role |
| GET /api/auth/users | Admin account list including active state |
| POST /api/auth/users | username, password (16–256 characters), role. Returns 201 or 409 on duplicate |
| PATCH /api/auth/users/{id} | role and/or active. Returns updated public account |
| POST /api/machines | Existing code and name plus optional machine_type, location, operational_status |
| GET /api/machines | Optional q, machine_type, location, operational_status and active. Results ordered by ID |
| GET /api/machines/{id} | Metadata including registration and operational status |
| PATCH /api/machines/{id} | Supply changed fields only, e.g. {"location":"Lab 2","operational_status":"under_maintenance"} or {"active":false} |

Invalid credentials return 401, insufficient role returns 403, unknown records return 404, conflicts return 409 and invalid payloads return 422. See the local /docs page for request schemas.

## Integrate with your existing GitHub checkout on Windows

Save the ZIP in Downloads. Stop Uvicorn before backing up the database or launching the upgraded server. From the repository root in VS Code PowerShell, inspect git status. Commit local source changes you intend to keep on the integration branch before applying patches. Keep .env, .venv and the database outside commits. Make a private backup of the configured DATABASE_PATH and any adjacent SQLite journal files while the application is stopped. Launch from the same directory as before.

~~~powershell
git status --short --branch
git fetch origin
git switch -c feature/phase-8-management
$stage = Join-Path $env:TEMP ("maintenance-p8-" + [guid]::NewGuid())
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\AI_Maintenance_Phase8.zip" -DestinationPath $stage
$patches = @(Get-ChildItem "$stage\integration\*.patch" | Sort-Object Name)
~~~

For a checkout without Phase 8A, apply both patches in sequence.

~~~powershell
git am --3way -- $patches[0].FullName $patches[1].FullName
~~~

If you already applied and committed the earlier **Phase_8A_User_Roles.patch**, apply only the second patch. If it is applied but uncommitted, commit your Phase 8A changes first.

~~~powershell
git am --3way -- $patches[1].FullName
~~~

Run only the appropriate patch command. If Git reports a conflict, inspect git status, resolve the listed files preserving your local work, then git add those files and git am --continue. git am --abort returns the branch to its pre-application state. Never unpack over the existing checkout. The ZIP’s maintenance folder is also a complete clean source snapshot.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed; review before continuing.' }
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

Keep this terminal open. In a second terminal in the project root, create a separate administrator once if needed. Enter a new username and password at the private prompts.

~~~powershell
.\.venv\Scripts\python.exe -m scripts.create_admin
~~~

Open http://127.0.0.1:8000/ and sign in as that admin. Check an existing engineer, register an operator, edit a test machine and verify history. The included browser tests use temporary databases. To run them locally:

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-browser.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m scripts.browser_management
.\.venv\Scripts\python.exe -m scripts.browser_check
~~~

After reviewing the feature branch, push it and open a pull request into your normal integration branch.

~~~powershell
git status --short --branch
git log -2 --oneline
git push -u origin feature/phase-8-management
~~~

## Validation

All 40 original automated tests remain unchanged. The Phase 8A permissions test and the new migration and lifecycle regression test bring the total to **42 passed** in 59.56 seconds on Linux x64, Python 3.12.16, with two dependency deprecation warnings. Coverage includes operator restrictions, account creation, duplicate names, access changes with existing tokens, self-lockout protection, legacy SQLite migration, combined and literal search, archived-machine ingestion and exact retries, retained history and process restart. Windows Python 3.12.10 execution and live Gemini calls require local verification. No provider, model, retrieval corpus, or new runtime dependency was introduced.

Both Playwright checks passed against a real FastAPI process in Chromium 131. The management walkthrough signed in as an admin, created an operator, registered a machine, edited its location, deactivated it, filtered the directory and verified the operator’s read-only view. The existing engineer walkthrough passed through replay, retrieval, fallback, review, maintenance, history and expiry. Its expected negative cases produced two 401 and two 503 console responses.
