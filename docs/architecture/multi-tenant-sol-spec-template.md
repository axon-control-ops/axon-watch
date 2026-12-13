# Sol Architecture Specification: <change name>

- Status: Draft | Accepted | Superseded
- Owner: <name>
- Accepted by: <operator>
- Version or commit: <immutable reference>
- Target workspace and stack: <verified target>

## 1. Problem and boundaries

- User outcome:
- In scope:
- Out of scope:
- Existing behavior and evidence:
- Premise or stack mismatches:

## 2. Canonical identity and tenancy

| Concern | Canonical source | Key/values | Evidence |
| --- | --- | --- | --- |
| Authenticated user | | | |
| Profile | | | |
| Tenant | | | |
| Membership lifecycle | | | |
| Roles | | | |
| Permission helper | | | |
| Trusted claim/context | | | |

State whether this is one-user-per-tenant or membership-based tenancy. Explain why
`auth.uid()` is or is not the tenant key.

## 3. Data model and isolation invariants

- Tables/columns/constraints/indexes:
- Tenant-aware foreign-key strategy:
- RLS `USING` and `WITH CHECK` rules:
- RPC, trigger, service-role, and `SECURITY DEFINER` boundaries:
- Storage, cache, realtime, queue, cron, webhook, and log scoping:
- Data retention, audit, and sensitive-field rules:

## 4. Access matrix

| Actor/role | Tenant relationship | Membership state | Resource | Operation | Result | Enforcement layer |
| --- | --- | --- | --- | --- | --- | --- |
| | | | | | | |

Include own-tenant allows and cross-tenant, unauthenticated, unaffiliated, inactive,
and forged-input denies.

## 5. State transitions

Define valid states, transition authority, idempotency keys, ordering, concurrency,
retry/reconnect behavior, offline behavior, and compensation or recovery paths for
web, iOS, Android, desktop, background, and realtime consumers as applicable.

## 6. API and client contract

- Endpoints/actions and validated inputs:
- Server-derived identity and tenant context:
- Response DTOs and error semantics:
- Node/Vercel runtime constraints:
- Expo platform behavior:
- Backward/forward compatibility window:

## 7. Migration and type handoff

- Ordered migration phases:
- Backfill and validation:
- Baseline Supabase type artifact and generation command:
- Expected post-migration type changes:
- Terra/Luna handoff payload:
- Rollback or roll-forward plan:

## 8. Verification and observability

- RLS and database policy tests:
- Server/API authorization tests:
- UI/platform behavior tests:
- Cross-tenant adversarial cases:
- Telemetry and audit signals without sensitive-data leakage:
- Deployment gates and acceptance criteria:

## 9. Decisions and risks

| Decision/risk | Resolution/mitigation | Owner | Blocking? |
| --- | --- | --- | --- |
| | | | |
