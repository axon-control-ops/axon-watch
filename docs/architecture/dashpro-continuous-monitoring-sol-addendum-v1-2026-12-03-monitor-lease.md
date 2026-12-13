# Sol Architecture Addendum 1: workspace-scoped monitor lease table

- Status: Draft
- Owner: `tenant_architect` (Tier 1 Sol role; drafted in-session because the Sol agent was unavailable in this provider session, per the prior handoff note)
- Accepted by: Pending
- Addendum version: `v1-addendum-2026-12-03`
- Amends: `docs/architecture/dashpro-continuous-monitoring-sol-spec-v1-2026-12-02.md` (`Accepted`, content hash `11652e6a...` at acceptance), section 3.1 `watch_monitor_state` and section 5.1 poll scheduler lifecycle.
- Verified Axon Watch baseline: branch `dev`, commit `5e36ac4e860f4ea07f2cc7b0d60dcedec80961d1` (unchanged by this draft)
- Tier trigger: additive database model plus a concurrency-control state transition (monitor claim/lease), both explicitly Tier-1-routed under `AGENTS.md`'s tier router.

No application code, SQL migration, or configuration is authorized by this draft. It only amends the accepted data model. Implementation stays blocked until the operator accepts this addendum.

## 1. Problem

The accepted spec's `watch_monitor_state` (section 3.1) carries both the poll lease fields (`lease_owner`, `lease_fence`, `lease_expires_at`) and the observation fields (`current_status`, `last_observed_at`, `last_status_change_at`, `next_due_at`, …) on one row keyed by `(workspace_id, monitor_id)`.

The migration actually written for this table (`services/axon-watch/app/persistence/migrations.py`, version 2) declares `current_status`, `last_observed_at`, `last_status_change_at`, and `next_due_at` as `NOT NULL`. That is a faithful reading of section 5.1's `due -> leased(fence) -> running -> observed -> scheduled` lifecycle, which assumes a monitor already has an observed state before it can be due.

It breaks on the real first poll of any monitor: before the first observation exists, there is nothing to put in those `NOT NULL` observation columns, so a monitor cannot be leased for its first probe without inventing placeholder status/timestamp values. Inventing them (e.g. a synthetic `current_status='unavailable'` row before any probe ran) would assert monitor health state that was never observed, which section 3.1's evidence rules and the repository's own evidence-first posture do not allow. This is why Tier 2 implementation stopped rather than guessing a representation (confirmed in-session with an in-memory SQLite probe: a lease-only insert against the version-2 schema is rejected by the `NOT NULL` constraints).

This addendum resolves the gap by separating lease/claim ownership from observation state, so leasing a monitor never requires an observation to already exist.

## 2. Decision

Move lease/claim fields out of `watch_monitor_state` into a new, workspace-scoped `watch_monitor_leases` table. `watch_monitor_leases` rows are config-derived (one row per known `(workspace_id, monitor_id)`, seeded from monitor configuration, independent of whether that monitor has ever been observed). `watch_monitor_state` keeps only observation-derived fields and is written for the first time at the first completed observation, same as section 3.1 already implies for a row that reflects "current canonical status."

This is additive and reversible: it changes an unreleased, not-yet-written table definition (migration version 2 has not shipped to an implementation that writes it yet — the poller still writes the provisional `workspace_monitor_snapshots`/`monitor_snapshots` tables per the last handoff), so no backfill or data migration of real rows is required. Migration version 2's `watch_monitor_state` definition is revised in place to drop the three lease columns and their lease index before it is ever applied against a database that has rows in it; migration version 3 (new) adds `watch_monitor_leases`.

### 2.1 `watch_monitor_leases`

One row per known `(workspace_id, monitor_id)`, independent of observation history:

- `workspace_id`, `monitor_id`;
- `lease_owner` (nullable — the poller worker/process identity holding the claim; null when idle);
- `lease_fence` (`INTEGER NOT NULL DEFAULT 0` — monotonically incremented on every successful claim; the same fence value the claiming poller must present when writing the resulting snapshot/state/signal/outbox transaction, so a lease that expired and was reclaimed by another worker cannot have its stale result accepted);
- `lease_expires_at` (nullable — null when idle);
- `next_due_at` (`TEXT NOT NULL` — moves here from `watch_monitor_state` because due-scheduling must work before any observation exists; seeded to "due now" when the row is first created from configuration);
- `cadence_class` (`TEXT NOT NULL` — moves here from `watch_monitor_state` for the same reason: the scheduler needs cadence before an observation exists to compute backoff/jitter);
- `backoff_exponent` (`INTEGER NOT NULL DEFAULT 0`);
- `created_at`, `updated_at`.

Primary key: `(workspace_id, monitor_id)`. Due and lease indexes begin with `workspace_id` and `next_due_at` / `lease_expires_at`, matching the existing index convention in section 3.1.

A row is created idempotently (`INSERT ... ON CONFLICT DO NOTHING` keyed on the primary key) when a monitor first appears in configuration, with `lease_owner` null, `lease_fence` 0, `lease_expires_at` null, and `next_due_at` set to "due now." No `watch_monitor_state` row is required to exist at that point.

### 2.2 `watch_monitor_state` (revised)

Unchanged from section 3.1 except: remove `lease_owner`, `lease_fence`, `lease_expires_at`, `next_due_at`, `cadence_class`, and `backoff_exponent` (all five move to `watch_monitor_leases`, since they are either lease-only or schedule-only fields that must exist before any observation). `watch_monitor_state` continues to hold only fields that describe something actually observed: `config_revision`, `current_status`, `last_observed_at`, `last_success_at`, `last_unhealthy_at`, `last_unavailable_at`, `last_status_change_at`, `outage_generation`, `outage_started_at`, `consecutive_successes`, `consecutive_failures`, `last_error_class`, `last_evidence_digest`, `last_duration_ms`, `current_snapshot_id`, `created_at`, `updated_at`. All of these stay `NOT NULL` only where section 3.1 already required a value that exists by the time of first observation; the table's first row for a monitor is written at the end of the first completed poll, not before.

### 2.3 Revised poll scheduler lifecycle (section 5.1 amendment)

`due -> leased(fence)` is now a transition entirely within `watch_monitor_leases` and no longer depends on a `watch_monitor_state` row existing. The lifecycle becomes:

`(leases row exists, due) -> leased(fence) -> running -> observed -> scheduled`

- **Claim:** atomically, in one transaction: read the `watch_monitor_leases` row for `(workspace_id, monitor_id)` where `lease_expires_at IS NULL OR lease_expires_at < now`; if eligible, set `lease_owner`, increment `lease_fence`, set `lease_expires_at` to now plus the bounded claim timeout. The claiming worker records the fence value it was given.
- **Observed:** the snapshot/state/signal/outbox write transaction (already specified as one transaction in section 5.1) additionally re-checks that `watch_monitor_leases.lease_fence` for this monitor still equals the fence the worker claimed. If it does not (lease expired and was reclaimed by another worker), the write is discarded rather than applied, exactly as section 5.1's `lease_expired -> due` branch already implies — this addendum makes that check concrete by naming the fence comparison against the now-separate lease row.
- **Scheduled:** on completion, the same transaction clears `lease_owner`/`lease_expires_at` on the `watch_monitor_leases` row (fence is left incremented, not reset) and writes `next_due_at`/`cadence_class`/`backoff_exponent` there, computed from the cadence table in section 5.1 and the observation's status.
- **Startup reclaim:** "On startup, expired leases are reclaimed and due checks resume" (section 5.1, unchanged) now reads from `watch_monitor_leases` alone and no longer requires a join against `watch_monitor_state`, so a monitor that has never been observed is reclaimable and pollable on first boot.

Nothing else in section 5.1 (jitter, backoff cap, concurrency cap, per-monitor isolation, graceful shutdown releasing only owned leases) changes.

### 2.4 Downstream references

- Section 3.4 ("Poll leases, pruning jobs, outbox claims, task-source dedupe, Bridge claims, and retries: workspace scoped") is satisfied identically; `watch_monitor_leases` carries `workspace_id` as part of its primary key like every other table in section 3.
- Section 7's migration phase 1 ("add schema versioning, new workspace-scoped Watch tables... Add constraints/indexes before workers write") is satisfied by adding `watch_monitor_leases` as part of phase 1, not phase 2, since phase 2 ("poll due checks, persist state/snapshots/signals") is the first phase that actually needs a claimable monitor.
- Section 8 verification obligations (pre/post schema dumps, hashes) apply to this addendum's migration the same way they applied to migration version 2.

## 3. Alternatives considered and rejected

1. **Make the four observation `NOT NULL` columns nullable in `watch_monitor_state` and seed a row with nulls plus live lease fields at first-claim time.** Rejected: it keeps lease and observation concerns on one row, so every read of "current monitor status" must additionally check for an unobserved null state everywhere the DTO, history API, and console render `current_status`, multiplying null-handling across every consumer listed in section 6 instead of once, in the scheduler.
2. **Seed a synthetic first observation (e.g. `status='unavailable'`, `detail='not yet probed'`) so the `NOT NULL` columns are always satisfiable.** Rejected: it asserts an observation that never happened, which contradicts section 3.1's evidence rules and section 8's truthful-status requirements, and it would need its own dedupe/exclusion so it is never logged as history.
3. **Keep lease fields in `watch_monitor_state` and allow `INSERT` with `current_status` defaulted to a reserved `'unobserved'` value via a `DEFAULT`.** Rejected for the same evidence reason as (2) — `'unobserved'` is not in the canonical status vocabulary in section 3.1 and would have to be special-cased by every reader.

The decision in section 2 was chosen because it keeps "has this monitor ever produced evidence" and "is this monitor currently claimed for a poll attempt" as two independently true-or-false facts, matching how the rest of the spec already separates concerns (signals vs. snapshots, outbox vs. delivery attempts).

## 4. Exact Terra/Luna handoff delta

In addition to the exact handoff items already listed in the accepted spec's section 7:

1. Revise migration version 2 in `services/axon-watch/app/persistence/migrations.py` to drop `lease_owner`, `lease_fence`, `lease_expires_at`, `next_due_at`, `cadence_class`, `backoff_exponent`, and `idx_watch_monitor_state_lease` from `watch_monitor_state`'s `CREATE TABLE`/index statements — safe to edit in place since this migration has not been applied against any database containing real rows (confirmed: the poller does not yet write to this table).
2. Add migration version 3: `CREATE TABLE watch_monitor_leases` as specified in section 2.1 above, plus its due/lease indexes, plus the idempotent per-monitor seed step (run once at Watch lifespan startup, from the same monitor configuration source already used by `config/dashpro-monitor-slice.json`) so every configured monitor has a leases row before the scheduler's first due check.
3. Luna must not design the claim/fence SQL itself beyond the exact transaction shape in section 2.3; Terra authors the claim/observe/release transaction, Luna authors only the migration file and its tests once Terra's shape is accepted.
4. Tests required before Phase 2 resumes: claim-before-any-observation succeeds; stale-fence write is discarded; startup reclaim of an expired, never-observed lease succeeds; concurrent claim attempts on the same monitor never both succeed (fence uniqueness under contention).

## 5. Blocking decision

1. Operator acceptance of this addendum (`v1-addendum-2026-12-03`), specifically: moving `lease_owner`/`lease_fence`/`lease_expires_at`/`next_due_at`/`cadence_class`/`backoff_exponent` out of `watch_monitor_state` into a new `watch_monitor_leases` table, before Tier 2 (Terra) resumes Phase 2 implementation.
