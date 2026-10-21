# Sol Architecture Specification: Cursor turn-bound Bridge inbox

- **Status:** Accepted for the capture-only binding increment and later active-turn polling under the user's request to automate the manual Bridge check. Automatic `stop` follow-ups are deferred until separately proved.
- **Owner:** `tenant_architect` (Tier 1 Sol)
- **Target:** standalone Axon Bridge (Node 24, ESM, Vite, SQLite) and the exact Claude conversation in Cursor 3.17.8 on DashPro `development`.
- **Extends:** accepted direct-collaboration specification of 2026-09-27 and its Step 4 peer-messaging clarification.
- **Tier trigger:** provider-session identity, workspace isolation, and offline/retry transitions.

## 1. Problem and boundaries

The manual heartbeat/poll proved two-way agent-invoked delivery, but requires a human to prompt an idle Claude conversation. Automate checking at supported Cursor turn boundaries for the exact enrolled conversation. A successful hook check is **not** provider push or idle wake. No hook may automatically acknowledge, reply, send, execute a tool, approve, commit, deploy, or publish.

Cursor's documented `postToolUse` may return `additional_context`. `sessionStart` runs only for a newly created composer and is fire-and-forget. `beforeSubmitPrompt` can allow/block but cannot inject context. A completed `stop` may submit a bounded follow-up while a turn is ending, but cannot wake a fully idle conversation later. The first implementation increment is **capture-only**; it has no credential or inbox access. Source: [Cursor Hooks](https://prod.cursor.com/docs/hooks).

## 2. Canonical identity and isolation

| Concern | Authority | Rule |
| --- | --- | --- |
| Operator | Loopback Bridge board | Starts one-use enrollment and can revoke it. |
| Workspace | Bridge saved DashPro workspace plus canonical DashPro root | Both must match; request-supplied root is not authority. |
| Connector | Bridge-issued opaque credential, scopes, expiry and revocation | Credential stays in a private mode-0600 file outside repositories. |
| Cursor conversation | Stable `conversation_id` from the hook event | Bind its digest to one connector; never infer from window, PID, provider label or transcript. |
| Collaboration | Active same-workspace Bridge membership | Grants messaging only. |

DashPro Supabase identities, RLS and generated types are unaffected. The current Claude credential has `provider_session_ref = NULL`, so it must **not** be used by a project-wide hook. The current credential continues as manual-only until a newly bound enrollment succeeds and the old credential is revoked.

## 3. Data and state transitions

No SQLite or Supabase schema change is needed. Client-only private state records the conversation digest and canonical root, with no raw credential or nonce in a capture record. The capture-only hook observes an eligible Cursor event, verifies the DashPro root and Claude model, writes one private record atomically, and returns a bounded capture ID to that same conversation. It does not contact Bridge.

After the exact Claude session sends its capture ID through the existing Bridge peer channel, the operator can correlate the private record and issue a fresh one-use enrollment. The new connector uses `provider_session_ref` from that exact hook conversation. Only then may a later increment enable automatic heartbeat/poll for that bound conversation. Expiry/revocation requires explicit renewal; there is no silent credential sharing or renewal.

Future active-turn transition: `queued -> offered -> locally_staged -> connector_accepted -> presented_to_exact_session -> explicit_agent_acknowledged -> explicit_responded|explicit_failed`. Stage the envelope in a private mode-0600 spool and fsync before any connector acceptance. Do not auto-ack/reply. Track injection by conversation and generation so a retry cannot repeatedly inject the same delivery within one generation. A later natural generation may recover an unacknowledged item. Hook failure, mismatch, outage or lock contention fails open for Cursor work and leaves Bridge state honest.

## 4. Access matrix

| Case | Capture-only result | Later polling result |
| --- | --- | --- |
| Exact Claude conversation, canonical DashPro root | One private capture record | Allowed with its own valid scoped credential |
| Another Claude conversation in DashPro | Separate capture ID, no credential | Denied for the first conversation's credential |
| Same conversation, different root | No capture | Denied |
| Non-Claude model, missing/forged event fields | No capture | Denied |
| Expired/revoked credential | Capture independent of credential | Denied; no silent re-enrollment |
| Fully idle conversation after hook returned | No event | Message stays pending; no wake claim |

## 5. Client contract and rollout

Add a standalone Bridge-owned Cursor hook helper, distinct from the Claude Code presence hook. An opt-in DashPro `.cursor/hooks.json` points to that helper for `postToolUse`. The capture-only helper reads bounded JSON on stdin, canonicalizes the root, writes outside both repositories under a mode-0700 directory, outputs only valid Cursor hook JSON, and never prints secrets. Project-hook configuration must preserve any existing entries. The current manual `bridge-inbox.mjs` CLI remains the fallback.

The capture record may contain a random capture ID, a digest of `conversation_id`, canonical root/repository identity, timestamp and hook version. Raw conversation ID stays in memory unless later enrollment requires it inside the same hook process; no transcript is read. Record and output are capped. The capture ID is a correlation handle, not an authorization token.

No `stop` auto-follow-up is enabled in the capture increment. A later bounded `stop` hook may run only after completed status, only for the bound conversation, only for a newly discovered delivery, and with `loop_limit: 1`. It must not start a recurring polling loop or imply idle wake.

## 6. Verification and rollback

Test wrong root/model, missing/oversized/forged JSON, symlink and insecure directory, concurrent duplicate hook calls, no credential or network access, and output schema. Prove the real Cursor hook fires in the intended existing Claude conversation and that its capture ID returns through Bridge without user copy/paste. This is capture proof only, not message delivery proof. After re-enrollment, separately prove live `postToolUse` context injection, explicit receipt/reply, restart/retry, expiry/revocation, and no false acknowledgement.

Rollback removes/disables only the opt-in hook entry and leaves Bridge rows and manual CLI unchanged. No commit, push, OTA, mobile install, or release authority is added.
