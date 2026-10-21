# Agent routing protocol

For every task, classify the work before editing files and follow
`config/agent-rules/multi-tenant-ai-agent-protocol.md`.

## Repository reality gate

- Verify the target workspace and its actual stack before applying a stack-specific rule.
- This repository currently uses FastAPI and SQLite for its own data plane. Supabase
  references here primarily monitor or bridge external workspaces. Do not claim that
  this repository has Supabase Auth, Postgres migrations, or RLS unless those systems
  have actually been introduced.
- When a request targets a bound external workspace, inspect that workspace rather
  than applying assumptions from this repository.
- Resolve bound external workspaces through `config/workspace-project-bindings.json`.
  Read the target repository's `AGENTS.md`, `WARP.md`, tracked playbook/operator
  guidance, and project-local profile before selecting a tier. The target profile is
  authoritative; do not duplicate or infer its stack, generated types, roles, or
  tenant model here. Do not impose a Node/TypeScript workflow on non-Node targets.

## Tier router

1. Route schema changes, tenant/RLS boundary changes, authentication-flow changes,
   and cross-platform state transitions to `tenant_architect` (GPT-5.6 Sol).
   Stop implementation and produce a structural Sol Architecture Specification.
2. Route feature additions, endpoints, UI layouts, and API data processing to
   `core_implementer` (GPT-5.6 Terra). For any Tier 1-triggered work, implementation
   is blocked until the Sol specification is accepted and supplied verbatim.
3. Route type declarations, unit tests, approved migration-file authoring, and
   configuration synchronization to `test_asset_engineer` (GPT-5.6 Luna).

Invoke the named custom agent whenever a tier trigger matches. For compound work,
run the Tier 1 -> Tier 2 -> Tier 3 handoff sequentially; do not parallelize dependent
architecture and implementation. If no trigger matches, continue in the current
session under the repository's normal rules.

## Non-negotiable tenant boundary

Never trust a request-supplied tenant, user, role, price, or authorization state.
Resolve identity and tenant scope from verified server-side auth context and enforce
the boundary in the database or server, not only in the UI. Every tenant-owned read,
write, RPC, cache key, storage path, realtime channel, and background job must carry
and validate the authoritative tenant scope.

`tenant_id = auth.uid()` is valid only for a documented one-user-per-tenant model.
For organization tenancy, authorize through an active membership that binds
`auth.uid()` to the row's tenant. Service-role access must be narrowly scoped and
explicitly justified.
