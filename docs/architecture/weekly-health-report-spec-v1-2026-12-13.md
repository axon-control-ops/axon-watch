# Architecture Specification: weekly health report (table, trigger, route)

- Status: **Proposed. Not accepted. Nothing in this specification is implemented.** Implementation is blocked until Sir King accepts it (AGENTS.md tier router: schema change plus a background state transition).
- Written by: Claude (Claude Desktop session), 2026-12-13, for Sir King. Not written by the `tenant_architect` tier; Sir King may want that tier to review it.
- Target: Axon Watch (FastAPI + SQLite data plane). Supabase and Sentry here are **external services being monitored**, not part of Watch's own data plane.
- Stage 1 (pure collectors, draft PR axon-watch#127) is already built and does not depend on this specification.
- Overall design (in the Axon Bridge repository): `docs/plans/2026-12-13-weekly-health-report-design.md`.
- Builds on: the accepted monitoring specification `dashpro-continuous-monitoring-sol-spec-v1-2026-12-02.md` and its lease addendum. Where this document says "migration N" it means the next free number after the lease table migration; today only migrations 1 and 2 exist, and the lease addendum's table (planned migration 3) is **not built yet**.

## 1. Evidence (read from code on 2026-12-13)
- Watch already has an append-only migration runner (`persistence/migrations.py`, table `schema_migrations`) and a 60-second background poller with jitter and back-off (`monitors/poller.py`).
- Watch's HTTP middleware requires `x-axon-internal-token` for any mutating request and for the "confidential GET" prefixes in `internal_auth.py`. A new GET route must be added to that list to be protected.
- Secrets are read from the vault by name; the vault must be unlocked (master password and TOTP, or auto-unlock).
- Watch has no weekly or calendar scheduler.

## 2. Data model (one additive table)
`weekly_health_reports`
- `report_id` INTEGER PRIMARY KEY AUTOINCREMENT
- `app_id` TEXT NOT NULL (`edusite` | `edudash`; from `config/weekly-health.json`, never from a request)
- `week_start` TEXT NOT NULL (ISO date of the Monday that starts the covered week, SAST)
- `generated_at` TEXT NOT NULL (UTC ISO)
- `status` TEXT NOT NULL (`complete` | `partial` | `vault_locked` | `failed`)
- `light` TEXT NOT NULL (`red` | `amber` | `green` | `unknown`)
- `report_json` TEXT NOT NULL (the sanitised report from stage 1; at most 64 KiB; contains no key values by construction)
- UNIQUE (`app_id`, `week_start`, `generated_at`) and an index on (`app_id`, `generated_at` DESC)
Retention: keep the latest 26 reports per app (half a year); older rows deleted in the same transaction as the insert.
Rollback: the table is additive and unreferenced by existing code; dropping it loses only history.

## 3. Identity and tenant boundary
- Single-operator system: the report covers fixed apps named in server-side config. No request-supplied app, tenant or workspace is trusted; the route takes no such parameter.
- `GET /internal/watch/reports/weekly/latest` returns the newest row per app. It is added to `_CONFIDENTIAL_GET_PREFIXES`, so it needs the internal token, and answers 503 when no token is configured (same rule as monitor history).
- `POST /internal/watch/reports/weekly/run` (mutating, token required) generates a report now. It takes no body.
- Tokens used to **read** Supabase and Sentry are separate read-only vault entries. The write-capable Supabase token needed to create keys or switch off legacy keys is never used by the report.

## 4. State transitions
- **Trigger:** one thread beside the poller sleeps until Sunday 08:00 Africa/Johannesburg. On start it runs immediately if the newest report for an app is older than 7 days (a missed week is not skipped).
- **Single runner:** a run first claims `(app_id, week_start)` inside one SQLite transaction (`INSERT` of a `status='running'` row guarded by the UNIQUE index); a second process or a double press finds the claim and exits. A `running` row older than 30 minutes is treated as dead and replaced. If the lease addendum's table is built first, the claim should reuse it instead; that choice belongs to the reviewer.
- **Vault locked:** write one `vault_locked` row with `light='unknown'` and no collector calls. Never block, never retry in a loop; the next scheduled run or a manual run tries again.
- **Per-section failure:** a Sentry or Supabase section that cannot be read is recorded as `unavailable`/`not_configured` inside `report_json`; the report is `partial`, never silently green.
- **No side effects:** no tasks, signals or deliveries are created from a report. Bridge reads it; nothing writes back to Supabase, Sentry or the repositories.

## 5. Data handling
- No key value is stored, logged or returned (stage 1 enforces this and tests it). Repository scanning reads file text in memory only and stores names, counts, roles and paths.
- The repository scan needs a read-only way to get file text from each repo's listed branches. Options for the reviewer: (a) the GitHub API with a read-only token held in the vault; (b) a shallow clone into a temp directory deleted after the run. Recommendation: (a), because it leaves no copy of the code on disk. Not decided here.

## 6. Failure and security review points
- A 30/min Supabase logs limit applies if failing-function counts are added later; the first version makes no logs calls.
- `GET /v1/projects/{ref}/api-keys` returns key values in its reply unless handled; the collector counts types only and never sends `reveal`.
- Supabase Edge Function secrets list returns values; it is **not** used.
- Docs checked: Supabase Management API reference and API keys guides; Sentry API reference (pages listed in the Bridge design document).

## 7. Out of scope here
The Bridge card, a phone view, moving the apps to the new Supabase keys, EduSite's Sentry project name (still a config value to fill in).

## 8. Acceptance
Accepted by: _pending_ · Date: _pending_ · Hash at acceptance: _pending_
