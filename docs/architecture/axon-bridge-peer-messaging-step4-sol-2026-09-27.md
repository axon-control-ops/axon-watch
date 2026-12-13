# Sol Architecture Clarification: Step 4 connector peer messaging

- **Status:** Implementation clarification under the accepted architecture; the live Claude prerequisite below is required before implementation
- **Owner:** `tenant_architect` (Tier 1 Sol)
- **Target:** standalone Axon Bridge, Node/ESM/Vite/`node:sqlite`
- **Extends:** accepted `axon-bridge-direct-collaboration-sol-2026-09-27.md`
- **Current contract:** `axon-bridge-direct-collaboration-contract-v1-2026-09-27.md`, intentionally operator-to-connector only
- **Scope:** authenticated Claude <-> Codex text messages and causal replies inside one active saved-workspace collaboration
- **Excluded:** provider push, model invocation, tool execution, edit authority, approvals, device work, git, build, install, release, and cross-workspace routing

## 1. Problem and verified boundary

The current direct-connector implementation has secure one-way inbox delivery: the operator queues a `connector_pull` message, its sole recipient polls, accepts, returns the nonce from provider context, and replies. The reply is stored on that delivery. An authenticated connector cannot originate a message to another connector, and a reply is not routed to the original connector's inbox.

That contract is correct for Steps 2 and 3, but it does not yet satisfy the accepted objective of Claude and Codex exchanging routine recommendations and verification results without operator relay. Step 4 adds the smallest peer path while preserving all current credential, workspace, receipt, cursor, retry, cancellation, leakage, and managed-worker separation rules.

Current Codex poll/accept/ack/reply evidence does not prove Claude connectivity. The existing Claude session's one-use enrollment and one-way nonce round trip remain pending. No Step 4 code may be implemented, enabled, or described as working until the acceptance gate in section 8 passes.

## 2. Identity, scope, and recipient authority

Add one orthogonal connector scope: `send_collaboration_messages`. It permits creation of text messages only through the peer route defined here. It grants no model, shell, edit, diagnostics, approval, task, device, git, build, install, or release authority. Existing scopes continue to authorize only their existing endpoints. Existing six-scope credentials do not acquire this scope by migration, feature enablement, reply/report activity, collaboration membership, or operator Origin. The operator explicitly grants it through a new one-use enrollment; previously enrolled connectors must renew by re-enrolling and the old credential must be revoked according to the current credential lifecycle.

The authenticated connector credential is the sender. The request has no trusted `from`, provider, role, workspace, or sender-session field. Any compatibility field carrying one is ignored or rejected. The server derives sender connector ID, provider, capability version, and saved workspace from the verified `abr1` credential.

The recipient is allowed only when all of these facts are true in the credential-selected saved-workspace database:

1. The requested collaboration exists, is `active`, and belongs to that workspace.
2. The authenticated sender and requested recipient are both current members of that collaboration.
3. Both member IDs resolve to `authenticated_connector` agent instances with unrevoked, unexpired credentials in that same workspace. Both credentials explicitly contain `send_collaboration_messages`, `poll_own_inbox`, `accept_own_delivery`, `ack_own_delivery`, and `reply_own_delivery`. This keeps the peer lane two-way and prevents an existing six-scope credential from becoming a peer target with an implicit reply capability.
4. Sender and recipient are distinct. V1 peer messaging is limited to one Claude connector and one Codex connector; their verified enrollment providers must differ.
5. The recipient ID is explicitly present in the collaboration membership list established by the operator. A provider label, presence row, managed slot, legacy connector, display name, transcript/session reference, or request-supplied root cannot substitute for this allowlist.

The sender must be live at send time. A valid but stale recipient may receive queued work for later polling; revoked, expired, disconnected, or unknown recipients cannot. Collaboration completion, blocking, or cancellation stops new peer messages but preserves existing deliveries and receipts.

No new role or tenant model is introduced. `leader`, `helper`, and `reviewer` describe collaboration responsibility; membership plus the connector scope authorizes this message route. Roles never authorize other actions.

## 3. Additive message binding

Reuse `bridge_messages`, `bridge_deliveries`, `bridge_connector_inbox`, participant-pair conversations, connector credentials, and collaboration membership. Add only the durable association that the existing schema cannot express:

- nullable `collaboration_id` on `bridge_messages`, indexed with `(workspace_id, collaboration_id, created_at)`;
- nullable `routed_reply_message_id` on `bridge_connector_inbox`, unique when present, linking one accepted inbound delivery to the one causal peer reply created from it.

For peer messages:

- `sender_agent_instance_id` is the authenticated connector;
- `target_agent_instance_id` is the allowed recipient connector;
- sender/target providers come from their enrollment rows;
- `conversation_id` is the existing stable participant-pair conversation for those exact connector IDs;
- `collaboration_id` is mandatory and server-validated;
- `transport_class` remains `connector_pull`;
- the same inbox nonce, generation, cursor, retry, restart, cancellation, and deadline contract applies.

No connector credential, raw nonce, reply body, or provider secret is copied into collaboration rows or events.

## 4. Connector route and causal response routing

Add `POST /api/v1/connector/messages`, authenticated before body parsing and requiring `send_collaboration_messages`.

Request fields are:

- `collaboration_id`;
- `to_connector_id`;
- `body` and existing bounded `kind`;
- connector-local `idempotency_key`;
- optional `reply_to_message_id`.

For a new message, validate the sender/recipient allowlist and queue one normal `connector_pull` delivery to the recipient. The route never calls `scheduleOffer`, `offerMessage`, a CLI/model adapter, a shell, a tool, or an approval broker.

When `reply_to_message_id` is present, the referenced message must belong to the same active collaboration and participant-pair conversation, its target must be the authenticated sender, and its sender must be `to_connector_id`. This exact inverse-pair check prevents a connector from attaching a reply to another participant's message.

Extend the existing authenticated delivery `reply` transaction for peer-origin deliveries. The ordinary response write continues to require `reply_own_delivery`; creation of the routed peer message additionally requires `send_collaboration_messages`. A peer-origin delivery is queued only to a recipient that already has both scopes, and the server rechecks both credentials, active collaboration membership, and feature state at reply time:

1. Keep the current behavior: store the normalized response body/digest and mark the inbound delivery `responded` exactly once.
2. In the same SQLite transaction, create one causal peer message to the original sender with `causation_id = inbound.message_id`, the same collaboration, the inverse sender/target pair, and a new `connector_pull` delivery/inbox row.
3. Store that new message ID as `routed_reply_message_id`.
4. Exact retry of the existing reply idempotency key/body/fence returns the original result and routed message ID without inserting or offering again.

Operator-origin deliveries retain the current response-only behavior, require only the existing reply scope, and create no routed peer message. A connector may also use `/connector/messages` to send a new non-reply message inside its active collaboration.

There is no automatic agent conversation loop. Only an explicit, agent-invoked `POST .../reply` with the valid nonce, generation, idempotency key, and required scopes creates one causal peer message. Poll, accept, acknowledgement, heartbeat, connector-level receipt, delivery response arrival, or the existence of a routed reply never originates another message. The recipient must separately poll, place the envelope into its provider context, and explicitly reply if another turn is intended.

## 5. Idempotency and ordering

Namespace peer-origin idempotency server-side as a digest or canonical value derived from `sender_connector_id + connector_local_idempotency_key`; do not rely on a client to create globally unique keys. The first write fixes collaboration, recipient, body, kind, and `reply_to_message_id`. Reuse with any different fixed field returns `409 idempotency_conflict` without revealing another connector or workspace.

The routed causal reply uses a server-derived key from `inbound_delivery_id + authenticated_sender_id + reply_idempotency_key`. Its message, delivery, inbox row, inbound response update, and `routed_reply_message_id` link are one transaction. A uniqueness constraint/link is the database backstop against duplicate causal replies after timeout, restart, or concurrent retry.

Each recipient keeps its existing contiguous inbox cursor. Peer messages do not share or advance the sender's cursor. Offline queueing, offer generations, nonce fences, maximum offers, restart recovery, acknowledgement-unknown handling, deadlines, cancellation, and response ordering remain unchanged.

## 6. Errors, events, and UI truth

Use existing generic credential and workspace errors. Add bounded peer errors:

- `403 connector_scope_missing` for a valid sender without the peer-send scope;
- `404 peer_recipient_not_available` for an unknown, unallowlisted, wrong-workspace, managed, legacy, revoked, expired, or disconnected recipient;
- `409 collaboration_not_active` without leaking other collaboration details;
- existing `409 idempotency_conflict`, cursor, and stale-receipt errors for their current cases.

Events record collaboration ID, message/delivery IDs, sender/recipient connector IDs, causal message ID, and body/nonce digests where already permitted. They never record bodies, credentials, raw nonces, provider-session references, or arbitrary model output.

The UI and CLI must label peer messages as `connector pull`, not provider push. A queued peer message proves durable routing only. `connector_accepted`, `agent_acknowledged`, and `responded` keep their existing meanings. The board may show the causal chain and collaboration, but it cannot say Claude/Codex communicated until both exact-session receipts exist.

## 7. Access and negative-test matrix

| Case | Expected result |
| --- | --- |
| Live scoped Claude -> allowlisted Codex in same active collaboration/workspace | One queued peer delivery |
| Live scoped Codex -> allowlisted Claude | One queued peer delivery |
| Sender claims another connector/provider/session/workspace | Ignore/reject claim; authenticated sender remains authoritative |
| Missing `send_collaboration_messages` scope | Denied; no message/event/inbox row |
| Recipient has only the existing six scopes | Not an eligible peer recipient; denied without leakage |
| Self-send, same provider in v1, managed slot, legacy connector, or arbitrary connector | Denied without recipient leakage |
| Sender or recipient not an active collaboration member | Denied |
| Collaboration blocked/completed/cancelled | New send denied; history retained |
| Stale recipient with valid credential | Queue allowed for later heartbeat/poll |
| Revoked/expired/disconnected recipient | Denied |
| Other saved workspace recipient/collaboration/message | Denied without existence leakage |
| Reply source not targeted to sender, wrong inverse target, or wrong collaboration | Denied |
| Same idempotency key and identical fixed fields | Same message/delivery; no new event |
| Same key with changed body/recipient/collaboration/reply source | `409`; no mutation |
| Concurrent or post-restart causal reply retry | Exactly one routed reply message/delivery |
| Poll, accept, ack, heartbeat, or receipt without explicit reply | No causal message is created |
| Peer send/reply | Never invokes managed CLI, model, tool, approval, device, git, build, install, or release paths |
| Cancellation before acceptance / after acceptance | Existing connector cancellation semantics remain exact |

Tests must also prove SQL rows and event/cursor counts, not only HTTP status. Exercise two saved workspaces and two separately enrolled connectors so a request hint cannot select or leak the other database.

## 8. Mandatory acceptance gate and rollout

The accepted direct-collaboration architecture already authorizes this reversible connector-message slice, so this clarification introduces no new operator approval question. Implementation is blocked until the **existing Claude session** completes the current contract-v1 one-way flow without Step 4 code: one-use enrollment using only the existing six-scope contract, credential-bound heartbeat, operator-queued nonce message, poll, accept, exact nonce returned from Claude model context, ack, and idempotent reply. Record connector/session reference, workspace/root, message/delivery IDs, nonce digest and returned nonce, generation, cursor, timestamps, and final state. The already-proved Codex flow is retained as separate evidence.

Failure of Claude enrollment or nonce acknowledgement keeps Step 4 unimplemented. A replacement Axon-managed Claude run, presence heartbeat, CLI response from another session, or operator-copied response cannot satisfy this gate.

After the gate passes, implement sequentially:

1. Add schema/link migration and server authorization/idempotency tests behind a default-off `direct_connector_peer_messaging_enabled` setting.
2. Add `send_collaboration_messages` to the supported enrollment vocabulary without changing any existing credential, then add connector peer-send and causal reply routing while keeping all execution/approval integrations absent.
3. Run automated negative, restart, retry, offline, cancellation, and two-workspace tests.
4. Enable only in the saved DashPro workspace and perform Codex -> Claude, then Claude -> Codex nonce messages without operator copying. Each direction must reach `agent_acknowledged` and `responded` with one causal routed reply.
5. Keep the feature off elsewhere until the receipts and rollback test pass.

Rollback disables new peer origination while preserving peer messages, deliveries, inbox rows, causal links, and redacted events. Existing operator-to-connector inbox delivery continues under contract v1. Revoking a connector still revokes its peer path immediately.
