# NOVEAM backend release-blocker remediation

All changes are uncommitted on `codex/noveam-release-blockers`, based on `6262efb`. Production `main`, destinations, credentials and data were not changed. No push, merge or deployment was performed.

## Backend changes

- `backend-python/main.py`: narrow enrollment/verified-onboarding dependencies, completed-onboarding checks on protected routes, optional professional identity registration fields, transactional persistence and self/session response retrieval.
- `backend-python/policy_safety.py`: only policy status and explicit acceptance permit enrollment sessions. Safety/moderation requests retain verified-MFA authentication.
- `backend-python/onboarding_backend.py`: additive accessibility settings columns and a mandatory review marker for completing an unfinished draft. Completed legacy rows and existing revision/content are preserved.
- New `backend-python/professional_identity.py`: active catalog/relationship validation and account-scoped storage/retrieval.
- New `backend-python/migrations/018_professional_identity.sql`: repeatable, additive catalog/identity tables. Existing catalogs and user/profile rows are not rewritten. No production sample data is seeded.
- New `backend-python/test_release_blockers.py`: actual FastAPI/PostgreSQL regressions with loopback/database-name guards, random schemas and synthetic accounts.

## Authorization boundary

Registration -> enrollment token -> current Rules/status and acceptance -> early onboarding draft -> MFA setup/verification -> verified token -> final wizard review/completion -> protected application access.

Enrollment is accepted only by the designated bootstrap dependencies. Protected application routes still require verified MFA, required policy acceptance and completed onboarding. Missing/expired tokens and attempts to skip review are rejected. Policy enforcement is not disabled in application code. Existing role/clinical permission checks remain.

## Migration and release order

Ship `professional_identity.py` and `migrations/018_professional_identity.sql` together with the changed backend files. Normal `initialize_database()` executes this additive migration inside the existing transaction/advisory lock. It also adds `user_settings.large_text` and `user_settings.reduced_motion` if absent. Existing values and progress are retained.

The migration creates catalogs only if missing. Newly created empty catalogs require authoritative application catalog data; the migration never inserts test selections. Identity values are returned in registration/session user responses and `/api/users/me`; omission remains compatible with old registration payloads.

Stage the backend/migrations before the matching frontend changes. Verify the existing published policy catalog and deployed database schema in staging before production approval. No production migration was run during this work.

## Executed verification

A temporary environment used pinned FastAPI 0.143.2, Starlette 1.8.0 and Pydantic 2.14.1, plus the repository requirements. A new PostgreSQL 16 container was bound only to 127.0.0.1:55439, with synthetic credentials and no existing volumes. Each test variant used its own schema. Production service variables were removed and application lifespan/external workers were not started.

- New backend suite: **28 passed, 0 failed**, policies both enabled and disabled.
- Included: two real loopback HTTP runs of the frontend transport and onboarding adapter through registration, Rules, MFA, completion, professional identity retrieval and logout.
- Frontend suite: **40 passed, 0 failed** (mocked DOM/SDK/worker tests and static validation).
- Python AST syntax: **20 files passed**.
- Historical backend suites: **1 passed, 31 setup errors**. A temporary export of unchanged backend main reproduced **1 passed, 31 errors**. These are pre-existing fixture/missing-file failures, not a green broader regression run.
- The old general fixture still configures SQLite instead of PostgreSQL. Policy/settings fixtures reference missing `016_policy_safety.sql`; settings also references missing `017_user_settings.sql`. The new release suite uses a test-only policy schema rather than inventing those production migration artifacts.
- One TestClient/httpx deprecation warning was emitted. No new test failures remained.
- Created schemas were removed and the disposable container was stopped/automatically removed. No production database or account was contacted.

Run from this repository:

```text
python -B -m pytest -p no:cacheprovider backend-python/test_release_blockers.py -q
```

Set `NOVEAM_TEST_DATABASE_URL` to a disposable loopback database named `noveam_release_test`. Set `NOVEAM_FRONTEND_FLOW_SCRIPT` to the absolute frontend `tests/local-backend-flow.cjs` path to include the HTTP flows (otherwise those two tests explicitly skip).

## Readiness

The four reported code blockers are addressed and covered by targeted tests. Production release sign-off remains pending recovery/repair of the broader historical tests, staged schema/catalog validation, browser/PWA/Firebase/provider checks, and the external Noviokro integration smoke test. The HTTP flow uses real networking and storage with a minimal DOM; it is not a browser/CORS/rendering or live Firebase test.

The full cross-repository report is `D:/Noveam-and-Noviokros/NOVEAM-frontend/RELEASE-BLOCKERS.md`. Commit and all publication actions require explicit approval.
