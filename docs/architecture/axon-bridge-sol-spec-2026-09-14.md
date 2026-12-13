# Sol Architecture Specification: Axon Bridge local agent collaboration

- Status: Accepted for the local-first Axon Bridge implementation slice
- Owner: Axon control-plane architecture
- Accepted by: Operator, 2026-09-14 ("yes i accept" in the project conversation)
- Version or commit: Accepted draft SHA-256 `954851beb83d929ebcb6dc5c37149232b82ab80fbc79fb764fa80ad686bf6675`; repository commit pending
- Target workspace and stack: `axon-watch` FastAPI/Python control plane, SQLite persistence, Vue console; bound `workspace_dashpro` is a separate Expo/React Native/TypeScript/Supabase project and is read-only for this design
- Tier trigger: Tier 1 data model, authorization, durable cross-process state transitions

## 1. Problem and boundaries

**User outcome.** An operator can see which agents are actually connected, send a scoped task or message, receive an explicit receipt, and coordinate work without mistaking a prepared handoff for live delivery. Axon Bridge is a real view in the existing Axon console backed by the control plane, not the sample-data Claude artifact.

**Existing behavior and evidence.** `app/cli_runtime/claude_agent.py` can launch a new headless Claude Code CLI process for an Axon composer turn; its command uses `--no-session-persistence`. `app/persistence/chat_store.py` persists console threads/messages in SQLite. `app/persistence/task_store.py` already has a durable workspace task ledger with leases. `app/terminal/agent_job_registry.py` and `agent_job_session_queue.py` keep terminal job and queue state in process memory. `routes/workspaces_agent_jobs.py` accepts a request-supplied `source_workspace_id`; `agent_job_access.py` treats an absent source as an operator request. These surfaces are useful integration points, not Bridge authorization or durable delivery receipts. The DashPro draft at `/tmp/dashpro-agent-bridge.u4o6Fm` provides a Node file/Git event CLI; its handoff explicitly says delivery to the original Claude sessions is unconfirmed. The original DashPro Claude sessions have repository continuation records, but no demonstrated live inbox transport.

**Connection lanes must remain separate.** (1) [Claude Code cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging) supports native Claude-to-Claude `ListAgents`/`SendMessage` on Linux v2.1.224+; the inspected installed CLI is v2.1.226 and the four DashPro IDE processes report v2.1.269. A Claude agent with those tools may address another discoverable Claude session when target inbox and permissions allow it. Codex cannot invoke those Claude tools directly. Axon cannot infer that a specific IDE session received or acted on a message merely from its transcript/session ID; confirm discoverability, addressability and acknowledgement in a live test. (2) A newly Axon-managed Claude CLI run can receive a queued prompt when its worker starts and report lifecycle events; this is a new run, not a continuation of those IDE sessions. (3) [Claude Channels](https://code.claude.com/docs/en/channels) may push through an opted-in MCP server to a running session only when that session starts with `--channels`; Channels is a research preview, and the existing DashPro processes were not started with that flag. (4) A Git/file handoff is a durable artifact for later pickup; `prepared`, `written`, and `observed` do not mean an agent read or accepted it. The UI must label each lane and receipt precisely.

**Scope.** Local-first single-operator Bridge in Axon console; bound-workspace task/message/event ledger; Claude/Codex provider adapters behind one transport contract; opt-in IDE connector only after its feasibility is proven; controlled file/Git export for DashPro compatibility. No DashPro app schema, Supabase Auth/RLS, mobile client, deployment, or new independent Bridge identity store. The DashPro draft remains unmerged and is not treated as a live service. No provider session is silently resumed, no OS process is injected, and no direct Claude provider API call is implied by the Bridge UI.

**Premise mismatch.** `axon-watch` is not the DashPro Supabase tenant. Its `workspace_id` is a local project scope, not `auth.uid()`, `organization_id`, or `preschool_id`. Native Claude-to-Claude messaging does not grant Codex or Axon direct access to Claude session tools. A transcript path or active PID is presence evidence only; a supported transport and target-specific receipt must be proven.

## 2. Canonical identity and tenancy

| Concern | Canonical source | Key/values | Evidence / required change |
| --- | --- | --- | --- |
| Operator | Axon server-validated desktop session or operator token | Current `desktop_session` / `operator` identity | `auth/middleware.py` and `auth/identity.py`; currently role-like labels, not distinct human accounts |
| Agent | Server-issued, short-lived capability bound to Axon run/worker and workspace | `agent_instance_id`, `run_id`, allowed operations, expiry | New contract; provider/agent strings in request data are display fields only |
| Workspace | Validated Axon catalog/binding | `workspace_id`, resolved canonical project root | `workspace_catalog.py`, `workspace_project_bindings.py`; never authorize solely from URL/body ID |
| Membership lifecycle | None in Axon today | Single local operator; explicit enabled/disabled workspace access grant | Do not invent DashPro membership or claim multi-user tenancy |
| Roles | `operator`, `bridge_worker`, `observer` capability sets | Permission vocabulary below | New central Bridge permission helper; current middleware is insufficient for reads |
| Permission helper | `require_bridge_permission(principal, workspace, action)` | `view`, `compose`, `dispatch`, `ack`, `claim`, `execute`, `cancel`, `admin` | New server-only boundary, applied to HTTP, SSE/WebSocket, jobs and adapters |
| Trusted context | Validated server session/token or minted worker capability | Never body/header-declared role or workspace | Current `source_workspace_id` request field is not a trusted claim |

For v1, enable Bridge only in an explicitly configured single-operator local deployment. A remote or multi-operator deployment is blocked until Axon has distinct operator identities, workspace grants, and revocation. Reject `anonymous` and `loopback` bypass for Bridge even if general control-plane compatibility still permits them. Require auth on **all** Bridge GET, SSE/WebSocket, POST, PATCH and DELETE operations; the current middleware protects mutations and only selected sensitive GETs. Bind the operator session to allowed workspace IDs on the server. A worker capability is issued only from an authorized Axon run, includes one workspace and one agent instance, and is revoked when the run ends. Do not reuse a general operator bearer in a provider process.

DashPro's target profile identifies `profiles.id = auth.uid()`, organization tenancy through `organization_members` with `membership_status` and `seat_status`, and table-specific `organization_id`/`preschool_id`. None are imported into Bridge. If a future Bridge adapter reads or writes DashPro application data, that is a separate DashPro Sol specification using its current generated `lib/database.types.ts`; this design only reads the repository binding and writes Axon-owned coordination state.

## 3. Data model and isolation invariants

Use the existing control-plane SQLite database and migration/`ensure_schema` mechanism. Preserve existing chat and workspace task rows. Add an Axon-owned Bridge projection with explicit `workspace_id NOT NULL` on each workspace-owned row:

- `bridge_agent_instances`: server-assigned ID, workspace ID, provider, connection class (`axon_managed`, `ide_connector`, `file_handoff`), process/run reference, heartbeat/expiry, last confirmed capability, state. A display name or transcript ID is never an auth key.
- `bridge_conversations` and `bridge_messages`: workspace ID, conversation/message IDs, sender principal, target instance or group, body reference or redacted content, sequence, created time, idempotency key and status. Prefer linking existing chat threads when Bridge is entered through composer; do not duplicate chat content without a canonical link.
- `bridge_deliveries`: one row per message/recipient with `queued`, `offered`, `transport_accepted`, `agent_acknowledged`, `failed`, `expired` states, attempt count, deadline, provider receipt ID and error class. A transport write is not an agent acknowledgement.
- `bridge_events`: immutable, sequenced, workspace-scoped audit events for message/task/connection changes with actor, causation ID, idempotency key and bounded metadata. Avoid raw prompts, secrets, learner data or full terminal output in the audit stream.
- `bridge_task_links`: workspace-scoped link to the existing `workspace_tasks.task_id`, handoff target, acknowledgement/acceptance receipt and exclusive-path conflict metadata. Keep `workspace_tasks` authoritative for task ownership and leases; do not create a competing task-state machine. Add fields or supporting rows only where the existing ledger cannot express receipts.
- `bridge_worker_capabilities`: preferably hashed token material, one workspace/run/instance, scopes, expiry and revocation. Keep secret values out of logs and UI. If short-lived signed tokens replace storage, document signing-key rotation and revocation.

Foreign keys and writes must prove that conversation, message, delivery, task link, run and agent instance share one workspace. For workspace-local identities, unique keys and query indexes begin with `workspace_id` where practical, including `(workspace_id, idempotency_key)` and `(workspace_id, sequence)`. SQLite has no Supabase RLS here: all reads and writes must pass the central server authorization helper and use workspace predicates in SQL, including joins and counts. Disable cross-workspace references via composite keys/checks or transaction-time validation. Scope stream subscriptions, caches, export paths, background jobs and retry keys by validated workspace. Canonicalize and allowlist repository paths before any file handoff; never let a request choose an arbitrary filesystem root.

Set bounded content and event retention, redaction rules, backup/restore behavior and transcript access before launch. Store only references to larger artifacts in approved Axon storage. Provider credentials remain in the existing vault/runtime; no token or raw child/learner information in Bridge events. Operator-directed cross-workspace collaboration requires two explicit scoped tasks/handoffs and authorization for both workspaces, never a worker-originated cross-workspace message.

## 4. Access matrix

| Actor/role | Workspace relationship | State | Resource / operation | Result | Enforcement |
| --- | --- | --- | --- | --- | --- |
| Authenticated local operator | Explicitly enabled bound workspace | Active session | View, compose, dispatch, cancel, export handoff | Allow under action-specific execution/step-up policy | Route helper + scoped SQL + worker preflight |
| Same operator | Other or disabled workspace | Any | Any Bridge data/action | Deny without counts, path or row leakage | Route helper + scoped SQL |
| Axon worker | Same workspace/run as minted capability | Active | Poll assigned inbox, acknowledge own delivery, report own progress | Allow within capability scope | Capability verifier + scoped transaction |
| Axon worker | Another workspace/run/agent | Any | Poll/ack/claim/execute | Deny | Capability verifier + scoped transaction |
| IDE connector | Same workspace and opted-in bound process | Live capability | Poll/ack its own queue | Allow; no authority to impersonate operator | Connector token + process binding |
| IDE connector | Disconnected/expired/revoked | Inactive | Poll/ack/execute | Deny; queued work remains queued/expired | Token verifier + lease fence |
| File/Git exporter | Same workspace, scoped service capability | Active | Write sanitized handoff artifact, report write receipt | Allow; cannot claim agent acknowledgement | Server adapter + path validation |
| Anonymous, loopback-bypass, unaffiliated or forged role/workspace | Any | Any | All Bridge endpoints/streams | Deny | Bridge-specific auth boundary |
| Read-only observer, if later introduced | Granted workspace | Active | View redacted status only | Allow only after identity/grant design; no dispatch | Server helper + DTO redaction |

An agent name such as `claude:session-id` is never proof of identity or delivery. `operator` versus `bridge_worker` is decided from validated server context, never a request field.

## 5. State transitions

**Connection:** `discovered` → `verified_live` → `stale`/`disconnected`/`revoked`. Discovery from process/transcript scanning does not permit Axon dispatch. `verified_live` requires a registered connector or Axon-owned process with authenticated heartbeat. Stale after bounded missed heartbeats; all state changes append events. A native Claude `ListAgents` result can establish Claude-side discoverability, and `SendMessage` can establish a Claude-side send attempt; neither proves an Axon-controlled inbox or recipient action. Existing IDE sessions remain Axon-unreachable until a supported connector passes an end-to-end ping/ack test.

**Message/delivery:** `queued` → `offered` → `transport_accepted` → `agent_acknowledged` → `responded` or `failed`/`expired`/`cancelled`. Persist the queued message and delivery before attempting a provider call. Claim with a compare-and-swap lease and monotonic fencing version in one SQLite transaction. A retry uses the same idempotency key; duplicate receipt IDs collapse to one state transition. After process restart, reconcile leased deliveries and reschedule within an attempt budget. If a provider accepts text but crashes before ack, show `transport_accepted, acknowledgement unknown`, never `delivered`. Agent response is a separate message tied by causation ID.

**Task:** existing `workspace_tasks` remains `open` → `leased` → `completed`/`failed`/`cancelled`. A Bridge handoff is proposed, written/offered, acknowledged, then accepted by the recipient before ownership changes. Lease expiry permits a fenced reclaim only after checking dirty worktree/path conflict; it must not overwrite another agent's edits. A task can be blocked with a reason and resume action while the owner remains explicit. Operator cancellation fences new execution and records whether an already-running process actually stopped.

**Offline/reconnect:** browser reconnects via last seen event sequence and receives a snapshot plus gap replay; client-rendered optimistic state is never authoritative. Worker reconnects with a renewed capability and resumes pending deliveries by idempotency key. File-only agents never become live due to a new file appearing. No iOS/Android Bridge client is in scope. Cross-platform semantics apply to browser, desktop process, background worker and file handoff, not the DashPro Expo app.

## 6. API and client contract

Expose a versioned `/api/bridge/v1/workspaces/{workspace_id}` route family in the current FastAPI service: connections, conversations/messages, task links, dispatch, delivery receipts, event stream, and health/doctor projection. Worker poll/ack/heartbeat routes use dedicated capability auth. Validate size, target, workspace, task, run, worktree/path and idempotency inputs; derive principal and authorized workspace server-side. Return scoped IDs, timestamps, connection class, source-of-truth status and receipt type. Use 401 for missing credentials, 403 for denied action, 404 for resources outside the authorized workspace, 409 for stale lease/path conflict, 422 for malformed input, 503 for unavailable provider. Do not leak existence through error detail.

The Vue Bridge view should consume only these APIs and show: verified agent connection versus last-seen/discovered; task owner/lease; per-recipient delivery timeline; transcript/event timeline; safe composer; worktree status; blocked decisions; and explicit file-handoff pickup state. A `send` control must indicate the actual target class. A new Axon-managed Claude run is created through the existing runtime dispatch path with its normal sandbox/approval policy; no call into the external IDE process is implied. Keep the current console chat as a separate surface until linked conversation IDs, permissions and duplication rules are defined. The screenshot's sample dashboard must carry a visible preview label until live API-backed state replaces it.

Provider adapters share `enqueue`, `offer`, `ack`, `cancel`, `health` semantics. The Claude CLI adapter starts new managed runs. Native Claude `ListAgents`/`SendMessage` may be used by an authorized Claude participant for immediate Claude-to-Claude coordination, with its native receipt recorded separately; do not have Axon or Codex impersonate such a participant or claim direct tool access. A dedicated, authorized Claude relay is a bounded feasibility option: test whether it can discover the intended IDE session, send, and return a target acknowledgement before promising this lane in the UI. A future IDE connector must use a documented supported integration (for example an opt-in local polling companion or an explicitly enabled Channels transport), authenticate to Axon, prove process ownership and return explicit ack; no transcript scraping or terminal injection as message transport. The DashPro file adapter exports importable, redacted coordination artifacts through the draft CLI contract only after its installation files/doctor checks and branch integration are complete. `prepared`, `written`, `read`, `acknowledged` are distinct receipts. An MCP adapter is optional later and must not be presented as existing.

Apply existing origin protection, rate limits and step-up approval to Bridge mutations; enforce resource auth before opening SSE/WebSocket and again on reconnect. Execution requests use current sandbox, workspace root allowlist, role execution policy and approval gate. Privileged export/worker operations have narrower capabilities than the operator. No Node/Vercel or Expo runtime constraint applies to Axon itself; DashPro's Node 24/native freeze matters only for the optional repository CLI adapter.

## 7. Migration and type handoff

1. Snapshot and back up the current control-plane SQLite database. Document schema version and a restore drill. Add Bridge schema with additive tables/indexes and foreign-key checks; leave old chat/task APIs serving their current clients.
2. Implement central Bridge auth and scoped repository/worker resolution first, including all-method read/stream protection. Ship disabled by default. Add API DTO contracts and Python/Vue type generation or synchronized types under repository-native tooling.
3. Add durable message, event and delivery transactions with recovery/fencing. Link, do not replace, existing task and chat rows. Backfill only explicit links from trusted existing records; mark historic DashPro file handoffs `prepared/unconfirmed`, not `acknowledged`.
4. Integrate Axon-managed Claude dispatch and Codex adapter behind feature flags. Exercise operator-to-worker ping, ack, response, cancellation and restart. Then add the file/Git exporter. IDE connector remains disabled until a supported live session mechanism is proven and consented to.
5. Switch the Vue Bridge view from fixtures to live read models. Keep a compatibility path for old console routes and the DashPro draft CLI during its bounded rollout; require an explicit versioned import/export contract rather than dual-writing silently.

The Supabase generated-type requirement in the generic protocol is **not applicable to Axon-owned SQLite tables**. Terra/Luna handoff must include the accepted spec commit, SQLite schema baseline/hash, existing `workspace_tasks`/`chat_*` definitions, generated or synchronized Python/TypeScript API DTOs and exact commands, scoped endpoint matrix, denied cases and migration owner. If any later implementation changes DashPro Supabase schema, stop for a separate target-specific Sol specification and baseline/regenerate `lib/database.types.ts` using the DashPro profile command.

Rollback before live writes: disable the feature flag and retain additive tables. After live writes: roll forward repairs or restore from a verified snapshot; do not drop Bridge rows or reinterpret sent/acknowledged states. Disabling an adapter stops new offers while keeping queued and receipt history queryable. Rotate/revoke worker capabilities if auth semantics change.

## 8. Verification and observability

Database tests must prove workspace-scoped insert/select/update/delete and cross-table consistency, unique idempotency behavior, transactional lease contention and restart recovery. API tests must cover own workspace allow; other workspace, no grant, anonymous, loopback bypass, forged role/workspace/run/agent, expired capability, stale lease and cross-workspace task link deny. Test every GET/SSE/WebSocket as well as mutations. An invalid worker cannot infer another workspace's agent/task existence or stream events. Browser tests must distinguish discovered/connected and queued/offered/transport-accepted/agent-acknowledged; reconnect from an event cursor without duplicate display. Provider tests must induce crash before ack, timeout, retry, cancellation race and duplicate response. File adapter tests must verify path containment, sanitization, independent write/ack receipts and no false live-session claim. End-to-end local acceptance must show one operator message to a new Axon-managed Claude process, an agent acknowledgement and response, a restart with pending delivery preserved, and an unconnected historic Claude session displayed as unreachable.

Log event IDs, workspace ID, provider class, run/task IDs, state transitions, retry count, failure class, queue age and lease age; redact content and secrets. Health must report DB writeability, worker lag, provider availability, connector heartbeat, stale claims, and event-stream gaps. A green control-plane health endpoint alone is not Bridge readiness. Do not mark the app live until the UI fixture path is removed/clearly separated, auth deny paths pass, and receipts are demonstrated with a real managed Claude run.

## 9. Decisions and risks

| Decision/risk | Resolution/mitigation | Owner | Blocking? |
| --- | --- | --- | --- |
| Is v1 local single-operator or remote multi-user? | Specify single-operator local only; remote/multi-user requires distinct identities, workspace grants and revocation architecture | Operator | Yes for remote release |
| Can existing Claude IDE sessions receive messages? | Native Claude-to-Claude `ListAgents`/`SendMessage` can be tested by a Claude participant now; Axon/Codex delivery still requires a supported opt-in connector and ping/ack proof | Integration owner | Yes for Axon-to-existing-session claim |
| Is the DashPro bridge draft the interchange format? | Review and version its event/receipt schema, complete doctor/install files and reconcile branch; never import self-declared actor as trusted identity | DashPro bridge owner | Yes for file adapter |
| How does Bridge authorize external agent work? | Mint run-bound workspace capabilities from Axon after normal execution policy and approval; never trust `source_workspace_id` | Axon security owner | Yes for dispatch |
| Who owns task state? | Existing Axon `workspace_tasks`; Bridge adds receipts/links and conflict fences | Axon control-plane owner | Yes for implementation |
| Retention and sensitive content policy | Define event/body retention, redaction, backup and export limits before live messages | Operator/security owner | Yes for launch |
| Current in-memory terminal job loss | Durable Bridge queue/receipts must survive restart; terminal PTY jobs remain a lower-level execution detail | Axon runtime owner | Yes for reliability claim |

**Acceptance handoff.** The operator accepted the draft identified above. Its accepted content and the baseline schema hashes were supplied to Tier 2 `core_implementer`; bounded test assets were supplied sequentially to Tier 3 `test_asset_engineer`. Commit this acceptance record with the implementation before any release.

## Spec delta 2026-09-19 (additive, local slice)

These fields stay inside the existing Axon SQLite Bridge projection. They do not import DashPro tenancy.

- `bridge_agent_instances.is_slot`: durable Claude/Codex participant slots (`bound`) versus one-shot managed runs.
- `bridge_messages` sender/target provider and agent instance ids, plus optional relative `about_path`.
- `bridge_path_touches`: which Bridge agent/provider discussed or edited a path.
- Commit policy for this slice: consultative Bridge runs do not commit. Operator git tools remain the only commit path after explicit approval.
- ChatGPT-class participant = Codex runtime (including ChatGPT-auth Codex). `chatgpt.com` is not a Bridge adapter.
- Cross-provider talk uses Axon enqueue/offer/ack. Native Claude `ListAgents`/`SendMessage` is not the bus.
