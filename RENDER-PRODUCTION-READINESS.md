# NOVEAM Render remediation — 2026-12-30

Implemented locally on `fix/render-production-readiness`, created from the initially clean local `main` at `40fa9d8`. No commit, push, merge, remote-branch integration, Render configuration change, deployment or production database connection was performed. Production readiness is **not yet verified**.

## Root causes and evidence

| Observation | Repository finding | Change / outstanding evidence |
| --- | --- | --- |
| Firebase initialization failed | The startup initializer accepted only `FIREBASE_PROJECT_ID`, `FIREBASE_CLIENT_EMAIL`, `FIREBASE_PRIVATE_KEY`. It did not parse service-account JSON or explicit credential files. Every exception became the same `initialization_failed` label. Separate Firebase helper files instead attempted implicit Application Default Credentials. | Consolidated explicit credential loading, newline normalization, field/PEM validation and SDK certificate validation. Log labels identify configuration categories without printing values, paths or exception text. **The exact Render failure cannot be established without its credential configuration and sanitized runtime diagnostics.** JSON incompatibility is a verified code limitation, not a proven description of Render's current settings. |
| GET `/` returns 503 | The missing-frontend fallback explicitly raised 503. Default frontend directory is a sibling `frontend-web`, outside Render's `backend-python/` root. | API root supports GET/HEAD without frontend files. `NOVEAM_SERVE_FRONTEND=0` explicitly selects API-only hosting. Default behavior still mounts an existing local frontend directory. |
| HEAD `/` returns 405 | The missing-frontend fallback registered GET only. | API root explicitly registers GET and HEAD; local `StaticFiles` retains its own HEAD handling. HTTP execution remains blocked locally. |
| LiveKit unavailable | `main.py` optionally imports `livekit.api`, but requirements omitted `livekit-api`. Missing variables or a non-WebSocket URL also disable configuration. | Added `livekit-api>=1.0,<2`, consistent URL validation for status/token endpoints, and sanitized missing-SDK/configuration labels. Existing authenticated meeting/admission checks and ten-minute token grants are retained. Dependency resolution and a live media session remain unverified. |
| Health/readiness unclear | Existing `/api/health` and `/api/system/health` queried PostgreSQL; no separate `/health` or `/ready` existed. | Added distinct liveness/readiness endpoints, retaining existing API health contracts. Missing database configuration now produces 503 instead of an uncaught RuntimeError on legacy health routes. |
| Database/migrations unknown | Startup invokes `initialize_database()` before Firebase and serving requests. Nested `db()` helpers share one transaction via a ContextVar; initialization takes transaction advisory lock `726683216`. It executes migration 018 through `initialize_professional_identity()`. Push initialization has a separate transaction/lock. | Migration execution is automatic, not a Render pre-deploy command. No database was contacted here. Seeing Uvicorn bind a port alone does not establish the schema or provider status. |

Firebase Admin initialization creates a local SDK app/Firestore client; success does **not** prove that a key is unrevoked, IAM is correct, Firestore is reachable, or Google login works. The existing browser Firebase flows and the backend's PostgreSQL session/MFA flows remain separate. No new Firebase-token-to-backend-session bridge was introduced.

## Endpoint behavior implemented

| Endpoint | Purpose | Response |
| --- | --- | --- |
| GET/HEAD `/` | API identity when static serving is disabled or frontend directory is absent | 200, generic service/status; local frontend hosting remains available |
| GET/HEAD `/health` | Process liveness | 200, `{"status":"ok"}`; no dependency calls |
| GET/HEAD `/ready` | Startup completion, MFA configuration, PostgreSQL accessibility, optionally required Firebase initialization | 200 `ready` or 503 `unavailable`; no dependency names or configuration values |
| GET `/api/health`, `/api/system/health` | Existing client contracts | Existing payloads retained; database availability required |

New probes use `Cache-Control: no-store`. Only GET/HEAD `/health` and `/ready` bypass the application HTTPS requirement and per-client rate bucket, allowing platform-internal HTTP probes without grouping them with user traffic. Security response headers still apply. HTTPS enforcement, CORS, request limits, authentication rate limits and authorization remain in place for existing application routes. Other methods do not receive the probe exemption.

Readiness uses a read-only `SELECT 1 FROM users LIMIT 0`, a two-second connection timeout and a transaction-local 1.5-second statement timeout. Database probe results, including failures, are cached for five seconds per process. Startup and shutdown state gates readiness. Firebase readiness is local initialization status, not a live provider request. LiveKit/Supabase/SMTP availability is not tested by this endpoint.

## Render variables

Configure secrets only in Render's environment or secret files. Do not paste credentials into logs, reports, commands or Git.

| Names | Requirement / setting |
| --- | --- |
| `DATABASE_URL` | Required. Use the correct Neon branch/database and TLS-enabled connection string. Prefer Neon's supplied pooled endpoint for application traffic. The value is never logged by the new diagnostics. |
| `NOVEAM_MFA_KEY` | Required. Preserve the existing key; replacing it can make existing encrypted MFA secrets unreadable. No change was made to its validation or encryption. |
| `NOVEAM_SERVE_FRONTEND` | Set `0` on Render. Local default is `1`, mounting only if the directory exists. |
| `NOVEAM_FRONTEND_BASE_URL` | `https://noveam.in`; used by existing frontend links. |
| `NOVEAM_ENV` | `production`; controls main application's production behavior. |
| `NOVEAM_REQUIRE_HTTPS` | `1`; configure the trusted TLS termination boundary before rollout. |
| `FORWARDED_ALLOW_IPS` | Uvicorn's trusted proxy IP/network configuration, if needed by the deployment. Validate Render ingress behavior and client-IP handling in staging. |
| `NOVEAM_TRUST_PROXY_HTTPS` | Existing application fallback, default `0`. Preserve the reviewed deployment setting. Enable only when ingress is restricted to a trusted proxy that overwrites forwarded headers. |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | Recommended Firebase method: entire service-account JSON, without an extra shell-quoting layer. |
| `GOOGLE_APPLICATION_CREDENTIALS` | Alternative: absolute path to a Render secret file, e.g. `/etc/secrets/firebase-service-account.json`. File content must be service-account JSON. |
| `FIREBASE_PROJECT_ID`, `FIREBASE_CLIENT_EMAIL`, `FIREBASE_PRIVATE_KEY` | Legacy alternative when neither JSON nor explicit file is supplied. Private key accepts actual newlines or literal `\n`. All three must be supplied. |
| `NOVEAM_FIREBASE_REQUIRED` | Set `1` if Firebase initialization must gate this service's readiness, as recommended for this deployment's stated integration. Default `0` keeps standalone backend sessions usable without Firebase. This does not bypass MFA or authorize requests. |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Required for LiveKit SFU functionality; production URL should use `wss://`. Missing configuration does not stop unrelated APIs. |
| `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `SUPABASE_STORAGE_BUCKET` | Preserve existing storage settings; bucket defaults to `noveam-media`. |
| `NOVEAM_DB_CONNECT_TIMEOUT` | Optional positive seconds, default `10` for normal application connections. Readiness has its own short timeout. |
| `NOVEAM_FRONTEND_DIR` | Local static frontend path only; no need to supply on API-only Render. Legacy alias `NOVEAGAMHEAM_FRONTEND_DIR` remains supported. |
| `NOVEAM_LOG_LEVEL` | Usually `INFO`. Diagnostics contain code-owned labels, not credential or exception data. |

Credential selection order is JSON, explicit file, then legacy split variables; an invalid selected source fails instead of silently switching credentials. An already initialized default Firebase app is reused. There is no implicit gcloud/metadata-server credential discovery in these helpers; local SDK users should explicitly supply a credential file.

Preserve all existing `NOVEAM_POLICY_ENABLED`, `NOVEAM_ENVIRONMENT`, `NRS_A01_OBSERVE`, `NOVEAM_SAFETY_ENFORCE`, Turnstile (`NOVEAM_TURNSTILE_SITE_KEY`, `NOVEAM_TURNSTILE_SECRET_KEY`), SMTP (`NOVEAM_SMTP_*`), VAPID (`VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`), upload and rate-limit settings. `NOVEAM_ENVIRONMENT` is a separate policy staging setting; it is not an alias for `NOVEAM_ENV`.

Firebase labels include `not_configured`, `invalid_service_account_json`, `credential_file_unreadable`, `invalid_credential_type`, `missing_project_id`, `missing_client_email`, `missing_private_key`, `invalid_private_key_format`, `invalid_service_account_certificate`, `sdk_dependency_unavailable`, and `admin_or_firestore_initialization_failed`. Use the label to investigate inside Render without disclosing the credential. The last label deliberately does not reveal raw provider errors.

## PostgreSQL and migration requirements

`018_professional_identity.sql` was inspected and left unchanged. It creates professional category/subcategory, cinema industry and account identity tables if absent, including foreign keys and relationship-presence checks. It does not seed production catalogs or rewrite existing user/profile data. `CREATE TABLE IF NOT EXISTS` is repeatable for the expected schema; it does not reconcile arbitrary incompatible pre-existing tables. Application validation still checks active selections and category relationships.

Normal startup executes this migration, other existing schema helpers, account security and onboarding initialization before reporting startup completion. **Starting this application with a production DATABASE_URL can execute production DDL.** Production startup/deployment therefore requires explicit approval for the startup migrations as well as the code release. No migration command was executed here.

The repository contains only migration 018. Historical policy/settings suites and instructions reference missing `016_policy_safety.sql` and `017_user_settings.sql`. Recover authoritative artifacts and verify the deployed policy schema/approved immutable catalog in staging; do not disable production policy controls or publish the synthetic staging catalog to make startup pass. The guarded release suite creates a small test-only policy fixture and is not a substitute for those production artifacts.

There is no application-side connection pool: each outer transaction opens and closes a psycopg connection. Existing `prepare_threshold=None` is retained for pooled-endpoint compatibility. Nested operations retain one transaction. Neon's pooled endpoint supplies server-side pooling; connection establishment latency still needs staging measurement. No unmeasured throughput or latency improvement is claimed. Ordinary queries/migrations still use existing statement/lock timeout behavior; the new short query timeout applies only to readiness. Stage realistic migration duration and lock contention before approval.

## Executed verification

All results below are from this remediation session, not historical reports.

| Check | Status | Result / limitation |
| --- | --- | --- |
| `verification/render-config.py` | PASS | 6 offline unit tests: split credentials, JSON/file loading, newline normalization, precedence and sanitized errors. Synthetic PEM text; not SDK certificate validation. |
| `verification/render-readiness-isolated.py` | PASS | 7 tests executing source functions in isolation: readiness gates, timeout arguments/cache, failure responses and LiveKit URL handling. Stubbed responses/connections; not HTTP or PostgreSQL integration. |
| `verification/backend-isolated.py` | PASS | 6 source-level regressions including route ordering, CORS allowlist and request-body limits. |
| `verification/auth-flow.py` | PASS | 8 auth-function tests using synthetic transactions. No actual PostgreSQL or HTTP authentication. |
| `verification/api-contract-audit.py` | PASS | 28 literal frontend API paths checked against 222 backend route declarations. Dynamic/provider contracts still require integration tests. |
| `verification/routing-smoke.cjs` | PASS | Existing Rules/onboarding client routing smoke test. |
| Frontend `tests/remediation.test.cjs` | PASS | 46 tests, 0 failed; mocked browser/SDK/worker and static checks, including registration/login/MFA/onboarding routing and Firebase sync behavior. No production provider calls. |
| Python AST parse | PASS | 31 backend/verification Python files parsed at the time of verification. |
| `git diff --check` | PASS | No whitespace errors. |
| Dependency installation | BLOCKED | Isolated `.render-venv` was created. `pip install -r backend-python/requirements.txt pytest httpx` could not reach the package index: Windows socket access denied, WinError 10013. Required packages are absent. Dependency resolution/build, including LiveKit, is unverified. |
| FastAPI/SDK/readiness/CORS HTTP tests | BLOCKED | Added `test_render_readiness.py`; pytest invocation stopped with `No module named pytest` before collecting tests. No successful FastAPI import/startup or real Firebase SDK initialization is claimed. |
| Actual startup, PostgreSQL and migration 018 | BLOCKED | Added `test_render_database.py` using the existing guarded loopback/random-schema fixture. No disposable PostgreSQL server/DSN was available; no installed postgres/psql executable was found in inspected locations and Docker is unavailable. |
| Release blockers, auth, historical policy/settings/general suites | BLOCKED | Combined pytest invocation could not run. Existing general fixture still assumes SQLite; missing migration 016/017 references remain. Historical failures were not reproduced in this session. |
| `verification/security-smoke.py` | BLOCKED | Execution stopped at missing `cryptography`. |
| `verification/onboarding-postgres.py` | BLOCKED | Execution stopped at missing `fastapi`; no database connection attempted. |
| Live Firebase/Google auth, LiveKit media, Neon, Supabase, browser CORS, Noviokro/NDI-A01/UIUX integration | BLOCKED | Not exercised against staging or production. Their modules/workflows were not changed. |

The initial offline configuration run caught a trailing escaped-newline bug in the new parser; it was corrected and the six-test suite rerun successfully. No executed check has an unresolved assertion failure. Blocked tests are not passes or skips.

Once dependencies and a disposable local PostgreSQL database named **noveam_release_test** are available, run from the repository root:

```powershell
.render-venv/Scripts/python.exe -m pip install -r backend-python/requirements.txt pytest httpx
# Set NOVEAM_TEST_DATABASE_URL securely to the disposable loopback database.
# The release fixture rejects non-loopback hosts and other database names.
$env:NOVEAM_FRONTEND_FLOW_SCRIPT = 'D:/Noveam-and-Noviokros/NOVEAM-frontend/tests/local-backend-flow.cjs'
.render-venv/Scripts/python.exe -B -m pytest -p no:cacheprovider backend-python/test_render_readiness.py backend-python/test_render_database.py backend-python/test_release_blockers.py backend-python/test_auth_flows.py -q
```

Run the historical suites separately and resolve their fixtures/missing authoritative migrations before release. New HTTP tests isolate dependencies; the new database test runs the actual application lifespan and repeat migrations against the guarded test schema with external provider/worker calls disabled. Even when those pass, a live staging provider/browser check is still required.

## Files and Git diff

- `.gitignore`: excludes the local verification environment/results.
- `backend-python/main.py`: shared Firebase initialization, optional LiveKit diagnostics/validation, configurable connection timeout, startup state, liveness/readiness and independent API root.
- `backend-python/firebase_config.py`: explicit credential parser/validator and reusable SDK initialization.
- `backend-python/firebase.py`: compatible entry point without credential initialization on import.
- `backend-python/requirements.txt`: declares the missing LiveKit API SDK and an explicit WebSocket transport for Uvicorn's existing real-time routes. Plain `uvicorn` does not guarantee a WebSocket implementation; dependency resolution remains unverified here.
- `backend-python/test_render_readiness.py`: new isolated FastAPI/SDK regressions; not yet executed.
- `backend-python/test_render_database.py`: new guarded PostgreSQL lifespan/migration regression; not yet executed.
- `verification/render-config.py`, `verification/render-readiness-isolated.py`: executable offline checks.
- `RENDER-PRODUCTION-READINESS.md`: this report and deployment procedure.

Migration SQL, auth/MFA/onboarding implementation, CORS origins, meeting admission/grants, ranking code, UIUX Engine and Noviokro implementation were not modified. Working changes are uncommitted. `git diff --stat` shows tracked edits only; the five new files above remain untracked until explicitly staged. Inspect both `git diff` and `git status --short` when reviewing.

Final tracked diff: **5 files, 178 insertions, 58 deletions**, plus **5 new files** (two dependency-backed test modules, two offline verification scripts and this report). No credential or environment file is included.

## Deployment procedure — requires approval before production actions

1. Review this branch locally. Restore dependency installation and execute the blocked HTTP/SDK/database/release tests. Use synthetic accounts and an isolated loopback database. Repair historical test prerequisites without weakening controls.
2. Prepare a separate staging Render service and isolated Neon branch using approved staging Firebase, Supabase and LiveKit resources. Do not point startup at production Neon. Verify schema/catalog compatibility and migration 018 twice, preserving existing rows and onboarding progress.
3. Configure Render root `backend-python/`; build `pip install -r requirements.txt`; start `uvicorn main:app --host 0.0.0.0 --port $PORT`. Keep **one worker/instance** until the existing in-process WebSocket hub and rate limiting have a separately tested multi-instance design. The updated requirements explicitly include a Uvicorn WebSocket transport; verify installation and a real connection in staging.
4. Set the variables above through Render's secure environment/secret file settings. Preserve the existing MFA key. Set API-only hosting and required Firebase readiness explicitly. Validate proxy trust, actual HTTPS detection, client-IP rate limiting and CORS from both allowed Hostinger origins. Do not blindly use wildcard forwarded-header trust.
5. Set Render's HTTP health-check path to **`/ready`**. It gates database/schema startup and required configuration. Use `/health` for external process-liveness monitoring. Render expects a successful status within five seconds; verify the readiness path meets this on staging, including Neon wake-up and failure/recovery. LiveKit failure must not fail the probe.
6. Exercise registration, policy acceptance, MFA setup/challenge/recovery, login, onboarding draft/review/completion, session/logout, Google login through the existing browser flow, storage upload/read, authenticated LiveKit status/token/admission and a real media session. Test NDI-A01/UIUX/Noviokro flows against their staging counterparts. Confirm the Hostinger client sends main API calls to `https://noveam-backend.onrender.com`; retain the separate Insights destination. Existing frontend routing tests found no literal path mismatch, so no frontend origin rewrite was made here.
7. Resolve the exact Firebase runtime diagnostic and verify real staging Firestore access/IAM. Confirm all blocker rows above have evidence. Review migration locks/runtime and take an authorized production backup/restore point before production approval.
8. Obtain explicit approval for the reviewed commit, production startup migrations and release. Before any merge/push to production `main`, coordinate Render's **On Commit** auto-deploy setting so publication does not accidentally trigger an unapproved deployment. No push or change to that setting was made here.
9. Only after approval, commit/stage the intended files, publish/review the feature branch, merge through the approved workflow, apply the reviewed Render configuration and deploy once. Do not add secret files, environment files, virtualenvs, logs or test database data. Startup applies the approved additive schema work; do not also run guessed migration commands.
10. Verify deployment logs contain `application/startup_complete`, the expected sanitized Firebase outcome, and the intended LiveKit configuration outcome. Check HTTPS GET and HEAD `/`, `/health`, `/ready`, existing API health, browser CORS and approved synthetic smoke accounts. Watch database errors, latency and media connectivity. If needed, revert the code release through the approved deployment workflow; retain additive tables/data and the MFA key. Do not drop identity/catalog tables as an automatic rollback.

## References checked

- [Render health checks](https://render.com/docs/health-checks): HTTP status/deadline and readiness routing behavior.
- [Render FastAPI deployment](https://render.com/docs/deploy-fastapi): build/start commands and port binding.
- [Render environment variables and secret files](https://render.com/docs/configure-environment-variables): secure configuration and `/etc/secrets/` paths.
- [Neon connection pooling](https://neon.com/docs/connect/connection-pooling): pooled endpoints and transaction pooling limitations.
- [LiveKit Python API](https://docs.livekit.io/reference/python/livekit/api/): `livekit-api` installation and server API.
- [Uvicorn settings](https://uvicorn.dev/settings/): forwarded proxy header trust and WebSocket server settings.
