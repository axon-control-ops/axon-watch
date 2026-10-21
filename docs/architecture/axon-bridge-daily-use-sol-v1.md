# Sol Architecture Specification: dependable daily Conversations

- **Status:** Draft; operator acceptance required before Terra or Luna work
- **Owner:** `tenant_architect` (Tier 1 Sol)
- **Target:** standalone Axon Bridge at `/run/media/vaxon/axon-data/repos/axon-nvme/repos/axon-bridge`, branch `dev`, HEAD `9a663471a5162f74aee33852d309712de39b28af`
- **Verified stack:** Node 24.19, JavaScript ESM, Vite 8.1.3, `node:sqlite`/SQLite 3.53.4, loopback web app on `127.0.0.1:4190`; Claude and Codex CLI subprocesses
- **Version receipt:** the worktree is dirty and changing concurrently. At 2026-09-21 05:43 UTC, tracked diff SHA-256 was `8af34deb68dc3b266f3f22b19c12f6e41137be17b329c7df4dfb76678b5cc5d6`. Re-snapshot before implementation.

## 1. Problem and boundaries

The operator needs Conversations to survive long work and restarts, preserve drafts/history and reading position, show truthful progress and outcomes, and execute authorized skills and tasks reliably. The screenshots’ timeout and “Complete” versus “INCOMPLETE” conflict are credible symptoms. Source confirms an absolute 60-second CLI timeout despite a 10-minute delivery deadline, plus Claude Execute’s `acceptEdits` combined with `--permission-prompts none`, which denies approval-gated commands. “100% remaining” must be labeled by its actual source: the available meter is CLI quota, not model context. Current source renders `responded` as “Complete,” even though that only proves a reply arrived.

Scope: delivery lifecycle, safe recovery, permission decision path, truthful labels, Markdown table layout, and regression coverage for workspace/draft/scroll isolation. Preserve loopback-only operation, refusal of commits/pushes/deploys, existing dirty files, and bounded retries. No vendor GUI connection, broad permission grant, or tenant/auth redesign.

**Premise gate:** Watch’s `config/workspace-project-bindings.json` has no standalone Bridge binding or project profile. Proposed bootstrap is binding key `workspace_axon_bridge`, display `Axon Bridge`, root equal to the target path above, with authoritative target-local profile `config/agent-rules/axon-bridge.profile.json`. That profile must record the verified stack, single local operator, SQLite-per-saved-workspace design, no Supabase entities/RLS, modes/access levels, CLI transports, test/build commands, loopback restriction, and no-commit rule. This is a proposed profile, not an existing accepted one.

## 2. Canonical identity and tenancy

| Concern | Canonical source | Key/values |
| --- | --- | --- |
| Operator | Bridge’s local loopback operator surface | `operator`; no Supabase or external login |
| Workspace scope | Server catalog and active database | catalog `id`, canonical `root_path`, selected `active_id` |
| Agent | Server-seeded instance and proven connector session | `operator`, `claude-slot`, `codex-slot`; connector session ID |
| Membership | Not applicable | no membership lifecycle or multi-user tenant |
| Roles/permission | Server runtime policy | `plan/read_only`, `debug/diagnostics`, `execute/workspace_write` or expiring `full_access` |
| Trusted context | Server-selected database and captured delivery policy | never trust request-supplied actor, workspace, role, or approval claim |

This is workspace isolation for one local operator, not organization tenancy. `auth.uid()` and RLS do not apply. The server must validate stale `x-axon-workspace` requests and resolve connector workspace roots through the saved catalog. The client’s workspace selection and visible controls are not authority.

## 3. Data model and isolation invariants

The root catalog lives in `data/bridge.sqlite`; each additional workspace has its own SQLite database under `data/workspaces/`. Messages, deliveries, events, runtime/session IDs, settings, grants, claims, and model preferences remain in the selected database. All reads/writes and SSE events must use that database and its server workspace ID. A workspace switch remains blocked while queued/running work or probes exist.

Read-only schema receipts: catalog schema SHA-256 `c94343eef5a6176fd01e7afc2ee069db9a2cb93e25e68bb78738a6a5864839ad`; currently selected `workspace_dashpro_import` database schema SHA-256 `70aeaf13e6f86512cd03fbe531db6695607438ddb08728932bab61003cf29d7c`. Both have `user_version=0`; the differing schemas reflect current additive initialization state. Physical-file hashes are unsuitable as stable baseline receipts while WAL is active. Baseline and post-change receipts should hash canonical `sqlite_master` SQL plus `PRAGMA table_info`, indexes, and foreign-key lists for every affected database, and report backup/WAL handling.

Existing delivery columns already include `effect_state`, `recovery_action`, `needs_operator_reason`, `attempt_history_json`, session ID, deadline, and provenance. No Supabase generated TypeScript entities or generation command exist; those handoff requirements are inapplicable. Any new approval persistence needs a specific, accepted SQLite migration design; do not repurpose expiring Full Access grants as command approvals.

Keep transcripts, drafts, and activity details out of approval logs. Approval audit may store a bounded command digest/summary, decision, workspace, delivery, expiry, and actor, without secrets or full tool output.

## 4. Access matrix

| Actor/context | Operation | Result and layer |
| --- | --- | --- |
| Local operator, selected workspace | Read its history, drafts, settings; send/cancel/recover | Allowed through loopback/origin check and active database |
| Stale browser tab or another workspace ID | Send, recover, stream, or mutate selected workspace | 409/deny at HTTP boundary; no cross-workspace effect |
| Connector registered for saved root | Presence/claim routes for its own root | Allowed only through server catalog resolution; no chat-delivery authority from presence |
| Unregistered/stale connector | Claim acknowledgement, delivery, or approval capability | Denied; declarations alone are not proof |
| Plan/read-only worker | Read | Allowed inside confinement; edits and commands requiring approval denied |
| Execute/workspace-write worker | Edit permitted source, run explicitly approved exact command | Allowed only within effective policy and OS confinement |
| Any worker/request | Git commit/push/deploy, forbidden paths, network fetcher bypass | Hard denied at policy/wrapper/confinement layers; approval cannot unlock |
| Timed-out delivery with uncertain effects | Automatic replay | Denied; park for operator recovery |
| Any client supplying actor, role, policy, approval, or workspace identity | Elevate privileges | Ignore/deny; use server-recorded state |

## 5. State transitions and recovery

A delivery follows queued → claimed/transport accepted → responded, failed, cancelled, or `needs_operator`. Progress must remain durable and stream to the selected workspace. The provider process should use a bounded idle timeout reset by genuine progress, capped by the delivery’s existing 10-minute deadline; startup silence and absolute deadline still terminate. Do not simply raise a global timeout. Preserve the provider session ID as soon as its event proves it, so a crash after progress can resume the same session.

Before replaying after timeout or restart, classify durable tool events and partial output. Safe automatic replay is limited to proven no-effect or read-only attempts within attempt/deadline bounds. Shell commands, edits, unknown tools, missing events, and partial responses park. “Resume” continues the same provider session with an instruction to inspect current state and avoid repeated work; “Retry safely” is offered only when evidence permits; “Keep partial reply” must remain visibly partial, not become “Complete”; “Mark blocked” preserves history. `recoverExpiredDeliveries` must apply the same effect gate as normal `offerMessage`, including legacy rows whose effect is unknown.

The client keeps drafts keyed by workspace and participant pair, leaves text intact on send failure, ignores stale SSE, and retains DOM nodes/scroll position when reading older messages. A refresh or workspace switch must not turn an uncertain turn into a new send.

## 6. API and client contract

Relevant routes: snapshot, conversation/message history, send, SSE stream, cancel, recover, settings, and workspace select/open. Existing idempotency keys remain mandatory for sends; recovery must be idempotent against the current delivery state and reject invalid/duplicate actions. A completed transport status means **“Reply received”**, not task completion. The UI must distinguish “Timed out,” “Needs attention,” “Partial reply kept,” “Blocked,” and “Reply received,” with any model-authored verdict shown separately. Tool progress is observed activity, not proof of successful completion.

Rename or explain the percentage meter as provider-reported **quota remaining for its window**. Do not call it context remaining or infer Codex quota where the CLI supplies none. Render Markdown tables with a usable minimum width and horizontal scrolling inside the reply, preserving readable columns at narrow widths rather than wrapping “Severity” into letter fragments.

For Claude Execute, an approval surface is necessary to run an operator-authorized test that currently prompts. The existing classifier/MCP prototype is not integrated; settings correctly refuse enabling it. Implement only a proven, fail-closed board round trip: exact command and workspace/delivery-bound nonce, one use and short expiry initially, explicit operator allow/deny, timeout/cancel as deny, and no wildcard or task/session grants in this phase. Retain `--disallowed-tools`, wrappers, bubblewrap, and hard-deny paths below it. Prove the installed Claude CLI accepts the broker invocation with a bounded fixture before exposing the setting. Codex `exec` has no proven mid-turn operator approval channel; do not render a fake Codex approval card. Its pre-authorization must be explicit and narrow, or show a truthful blocked state. Do not enable an arbitrary prefix allowlist as a shortcut.

## 7. Migration, compatibility, and handoff

1. Bootstrap the Watch binding and authoritative Bridge-local profile only after operator accepts their facts. Snapshot current target worktree and every affected SQLite schema.
2. Terra implements delivery timeout/restart recovery and truthful client/API semantics from this specification. If the approved exact-command broker requires persistence, first add only the accepted SQLite approval record and indexes, additive and default-off.
3. Luna adds focused unit/integration/browser tests and any approved migration/config synchronization after Terra’s implementation, then produces post-change schema receipts.
4. Preserve existing rows, workspace catalogs, provider sessions, and draft storage. Legacy deliveries with null effect state are unknown, never silently replayed. A feature-disabled broker reproduces current denial behavior.
5. Roll forward by disabling the broker and restoring prior timeout behavior if provider integration fails; do not delete delivery history or migrate backward destructively. Back up the full `data/` directory including catalog and workspace WAL files before schema changes.

Handoff must attach this accepted specification verbatim, accepted version, schema receipts, exact target profile/binding, access matrix, affected files/routes, deny-path cases, backup owner, and migration order. There is no Supabase type-generation receipt to attach.

## 8. Verification and observability

Run `npm test`, `npm run build`, and the existing Playwright composer/browser harness against isolated fixture databases. At this read-only snapshot, `npm test` passed **218/218** after a concurrent fix to `railStatus`; the earlier 29 DOM failures were transient and should not be reported as a current defect. The root agent reports build/browser checks passing separately.

Add focused cases for progress beyond 60 seconds but below the delivery deadline; true idle and deadline expiry; restart after an opaque command or missing events without replay; same-session resume; partial reply labels; denied, expired, duplicate, wrong-workspace, and hard-denied approvals; exact-command approval actually reaching Claude; Codex approval unavailability; draft/history/scroll preservation across refresh, SSE, and workspace switches; quota versus context copy; and readable severity tables at desktop and narrow widths. Verify no `agent_acknowledged` without real evidence and no commit/push/deploy path.

Telemetry should expose delivery ID, workspace ID, status, attempt count, deadline, effect class, approval decision reason, and provider session presence—not transcript text, secrets, or arbitrary command output. Acceptance requires a bounded real Claude CLI probe for the permission path and browser proof for the visible states.

## 9. Blocking decisions and risks

| Decision/risk | Proposed resolution | Blocking? |
| --- | --- | --- |
| Missing Watch binding and target-local profile | Accept the concrete `workspace_axon_bridge` binding and profile facts above | **Yes** |
| Specification status | Operator marks an exact version Accepted; this draft cannot self-accept | **Yes** |
| Approval persistence and CLI integration | Accept the narrow exact-command, once-only design; prove a real Claude round trip before enabling | **Yes for that feature** |
| Current dirty/moving worktree | Re-snapshot and preserve all existing changes before Terra/Luna edits | Yes at handoff |
| Supabase type handoff premise | Mark not applicable and use native SQLite schema receipts | Resolved by target evidence |
| Broader tenancy/auth or vendor GUI connections | Excluded from this change | No |

No application or configuration files were changed in this architecture pass.
