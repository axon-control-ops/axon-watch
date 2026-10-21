# Axon Bridge local slice: operating status

The accepted [Sol specification](axon-bridge-sol-spec-2026-09-14.md) has an opt-in implementation in Axon Watch's FastAPI/SQLite control plane and Vue console.

## Live now (local operator only)

- Join **Axon-managed Claude and Codex slots** for an enabled workspace (`POST /api/bridge/v1/workspaces/{id}/participants`).
- Send an ask/tell message from one slot to the other on the **Axon bus** (`POST …/messages`). Claude does not call Codex tools; Codex does not call Claude `ListAgents`/`SendMessage`.
- Persist sender/target provider + agent instance, optional relative `about_path`, delivery receipts, and path attribution (`discussed`).
- Commit gate is refused by default: consultative Bridge runs do not commit. The UI shows **Do not commit** with reasons.
- Existing **new consultative Claude run** dispatch remains available.

ChatGPT-class in this slice means the **Codex runtime** (including ChatGPT-auth Codex). `chatgpt.com` is not connected.

## Phase 1 operations centre

The Bridge snapshot now carries a read-only operations projection used by the console's morning brief:

- **Capability-aware assignment:** a bound slot is assignable only when its managed runtime is available and authenticated, its probe is fresh, and the required MCP tool IDs are present. A rejected assignment returns the missing capabilities, exact remediation and any verified alternative worker. Claude IDE and ChatGPT web presence remain explicitly presence-only.
- **Evidence-backed briefing:** the executive summary, per-agent objectives/results/challenges/next actions, dependency waits, collaborators, recent conversations, delivery outcomes and operator action inbox are rebuilt from persisted Bridge tasks, events, messages and delivery receipts. Each action explains why it matters, blocked work, who is waiting, safe choices and the effect of postponing it. The browser refreshes this read-only snapshot every 30 seconds and retains a manual refresh action.
- **Git preflight:** local Git inspection remains read-only. It shows branch/upstream divergence, conflicts, renames, deletions, candidate staged contents and searchable/filterable staged, unstaged and untracked path groups. It also inspects relative imports in staged JavaScript/TypeScript/Vue sources. If a staged source imports a changed local dependency outside the staged set, the snapshot reports `staged_dependency_missing` and automatic repair retries remain disabled.
- **GitHub observation:** when `origin` is a GitHub repository and an authenticated `gh` CLI is available, Bridge queries only the open pull request for the checked-out branch and its check roll-up. The console displays reported author, requested reviewers, merge state, review decision and current checks. Missing credentials, no current PR and unavailable data are reported rather than inferred. Branch protection is not inferred from the clone.
- **Safety ledger:** set `AXON_WATCH_SAFETY_LEDGER_PATH` to an existing regular file that the control-plane service account can read and write. A missing, non-file or inaccessible target is reported as degraded with the repair action; unsafe automation stays disabled.

Phase 1 semi-autonomy is deliberately bounded. Bridge may refresh projections, classify readiness and persist delivery receipts. Binding workers, dispatching work, staging files and starting a delivery remain operator actions. Commit, push, merge, deploy, secret access, external publication and destructive filesystem or database actions are denied by this slice.

## Still unconnected / not live

- Existing Claude IDE sessions remain `unconnected` until a ping/ack connector is proven.
- ChatGPT GUI, Cursor GUI, and auto-commit are out of scope.
- A returned CLI body is `responded`, never `agent_acknowledged`.
- File/Git `prepared`/`written` handoffs from the separate DashPro draft are not delivery.

## Enabling a local test

Set `AXON_WATCH_AUTH_MODE=local_token` and a nonempty `AXON_WATCH_OPERATOR_TOKEN` (or use a valid desktop session). Set `AXON_WATCH_BRIDGE_ENABLED=1` and `AXON_WATCH_BRIDGE_WORKSPACE_IDS` to the exact IDs of bound workspaces that this local operator may use. Keep the public base URL on loopback and do not enable this slice on a remotely reachable control plane. The route checks these requirements on every GET and POST and rejects anonymous and loopback-bypass identities. The feature remains disabled by default.

Open the Bridge tab in the console. Join Claude and Codex, then send an Axon-bus message, or start a new consultative Claude run. It cannot resume or message an IDE Claude session. Delivery states `queued`, `offered`, `transport_accepted`, `agent_acknowledged`, `responded`, `failed`, and `acknowledgement_unknown` are listed; this slice never writes `agent_acknowledged`. A returned CLI reply is `responded`.

An isolated local API smoke test on 2026-09-14 returned HTTP 200, `runtime_id=claude_local`, `status=responded`, and the requested `AXON_BRIDGE_PONG` through a new managed Claude run. A subsequent snapshot returned the persisted delivery and five events. This did not restart or alter the public Axon service.

## Remaining before broader release

1. Prove an opt-in connector to a specific existing Claude IDE session with a target-level ping, acknowledgement, expiry, and revocation. Until then the UI must show those sessions as unconnected. Native Claude-to-Claude `ListAgents`/`SendMessage` is a separate Claude-side capability, not an Axon/Codex inbox.
2. Replace the current runtime/MCP readiness projection with durable per-worker capability and permission receipts; add explicit ack/cancel/heartbeat routes, retry fencing, event-cursor replay, retention/redaction, and backup/restore verification. The current synchronous managed-run call has no independent worker acknowledgement and must not automatically retry an uncertain offer.
3. Complete task acceptance and path-conflict coordination before granting agents execution ownership; the current task view is read-only and the composer is consultative.
4. Design distinct operator identities, workspace grants, and revocation before exposing Bridge on the public/tunnel deployment. The current local-token identity is deliberately insufficient for a remote multi-user service.
5. Reconcile and finish the separate DashPro file/Git bridge draft before calling file handoffs delivered. Its prepared/written receipts do not establish IDE-agent acknowledgement.
6. Add credential-backed branch-protection, reviewer, unresolved-comment and linked-issue queries before presenting those GitHub fields as known. The current projection intentionally stops at the open current-branch PR and check roll-up.

The scope and rollout boundaries above are narrower than the full accepted specification. Do not label the existing Claude IDE sessions connected or deploy this slice remotely on the strength of the managed-run smoke test.
