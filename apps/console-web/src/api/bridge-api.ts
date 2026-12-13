import { fetchJson } from './client';

export type BridgeDelivery = {
  delivery_id: string;
  message_id: string;
  status: string;
  attempt_count: number;
  provider_receipt_id: string | null;
  error_class: string | null;
  response_content?: string | null;
  updated_at: string;
  connection_class: string;
  provider?: string;
  sender_provider?: string | null;
  sender_agent_instance_id?: string | null;
  target_provider?: string | null;
  target_agent_instance_id?: string | null;
  about_path?: string | null;
};

export type BridgeParticipant = {
  agent_instance_id: string;
  provider: string;
  connection_class: string;
  state: string;
  last_seen_at: string | null;
  is_slot?: boolean;
};

export type BridgeConversation = {
  message_id: string;
  body: string;
  sender_provider: string | null;
  sender_agent_instance_id: string | null;
  target_provider: string | null;
  target_agent_instance_id: string | null;
  about_path: string | null;
  created_at: string;
  status: string | null;
  response_content: string | null;
};

export type BridgeAction = {
  priority: string;
  action: string;
  reason: string;
  why_it_matters: string;
  blocked_work: string[];
  who_is_waiting: string[];
  safe_actions: string[];
  consequence_of_postponing: string;
};

export type BridgeSnapshot = {
  workspace_id: string;
  enabled: boolean;
  connections: BridgeParticipant[];
  participants?: BridgeParticipant[];
  conversation?: BridgeConversation[];
  path_touches?: Array<{
    touch_id: string;
    path: string;
    agent_instance_id: string;
    provider: string;
    kind: string;
    created_at: string;
  }>;
  commit_gate?: {
    can_commit: boolean;
    commit_now: boolean;
    reasons: string[];
    detail: string;
    branch: string;
    dirty_paths: string[];
    path_conflicts: string[];
  };
  chatgpt_class?: { state: string; detail: string };
  receipt_states?: string[];
  deliveries: BridgeDelivery[];
  events: Array<{ sequence: number; event_type: string; actor: string; created_at: string }>;
  tasks: Array<{
    task_id: string;
    goal: string;
    status: string;
    owner_role: string;
    lease_holder: string | null;
    lease_expires_at: string | null;
  }>;
  ide_claude: { state: string; detail: string };
  morning_brief?: {
    generated_at: string;
    executive_summary: { headline: string; evidence_window: Record<string, number> };
    team_reports: Array<{
      agent: string;
      state: string;
      current_work: string;
      challenge: string;
      next_step: string;
      evidence: Record<string, unknown>;
      current_objective: string;
      completed_work: string[];
      work_in_progress: string;
      challenges: string[];
      collaborators: string[];
      recent_communications: BridgeConversation[];
      waiting_on: Array<{ task_id: string; goal: string; waiting_for: string[]; owner_role: string }>;
      most_recent_result: BridgeDelivery | null;
      next_action: string;
      freshness_at: string;
      evidence_identifiers: Record<string, Array<string | number>>;
    }>;
    agents: Array<{
      agent_instance_id: string;
      provider: string;
      label: string;
      connection_class: string;
      availability: string;
      assignable: boolean;
      missing: string[];
      remediation: string;
      capabilities: string[];
    }>;
    collaboration: {
      recent_messages: BridgeConversation[];
      recent_events: BridgeSnapshot['events'];
      waiting_dependencies: Array<{ task_id: string; goal: string; waiting_for: string[]; owner_role: string }>;
    };
    user_action_inbox: BridgeAction[];
    recent_outcomes: Array<BridgeDelivery & { outcome_state: string }>;
    next_moves: BridgeAction[];
    empty_state: string | null;
  };
  git_command_center?: {
    status: string;
    generated_at: string;
    branch?: string;
    upstream?: string | null;
    detail?: string;
    ahead?: number | null;
    behind?: number | null;
    conflicts?: Array<{ path: string; state: string }>;
    renames?: Array<{ path: string; state: string }>;
    deletes?: Array<{ path: string; state: string }>;
    candidate_commit_contents?: Array<{ state: string; path: string }> | null;
    counts?: { staged: number; unstaged: number; untracked: number };
    groups?: Record<string, { staged: string[]; unstaged: string[]; untracked: string[] }>;
    preflight?: {
      classification: string;
      dependency_closure: { closed: boolean; gaps: Array<{ source: string; missing_staged_dependency: string; import: string }> };
      problems: Array<{ class: string; severity: string; detail: string }>;
      retry: { automatic: boolean; max_automatic_attempts: number; reason: string };
      next_safe_action: string;
    };
  };
  github_operations?: {
    repository: string | null;
    remote?: string | null;
    default_branch?: string | null;
    current_branch?: string | null;
    source: string;
    pull_requests: { status: string; detail?: string; items: Array<{ number?: number; url?: string; title?: string; author?: string; requested_reviewers?: string[]; mergeability?: string | null; review_decision?: string | null; draft?: boolean; base_branch?: string | null }> };
    checks: { status: string; detail?: string; items: Array<{ name?: string; status?: string | null; conclusion?: string | null }> };
    branch_protection: { status: string; detail?: string };
    actions: string[];
  };
  safety_ledger?: { status: string; detail: string; operator_action: string };
  semi_autonomy?: { phase: string; automatic: string[]; requires_operator: string[]; denied: string[]; evidence: string };
};

export function fetchBridgeSnapshot(workspaceId: string): Promise<BridgeSnapshot> {
  return fetchJson(
    `/api/bridge/v1/workspaces/${encodeURIComponent(workspaceId)}`,
    {},
    'Bridge status unavailable',
  );
}

export function bindBridgeParticipant(input: {
  workspaceId: string;
  provider: 'claude' | 'codex';
}): Promise<BridgeParticipant> {
  return fetchJson(
    `/api/bridge/v1/workspaces/${encodeURIComponent(input.workspaceId)}/participants`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ provider: input.provider }),
    },
    'Bridge join failed',
  );
}

export function sendBridgeMessage(input: {
  workspaceId: string;
  fromAgentInstanceId: string;
  toAgentInstanceId: string;
  body: string;
  idempotencyKey: string;
  aboutPath?: string;
}): Promise<BridgeDelivery & { runtime: { runtime_id: string; label: string; content: string } }> {
  return fetchJson(
    `/api/bridge/v1/workspaces/${encodeURIComponent(input.workspaceId)}/messages`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        from_agent_instance_id: input.fromAgentInstanceId,
        to_agent_instance_id: input.toAgentInstanceId,
        body: input.body,
        idempotency_key: input.idempotencyKey,
        about_path: input.aboutPath || undefined,
      }),
    },
    'Bridge message failed',
    60_000,
  );
}

export function dispatchBridgeClaude(input: {
  workspaceId: string;
  body: string;
  idempotencyKey: string;
}): Promise<BridgeDelivery & { runtime: { runtime_id: string; label: string; content: string } }> {
  return fetchJson(
    `/api/bridge/v1/workspaces/${encodeURIComponent(input.workspaceId)}/dispatch`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        body: input.body,
        idempotency_key: input.idempotencyKey,
        target_class: 'axon_managed_claude',
      }),
    },
    'Bridge dispatch failed',
    60_000,
  );
}
