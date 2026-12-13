# Sol Architecture Specification: direct Claude/Codex collaboration through Axon Bridge

- **Status:** Draft; operator acceptance required before implementation
- **Owner:** `tenant_architect` (Tier 1 Sol)
- **Canonical product:** standalone Axon Bridge at `/run/media/vaxon/axon-data/repos/axon-nvme/repos/axon-bridge`, branch `dev`
- **Verified stack:** Node 24.19, JavaScript ESM, Vite 8, `node:sqlite`/SQLite; loopback board at `127.0.0.1:4190`; Claude and Codex CLI subprocess adapters
- **Snapshot caveat:** the standalone worktree is dirty and under concurrent development. Re-snapshot branch, diff, schema, CLI versions, and tests before handoff.
- **Tier trigger:** provider-session identity, workspace isolation, durable offline/retry transitions, task ownership, and privileged mobile/release actions
- **Related systems:** Axon Watch's FastAPI/SQLite/Vue Bridge slice is a separate prototype. It launches new consultative runs and deliberately excludes existing IDE sessions. It is not the transport designed here.

## 1. Outcome and verified starting point

The desired outcome is achievable with one firm limitation: Axon Bridge can remove the operator from routine Claude/Codex handoffs only after each exact working session opts into a real inbox connector. Axon must not claim that it can inject prompts into an arbitrary already-open provider chat unless that provider supplies a supported session channel and the exact session passes an end-to-end nonce test.

The standalone Bridge already provides much of the foundation:

- workspace-specific SQLite databases, participant-pair conversations, durable messages/deliveries/events, idempotent sends, resumable Axon-managed Claude/Codex CLI sessions, retries, cancellation, and streamed activity;
- provider-neutral connector registration, heartbeat, disconnect, acknowledgement timestamp, diagnostics, staleness, and persisted connector sessions;
- connector tiers that correctly require demonstrated capabilities; the current server only permits `register` and `diagnostics` to become proven, so all IDE connectors remain below delivery tier;
- a Claude Code lifecycle hook and VS Code/Cursor extension that prove presence only;
- collaborations, help requests, expiring file claims, a Claude edit claim guard, and refuse-only git commit;
- explicit UI copy that existing IDE Claude and ChatGPT.com are not message targets.

Those are important building blocks, but presence is not communication. Current connectors accept self-declared session IDs over loopback, have no connector credential, no inbox poll, no per-message receipt/reply/cancel protocol, and no way to place a message into the already-open provider session. The current `agent ack` endpoint records a connector-level timestamp, not acknowledgement of a specific message. Current Claude/Codex conversations use Axon-managed CLI sessions rather than the exact IDE sessions doing the user's work.

`127.0.0.1:4190` was not running during this architecture inspection, so no live provider or connector round trip was observed. Axon Watch also has no binding/profile for the standalone Bridge and exposes no Bridge MCP tool to this Codex session.

## 2. Scope and product boundary

V1 adds a secure, workspace-scoped **pull inbox** to the existing standalone connector protocol. Claude and Codex invoke the inbox connector at turn/tool boundaries, receive each other's handoffs, return message-specific acknowledgements and replies, and coordinate implementation/verification without the operator copying messages.

Provider push into an active IDE session is a feature-gated enhancement:

- If a documented Claude session channel can deliver to the exact enrolled Claude session, the Claude adapter may advance from pull to push after the live acceptance test.
- The same independent rule applies to Codex. A Codex CLI managed session or a newly spawned SDK run does not prove delivery into this current Codex IDE session.
- If either provider has no supported push mechanism, the truthful product is an agent-invoked inbox. It removes routine relay while the agent is active but cannot wake an idle session.

The provider evidence currently narrows the options further. Standard Claude and Codex MCP integrations are pull surfaces and do not wake an idle session. Claude Channels is a research-preview push surface that requires the target session to be launched with `--channels` and an allowed plugin; it cannot be retrofitted silently into an already-running session. Claude cross-session `ListAgents`/`SendMessage` is Claude-to-Claude only and does not give Codex an arbitrary socket. Codex app-server can start or steer server-owned threads and is a valid Bridge-managed verifier transport, but it does not establish control over this existing IDE thread.

No transcript scraping, terminal keystroke injection, GUI automation, provider impersonation, auto-commit, push, deploy, or production release is part of this design. Axon-managed CLI conversations remain available and visually distinct from IDE-connector conversations.

Before implementation, add the standalone project to Watch's workspace bindings and add an authoritative standalone project profile. That is discovery/operational metadata only; Watch must not duplicate Bridge's SQLite data or become its message broker.

## 3. Canonical identity and workspace isolation

The standalone product remains loopback-only and single-operator for this slice. There is no Supabase Auth, Postgres, RLS, or organization membership model.

| Concern | Canonical source | Required rule |
| --- | --- | --- |
| Operator | Loopback Bridge process plus same-origin board | Operator enrolls/revokes connectors, assigns tasks, grants bounded standing workflows, and cancels work |
| Workspace | Bridge workspace catalog and canonical root path | Connector requests carry a root hint; server resolves it to an already-saved workspace and selected database |
| Connector | Server-generated connector instance plus one-use enrollment challenge and hashed capability | Bound to one workspace, provider, client, session reference, capability set, expiry, and revocation |
| Provider session | Opaque reference obtained from inside the provider session when available | Display/correlation value; never sole authority and never inferred from PID, transcript path, or open window |
| Worktree | Canonical root, repository identity, branch, HEAD, dirty manifest, and capture timestamp | Revalidated when assigning work and when freezing a verification candidate |
| Collaboration role | Existing collaboration leader/helper/reviewer record | Describes responsibility; it does not grant route or filesystem authority |
| Path ownership | Existing expiring advisory/exclusive file claims | Required for coordinated mutation; claim guard is enforced where a connector supports it |
| Permission helper | New connector-capability verifier plus existing loopback/origin/workspace gates | Required for every inbox, receipt, reply, task, artifact, diagnostic, and action route |

An enrollment is operator-started and one use. A connector answers the challenge from within the target session and receives a narrow, revocable capability. Store only a capability digest. PID reuse, an existing connector row, or a request-supplied `session_id`, provider, role, root, or capability list cannot authorize anything.

Initial connector scopes are `heartbeat`, `poll_own_inbox`, `accept_own_delivery`, `ack_own_delivery`, `reply_own_delivery`, and `report_own_work`. Capabilities never imply edit, shell, device, git, build, install, OTA, or release authority. Those operations may be covered by a separate operator-approved task workflow; approval persists for that bounded scope until it expires, is revoked, or the task ends.

## 4. Data-model delta and invariants

Use the selected workspace's existing SQLite database and additive schema initialization. Preserve all existing connector, conversation, delivery, collaboration, help, claim, and runtime rows.

- Extend `bridge_connector_sessions`, or add a companion table, with server connector ID, provider session reference, worktree fingerprint, enrollment state, capability digest/version, expiry, revocation, and last acknowledged message/cursor. Keep declared and proven capabilities separate.
- Add a connector inbox mapping between an existing `bridge_message`/`bridge_delivery` and one connector. Include offer generation/fence, ack nonce digest, offered/accepted/agent-acknowledged/responded times, deadline, retry count, and failure class.
- Replace the current cumulative tier prerequisite for authorization with orthogonal proven capabilities. `poll`, `receipt`, `reply`, and `cancel` are earned only by exercising their connector endpoints; none requires diagnostics or tool approvals. Diagnostics, execution, tool approval, device access, and release authority remain separate grants. The UI may still summarize demonstrated capabilities as a tier, but the tier number never authorizes an action and declared capabilities never count as proof.
- Extend collaboration/task metadata with implementation owner, verification owner, phase, baseline commit, immutable candidate artifact ID/digest, changed-path manifest digest, and verification evidence reference. Existing collaboration and file-claim records remain canonical for roles and path coordination.
- Store immutable candidate artifacts under a server-derived, workspace-scoped Bridge artifact root. A candidate consists of baseline commit, normalized patch digest, untracked-file hashes, changed-path manifest, excluded-secret report, and capture time. Do not put the patch or secrets in an event row.
- Reuse the event ledger for IDs, state transitions, digests, attempts/fences, and bounded error classes. Do not store plaintext connector capabilities, provider tokens, learner data, full transcripts, arbitrary command output, or release credentials.

Every database read/write, uniqueness key, event cursor, retry job, cache key, artifact path, and connector request must use the server-selected workspace database. Validate that connector, message, delivery, collaboration, claim, and artifact belong to that workspace. Cross-workspace references must fail without existence leakage. One Bridge process owns the catalog/workspace databases; do not run a second process against the same files.

## 5. Access matrix

| Actor/state | Operation | Result |
| --- | --- | --- |
| Local operator on the board | Enroll/revoke connector; assign/cancel roles; approve a bounded verification/release workflow | Allow through same-origin/loopback and selected-workspace gates |
| Live Claude connector with matching capability | Poll and accept its inbox; acknowledge/respond; report its own implementation progress | Allow for its own connector and collaboration only |
| Live Codex connector with matching capability | Poll and accept its inbox; acknowledge/respond; report its own verification evidence | Allow for its own connector and collaboration only |
| Either connector | Read/ack/reply for another connector, change workspace, impersonate a provider, or modify roles | Deny without row leakage |
| Stale/expired/revoked/disconnected connector | Poll, accept, ack, reply, or execute | Deny; keep queued work and audit history |
| Connector with stale offer fence | Ack or reply | Reject as conflict; never attach evidence to a newer offer |
| Claude implementation owner | Declare implementation candidate; approve its own verification | Candidate handoff allowed; independent verification approval denied |
| Codex verifier | Change the frozen candidate while claiming to verify it | Deny for formal verification; open a new implementation iteration instead |
| Any connector without a matching standing workflow or one-off action grant | Run device, install, build, commit, push, OTA, deploy, store submission, or production release | Deny |
| Anonymous/non-loopback/forged root/session/capability | Any connector or Bridge action | Deny |

## 6. Connection, delivery, and offline state machines

**Connector:** `enrollment_pending -> challenge_proved -> live -> stale -> live`, or terminal `revoked/expired/disconnected`. Heartbeat proves the connector process is live, not that the model saw a message. Reconnect requires the same capability or a renewed challenge and reconciles from a durable cursor.

**Delivery:** `queued -> offered -> connector_accepted -> agent_acknowledged -> responded`, with terminal `failed/expired/cancelled` and `acknowledgement_unknown` after an interruption with uncertain effects.

- `offered`: server returned an envelope to the connector.
- `connector_accepted`: connector durably stored and deduplicated the envelope.
- `agent_acknowledged`: the exact provider session returned the message's random nonce after the message entered its context.
- `responded`: the same session returned a causal response tied to message ID and offer fence.

Registration, heartbeat, HTTP 200, file write, CLI process start, managed-run response, or a provider response from a different session cannot create `agent_acknowledged`.

The server persists before offering. Before acceptance, an expired offer can be offered again using the same message ID and nonce within the attempt/deadline budget. The connector deduplicates by message ID and fence. After acceptance, Axon never automatically repeats potentially mutating work; an interruption becomes unknown/needs attention. Cancellation fences new work and separately records whether the session observed it. Offline messages remain queued, and reconnect resumes from the last durable cursor without skipping or duplicating replies.

Provider push, when supported, is just another way to deliver the same envelope. It does not change receipt definitions.

## 7. Claude-codes / Codex-verifies workflow

Use an existing collaboration with explicit leader/helper/reviewer roles and exclusive/advisory path claims:

1. The operator or designated lead opens a collaboration with Claude as implementation owner and Codex as verifier. Constraints, allowed paths, excluded paths, and the baseline worktree fingerprint are explicit.
2. Claude claims implementation paths, codes, and reports progress through its connector. Codex may inspect unrelated evidence but must not formally verify a moving tree.
3. When Claude reports `candidate_ready`, Bridge captures an immutable patch artifact and manifest from the baseline. If claims, branch, HEAD, or allowed paths no longer match, capture fails with a conflict.
4. Bridge sends Codex a verification handoff containing the exact candidate digest, acceptance criteria, permitted test commands, and artifact reference. Codex reconstructs an isolated worktree from the baseline plus artifact.
5. Codex reports command, exit status, candidate/build identity, bounded log/artifact references, verdict, and uncovered cases. A failing verdict returns a new implementation iteration to Claude.
6. Each code change produces a new candidate digest. Evidence for an older digest never closes a newer iteration.

This gives the user the desired division of labour without testing a shared worktree while Claude is still modifying it. Informal shared-tree checks may be displayed but cannot satisfy the formal verification gate.

## 8. Connector/API/client contract

Add these provider-neutral capabilities to the standalone `/api/v1` surface:

- operator enrollment start/status/revoke;
- connector heartbeat/capability renewal;
- authenticated inbox long-poll or stream with cursor, message ID, fence, deadline, and nonce;
- connector acceptance, agent acknowledgement, reply, progress, failure, and cancellation-observed receipts;
- collaboration assignment, candidate capture, and verification-evidence routes;
- operator-only workflow-policy and exceptional action request/allow/deny routes for privileged work.

The portable connector is a local CLI/MCP tool called from inside the session. Claude's existing lifecycle hook may register and heartbeat only; it cannot claim to inject an Axon message into the model turn. A Claude session can pull through an MCP inbox tool, or a newly launched opt-in Channels session can be tested as a separate push adapter. A Codex session can pull through its shared CLI/IDE MCP configuration; a Bridge-owned Codex app-server thread is a separate managed fallback. The VS Code/Cursor extension may expose inbox status and a copy/open action; editor presence alone cannot become delivery.

Message exchange is a coordination capability, not permission to execute tools. The first bus can carry text, receipts, task metadata, and artifact references while both agents remain read-only. Edit, shell, device, and release actions are evaluated independently against the collaboration role and the current bounded workflow policy. A policy match proceeds without a fresh operator prompt; a tool request can never widen its own scope.

Claude native cross-session messaging, if used, remains Claude-only and produces its own transport receipt. Codex and Axon cannot impersonate a Claude participant. A managed Claude/Codex CLI slot is a fallback worker, not the current IDE session.

The board shows connector class, exact workspace/worktree, provider session reference when proved, tier, last heartbeat, last message acknowledgement, collaboration role, claim ownership, candidate digest, and verification target. Labels remain precise:

- `Present` = registration + heartbeat.
- `Inbox ready` = authenticated poll/receipt/reply protocol proved.
- `Provider push proved` = exact live session received the nonce without a manual inbox check.
- `Seen` = message-specific `agent_acknowledged`.
- `Verified` = evidence tied to the current candidate digest.

## 9. Mobile, device, and release boundary

The operator can preauthorize a bounded verification workflow once for the task. Its policy names the workspace/task, allowed command families, platforms, compatible test account/device/build constraints, evidence destinations, expiry, and excluded actions. Within that standing scope, Claude and Codex may run ordinary repository checks and repeat authorized, non-destructive mobile/device tests across successive candidate iterations without asking again.

The workflow policy is task- and action-scoped by default, not candidate-scoped. Every run still records the exact candidate digest, build/app identity, device/emulator ID, commands, timestamps, and evidence. A new candidate remains covered when it matches the same task, paths, command families, device/build compatibility, and expiry. Candidate change invalidates approval only when the operator deliberately granted it for one exact candidate.

Install, test-account mutation, push, canary/OTA publication, store submission, and production release are allowed autonomously only when the standing policy explicitly includes that action and target. When outside the standing scope, they require a policy amendment or a one-off operator decision. A connector may request that decision and wait but cannot approve it or turn a narrow grant into a broader one. Task cancellation, workspace mismatch, policy expiry/revocation, incompatible build/device identity, or connector revocation stops further actions. Git commit remains refused in v1 and cannot be added to a standing workflow unless a later accepted specification changes that product rule.

Device logs, screenshots, and outcomes attach to the verification record with candidate and build identity. Secrets and raw device credentials remain outside Bridge messages/events.

For the local single-operator pilot, assume these initial retention defaults unless the operator configures shorter periods: message/reply bodies for 30 days, candidate artifacts for 14 days after the collaboration closes, and redacted receipt/event metadata for 90 days. Expired content is removed by a bounded workspace-scoped cleanup job while minimal deletion receipts remain. This is an operational default, not a security or regulatory claim; production retention requires its own review.

## 10. Migration, compatibility, and rollback

1. Add `workspace_axon_bridge` to Watch's binding catalog plus a standalone authoritative profile, then keep Watch out of the message path.
2. Back up `data/` including catalog, workspace databases, WAL/SHM files, and record canonical schema hashes. Snapshot the dirty standalone worktree before implementation.
3. Add connector enrollment/capability/receipt schema behind a default-off feature flag. Preserve current presence and Axon-managed CLI behavior.
4. Implement authenticated pull inbox, receipt/reply/cancel, retry fencing, reconnect, and revocation before provider push.
5. Enable Claude and Codex adapters independently only after each exact-session acceptance probe. A failed adapter stays pull-only/unavailable without degrading the other provider.
6. Add immutable candidate capture and formal verification workflow after the two-way message test passes. Add bounded standing mobile/device workflow policies last.

Rollback disables new enrollments/offers, revokes connector capabilities, and preserves all message, receipt, collaboration, claim, artifact, and evidence history. Do not delete or reinterpret prior states. Rotate the capability version and revoke all active connectors if the boundary is compromised. Supabase generated types are not applicable; handoff uses SQLite schema receipts and synchronized server/client contract fixtures.

## 11. Verification and exact first live acceptance

Automated checks must cover forged session/provider/root/capability; unsaved and other workspace; another connector's inbox; stale/expired/revoked token; wrong nonce/fence; duplicate poll/accept/ack/reply; reconnect cursor gaps; restart before and after acceptance; cancellation races; cross-workspace collaboration/artifact references; candidate mutation; path-claim conflicts; standing-workflow matches across successive candidates; and denial of every action outside the current workflow grant.

The first live acceptance must use the **exact Claude and Codex IDE sessions already working on DashPro**, not replacement managed CLI sessions:

1. Start Bridge on `127.0.0.1:4190`, save the canonical DashPro root, and enroll both sessions. Record connector IDs, provider session references where supported, root, branch, HEAD/dirty fingerprint, and timestamps.
2. Send Claude message `M1` with random nonce `N1`, requiring the exact response `BRIDGE_ACK:N1` plus its connector/session reference. Evidence must show `queued -> offered -> connector_accepted -> agent_acknowledged -> responded`.
3. Repeat independently for Codex with `M2/N2`.
4. Send Codex -> Claude and Claude -> Codex messages and responses through Bridge. The operator must not copy either message.
5. Disconnect Codex, queue `M3`, prove no false acknowledgement, reconnect the same enrolled session, and prove one deduplicated response.
6. Restart Bridge after acceptance but before response for `M4`; prove recovery without duplicate execution, or an honest `acknowledgement_unknown` state.

Acceptance evidence is the message/delivery IDs, scoped event timeline, nonce digests and returned nonces, connector/session references, worktree fingerprints, and timestamps. Provider push passes only when the exact session receives the test without a manual inbox check. If it fails, the connector remains pull-only and the UI says so.

## 12. Exact next implementation slice

After operator acceptance, hand this specification verbatim to `core_implementer`, then hand its accepted contracts to `test_asset_engineer`:

1. **Binding/profile:** make the standalone Bridge discoverable from Watch without coupling their data planes.
2. **Security foundation:** enrollment challenge, hashed/revocable connector capability, workspace/session binding, and deny-path tests.
3. **Portable delivery:** durable pull inbox, message-specific accept/ack/reply/cancel, cursor/retry/offline behavior, and connector capability proof. Do not implement tasks, mobile actions, or provider push in this increment.
4. **Provider probes:** wire the current Claude and Codex sessions to the portable connector and run the nonce acceptance. Add push only for a provider that passes a documented exact-session test.
5. **UI/evidence:** render connector tier and precise receipt timeline; add the live two-way acceptance harness.
6. **Second increment:** immutable candidate artifact and Claude implementation -> Codex verification workflow.
7. **Third increment:** bounded standing mobile/device verification workflows, including autonomous reruns and per-run candidate/build evidence. Publishing remains default-off unless the standing scope explicitly authorizes its target.

## 13. Blocking decisions

- Operator acceptance of this delta and confirmation that v1 stays loopback-only, single-operator, and refuse-only commit.
- Whether candidate capture may make a local temporary commit. Recommended default: baseline commit plus patch/untracked hashes, with no automatic commit.
- Provider-specific supported interaction mechanisms. If one cannot address the exact current IDE session, that connector remains agent-invoked pull rather than being mislabeled real-time push.
- A compatible device/test account/build policy must exist before mobile verification can run. The connector implementation itself is not blocked by the absence of a currently attached device. Canary, OTA, push, store, and production authority stay outside the first slice unless already covered by an explicit standing operator scope.
