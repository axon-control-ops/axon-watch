# Dashpro task/team boards and dashboard upgrade plan

## Objective

Inspect the **Dashpro workspace** and produce a detailed, evidence-backed Markdown plan to improve its task/team boards, dashboard UI/UX, business logic, workflows, tools, communication, realtime updates, and notifications.

The desired outcome is a practical work-management experience that helps people understand their responsibilities, coordinate work, follow procedures, and complete assigned tasks efficiently. Each dashboard must have a distinct purpose and functions suited to its users and assigned work, while retaining consistent shared interaction patterns.

This request is for an audit and upgrade plan, not application implementation.

## User concerns to investigate

Treat these as user-reported concerns to validate, not established audit findings:

- The task/teams board feels incomplete and does not function as a true task board.
- Available tools do not sufficiently support the work people need to do.
- Communication and coordination do not flow effectively between tasks, teams, and dashboards.
- Dashboards need differentiated functions that reflect their users' actual responsibilities.
- Realtime updates and notifications are needed to keep work coordinated.
- The programme UI needs collapsible sections for every category, with meaningful information and processes/procedures, rather than only status labels such as “Planned.”

## Workspace discovery and repository rules

1. Resolve Dashpro through `config/workspace-project-bindings.json` in the current Axon Watch workspace. Do not guess the target path or substitute Axon Watch for Dashpro.
2. Read the target workspace's `AGENTS.md`, `WARP.md`, tracked playbook/operator guidance, and project-local profile. Inspect branch/worktree state and preserve existing user changes.
3. Establish the actual stack, supported platforms, dashboard inventory, role and permission vocabulary, tenant model, task/team/programme entities, and existing communication and notification mechanisms from source evidence.
4. Follow `config/agent-rules/multi-tenant-ai-agent-protocol.md` and the target's authoritative instructions. Report missing or contradictory binding/profile information rather than inventing it. Do not assume Supabase, Expo, TypeScript, or Axon Watch's FastAPI/SQLite stack applies to Dashpro.
5. Record the task classification. Where proposed schema, authorization, authentication, or cross-platform state transitions trigger Tier 1, invoke `tenant_architect` and produce the structural Sol Architecture Specification required by repository rules. Keep dependent architecture and implementation sequential. Future Tier 2 work belongs to `core_implementer`; Tier 3 assets belong to `test_asset_engineer`. Implementation requires the accepted Tier 1 specification supplied verbatim where applicable; do not implement as part of this planning task.

## Suggested skills

Use all skills relevant to this scope, selecting them by the work actually discovered. Do not activate unrelated workflows merely to use the whole catalogue.

- `app-flow-auditor`: inspect existing journeys, dashboard navigation, design inconsistencies, and broken or incomplete flows; anchor recommendations to evidence.
- `app-delivery-workflow`: turn the findings into a phased plan with dependencies, acceptance criteria, verification, and release considerations.
- `realtime-notifications`: plan event propagation, notification delivery, deep links, and behavior across reconnects and supported app lifecycle states.

If discovery establishes a need, add focused skills such as `multi-tenant-rbac` for permission boundaries, `expo-cross-platform-ui` for confirmed Expo interfaces, and `supabase-schema-change` for confirmed Supabase schema proposals. Use other advertised specialists only when their scope applies. Skill availability does not establish connected services or permission to change live data.

## Audit the current experience

Trace representative journeys from discovering work through assignment, execution, communication, handoff, and completion. Inspect source and, when available, the running UI using existing authorized access. Separate observed runtime behavior from conclusions based on source inspection.

For each material finding, capture:

- Affected dashboard, screen, route, component, or service, with actual source references.
- Intended user and task, current behavior, and the specific friction or failure.
- Whether the finding is confirmed, a user-reported concern, or an unverified hypothesis.
- Consequence for clarity, coordination, effort, correctness, or completion.
- Recommended change, rationale, dependencies, and observable acceptance criteria.

Inventory what already works and should be retained. Distinguish missing features from existing features that are hidden, disconnected, or difficult to use. If runtime access is unavailable, document the gap and the exact journeys still requiring validation.

## Required planning areas

### 1. Dashboard purposes and responsibilities

Create a matrix covering every discovered dashboard: authorized users, primary purpose, assigned work, essential information, available actions/tools, incoming and outgoing handoffs, communication needs, and success signals.

Specify what makes each dashboard functionally distinct. Avoid cosmetic differentiation or duplicating the same generic board everywhere. Identify shared components and interaction conventions that should remain consistent. Use verified role names; label any proposed new role or permission as a decision requiring review.

### 2. Task and team board behavior

Define what a complete work journey requires in Dashpro's actual domain. Evaluate capabilities such as task creation, ownership, assignment, status transitions, prioritization, deadlines, search/filtering, task details, supporting information, dependencies, and handoffs. These are evaluation candidates, not a preapproved feature list: recommend only what addresses demonstrated needs.

Describe the proposed board structure, useful views, task-card content, detail layout, team context, and navigation between work and its supporting information. Explain which actions belong directly on the board and which belong in task details.

For proposed workflow changes, define states, allowed transitions, authorized actors, required inputs, validation, blocked conditions, completion evidence, and reopening or correction behavior where relevant. Connect UI actions to authoritative server behavior rather than treating status labels as the entire workflow.

### 3. Programme UI and collapsible categories

Discover the existing programme categories and propose a collapsible section for **every category**. Do not invent category names or institutional procedures.

Specify each section's collapsed summary and expanded content. Determine how it should expose purpose, relevant details, process/procedure, responsible people, required actions, supporting resources, progress, blockers, and completion requirements where those concepts fit the actual domain.

Explain default expansion, expand/collapse controls, navigation to a specific section, state persistence where appropriate, mobile behavior, and keyboard/screen-reader accessibility. Statuses such as “Planned” may remain useful summaries, but must lead to actionable information and next steps.

Identify missing procedure content and who must supply or approve it. Clearly label proposed content structures rather than presenting invented procedures as policy.

### 4. Communication and coordination

Map how task owners, teammates, and other verified participants exchange information and hand off work. Evaluate contextual discussions, mentions, activity history, announcements, and existing channels only where they address discovered gaps.

Define where each type of communication lives, how it links to a task/team/programme, who can see or act on it, and how users move from a message to the required action without losing context. Address fragmented conversations, unread state, and duplicated information where applicable. Explain when a workflow event needs a notification versus a passive activity record.

### 5. Realtime updates and notifications

Provide an event matrix covering relevant changes, recipients, permission scope, affected views, delivery surfaces, deep-link destinations, and unread/read behavior. Separate required realtime state synchronization from user-facing notification delivery.

Plan behavior for simultaneous edits, optimistic updates if used, failed writes, duplicate or out-of-order events, reconnect catch-up, stale data, revoked access, and supported foreground/background/offline states. State which capabilities already exist, which need extension, and which remain unverified.

Recommend notification controls and noise reduction appropriate to the workflows. Do not assume external email, push, or messaging providers are connected. Explain any delivery limitations and integration decisions using the actual stack and current official documentation where needed.

### 6. UI/UX quality and integration

Cover navigation, information hierarchy, progressive disclosure, responsive behavior, accessibility, and empty/loading/error/permission-denied states across the affected flows. Describe concrete interactions or lightweight wireframes where they clarify the proposal.

Map each proposed capability to existing components, APIs, state management, data structures, and services where verified. Label new interfaces and entities as proposals. Reuse working architecture where appropriate and expose consequential decisions rather than silently selecting a new stack.

For tenant-owned data and events, derive identity and tenant scope from verified server-side context and enforce authorization on the server/database, including subscriptions and notification recipients. UI visibility alone is insufficient. Follow the target's documented tenant model.

## Detailed Markdown plan deliverable

Save the completed plan in the verified Dashpro workspace using its documentation conventions. If no convention exists, use the proposed fallback `docs/plans/task-team-dashboard-upgrade-plan.md`; report the actual final path. Preserve existing files rather than overwriting unrelated work.

Include:

1. Outcome and scope, with an explicit distinction between findings and proposals.
2. Current-state audit and evidence references.
3. Dashboard responsibility/function matrix.
4. Proposed task/team information architecture and end-to-end workflows.
5. Programme category collapsible-section design and procedure-content needs.
6. Communication flows and realtime/notification event matrix.
7. Architecture implications and required Tier 1 specification references.
8. Prioritized implementation phases, dependencies, and acceptance criteria for each work package. Explain prioritization through user impact and prerequisites. Do not invent deadlines or commitments.
9. Verification plan covering role-specific journeys, applicable tenant deny paths, task transitions, realtime/reconnect behavior, notification routing, accessibility, and supported platforms.
10. Rollout and compatibility considerations appropriate to the proposed changes, including handling existing records if their meaning changes.
11. Risks, assumptions, unresolved decisions, unavailable evidence, and necessary next actions.

Make work packages specific enough for subsequent implementation: problem, proposed behavior, affected verified areas, dependencies, architecture decisions, and how completion will be demonstrated. Keep optional enhancements separate from essential fixes.

## Critical review and completion criteria

Before delivery, re-read the original request and check that UI/UX, logic, flow, tools, communication, differentiated dashboards, realtime updates, notifications, and collapsible programme categories are all substantively addressed.

Review material findings as confirmed errors, missing work, unsupported assumptions, unverified claims, quality improvements, or verified/no issue. Correct unsupported conclusions and contradictions. Verify referenced paths and distinguish checks actually performed from future implementation tests. Do not claim the application has been changed, tested, or deployed when only the plan exists.

The plan is complete when every discovered dashboard has a justified purpose, recommended changes have evidence or an explicit proposal label, programme categories have actionable expanded-content designs, communication and event flows are defined, and phased work has observable acceptance criteria. Explicitly document anything blocked by unavailable access or unresolved product decisions.

Return the Markdown file link with a concise summary of the main findings, proposed priorities, validation actually performed, and material open decisions. Use the user's requested critical-review response structure when provided, and base confidence on available evidence.
