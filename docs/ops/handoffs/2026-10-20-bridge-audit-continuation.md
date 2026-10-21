# Axon Bridge feature read-only audit continuation

## Current resume point

- Objective and latest operator steering: operator asked (this Bridge conversation) for a
  `/code-verifier` + `/app-flow-auditor`-style read-only, end-to-end audit reporting confirmed
  bugs, missing logic, broken journeys and improvement opportunities with file-level evidence,
  severity and a prioritized fix plan, distinguishing verified findings from suggestions. No
  commit, push, stage or runtime mutation was authorized or performed.
- App, repository, worktree, branch, HEAD: Axon Watch at
  `/run/media/vaxon/axon-data/repos/axon-nvme/repos/axon-watch`, branch `dev`, HEAD `09db8c64`
  (unchanged by this turn).
- Previous agent/session: a prior Codex-slot turn in this same Bridge conversation replied
  "insufficient evidence" to an unrelated `/axon-bridge-super-review` request (no linked reply
  existed). This Claude turn is the first to actually run the requested audit.
- Next owner and exact next action: operator review of the findings below. No further Bridge
  agent action is pending; this record exists so the next audit pass does not re-derive the
  pickup state or re-walk files already read here.

## Pickup receipt

- Pickup timestamp: 2026-10-20 (this turn). Source references: `AGENTS.md`,
  `config/agent-rules/multi-tenant-ai-agent-protocol.md`, prior handoff
  `2026-10-17-axon-bridge-operations-centre-continuation.md` (unrelated feature-implementation
  task, not this audit), this Bridge conversation's operator messages.
- Checks performed to reconcile state: confirmed the worktree's dirty/untracked file set is
  byte-for-byte the same as the 2026-10-17 08:48 SAST handoff (same HEAD, same modified and
  untracked paths) — i.e. no new local changes since that prior feature pass. Confirmed no
  handoff or evidence existed yet for the audit request itself.
- Scope actually covered (not literally "the whole project"): the active, uncommitted Axon
  Bridge backend feature (`services/control-plane/app/bridge/*`, `app/routes/bridge.py`,
  `app/workspace_delivery/borrowed_document_assets.py`) plus the tracked files the dirty diff
  touches (`sandbox_preview.py`, `routes/__init__.py`, `verifier_runner.py`,
  `changed_paths.py`) and the matching frontend (`bridge-api.ts`, `AxonBridgePanel.vue`). This
  was chosen as the highest-risk, most recently touched surface given the size of the full
  repository (console-web app broadly, android/, supabase/, registration/delivery flows, etc.
  were **not** audited this turn).

## Findings (read-only; nothing in the repo was changed)

1. **Confirmed — misleading dispatch-readiness diagnostics (medium severity).**
   `services/control-plane/app/bridge/projections.py:217-279` (`assignment_guard`). The
   `missing` fallback branch (`if not missing: missing = sorted({... candidate["missing"] ...})`)
   is unreachable whenever any candidate slot exists: `required` always contains
   `_BASELINE_CAPABILITIES`, and a non-assignable candidate's `capabilities` list is always `[]`
   (`_managed_agent_projection` only populates it when `availability == "assignable"`), so
   `missing` is computed as exactly `required` and is never empty — the detailed, actionable
   per-candidate reasons (e.g. `claude_authenticated_runtime`, `claude_runtime_binary`,
   `fresh_presence_receipt`) never surface. This is the payload returned to the operator UI on a
   409 from `POST .../dispatch` and `POST .../messages`, and to `GET .../assignment-readiness`.
   An operator blocked on "runtime not authenticated" instead sees the generic, always-true
   `["workspace_files.read", "runtime.status"]`. Existing tests
   (`tests/test_axon_bridge_operations.py:49,63,82,133`) only assert the generic baseline
   strings appear, so they pass without exercising the richer path — confirming this is latent,
   not covered.
   - Fix: when `candidates` is non-empty and none are assignable, union each candidate's own
     `missing` list (already computed per-candidate) into the response instead of only unioning
     `capabilities`.

2. **Design note — idempotency key namespace is shared across call types (low severity,
   worth a decision, not confirmed as exploitable).**
   `services/control-plane/app/bridge/store.py:41-59` (`queue_claude_delivery`) looks up an
   existing message by `workspace_id + idempotency_key` only, with no scoping by call type
   (direct Claude dispatch vs. slot-to-slot bus message in `collaboration.py:167-186`, which
   uses the same `bridge_messages.idempotency_key` uniqueness constraint). If a caller reused an
   idempotency key across a `dispatch` call and a `messages` call, behavior depends on incidental
   field equality rather than an explicit type check. Low practical risk since idempotency keys
   are caller-chosen and meant to be unique per intent, but worth either namespacing the key
   (e.g. prefixing by route) or asserting message "kind" explicitly in the conflict check.

3. **Verified clean — no bug found (ruled out during audit, noted so it isn't re-investigated).**
   `services/control-plane/app/workspace_delivery/borrowed_document_assets.py` stores its
   borrow-baseline manifest at `checkout.parent / ".axon-si-borrowed-assets.json"`. This looked
   like a possible cross-sandbox collision at first read, but
   `services/control-plane/app/safe_improvement/isolated_executor.py:217-218` creates `parent`
   via a fresh `tempfile.mkdtemp(...)` per isolation root, so each disposable checkout's parent
   directory is unique — no collision between concurrent runs. No fix needed.

4. **Verified clean — changed-path wiring is consistent.**
   The diff in `app/workspace_agents/verifier_runner.py` (now delegating to
   `app.workspace_delivery.changed_paths.list_changed_paths`) and the updated
   `app/workspace_delivery/changed_paths.py` (now also excluding
   `unchanged_borrowed_asset_paths`) call each other with matching signatures
   (`run_git(args, *, cwd)` vs. `run(args, cwd=...)`); no breakage found.

## Resume instructions

- First action for the next pass: either (a) have the operator confirm finding #1 is worth
  fixing and get explicit authorization to edit `projections.py` (this turn stayed read-only
  per the operator's "keep it read-only" instruction), or (b) continue the audit into the parts
  of the repository not yet covered (console-web shell beyond the Bridge panel, android/,
  supabase/, workspace_delivery publish flow, registration/delivery docs under docs/).
- Do not repeat: re-reading `app/bridge/*.py`, `routes/bridge.py`,
  `borrowed_document_assets.py`, `bridge-api.ts`, `AxonBridgePanel.vue`, or re-tracing the
  isolation-checkout tempdir uniqueness question — all already verified above.
- Local-only vs committed: nothing was changed, staged, committed or pushed in this turn.
