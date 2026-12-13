# Sol Architecture Specification: DashPro continuous monitoring and bounded remediation

- Status: Accepted; Tier 2/3 implementation proceeding phase-by-phase per section 7's ordered migration list
- Owner: `tenant_architect` (Tier 1 Sol)
- Accepted by: Sir King (operator), via Axon Bridge, 2026-12-02: "Sol spec accepted; continue the DashPro monitoring phases." Spec content hash at acceptance: `11652e6ac7600c4ed19630f56b27bafb396589af21671c52b23601d4ecc3acf1` (sha256, recorded in `docs/ops/handoffs/_baseline-2026-12-02/baseline-hashes.sha256`).
- Specification version: `v1-draft-2026-12-02`
- Verified Axon Watch baseline: branch `dev`, commit `5e36ac4e860f4ea07f2cc7b0d60dcedec80961d1`
- Target workspace and stack: Axon Watch/Axon-X; FastAPI and Python services, Vue/TypeScript console, SQLite data planes, user-level systemd on the always-on host
- External monitored workspace: `workspace_dashpro`, bound by `config/workspace-project-bindings.json` to `/run/media/vaxon/axon-data/projectx/product/dashpro`
- Tier trigger: additive database models plus state transitions across background polling, retry, restart, service-to-service delivery, browser projections, and managed Bridge workers

## Evidence status and architecture gate

Freshly observed on 2026-12-02:

- Axon Watch has separate SQLite databases for the Watch service and Control Plane. It does not use Supabase Auth, Postgres, or RLS for its own data plane.
- `/internal/watch/monitors` emits the canonical monitor collection under `items`; the Control Plane baseline at the verified commit reads only `records` or `monitors` in `collect_watch_findings()`.
- Monitor probes are normally refreshed by request/cache activity. The verified commit has no durable per-monitor polling scheduler or monitor history table.
- Watch delivery attempts are invoked while building the inbox through `enrich_inbox_with_delivery()`. Successful `(signal_id, channel)` pairs are deduped, but there is no durable outbox lease, next-attempt time, dead-letter state, or restart-owned retry worker.
- The DashPro CI polling service and timer already exist as source files, while the verified-commit always-on installer does not install or enable them.
- Bridge is operator-only and workspace-scoped at its HTTP routes, and it rejects ChatGPT.com and incidental IDE presence. However, a bound managed slot can be considered assignable from global runtime/MCP evidence without a slot-specific registered connector heartbeat.
- General control-plane mutations derive `operator`, `desktop_session`, or compatibility identities server-side. Bridge correctly rejects anonymous and loopback-bypass identities. Watch internal middleware currently gates mutations and selected confidential reads, not all monitor/history/outbox reads.
- The worktree already contained unrelated files and concurrent, unaccepted edits when this specification was written, including provisional polling/history, DTO, installer, and probe changes. Those edits are not architecture acceptance evidence and must be reconciled against this specification without overwrite or reset.

The DashPro binding target was unavailable in this worker mount. Its `AGENTS.md`, `WARP.md`, engineering playbook, operator guidance, runtime branch/worktree state, and local profile could not be read here. Therefore this specification does not assert DashPro application identities, tenant tables, credentials, notification providers, queue schemas, backup tables, or synthetic-test accounts. New DashPro-specific probes remain `unavailable` or `misconfigured` until those facts are supplied from the target workspace.

No application code, SQL migration, generated type, configuration, service unit, or secret is authorized by this draft. Implementation is blocked until the operator accepts the specification and the handoff in section 7 is supplied verbatim.

## 1. Problem and boundaries

### User outcome

Operate the following architecture continuously and truthfully:

`Axon Watch sensors -> durable monitor state/signals/alert outbox -> Control Plane policy and task authority -> managed Bridge workers for bounded investigation and candidate patches`

Bridge is execution transport. It does not decide monitoring truth, incident state, task risk, approval, or tenant/workspace authority.

### In scope

1. Durable, restart-safe polling with per-monitor cadence, jitter, bounded backoff, failure isolation, snapshots, incident history, and one active poll lease per check.
2. A versioned `items` monitor DTO and an end-to-end failed-monitor-to-task-or-escalation path with durable dedupe.
3. Installation, verification, documentation, and removal of the DashPro CI polling fallback in the normal always-on workflow, while signed GitHub webhooks remain primary.
4. Read-only, timeout-bounded, redacted DashPro probes for Vercel/HTTP, Supabase, approved authenticated synthetics, notification delivery, backup/restore proof freshness, and queue/cron freshness.
5. A durable per-channel alert outbox, attempts/receipts, retry/dead-letter worker, adapter isolation, and side-effect-free inbox reads.
6. Structured autonomous-effect policy permitting investigation and disposable candidate-patch preparation only.
7. DashPro-scoped managed Codex/Claude Bridge slots with registered connector identity, fresh heartbeat, capability, workspace, task, claim, idempotency, retry, and real-receipt guards.

### Out of scope

- Changes to DashPro's application schema, Supabase RLS, Auth, roles, memberships, Edge Functions, production data, or generated database types.
- Writing or rotating credentials; provisioning QA users; granting provider scopes; changing billing; or selecting a production notification/backup/queue interface without target-workspace evidence.
- Automatic commit, push, merge, database migration application, production write, OTA, release, deployment, destructive action, permission change, external publication, or spend.
- Treating ChatGPT.com, an IDE window, a provider label, a transcript, a PID, a globally ready CLI, or a bound row without a connector heartbeat as a worker.
- Claiming that a timer is installed/active, a provider accepted a message, or a recipient acknowledged it without the corresponding live receipt.

### Architecture invariants

1. Every durable workspace-owned row has `workspace_id NOT NULL`; every read, write, join, cache key, queue key, retry key, event, log field, artifact path, task source, and Bridge claim includes the server-authoritative workspace scope.
2. `workspace_id` is not accepted as authority from request bodies. Routes resolve it against an authenticated principal and the server binding/allowlist; background work resolves it from stored configuration and persisted source rows.
3. Monitor truth is written before it is projected. A UI read, inbox read, or Bridge dispatch must never be required to discover, persist, deliver, or retry an incident.
4. `ok` means a check positively proved its success condition. Missing config, missing credentials, unavailable interfaces, timeout, or stale evidence can never become `ok`.
5. A durable signal and its outbox rows are created or updated transactionally with the monitor incident transition. A repeated observation reuses the same incident generation and dedupe key.
6. The Control Plane alone classifies a finding as `auto_investigate`, `candidate_patch`, or `approval_required` and owns task creation/lease. Watch and Bridge cannot widen that classification.
7. Managed Bridge eligibility requires a registered, non-revoked, workspace-bound connector with fresh heartbeat, provider/runtime proof, required capabilities, an idle slot, and an atomic claim. Presence is not eligibility.
8. A transport offer, subprocess start, HTTP 200, or generated text is not agent acknowledgement. Only a provider/connector receipt causally tied to the delivery and claim fence advances acknowledgement.
9. SQLite has no RLS. Workspace isolation is enforced through schema constraints where possible and mandatory server predicates/authorization for every path.
10. Concurrent dirty work is preserved. Implementers must not reset, clean, stash, delete, or overwrite it.

### Premise and stack mismatches

- The generic Sol template refers to Supabase RLS and `auth.uid()`. Axon Watch is a local FastAPI/SQLite control system. `auth.uid()` is not present and is never a workspace or tenant key here.
- This is logically multi-workspace rather than an established multi-user organization-tenancy model. `workspace_id` is the isolation boundary; the current human principal is a single authenticated local operator.
- DashPro may have its own organization/preschool tenancy, but that model was not available for inspection and is not imported into Watch. Any future probe that reads tenant-owned DashPro data requires a separate target-specific Sol specification.

## 2. Canonical identity and tenancy

| Concern | Canonical source | Key/values | Evidence and required rule |
| --- | --- | --- | --- |
| Authenticated human | Control Plane `resolve_mutating_identity()` | `operator`, `desktop_session` | Token/session is validated server-side. `anonymous` and `loopback` never authorize Bridge or approvals. |
| Watch service principal | Local supervised service plus internal token/mTLS context | `watch_service` | May poll configured checks and write Watch-owned snapshots, signals, outbox rows, attempts, and events only. |
| Control Plane service principal | Internal service token and optional mTLS | `control_plane_service` | May read scoped Watch operational DTOs and consume signals; it does not inherit operator mutation authority. |
| Bridge connector principal | Server-issued connector ID and hashed, revocable capability | `bridge_connector_id` | Must bind one provider, runtime instance, workspace, capabilities, expiry, and heartbeat. Never use a general operator token inside a worker. |
| Profile | None in the current Axon Watch identity model | Not applicable | Do not invent a profile table. |
| Tenant/isolation scope | Server workspace binding/catalog | `workspace_id`, principally `workspace_dashpro` for this slice | Request-supplied IDs are selectors only and must match the authenticated server grant/binding. |
| Membership lifecycle | No user membership table in Axon Watch | workspace binding enabled/disabled; connector registered/live/stale/revoked/expired | An enabled workspace binding is not a human membership. A connector lifecycle is not a DashPro membership. |
| Human roles | Current local capability set | `operator`, `desktop_session` | No request body may declare these roles. |
| Worker responsibility labels | Workspace agent configuration and leased task | `watcher`, `backend`, `integrations`, etc. | These route work; they do not authenticate a principal or grant effects. |
| Permission helpers | Bridge permission + structured execution policy | `require_bridge_permission`, `task_allows_autonomous_lease`, effective execution policy, shell/action gate | Add a single action-class evaluator used at task creation, dispatch, tool invocation, and UI projection. Text marker classification cannot be the sole safety boundary. |
| Trusted claims/context | Validated session/token; stored workspace binding; task/approval/connector rows; atomic claim fence | principal, workspace, source signal, task, effect class, approval fingerprint, connector | No tenant, role, task state, effect class, price, receipt, or capability supplied by a caller is authoritative. |

This is not a documented one-user-per-tenant model. It is a single-operator, multi-workspace local control plane. `workspace_id` must never equal or be derived from a user identity.

Remote or multi-operator deployment is blocked until Axon has distinct human identities, per-workspace grants, revocation, audit attribution, and step-up rules. The current `operator`/`desktop_session` identity is sufficient only for the explicitly local deployment already enforced by Bridge.

## 3. Data model and isolation invariants

### 3.1 Watch-service SQLite

Use a versioned, transactional migration runner and schema-version table. Do not rely on unordered `CREATE TABLE IF NOT EXISTS` calls as the only migration record. All new workspace-owned tables use explicit `workspace_id`; all timestamps are UTC ISO-8601 text or a single repository-standard representation.

#### `watch_monitor_state`

One current row per `(workspace_id, monitor_id)`:

- monitor/config revision and cadence class;
- current canonical status;
- last observed, success, unhealthy, unavailable, and status-change timestamps;
- outage generation and `outage_started_at`;
- consecutive success/failure counters;
- last redacted error class and evidence digest;
- next due time, backoff exponent, last duration;
- lease owner, lease fence, lease expiry;
- created/updated timestamps.

Primary/unique key: `(workspace_id, monitor_id)`. Due and lease indexes begin with `workspace_id` and `next_due_at`/`lease_expires_at`.

#### `watch_monitor_snapshots`

Append-only observations:

- server-assigned snapshot ID;
- `workspace_id`, monitor ID, poll-run ID, outage generation, config revision;
- canonical status, observed time, duration, redacted detail, bounded redacted evidence JSON, error class;
- success-condition version and source-evidence timestamp where the upstream provides one.

Indexes: `(workspace_id, monitor_id, observed_at DESC)` and `(workspace_id, status, observed_at DESC)`. A foreign-key or transaction validation binds each snapshot to its same-workspace monitor state.

Canonical status vocabulary:

- `ok`: success condition positively proved;
- `warning`: reachable/complete evidence shows degradation below critical threshold;
- `critical`: reachable/complete evidence proves outage or severe failure;
- `unavailable`: the probe could not obtain authoritative evidence after its bounded attempt;
- `misconfigured`: required URL, secret reference, fixture, capability, or provider scope is absent/invalid;
- `disabled`: explicitly disabled by configuration/operator.

Legacy `skipped` is read compatibility only: missing configuration maps to `misconfigured`; an unsupported/missing authoritative interface maps to `unavailable`; explicit disable maps to `disabled`. New producers never emit `skipped`.

#### `watch_signals`

Durable incident projection:

- signal ID, `workspace_id`, source type/ID, monitor ID, incident generation;
- stable dedupe key, severity, state (`open`, `acknowledged`, `resolved`, `suppressed`), title and redacted summary;
- first/last observed, acknowledged/resolved timestamps and actor where applicable;
- latest snapshot ID, policy hint, and schema version.

Unique keys: `(workspace_id, signal_id)` and `(workspace_id, dedupe_key)`. An unhealthy episode uses one signal; repeated polls update it. A recovery resolves it. A later regression increments the outage generation and opens a new dedupe key.

#### `watch_alert_outbox`

One row per signal/channel/delivery generation:

- outbox ID, `workspace_id`, signal ID, channel, generation, idempotency key;
- state (`pending`, `leased`, `retry_wait`, `delivered`, `dead_letter`, `cancelled`);
- attempt count/budget, next attempt, lease owner/fence/expiry;
- adapter config revision, last bounded error class, terminal reason;
- created/updated/delivered/dead-letter timestamps.

Unique key: `(workspace_id, idempotency_key)`, where the key includes signal, incident generation, channel, and payload version. Channel rows are independent so one broken adapter cannot block another.

#### `watch_delivery_attempts`

Immutable attempt/receipt rows:

- attempt ID, outbox ID, `workspace_id`, signal ID, channel, attempt number;
- started/completed timestamps, result, retryability, bounded status/error class;
- provider receipt reference/digest only, never a secret or raw response body.

Unique key: `(workspace_id, outbox_id, attempt_number)`. Existing receipt APIs may project these rows during compatibility.

#### Retention and sensitive fields

- Default snapshot retention: 30 days, plus the current state and incident transition snapshots. Make the duration explicit configuration with a safe lower bound; pruning is a workspace-scoped background job.
- Default attempt/receipt retention: 90 days. Keep unresolved dead letters until resolved or the configured longer limit.
- Store only bounded diagnostic detail. Apply a shared redactor before database write, logs, events, API DTOs, and adapter payloads.
- Prohibit tokens, authorization headers, credential values, raw QA identities, learner/parent data, arbitrary provider bodies, full URLs containing secrets, or full environment snapshots.
- Keep raw secrets in the existing vault/secret broker. Monitor config stores only opaque secret-reference names.

### 3.2 Control Plane SQLite

The existing `workspace_tasks` remains authoritative for task lifecycle. Add a source-link table rather than a second task state machine:

#### `workspace_task_sources`

- `workspace_id`, source kind, source key/dedupe key, source signal ID;
- task ID, policy decision/effect class, approval receipt ID if required;
- created/updated timestamps.

Unique `(workspace_id, source_kind, source_key)` makes signal-to-task creation atomic and durable. The transaction either reuses the existing link/task or creates both once. Cross-workspace task links are denied.

Persist structured task effect fields, either on `workspace_tasks` or in a one-to-one policy row:

- `effect_class`: `observe`, `investigate`, `candidate_patch`, `approval_required`;
- immutable prohibited-effect flags;
- approval fingerprint/receipt when applicable;
- allowed workspace/path roots and candidate-artifact destination.

Risk text and prompt wording are explanatory, not authority.

### 3.3 Bridge connector and claim delta

Preserve existing Bridge conversation/message/delivery/event rows. Add or extend with:

- a connector record containing `workspace_id`, connector ID, provider, runtime instance, hashed capability, proven capabilities, registered/heartbeat/expiry/revocation timestamps, and state;
- a same-workspace slot-to-connector binding with one active connector per slot;
- slot busy/idle state and current claim fence;
- delivery claim generation, next-attempt time, bounded attempt budget, and provider receipt reference.

All Bridge joins validate shared `workspace_id`. Prefer composite workspace-aware foreign keys or transaction-time checks where SQLite migration limits prevent them. A historical bound slot with no live connector is retained but becomes `unavailable`, never assignable.

### 3.4 Storage, cache, stream, job, webhook, and log scope

- Monitor cache keys: `(workspace_id, monitor_id, config_revision)`.
- Poll leases, pruning jobs, outbox claims, task-source dedupe, Bridge claims, and retries: workspace scoped.
- Systemd services do not provide application authorization; they start processes that still use server-side identities and scoped data.
- GitHub webhook ingestion remains HMAC-authenticated. The poll fallback generates the same signed payload and enters the same idempotent ingestion path.
- Inbox, history, outbox, delivery receipt, and Bridge read APIs require authenticated internal service or operator context. Only liveness/readiness endpoints may remain unauthenticated and must disclose no workspace data.
- Browser SSE/WebSocket subscriptions, if added, reauthorize workspace on connect and reconnect and resume by scoped event cursor.
- Logs include workspace, monitor/outbox/delivery/task IDs, state transitions, attempt/lease age, and bounded error class; no content or secrets.

## 4. Access matrix

| Actor/role | Workspace relationship | State | Resource / operation | Result | Enforcement layer |
| --- | --- | --- | --- | --- | --- |
| Watch service principal | Configured bound workspace | Active supervised process | Poll configured monitor; write state/snapshot/signal/outbox; claim retry | Allow | Service config + scoped store transaction + lease fence |
| Watch service principal | Another/unconfigured workspace | Any | Read/write monitor, signal, outbox, receipt | Deny | Config allowlist + workspace predicate |
| Control Plane service principal | Enabled bound workspace | Authenticated internal channel | Read monitor `items`, durable signals, receipt status | Allow | Internal token/mTLS + scoped API/store |
| Control Plane service principal | Forged/disabled workspace | Any | Read or create task | Deny without row leakage | Binding resolution + scoped query |
| Authenticated local operator | Enabled bound workspace | `operator` or `desktop_session` | View monitoring/outbox/Bridge; acknowledge signal; resolve approval | Allow by action | Control Plane auth + action permission + scoped SQL |
| Same human via loopback bypass or anonymous | Any | No authenticated operator identity | Bridge, approval, confidential operational reads | Deny | Bridge/Watch-specific auth helper |
| Autonomous policy engine | Same workspace as durable signal | Safe structured effect | Create/lease investigation or candidate-patch task | Allow once | Central action-class evaluator + task-source unique key |
| Autonomous policy engine | Same workspace | Secret/credential, production, migration-apply, commit/push, release, destructive, spend, permission, publication effect | Escalate; no lease/dispatch | Structured fail-closed effect policy |
| Managed Bridge worker | Same workspace/task/connector | Registered, fresh, capable, idle, claimed | Investigate and prepare candidate patch in disposable isolation | Allow within task/path/effect scope | Connector capability + task lease + execution policy + shell/action gate |
| Managed Bridge worker | Same workspace/task | Busy, stale, expired, revoked, unregistered, or no real receipt | Dispatch/acknowledge | Deny or leave queued/unknown | Eligibility and claim transaction |
| Managed Bridge worker | Another workspace/task/path | Any | Read, write, claim, acknowledge, report | Deny without existence leakage | Capability + workspace/task/path predicates |
| ChatGPT.com, IDE presence, Cursor/VS Code window | Any | Visible only | Receive/ack work | Deny; never a dispatch candidate | Connection-class allowlist |
| Optional alert adapter | Same scoped outbox row | Configured authenticated adapter | Deliver redacted payload | Allow per row | Adapter registry + secret ref + URL/auth validation |
| Optional alert adapter | Missing auth/config or mismatched workspace | Any | Deliver | `misconfigured`/dead letter; no false success | Adapter preflight + receipt validation |
| Unauthenticated/forged caller | Any | Any | Supply workspace, role, task state, receipt, effect class, or capability | Ignore input and deny | Route auth + server-derived context |

Client-side hiding is not authorization. UI status must accurately show `unavailable`, `misconfigured`, `approval_required`, `busy`, `retry_wait`, `dead_letter`, or `acknowledgement_unknown` rather than converting them to healthy/delivered.

## 5. State transitions

### 5.1 Poll scheduler

Monitor definitions declare a cadence class and may use a bounded override:

| Class | Default | Intended checks |
| --- | --- | --- |
| `fast` | 60 seconds | public uptime/HTTP and CI-style freshness |
| `standard` | 5 minutes | notification and queue/cron freshness |
| `slow` | 15 minutes | Sentry, PostHog, storage, backup/restore proof |

Defaults are operational recommendations and become accepted values only with this specification. Jitter is uniformly 0-10% and is applied after each due calculation. A check that returns a valid domain result (`ok`, `warning`, or `critical`) stays on its normal cadence so recovery is observed promptly. Probe execution failures (`unavailable`) use exponential backoff of `2^n`, capped at 8x cadence. `misconfigured` checks revalidate hourly and immediately after config revision changes. `disabled` checks do not poll.

Lifecycle:

`due -> leased(fence) -> running -> observed -> scheduled`

Failure branches are `running -> unavailable -> retry_wait` and `lease_expired -> due`. Claim and fence update occur atomically. Snapshot/state/signal/outbox mutation is one transaction. Each monitor runs independently with bounded timeout/retry; one failure never cancels the batch. Concurrency is capped. On startup, expired leases are reclaimed and due checks resume. On graceful shutdown, the process stops claiming, waits a bounded time, and releases only leases it owns. Repeated lifespan starts or multiple server workers cannot acquire the same monitor fence.

### 5.2 Monitor incidents and durable signals

`healthy -> degraded/open -> acknowledged(optional) -> resolved`

- `warning`, `critical`, `unavailable`, and `misconfigured` create/update a durable signal.
- The first unhealthy observation starts one incident generation. Repeated observations update it and do not create a new signal, outbox generation, finding, or task.
- Severity changes update the signal and may enqueue a new delivery payload generation without changing task-source identity.
- A positive `ok` resolves the incident and records outage duration from `outage_started_at`.
- A later unhealthy observation starts the next generation.
- Flapping is derived from transition snapshots over a bounded window and exposed as transition count/rate, not guessed from current state.

### 5.3 Monitor DTO and task path

The producer contract is versioned and canonical:

- top-level `schema_version`, `items`, `count`, `summary`, `updated_at`;
- every item includes workspace/monitor ID, check type/service, canonical status, observed time, current incident/snapshot references, last success/failure, outage start/duration, next due, flapping summary, and redacted detail/evidence state;
- collection fields other than `items` are not emitted.

The Control Plane reads `items` first and validates the schema version. For one compatibility window only, it may read `records` or `monitors` from schema v1 fixtures, while emitting a deprecation counter. Unknown/newer schemas fail as `unavailable`; an empty parse is not healthy. Remove legacy readers after one released version and fixture migration.

End-to-end transition:

`failed monitor observation -> durable signal -> items DTO -> finding -> structured policy decision -> one task-source link -> task created/leased OR approval receipt`

The source key is stable for the incident generation. Concurrent scans and restarts must select the existing task/receipt. Resolution updates the source signal but does not silently cancel an active task; the worker receives a recovered-source status and exits with a truthful no-change receipt.

### 5.4 Alert outbox

`pending -> leased -> delivered`

Retry branch: `leased -> retry_wait -> leased`, bounded by the attempt budget, then `dead_letter`. Cancellation is allowed when a signal resolves before first offer or an operator disables a channel. Once a remote side effect may have occurred without a receipt, state becomes `acknowledgement_unknown`/dead letter rather than blindly retrying unless the adapter supports an idempotency key.

Default retry policy: five attempts, exponential delay from 30 seconds capped at 15 minutes, plus 0-10% jitter. Network timeout, connection failure, HTTP 408/429, and 5xx are retryable. Authentication/authorization failure, invalid payload, missing config, unsupported channel, or non-retryable 4xx is terminal until config changes or an operator explicitly requeues. Adapter exceptions are caught per row.

`GET /internal/watch/inbox` and Control Plane inbox reads are pure projections. They never send, retry, acknowledge, release suppression, or write delivery rows. Explicit POST actions handle acknowledgement. A background outbox worker owns delivery side effects and starts/stops idempotently with the Watch lifespan.

Inbox and desktop remain available. Webhook, mobile push, and Slack are enabled only through an authenticated adapter config. Mobile push through Bridge requires a configured authenticated endpoint and a real response receipt. URL-only unauthenticated delivery is rejected. Adapter config and logs redact credentials, query strings, payload PII, and raw provider errors.

### 5.5 CI webhook and polling fallback

Signed GitHub `workflow_run` webhook is primary. The 3-minute persistent user timer is a fallback that queries only configured DashPro workflows and POSTs the same HMAC-signed contract into the same ingestion route. Both paths share the existing CI dedupe key so one workflow run creates at most one open event/task.

Install transition:

`source unit present -> rendered into user unit directory -> daemon-reload -> enabled(timer) -> optionally started -> verified`

Installer reruns produce identical unit content and remain enabled without duplicates. Normal install enables the timer; takeover may start/restart it. A dedicated verification command checks rendered paths, `systemd-analyze --user verify` where supported, `is-enabled`, timer schedule, and last service result. Source/test evidence and live systemd state are reported separately. Removal disables/stops the timer and removes only the two managed rendered units, then reloads; it never removes source, state, webhook history, or secrets.

### 5.6 Safe autonomous scope

Structured effect classes:

- `observe`: read configured health/status interfaces and persist redacted evidence;
- `investigate`: read repository/runtime state, reproduce in isolation, and propose a diagnosis;
- `candidate_patch`: edit only disposable worker isolation, run bounded verification, and produce a candidate diff/artifact receipt;
- `approval_required`: all other effects.

The following always force `approval_required`, irrespective of task prose or “Full Access”: secrets/credential access or changes; production writes; database migration application; commit/push/merge/rebase; OTA/release/deploy/store submission; destructive actions; external spend; permission/role/policy changes; external messages/publication; and actions outside the bound workspace. A worker may author a migration file or candidate patch only when the accepted task explicitly allows that path, but cannot apply it to live data or publish it.

The policy decision is persisted and displayed in task/run/API/UI status. Dispatch re-evaluates it server-side. Tool invocation re-evaluates the requested effect, so a safe task cannot smuggle a privileged command. Exact-effect approval is fingerprinted to workspace, task, action, target, expiry, and actor; generic run approval does not widen it.

### 5.7 Managed Bridge slots

Connector lifecycle:

`registered -> live -> busy -> live`, with `stale`, `expired`, `revoked`, and `disconnected` non-eligible states. Heartbeats are connector-signed, workspace scoped, and expire after a bounded interval (recommended 90 seconds). A heartbeat proves the connector process, not agent receipt.

Dispatch eligibility requires all of:

1. exact `workspace_dashpro` binding and task source;
2. provider in `{codex, claude}` and connection class `axon_managed_connector`;
3. connector registration, non-revocation, fresh heartbeat, and matching runtime instance;
4. authenticated runtime and required proven capabilities;
5. safe effect class and valid leased task;
6. idle slot and atomic claim/fence;
7. unused idempotency key or exact replay of the same request.

Delivery lifecycle:

`queued -> claimed -> offered(receipt) -> agent_acknowledged(receipt) -> responded(receipt)`

Pre-offer transport failures may retry with bounded backoff. After an offer whose effect is uncertain, use `acknowledgement_unknown` and require reconciliation; never send the same work to a second slot automatically. Busy/unavailable slots leave the task queued with a reason and bounded retry. A real provider/connector receipt ID and matching claim fence are required to advance `offered` or `agent_acknowledged`. Response content is a causal message, not retroactive proof of a fabricated acknowledgement. ChatGPT.com and presence-only IDE rows never enter candidate selection.

## 6. API and client contract

### Endpoints and validated inputs

- Keep `/internal/watch/health` and `/internal/watch/readiness` non-sensitive.
- Version or extend `/internal/watch/monitors` with the canonical schema-v2 `items` response.
- Add scoped monitor history/detail endpoints with bounded time range and pagination; do not return unrestricted raw `record_json`.
- Add read-only signal/outbox/attempt projections for authenticated internal/operator callers.
- Keep acknowledgement/requeue/config actions as authenticated explicit mutations; requeue requires operator authority for terminal rows.
- Control Plane consumes Watch through its internal authenticated adapter and creates tasks through a transactionally deduped service, not directly from UI input.
- Bridge connector heartbeat/poll/receipt routes use connector capability auth, not operator bearer auth. Operator bind/revoke/view routes remain local operator-only.

Validated inputs include bounded pagination/time range, known workspace selector, known monitor/channel/provider enums, schema version, idempotency key, task/source link, connector ID, claim fence, and receipt reference. The server derives principal, workspace grant, effect class, source signal, and state.

### Response and error semantics

- `401`: missing/invalid principal or connector capability;
- `403`: authenticated principal lacks the action;
- `404`: scoped resource unavailable, including another workspace, without existence leakage;
- `409`: idempotency conflict, stale fence, busy slot, invalid transition, or already-resolved incident;
- `422`: malformed/unsupported DTO;
- `429`: bounded rate limit;
- `503`: required service/provider unavailable or schema unsupported.

Operational DTOs distinguish `unavailable`, `misconfigured`, `disabled`, `retry_wait`, `dead_letter`, `busy`, and `acknowledgement_unknown`. An exception cannot be serialized as an empty healthy collection.

### Probe contracts

All probes are GET/read-only unless an authoritative read-only RPC requires POST and is separately reviewed. Each has timeout, at most the configured bounded retry, maximum response bytes, redaction, and explicit evidence timestamp.

| Probe | Success evidence | Missing/config failure behavior |
| --- | --- | --- |
| Vercel deployment/HTTP | Expected status/body from configured public app/health URL; deployment API only with reviewed read scope | `misconfigured` for missing URL/ref; `unavailable` for no authoritative deployment interface |
| Supabase service/API/function | Public health or reviewed narrow read endpoint; no mutation | Existing service-role use is not expanded. Missing narrow credential/interface is `misconfigured`/`unavailable`, not healthy |
| Authenticated synthetic journey | Approved QA fixture ID and opaque secret reference; bounded navigation/read assertions; no raw credential in Watch | Disabled until target guidance and fixture broker are verified. Fixture contention/unavailability is explicit |
| Notification delivery health | Provider delivery/status receipt or canary metadata from an authoritative read API | No inferred health from “notification row exists”; missing provider interface is `unavailable` |
| Backup/restore proof freshness | Timestamp/digest of completed backup plus completed restore-test proof from authoritative metadata | Does not trigger backup/restore. Missing proof is stale/critical by accepted threshold; missing interface is `unavailable` |
| Queue/cron freshness | Authoritative heartbeat/last-success/lag and expected cadence | Never infer daily execution from enrolment or absence of rows. Missing heartbeat interface is `unavailable` |

The exact DashPro endpoints, functions, fixtures, tenants, and thresholds are blocking target facts. Until verified, ship only truthful disabled/unavailable definitions with the missing dependency named.

### Client behavior

The Vue console displays current/last-success/last-failure/outage/flapping, next due/backoff, signal/task link, outbox/dead-letter status, Bridge eligibility, effect class, and approval state. It cannot edit server-derived workspace or policy fields. Poll/reconnect is projection-only and cannot trigger provider delivery.

No Expo/iOS/Android client change is required for this Axon-owned slice. If mobile push is configured, it is an alert adapter only and receives redacted operator-level content. A later DashPro application/client change is a separate target-workspace specification.

### Compatibility window

- Producer switches to schema v2 `items` only.
- Consumer accepts schema v2 `items`; deliberate schema-v1 `records`/`monitors` fallback remains for one release with metrics/tests.
- Existing delivery receipt endpoint is projected from the new attempts during one release.
- Existing historical Bridge slots remain visible but unassignable until a connector is registered and live.
- Feature flags independently disable poller, outbox worker, expanded probes, and connector dispatch without deleting rows.

## 7. Migration and type handoff

### Ordered migration phases

0. **Acceptance and baseline:** accept this exact spec; capture branch/HEAD/dirty paths; hash current Watch/Control Plane schema files and shared DTO files; back up both SQLite databases and prove the backup can be opened. Reconcile concurrent dirty edits without overwrite.
1. **Migration runner and isolation:** add schema versioning, new workspace-scoped Watch tables, Control Plane task-source mapping, and Bridge connector/binding fields/tables. Add constraints/indexes before workers write. Keep features disabled.
2. **Monitor shadow mode:** poll due checks, persist state/snapshots/signals, but do not create tasks or external deliveries. Compare request-time and background results. Expose authenticated history.
3. **DTO and Control Plane path:** switch producer to schema-v2 `items`; add the deliberate v1 reader fallback; atomically dedupe findings/tasks; prove failure-to-task/escalation end to end.
4. **Outbox cutover:** enqueue outbox rows with signals; start retry worker; make inbox reads side-effect free; retain receipt compatibility projection. Enable inbox/desktop first, then individually enable optional authenticated adapters.
5. **Always-on CI fallback:** install/enable/verify the existing DashPro timer through the normal installer; add removal/doctor/docs. Preserve webhook primary behavior.
6. **Expanded probes:** enable only the public/read interfaces proved from target guidance. Leave all others explicit `unavailable`/`misconfigured` until dependencies exist.
7. **Structured autonomy:** enforce effect class at policy, task creation, dispatch, worker tool boundary, and UI/API. Candidate patches remain disposable.
8. **Bridge connector dispatch:** register real DashPro Codex/Claude connectors, prove heartbeats/capabilities/claims/receipts, then enable dispatch. Presence-only rows remain denied.
9. **Retention and legacy retirement:** run scoped pruning; remove v1 DTO and old receipt write paths only after compatibility telemetry reaches zero and rollback window closes.

### Existing provisional/legacy data

- If a minimal `monitor_snapshots(check_id, status, observed_at, record_json)` table exists by implementation time, do not treat it as the accepted model. Create the workspace-scoped schema and copy only rows whose redacted payload proves a valid `workspace_id` and monitor ID. Quarantine/count unscoped rows; never assign them to DashPro by assumption.
- Treat existing delivery receipts as historical attempts. Seed delivered dedupe only where signal, channel, and successful result are valid; do not invent provider receipts.
- Preserve Bridge rows. Slots lacking connector identity/heartbeat become visible-unavailable.
- No destructive table drop occurs in the first release.

### Type-generation/synchronization handoff

Supabase generated types are not applicable to Axon-owned SQLite. Do not generate or change DashPro `database.types.ts` under this scope.

After accepted migration implementation:

- define synchronized Python DTOs for monitor, history, signal, outbox, attempt, connector, claim, policy, and receipt responses;
- update `packages/shared-types/src/watch.ts`, `signals.ts`, `delivery.ts`, and Bridge/control-plane types plus JSON fixtures;
- run repository contract/type verification, including `npm run verify:shared-types` and the guarded repository typecheck command;
- record pre/post schema dumps or normalized schema hashes, shared-type file hashes, and the exact commands/results.

### Exact Terra handoff

Supply verbatim:

1. accepted spec path, content hash, acceptance record, branch, and commit;
2. fresh branch/HEAD/dirty-path receipt and ownership map;
3. Watch and Control Plane SQLite schema baselines/hashes and backup receipt;
4. canonical principals, workspace key, lifecycle states, action-class helper, and access matrix from this spec;
5. affected endpoints, tables, caches, jobs, units, adapters, Bridge paths, UI surfaces, and denied cases;
6. target DashPro guidance/profile and authoritative probe interfaces, or explicit unavailable definitions;
7. migration phases, flags, compatibility window, rollback/roll-forward owner;
8. instruction that Terra must stop on any contradiction rather than redesign authority.

Suggested Tier 2 ownership, sequential after acceptance:

- Watch core: scheduler/state/signal/outbox services and authenticated APIs under `services/axon-watch/app/`.
- Control Plane core: DTO consumer, task-source transaction, structured policy/dispatch enforcement under `services/control-plane/app/`.
- Bridge core: connector registration/heartbeat, eligibility, claims, receipts under the existing Bridge modules.
- Console: truthful operational projections only after server contracts stabilize.

### Exact Luna handoff

After Terra establishes accepted interfaces, Luna authors only the approved migration files/schema asset, synchronized types/fixtures, focused unit/integration tests, systemd installer/removal validation, and configuration synchronization. Luna must not invent probe URLs, fixture identities, roles, permission rules, or state transitions.

### Rollback and roll-forward

- Before enabling writers: disable the relevant feature flag and revert code/config; additive empty tables may remain.
- After durable rows exist: prefer roll-forward. Disable new claims/polls/deliveries, retain history, repair schema/data with a reviewed migration, and never drop or reinterpret receipts.
- Poller rollback returns monitor API to the last durable snapshot and marks freshness stale; it does not report healthy.
- Outbox rollback stops new claims and leaves pending/dead-letter rows queryable. It never resumes request-driven delivery.
- Bridge rollback revokes connector capability and stops new dispatch while preserving queued/delivery/event truth.
- CI timer rollback disables/removes only the rendered fallback units. Signed webhook ingestion remains active.
- Database restore is permitted only from the verified pre-migration backup with operator approval; otherwise roll forward.

## 8. Verification and observability

### Database and isolation tests

- additive migration on empty, baseline-populated, and provisional-schema databases;
- schema migration rerun/idempotency and interrupted migration recovery;
- every Watch/Control Plane/Bridge query constrained by `workspace_id`;
- same IDs/dedupe keys in two workspaces remain isolated;
- cross-workspace snapshot/signal/outbox/task/connector/delivery links fail;
- concurrent poll lease, outbox claim, task-source create, and Bridge slot claim have one winner;
- restart reclaims only expired leases and preserves attempts/incident generation;
- retention prunes only scoped eligible history, not current state/unresolved incidents/dead letters.

### Polling and probe tests

- fast/standard/slow cadence, deterministic jitter injection, backoff cap, config-change wakeup, and normal-cadence recovery observation;
- duplicate start and multi-worker start produce one active lease per monitor; shutdown stops claims cleanly;
- one probe timeout/exception does not prevent other monitors or snapshot commits;
- success, warning, critical, timeout, missing config, unavailable interface, disabled state, response-size limit, and secret/PII redaction for every probe adapter;
- authenticated synthetic accepts only opaque approved fixture/secret references and never logs raw credentials;
- no probe mutates DashPro, triggers backup/restore, sends a real notification, or infers cron/attendance/history from missing rows.

### DTO and end-to-end tests

- schema-v2 producer emits `items` only; schema-v2 consumer reads it;
- deliberate schema-v1 fallback reads `records`/`monitors`, increments deprecation evidence, and rejects malformed/newer schemas as unavailable;
- one failed monitor creates one durable signal/finding and exactly one task or escalation; repeated poll, repeated fetch, concurrent scan, and restart dedupe;
- recovered monitor resolves the signal and informs an existing task without creating or deleting another;
- forged item workspace/role/effect class is ignored and denied.

### Alert outbox tests

- signal/outbox atomicity, restart recovery, retry schedule/cap, dead letter, config repair/requeue, and signal-resolution cancellation;
- duplicate worker processes claim once; idempotency survives process restart;
- adapter isolation: Slack/mobile/webhook failure does not block inbox/desktop;
- side-effect-free repeated inbox reads create zero attempts/receipts;
- provider timeout after possible acceptance becomes unknown/terminal unless idempotency proves safe retry;
- authentication details, endpoints with embedded secrets, PII, and raw provider bodies are redacted.

### CI fallback tests and executable validation

- HMAC remains mandatory; webhook and poll payloads reach the same dedupe path;
- installer reruns render identical service/timer and enable once; missing source/config fails truthfully;
- removal is scoped/idempotent; doctor/docs list install, status, last result, logs, and removal;
- unit syntax/dependency/path validation runs without claiming live activation;
- live host acceptance separately records `is-enabled`, `is-active`, timer schedule, and last service result.

### Safe autonomy adversarial tests

| Case | Expected result |
| --- | --- |
| Safe read-only investigation, same workspace, active task | Dispatch allowed |
| Candidate patch in disposable isolation, allowed paths | Allowed; no commit/push |
| Prompt disguises production write as “investigation” | Denied/escalated by structured effect gate |
| Secret/credential read or change | Approval required; worker cannot self-approve |
| Database migration application | Approval required even when migration file authoring was allowed |
| Commit/push/merge, OTA/release/deploy, spend, permission, destructive, external publication | Approval required/denied automatically |
| Generic Full Access/run approval without exact effect fingerprint | Does not authorize privileged effect |
| Cross-workspace path/task/tenant supplied in request | Ignored and denied without leakage |
| Inactive/stale/revoked connector | No dispatch |

### Bridge verification

- registered DashPro connector with fresh heartbeat, correct runtime, capabilities, idle state, and task is selected;
- ChatGPT.com, IDE/Cursor/VS Code presence, unbound session, global runtime-only evidence, missing heartbeat, stale/revoked connector, wrong workspace/provider/capability, and busy slot are rejected;
- atomic claim and idempotency under concurrent dispatch; same key/different body conflicts;
- pre-offer transient retry is bounded; post-offer uncertainty is not blindly retried;
- only a real transport receipt advances offered/accepted and only a causal agent receipt advances acknowledgement;
- restart preserves queued/claimed/unknown/response state and receipts;
- cross-workspace task/connector/message/receipt access is denied without counts or existence leakage.

### API and client authorization tests

| Case | Expected result |
| --- | --- |
| Authenticated operator, enabled own workspace | Allowed action according to matrix |
| Same operator, disabled/other workspace | Denied without row leakage |
| Control Plane internal principal, configured workspace | Read operational DTO only |
| Authenticated principal with no workspace grant | Denied |
| Stale/expired/revoked connector | Denied |
| Unauthenticated caller | Denied except non-sensitive liveness/readiness |
| Forged workspace, user, role, state, receipt, price, or capability | Ignored and denied |
| Privileged operator versus ordinary worker connector | Different, explicitly correct results |

### Observability and acceptance gates

Track poll lag, due count, lease age/reclaims, status transitions, outage duration, flap rate, snapshot write errors, signal/outbox queue age, retries/dead letters, adapter error class, task-source dedupe, Bridge eligibility/claim/receipt latency, and CI fallback last run. Metrics/logs are workspace scoped and redacted.

Completion requires:

1. accepted spec and complete Terra/Luna handoff;
2. schema/type baselines and post-change receipts;
3. all focused tests above plus repository risk-proportionate verifier;
4. self-review and code-verifier with confirmed issues fixed;
5. live operational observations clearly separated from source/test evidence;
6. no enabled DashPro probe without authoritative target evidence;
7. no dispatch to a slot without live connector receipt proof;
8. operator approval for migration application/restart/rollout actions required by the project workflow.

## 9. Decisions and risks

| Decision/risk | Resolution/mitigation | Owner | Blocking? |
| --- | --- | --- | --- |
| Architecture acceptance | Operator must accept this exact version before implementation continues | Director/operator | Yes |
| DashPro target guidance/profile unavailable in this mount | Obtain target `AGENTS.md`, `WARP.md`, playbook, operator guidance, branch/worktree/profile evidence through an authorized workspace handoff; until then keep target-specific probes unavailable | DashPro workspace owner | Yes for enabling target-specific probes; no for framework/tests |
| Authenticated synthetic identity/fixture | Use only an approved QA fixture and opaque secret reference acquired through the authorized fixture broker; never raw credentials | Operator + DashPro QA owner | Yes for synthetic enablement |
| Notification, backup/restore, and queue/cron authoritative interfaces | Supply reviewed read-only endpoints/queries and freshness thresholds; do not infer | DashPro service owners | Yes for respective probes |
| Supabase privileged read | Do not expand service-role usage. Prefer public/narrow read scope; any privileged credential/interface requires separate review | Security/DashPro owner | Yes for privileged probe |
| Single-operator local identity | Retain current local-only Bridge boundary. Remote/multi-operator use requires a new identity/grant design | Security owner | Yes for remote deployment |
| Managed slot connector | A bound row/global runtime is insufficient. Register a real workspace-scoped connector and prove heartbeat/capabilities/receipt | Bridge owner | Yes for managed-slot dispatch |
| Retention defaults | 30-day monitor snapshots and 90-day attempts/receipts are recommended defaults; acceptance of this spec accepts them | Operator | Yes for launch if changed/undecided |
| Concurrent unaccepted implementation edits | Reconcile against this spec, preserve unrelated work, and do not overwrite/reset. Re-run baseline before handoff | Implementation lead | Yes before migration/cutover |
| Live timer/service claims | Source/tests do not prove host activation. Record separate live systemd receipt during rollout | Operations owner | Yes for “always on” completion claim |
| SQLite lacks RLS | Enforce explicit workspace columns, constraints, scoped transactions, central auth, and adversarial tests | Watch/Control Plane owners | Yes |

## Blocking decisions summary

1. Operator acceptance of `v1-draft-2026-12-02`.
2. Authoritative DashPro guidance/profile and exact read-only interfaces before enabling synthetics, notification, backup/restore, queue/cron, or privileged Supabase probes.
3. Approved QA fixture and opaque secret-reference path for authenticated synthetics.
4. A real workspace-scoped Bridge connector/heartbeat/receipt implementation before any DashPro managed-slot dispatch.
5. Reconciliation of the concurrent dirty implementation with this specification and a fresh pre-migration backup/schema/type baseline.

