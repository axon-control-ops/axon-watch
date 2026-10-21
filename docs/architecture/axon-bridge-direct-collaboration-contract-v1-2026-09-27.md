# Axon Bridge direct-collaboration implementation contract v1

- **Tier:** Tier 1 clarification of the accepted Sol specification; architecture only
- **Accepted specification:** `axon-bridge-direct-collaboration-sol-2026-09-27.md`
- **Accepted SHA-256:** `deb3461c535985d60ed6d178d8b13bd480f1d394dd1c6f040e6980b4793e3d30`
- **Target:** standalone Axon Bridge, Node/ESM/Vite/`node:sqlite`
- **Increment:** security foundation plus portable one-way pull delivery only

This contract selects implementation details already permitted by the accepted specification. It does not add provider push, peer task routing, candidate capture, mobile actions, model invocation, tool execution, or release authority.

## 1. Compatibility boundary

The implementation is additive and default-off. Add `direct_connector_inbox_enabled INTEGER NOT NULL DEFAULT 0` to `bridge_settings`. Existing `/api/v1/agents/*` registration remains a **presence-only legacy surface** and never receives inbox authority. Existing Axon-managed Claude/Codex slots, conversations, offer worker, permission broker, and CLI sessions keep their current behavior.

When the feature is off, operator feature routes fail with `404 feature_unavailable`. Connector and enrollment authentication always runs through the generic authentication-failure contract first: an unknown catalog hint, absent schema, invalid secret, revoked/expired row, or credential revoked by feature disable returns the same generic `401`, without revealing workspace or feature existence. Only an otherwise valid authenticated request may receive `404 feature_unavailable` after authentication. Turning the feature off revokes active connector credentials and pending enrollments in the selected workspace but preserves messages, deliveries, receipts, and events. Re-enabling does not restore revoked credentials.

No connector delivery may call `scheduleOffer`, `offerMessage`, a CLI adapter, a model endpoint, a shell, or a tool. Add `transport_class TEXT NOT NULL DEFAULT 'managed_cli'` to `bridge_deliveries`; new pull deliveries use `connector_pull`. Managed-runtime claim/recovery queries must explicitly require `transport_class = 'managed_cli'`. Connector inbox queries must explicitly require `transport_class = 'connector_pull'`.

### Static artifact boundary prerequisite

The current Vite server has been proven to return `data/bridge.sqlite` and its WAL over HTTP. This violates the accepted workspace-isolation and secret-storage invariants independently of the connector feature flag. Fix it before enabling enrollment.

Add one shared private-artifact predicate and install it as early middleware in both Vite development (`configureServer`) and Vite preview (`configurePreviewServer`). Evaluate the URL pathname without its query, reject malformed encoding, normalize encoded separators, and cover Vite's `/@fs/` form. Return a generic non-cacheable `404` without echoing the requested path for:

- the repository's `data/` tree, including saved-workspace databases and artifact storage;
- `*.sqlite`, `*.sqlite-wal`, `*.sqlite-shm`, and equivalent SQLite journal files regardless of URL spelling;
- connector credential/enrollment stores or later server-private artifact roots.

Keep Vite 8's existing `server.fs.deny` defaults intact and add the same private patterns as defense in depth; do not replace the defaults with a shorter list. The production build must fail verification if `dist/` contains `data/`, a SQLite database/journal, an enrollment/credential store, or another server-private artifact. Normal app assets and `/api/health` must continue to work. The guard does not authorize exposing source files that Vite already denies and does not weaken the loopback/origin/API checks.

## 2. Canonical workspace and connector identity

The operator starts enrollment from the selected saved workspace. The server captures `bridge.workspaceId`, resolves the catalog entry, and writes into that entry's workspace database. The request body cannot select a workspace.

An enrollment code and connector credential use these opaque wire forms:

```text
abe1.<catalog_workspace_id>.<enrollment_id>.<random_secret>
abr1.<catalog_workspace_id>.<connector_id>.<random_secret>
```

Each random secret is 32 random bytes encoded base64url. The catalog workspace ID and row ID are lookup hints only. Authorization succeeds only after loading that saved catalog entry, opening its database, finding the matching row, hashing the secret with SHA-256, and comparing the digest with `timingSafeEqual`. Store no plaintext enrollment or credential secret.

After credential authentication, that credential's catalog workspace is authoritative even if the board has switched workspaces. `x-axon-workspace-root` is optional compatibility metadata. If supplied, canonicalize it and require it to equal the credential's saved catalog root. It never selects the database. A mismatch returns a generic scope error.

The server creates `connector_id`; for authenticated connectors it is also the `bridge_connector_sessions.session_id` and a new non-slot `bridge_agent_instances.agent_instance_id` with `connection_class = 'authenticated_connector'`. Caller-supplied provider, client, display name, provider-session reference, root, role, or capabilities cannot alter the operator-authorized enrollment.

Once a `connector_id` exists in `bridge_connector_credentials`, reserve that ID from every legacy `/api/v1/agents/*` mutation. Legacy register, heartbeat, ack, capability, diagnostics, and disconnect calls must fail with the same generic `403 connector_auth_required` and cannot upsert or alter its provider, client, display name, declared/proven capabilities, state, task, timestamps, or disconnection status. This remains true after expiry, revocation, or disconnect so an old authenticated identity cannot be reclaimed through the presence API.

## 3. Additive SQLite schema

Add through `ensureSchema`; do not rewrite or delete legacy rows.

### `bridge_connector_enrollments`

| Column | Contract |
| --- | --- |
| `enrollment_id TEXT PRIMARY KEY` | Server-generated ID |
| `workspace_id TEXT NOT NULL` | Existing per-database `local` key |
| `catalog_workspace_id TEXT NOT NULL` | Saved-workspace catalog ID captured at start |
| `connector_id TEXT NOT NULL UNIQUE` | Server-generated connector ID |
| `provider TEXT NOT NULL` | `claude` or `codex` from operator request |
| `client TEXT NOT NULL` | Existing validated client vocabulary |
| `display_name TEXT NOT NULL` | Operator label, max 120 chars |
| `requested_scopes_json TEXT NOT NULL` | Server-normalized subset of the fixed v1 scopes |
| `challenge_digest TEXT NOT NULL` | SHA-256 base64url digest |
| `state TEXT NOT NULL` | `pending`, `completed`, `expired`, or `revoked` |
| `expires_at TEXT NOT NULL` | Five minutes after creation |
| `created_at`, `completed_at`, `revoked_at TEXT` | Durable lifecycle times |

Indexes: `(workspace_id, state, expires_at)` and unique `(workspace_id, connector_id)`.

### `bridge_connector_credentials`

| Column | Contract |
| --- | --- |
| `connector_id TEXT PRIMARY KEY` | One-to-one with the authenticated connector session |
| `workspace_id TEXT NOT NULL` | Existing per-database `local` key |
| `catalog_workspace_id TEXT NOT NULL` | Must match the enrollment and catalog lookup |
| `enrollment_id TEXT NOT NULL` | Issuing enrollment |
| `provider_session_ref TEXT` | Opaque correlation value; never authority |
| `credential_digest TEXT NOT NULL UNIQUE` | SHA-256 base64url digest |
| `capability_version INTEGER NOT NULL DEFAULT 1` | Rotation/revocation fence |
| `scopes_json TEXT NOT NULL` | Granted fixed scopes |
| `worktree_fingerprint_json TEXT` | Enrollment-time root/branch/HEAD/dirty fingerprint when available |
| `last_accepted_cursor INTEGER NOT NULL DEFAULT 0` | Server-authoritative contiguous inbox cursor |
| `issued_at`, `expires_at TEXT NOT NULL` | Credential lifetime; default 24 hours |
| `last_authenticated_at`, `revoked_at TEXT` | Audit lifecycle |

Indexes: `(workspace_id, expires_at, revoked_at)` and `(workspace_id, catalog_workspace_id, connector_id)`.

### `bridge_connector_inbox`

| Column | Contract |
| --- | --- |
| `cursor INTEGER PRIMARY KEY AUTOINCREMENT` | Durable per-database ordering |
| `workspace_id TEXT NOT NULL` | Existing per-database `local` key |
| `delivery_id TEXT NOT NULL UNIQUE` | Existing connector-pull delivery |
| `connector_id TEXT NOT NULL` | Only authorized recipient |
| `offer_generation INTEGER NOT NULL DEFAULT 0` | Receipt fence |
| `ack_nonce TEXT NOT NULL` | Random 128-bit base64url receipt nonce; recoverable across restart |
| `ack_nonce_digest TEXT NOT NULL` | SHA-256 digest used in events/evidence |
| `offered_at`, `offer_expires_at TEXT` | Current 60-second offer lease |
| `accepted_at`, `agent_acknowledged_at`, `responded_at TEXT` | Message-specific receipts |
| `deadline_at TEXT NOT NULL` | Default 24 hours after queueing |
| `offer_count INTEGER NOT NULL DEFAULT 0` | Maximum three expired unaccepted offers |
| `accept_idempotency_key TEXT` | First successful accept key, max 160 characters |
| `reply_idempotency_key TEXT` | First successful reply key, max 160 characters |
| `reply_body_digest TEXT` | SHA-256 base64url digest of the normalized reply body |
| `failure_class TEXT` | Bounded enum; never raw exception text |
| `cancel_requested_at`, `cancel_observed_at TEXT` | Cancellation evidence |
| `created_at`, `updated_at TEXT NOT NULL` | Durable lifecycle times |

Indexes: `(workspace_id, connector_id, cursor)`, `(workspace_id, connector_id, delivery_id)`, and `(workspace_id, deadline_at)`.

The raw nonce is operational receipt material, not an authentication capability. It is persisted only because the accepted retry contract requires the same nonce after restart. Never return it in operator list/status APIs, events, logs, diagnostics, or errors. Events contain only `ack_nonce_digest`.

`bridge_deliveries.status` is the canonical delivery state; the inbox row stores connector-only receipt facts. Add the connector states `connector_accepted`, `agent_acknowledged`, and `acknowledgement_unknown` to every server/client status contract. All delivery and inbox writes occur in one SQLite transaction.

## 4. Routes and authorization

### Operator-only, selected-workspace routes

These routes require loopback **and an explicit allowed same-origin `Origin` header**. Unlike generic API calls, an absent Origin is denied. They also require the current `x-axon-workspace` value when the client has one.

| Route | Behavior |
| --- | --- |
| `POST /api/v1/connector-enrollments` | Start one enrollment; body may contain provider, client, display name, and a requested subset of fixed scopes. Return the enrollment code once. |
| `GET /api/v1/connector-enrollments/:id` | Return redacted state; never challenge or credential material. |
| `POST /api/v1/connector-enrollments/:id/revoke` | Revoke pending enrollment. |
| `POST /api/v1/connectors/:id/revoke` | Revoke credential, increment capability version, and terminate new connector activity. |
| `POST /api/v1/connectors/:id/messages` | Queue text to that connector only; requires `body`, `kind`, and `idempotency_key`. Creates existing message/delivery rows plus inbox mapping, with `transport_class = 'connector_pull'`; never invokes a model. |

The operator message route is the only new send route in this increment. Authenticated connectors may reply to a delivery addressed to themselves; they cannot originate arbitrary peer messages yet.

### Enrollment completion

`POST /api/v1/connector-enrollments/complete` is loopback-only and accepts the one-use `enrollment_code` plus optional opaque `provider_session_ref`. The code selects the saved workspace through its catalog ID. Atomically require pending/unexpired/unrevoked state, compare the challenge digest, mark the enrollment completed, create the authenticated agent/session/credential rows, and return the connector credential once. Replay returns the same generic enrollment failure and never reissues a credential.

### Authenticated connector routes

Use `Authorization: Bearer abr1...`. Authenticate and select the credential-bound workspace before reading route IDs or bodies.

For every credential-authenticated connector route, check the Authorization header and credential before parsing JSON or looking up a delivery. Thus a missing or invalid credential returns the generic `401` even when the submitted JSON is malformed. Enrollment completion is the narrow exception because the enrollment code is carried in its size-bounded JSON body; malformed JSON may retain the existing generic `400 invalid_json`, while every well-formed but unusable enrollment code follows the generic authentication failure below.

| Route | Required scope and behavior |
| --- | --- |
| `POST /api/v1/connector/heartbeat` | `heartbeat`; restore `stale -> live`, update bounded state/task, never acknowledge a message; terminal `disconnected`, `revoked`, or `expired` identities must re-enroll |
| `GET /api/v1/connector/inbox?after_cursor=N&wait_ms=M` | `poll_own_inbox`; v1 limit is one envelope, `wait_ms` capped at 25,000 |
| `POST /api/v1/connector/deliveries/:id/accept` | `accept_own_delivery`; require matching generation and nonce |
| `POST /api/v1/connector/deliveries/:id/ack` | `ack_own_delivery`; require matching generation and nonce returned from the exact provider context |
| `POST /api/v1/connector/deliveries/:id/reply` | `reply_own_delivery`; require matching generation and nonce, bounded text reply, and idempotency key |
| `POST /api/v1/connector/deliveries/:id/fail` | `report_own_work`; bounded failure class and redacted summary |
| `POST /api/v1/connector/deliveries/:id/cancel-observed` | `report_own_work`; record observation of an existing cancellation only |

Fixed v1 scopes are `heartbeat`, `poll_own_inbox`, `accept_own_delivery`, `ack_own_delivery`, `reply_own_delivery`, and `report_own_work`. The server grants only the operator-requested subset of these names. Scope grants authorize endpoints; orthogonal `proven_capabilities_json` records successful endpoint exercise for UI evidence. A tier number, declared capability, collaboration role, or existing access grant never authorizes these routes.

## 5. Delivery, cursor, retry, restart, and cancellation rules

1. Queue and persist before offer. A connector that is stale but has an unexpired, unrevoked credential may have offline work queued; it cannot poll until a successful heartbeat restores `live`.
2. The server owns `last_accepted_cursor`. A client `after_cursor` greater than that value is a conflict; a lower value is harmless. V1 offers only the next item, which prevents cursor gaps.
3. First poll changes `queued -> offered`, increments generation and offer count, and returns message ID, delivery ID, cursor, generation, deadline, nonce, kind, body, and bounded metadata. Repeated poll during the 60-second lease returns the same envelope.
4. An expired unaccepted offer may be offered again with the same delivery/message IDs and nonce but a new generation. A stale generation is always rejected. After three expired offers, mark `failed/offer_timeout`; never invoke a model or replay execution.
5. Accept is durable and idempotent for the exact connector, generation, nonce, and idempotency key. The first successful accept stores `accept_idempotency_key`, changes `offered -> connector_accepted`, and advances the contiguous server cursor. A retry using the same key, connector, delivery, accepted generation, and nonce returns the current delivery receipt without another transition or event. A different accept key after acceptance returns `409 idempotency_conflict`; a reused key with a stale generation or wrong nonce follows `409 stale_delivery_receipt`. It proves connector storage, not model visibility.
6. Ack changes `connector_accepted -> agent_acknowledged`. Only the matching nonce returned from the exact provider context may do this. Heartbeat, HTTP 200, registration, poll, acceptance, or a managed-worker response cannot.
7. Reply normalizes the body exactly as the first write will store it, computes its SHA-256 base64url digest, then atomically stores `reply_idempotency_key`, `reply_body_digest`, and the body in the existing delivery response field while changing `agent_acknowledged -> responded`. Do not duplicate the raw body in the inbox table or event ledger. Reply before ack is rejected. A retry using the same key, connector, delivery, accepted generation, nonce, and body digest returns the existing responded delivery, including the original response, without another write or event. Reuse of the same reply key with a different body digest, or any different reply key after a reply is stored, returns `409 idempotency_conflict`. Wrong connector, generation, or nonce is checked before idempotency and follows the existing non-leaking scope/fence errors.
8. After acceptance, never re-offer automatically. On process restart, `offered` returns to `queued` with a new generation on the next offer. `connector_accepted` becomes `acknowledgement_unknown`; only the same credential, generation, and nonce may later reconcile it to acknowledged/responded. `agent_acknowledged` remains acknowledged and may receive its one causal reply.
9. Before acceptance, operator cancellation marks the delivery `cancelled`. After acceptance/ack, it records `cancel_requested_at`, prevents new execution claims, and waits for `cancel-observed`; it never asserts the provider stopped without that receipt. No first reply may be created after cancellation is requested or completed. An exact idempotent retry of a reply already committed before cancellation returns that existing response; it does not create a new transition or imply that cancellation was ineffective.
10. Expired/revoked/disconnected credentials cannot poll, accept, ack, reply, or report. Rows and redacted events remain for audit.

## 6. Error, logging, and leakage contract

- Missing, malformed, wrong-secret, expired, revoked, disabled, wrong-version, unknown-catalog, missing-schema, or unknown connector credentials all return `401 connector_auth_failed` with `Connector credential is invalid or unavailable`. Perform this generic result before feature/workspace-specific errors.
- Missing, malformed, replayed, expired, revoked, disabled, unknown-catalog, missing-schema, or wrong-secret enrollment codes all return the same `401 connector_auth_failed` with `Connector credential is invalid or unavailable` used for connector credentials.
- Root/catalog mismatch returns `403 connector_scope_mismatch` without naming either workspace.
- Another connector's or another workspace's delivery returns `404 delivery_not_available`.
- Wrong/expired generation or wrong nonce returns `409 stale_delivery_receipt`; do not reveal expected values or which check failed.
- Stale connectors return `409 connector_not_live`; heartbeat is the only authenticated recovery path.
- Never log or place in events: Authorization, enrollment code, challenge, credential secret, raw nonce, full message/reply body, arbitrary model output, provider token, environment, or request headers. Log/event only IDs, digests, bounded states, timestamps, capability version, and bounded failure classes.
- Keep existing JSON body limit and add smaller route bounds: message/reply 16,000 characters, display name 120, provider-session reference 256, task/summary 500, idempotency key 160.

## 7. Required first-increment verification

The increment is incomplete until tests prove:

- feature default-off and disabling revokes without deleting history;
- enrollment requires same-origin operator initiation, is one-use, expires, and never persists/returns a plaintext secret after issuance;
- completion after board workspace switch still selects the enrollment's saved workspace;
- a forged root, workspace/catalog ID, session/provider/client, scope, credential, capability version, revoked/expired credential, and legacy presence session cannot gain inbox access;
- legacy presence endpoints cannot register, mutate, revive, acknowledge, prove capabilities for, or disconnect an authenticated connector ID, including after that identity expires, is revoked, or disconnects;
- another connector and another workspace cannot discover or operate a delivery;
- queue does not call any adapter/model/worker, and managed workers never claim `connector_pull` rows;
- real Vite development and preview HTTP requests return a generic `404` for `data/bridge.sqlite`, WAL/SHM/journal variants, encoded/query variants, and `/@fs/` paths, while the app shell and `/api/health` still work; `dist/` contains no private artifact;
- unique nonce delivery, duplicate poll, accept/ack/reply idempotence, stale fence rejection, cursor recovery, three-offer exhaustion, restart before/after acceptance, cancellation races, and nonce-free errors/logs;
- existing presence, Axon-managed CLI, multi-workspace, origin, and full repository tests remain green.

Only after those checks pass should the exact-session Claude and Codex nonce probe begin. Provider push, direct peer-originated messages, task workflow, candidate capture, and mobile verification remain later accepted increments.

## 8. No new architecture decision

No additional operator decision is required for this increment. The accepted scope already fixes loopback-only, single-operator, default-off, pull-first, refuse-only commit, and no release authority. Credential lifetime, enrollment TTL, offer lease, attempt cap, route names, and the companion-table choice above are reversible implementation selections within that boundary.
