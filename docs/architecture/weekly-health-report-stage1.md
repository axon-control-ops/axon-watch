# Weekly health report, stage 1: collectors

Design: `docs/plans/2026-12-13-weekly-health-report-design.md` in the Axon Bridge repository (not committed there yet).

## Built in this change
- `services/axon-watch/app/reports/weekly_health.py`: pure functions. The caller passes the HTTP `get`, the tokens (already read from the vault) and the repository files, so the module has no network, vault or database code.
  - Sentry: unresolved issues for 7 days (org issues endpoint, follows the `Link` header, at most 5 pages), new this week, top 5 by events.
  - Supabase Management API: security and performance advisors (both experimental), Edge Function list and status, API key types (counted only), legacy-keys-enabled flag (a 404 reads as "unknown", never "off").
  - Old keys: a scan of file texts for legacy variable names and JWT-shaped strings, decoded only to read their `role`. Output is names, counts, roles and paths.
  - Traffic light: red (service_role key committed, advisor ERROR, throttled function), amber, green.
- `config/weekly-health.json`: the two apps, Supabase project refs, schedule. `sentry_org` and `sentry_project` for EduSite are `null` and must be filled in.
- `tests/test_weekly_health.py`: 15 tests on canned replies.

## Rules the code keeps
No key value is stored, logged or returned. The Supabase key list is only counted by type, `reveal` is never sent, and free text from Sentry is redacted and cut to 120 characters.

## Deliberately not here yet
- The Sunday trigger, the vault read, the repository clone/scan runner, the `weekly_reports` table and the `GET /internal/watch/reports/weekly/latest` route. They depend on files that are **uncommitted in the main Axon Watch working folder** (`app/persistence/migrations.py`, `app/monitors/snapshot_store.py`, changes to `watch_store_sqlite.py`) and are not on any branch, so they cannot be built on this branch.
- Failing-function counts (needs the Supabase logs endpoint; its SQL source name is unconfirmed).
- Sentry event counts versus last week (`stats_v2` needs project IDs; not yet confirmed).
- Bridge side (card on the Connections page).

## Process note (AGENTS.md tier router)
The table and route that come next are a schema change, which this repository routes to an architecture specification first. This change adds none; the next stage should attach that specification before it is built.
