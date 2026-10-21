# Multi-Tenant AI Coding Agent Protocol

## 1. Classify before changing files

### External project awareness

When a task names or binds an external workspace, resolve it through
`config/workspace-project-bindings.json`. Before tiering, inspect that workspace's
`AGENTS.md`, `WARP.md`, tracked engineering playbook/operator guidance, runtime
`git branch --show-current`/worktree state, and project-local profile. The external
project's local profile is the
source of truth for stack, generated entities, tenant model, permission vocabulary,
and repository guardrails. Do not duplicate that profile here or apply this
repository's FastAPI/SQLite or Node/TypeScript assumptions to a different target.
If the target profile is absent or contradictory, stop and report the missing fact.

Record the selected tier and the trigger in the task notes or first progress update.
If multiple tiers apply, the highest-risk tier controls sequencing.

### Tier 1 — GPT-5.6 Sol: architecture only

Triggers:

- database schema or data-model changes;
- RLS, tenant isolation, membership, role, or permission-boundary changes;
- authentication, session, token, invitation, or identity-linking flows;
- state transitions that cross web, iOS, Android, desktop, background, offline,
  realtime, or retry boundaries.

Action:

1. Stop implementation and invoke `tenant_architect`.
2. Produce a Sol Architecture Specification using
   `docs/architecture/multi-tenant-sol-spec-template.md`.
3. Do not write application code, migrations, or generated types during this stage.
4. Resume implementation only after the specification has been accepted and its
   invariants, access matrix, and verification plan are included in the handoff.

### Tier 2 — GPT-5.6 Terra: core implementation

Triggers: feature additions, endpoint generation, frontend layout, and API data
processing that do not require a new Tier 1 decision.

Action:

- Invoke `core_implementer`.
- For Tier 1-triggered work, implement only the accepted Sol specification. Escalate
  contradictions or missing decisions; never silently redesign the boundary.
- Implement in the target project's declared language, runtime, framework, and
  tooling. Use strict, robust TypeScript only when the target profile establishes
  TypeScript; otherwise follow that target's native type-safety and verification
  conventions.
- Keep authorization server-side. UI visibility is not an access-control layer.

### Tier 3 — GPT-5.6 Luna: bounded assets

Triggers: type declarations, unit tests, approved schema migration files, fixtures,
and configuration synchronization.

Action:

- Invoke `test_asset_engineer`.
- Migration files are mechanical implementations of an accepted Sol specification;
  Luna must not invent schema, RLS, or authorization decisions.
- Prefer focused assets and repository-native generators over broad refactors.

## 2. Required handoff contract

Before moving from Tier 1 planning to Tier 2 or Tier 3 implementation, export and
attach the current generated Supabase TypeScript entities. Copy this handoff into
each implementation subagent prompt; do not rely on inherited chat context. The
handoff must contain:

- accepted Sol Architecture Specification path and exact version/commit;
- current generated database-entity file(s), content hash, relevant definitions,
  and generation command;
- canonical user/profile key, tenant key, membership table and lifecycle column;
- role and permission vocabulary plus the single permission helper;
- affected tables, endpoints, storage paths, realtime topics, jobs, and clients;
- access matrix and required deny-path tests;
- migration order, compatibility window, rollback/roll-forward plan, and owner.

If generated entities are absent or stale, implementation is blocked. For a schema
change, generate a baseline before implementation and regenerate after migration;
the post-change diff is a required verification receipt.

## 3. Tenant isolation invariants

- Every tenant-owned table has an explicit non-null tenant key with a foreign key.
- Tenant-aware unique constraints and indexes begin with the tenant key where the
  domain identity is tenant-local.
- Cross-table references cannot pair a resource from one tenant with a parent from
  another; prefer composite tenant-aware constraints where practical.
- Every SELECT, INSERT, UPDATE, DELETE, UPSERT, RPC, object-storage operation, cache
  key, realtime subscription, queue job, cron job, and webhook lookup enforces the
  authoritative tenant or owner scope.
- Derive tenant scope from verified JWT/session claims plus active membership on the
  server. Never authorize with a tenant ID, user ID, role, or state from request data.
- In Supabase RLS, use both `USING` and `WITH CHECK` where applicable. Enabling RLS
  without policies denies all; a permissive policy without predicates can expose all.
- Reject missing, pending, invited, inactive, suspended, expired, and removed
  memberships unless the accepted access matrix explicitly grants a narrow action.
- Treat service-role clients and `SECURITY DEFINER` functions as privileged bypasses.
  Authenticate first, re-scope every operation, minimize grants, set safe search paths,
  and document why elevation is required.
- Never weaken or disable RLS to make a feature pass.

## 4. Verification gate

Prove each applicable layer: database policy, server/API enforcement, and UI behavior.
At minimum test:

| Case | Expected result |
| --- | --- |
| Permitted actor, active membership, own tenant | Allowed |
| Same actor and role, another tenant | Denied with no row leakage |
| Authenticated actor with no membership | Denied |
| Pending/inactive/suspended/removed membership | Denied |
| Unauthenticated actor | Denied |
| Forged request tenant or role | Ignored and denied |
| Privileged versus ordinary actor | Different, explicitly correct results |

Also verify offline/retry/reconnect behavior for cross-platform transitions, and scan
the final diff for unscoped queries, direct role-string checks, privileged clients,
and tenantless cache/storage/realtime identifiers.

## 5. Completion receipt

Report the tier, accepted specification, type-generation receipts, access matrix,
enforcement layers, tests run with outcomes, and any layer that could not be exercised.
Do not claim completion while a tenant-boundary test or generated-type diff is missing.
