<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';

import {
  bindBridgeParticipant,
  dispatchBridgeClaude,
  fetchBridgeSnapshot,
  sendBridgeMessage,
  type BridgeSnapshot,
} from '../../api/bridge-api';
import { useShellStore } from '../../stores/shell';
import AxonBridgeEngineeringCenter from './AxonBridgeEngineeringCenter.vue';

const shell = useShellStore();
const snapshot = ref<BridgeSnapshot | null>(null);
const loading = ref(false);
const dispatching = ref(false);
const joining = ref('');
const error = ref('');
const prompt = ref('');
const aboutPath = ref('');
const fromId = ref('');
const toId = ref('');
const workspaceId = computed(() => shell.currentWorkspace?.workspace_id ?? '');
const participants = computed(() => snapshot.value?.participants ?? []);
const brief = computed(() => snapshot.value?.morning_brief);
const agents = computed(() => brief.value?.agents ?? []);
const claudeSlot = computed(() => participants.value.find((item) => item.provider === 'claude'));
const codexSlot = computed(() => participants.value.find((item) => item.provider === 'codex'));
const commitGate = computed(() => snapshot.value?.commit_gate);
const selectedSource = computed(() => agents.value.find((item) => item.agent_instance_id === fromId.value));
const selectedTarget = computed(() => agents.value.find((item) => item.agent_instance_id === toId.value));
const canTalk = computed(() => Boolean(
  prompt.value.trim()
  && selectedSource.value?.assignable
  && selectedTarget.value?.assignable
  && fromId.value !== toId.value,
));
const canDispatchClaude = computed(() => agents.value.some((item) => item.provider === 'claude' && item.assignable));
let refreshTimer: ReturnType<typeof setInterval> | undefined;

async function refresh(): Promise<void> {
  const requestedWorkspaceId = workspaceId.value;
  if (!requestedWorkspaceId || loading.value) {
    return;
  }
  loading.value = true;
  error.value = '';
  try {
    const nextSnapshot = await fetchBridgeSnapshot(requestedWorkspaceId);
    if (workspaceId.value === requestedWorkspaceId) {
      snapshot.value = nextSnapshot;
      const nextParticipants = nextSnapshot.participants ?? [];
      if (!fromId.value && nextParticipants.length) {
        fromId.value = nextParticipants[0]?.agent_instance_id ?? '';
      }
      if (!toId.value && nextParticipants.length > 1) {
        toId.value = nextParticipants[1]?.agent_instance_id ?? '';
      }
    }
  } catch (cause) {
    if (workspaceId.value === requestedWorkspaceId) {
      snapshot.value = null;
      error.value = cause instanceof Error ? cause.message : 'Bridge status unavailable';
    }
  } finally {
    if (workspaceId.value === requestedWorkspaceId) {
      loading.value = false;
    }
  }
}

async function join(provider: 'claude' | 'codex'): Promise<void> {
  if (!workspaceId.value) {
    return;
  }
  joining.value = provider;
  error.value = '';
  try {
    const bound = await bindBridgeParticipant({ workspaceId: workspaceId.value, provider });
    if (provider === 'claude') {
      fromId.value = bound.agent_instance_id;
    } else {
      toId.value = bound.agent_instance_id;
    }
    await refresh();
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Bridge join failed';
  } finally {
    joining.value = '';
  }
}

async function sendTalk(): Promise<void> {
  const body = prompt.value.trim();
  if (!body || !workspaceId.value || !fromId.value || !toId.value) {
    return;
  }
  dispatching.value = true;
  error.value = '';
  try {
    await sendBridgeMessage({
      workspaceId: workspaceId.value,
      fromAgentInstanceId: fromId.value,
      toAgentInstanceId: toId.value,
      body,
      idempotencyKey: crypto.randomUUID(),
      aboutPath: aboutPath.value.trim() || undefined,
    });
    prompt.value = '';
    await refresh();
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Bridge message failed';
  } finally {
    dispatching.value = false;
  }
}

async function dispatchClaude(): Promise<void> {
  const body = prompt.value.trim();
  if (!body || !workspaceId.value) {
    return;
  }
  dispatching.value = true;
  error.value = '';
  try {
    await dispatchBridgeClaude({
      workspaceId: workspaceId.value,
      body,
      idempotencyKey: crypto.randomUUID(),
    });
    prompt.value = '';
    await refresh();
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Bridge dispatch failed';
  } finally {
    dispatching.value = false;
  }
}

watch(
  workspaceId,
  () => {
    snapshot.value = null;
    fromId.value = '';
    toId.value = '';
    void refresh();
  },
  { immediate: true },
);

onMounted(() => {
  // Read-only snapshots only: never queue work, retry a delivery, or mutate Git.
  // `refresh` refuses overlap, so a slow runtime/GitHub observation cannot pile up.
  refreshTimer = setInterval(() => { void refresh(); }, 30_000);
});

onBeforeUnmount(() => {
  if (refreshTimer) {
    clearInterval(refreshTimer);
  }
});
</script>

<template>
  <section class="axon-bridge-panel" aria-label="Axon Bridge">
    <header>
      <div><p>Live collaboration</p><h3>Axon Bridge</h3></div>
      <button type="button" :disabled="loading" @click="refresh">
        {{ loading ? 'REFRESHING…' : 'REFRESH' }}
      </button>
    </header>
    <p v-if="error" class="axon-bridge-panel__error" role="alert">{{ error }}</p>
    <template v-else-if="snapshot">
      <p class="axon-bridge-panel__notice">
        Existing Claude IDE sessions: <strong>{{ snapshot.ide_claude.state }}</strong>.
        {{ snapshot.ide_claude.detail }}
      </p>
      <p class="axon-bridge-panel__notice">
        ChatGPT-class: <strong>{{ snapshot.chatgpt_class?.state }}</strong>.
        {{ snapshot.chatgpt_class?.detail }}
      </p>
      <section class="axon-bridge-panel__brief" aria-label="Morning brief">
        <div class="axon-bridge-panel__section-heading">
          <div><p>Operator morning brief</p><h4>{{ brief?.executive_summary.headline ?? 'Refreshing operational evidence…' }}</h4></div>
          <time v-if="brief?.generated_at">{{ brief.generated_at }}</time>
        </div>
        <p v-if="brief?.empty_state" class="axon-bridge-panel__empty">{{ brief.empty_state }}</p>
        <div class="axon-bridge-panel__grid">
          <article>
            <h5>Team reports</h5>
            <p v-if="!brief?.team_reports.length" class="axon-bridge-panel__empty">No managed-agent evidence yet.</p>
            <ol v-else>
              <li v-for="report in brief.team_reports" :key="report.agent">
                <strong>{{ report.agent }}</strong> · {{ report.state }}<br>
                <span>Now: {{ report.current_work }}</span><br>
                <span>Challenge: {{ report.challenge }}</span><br>
                <span>Next: {{ report.next_step }}</span>
                <p>Collaborators: {{ report.collaborators.join(', ') || 'none evidenced' }}</p>
                <p>Most recent result: {{ report.most_recent_result?.status || 'none evidenced' }}<span v-if="report.most_recent_result?.error_class"> · {{ report.most_recent_result.error_class }}</span></p>
                <details>
                  <summary>More evidence · {{ report.freshness_at }}</summary>
                  <p>Objective: {{ report.current_objective }} · {{ report.work_in_progress }}</p>
                  <p>Completed: {{ report.completed_work.join(', ') || 'none evidenced' }}</p>
                  <p>Challenges: {{ report.challenges.join(', ') || 'none evidenced' }}</p>
                  <p>Waiting: {{ report.waiting_on.map((item) => item.goal).join(', ') || 'nothing evidenced' }}</p>
                  <p>Next action: {{ report.next_action }}</p>
                  <p>Tasks: {{ report.evidence_identifiers.task_ids.join(', ') || 'none' }}</p>
                  <p>Deliveries: {{ report.evidence_identifiers.delivery_ids.join(', ') || 'none' }}</p>
                  <p>Messages: {{ report.evidence_identifiers.message_ids.join(', ') || 'none' }}</p>
                </details>
              </li>
            </ol>
          </article>
          <article>
            <h5>Waiting and dependencies</h5>
            <p v-if="!brief?.collaboration.waiting_dependencies.length" class="axon-bridge-panel__empty">No task dependency is currently blocking work.</p>
            <ol v-else>
              <li v-for="item in brief.collaboration.waiting_dependencies" :key="item.task_id">
                <strong>{{ item.goal }}</strong><br>Waiting for {{ item.waiting_for.join(', ') }}
              </li>
            </ol>
          </article>
          <article>
            <h5>Your action inbox</h5>
            <ol>
              <li v-for="item in brief?.user_action_inbox ?? []" :key="item.action">
                <strong>{{ item.priority }}</strong> · {{ item.action }}<br>{{ item.reason }}
                <p>Why: {{ item.why_it_matters }}</p>
                <p>Blocked work: {{ item.blocked_work.join(', ') || 'none evidenced' }}</p>
                <p>Who is waiting: {{ item.who_is_waiting.join(', ') || 'none evidenced' }}</p>
                <p>Safe actions: {{ item.safe_actions.join(' · ') }}</p>
                <p>If postponed: {{ item.consequence_of_postponing }}</p>
              </li>
            </ol>
          </article>
          <article>
            <h5>Recent communications</h5>
            <p v-if="!brief?.collaboration.recent_messages.length" class="axon-bridge-panel__empty">No Axon-bus communications recorded.</p>
            <ol v-else>
              <li v-for="message in brief.collaboration.recent_messages" :key="message.message_id">
                <strong>{{ message.sender_provider || 'unknown sender' }} → {{ message.target_provider || 'unknown recipient' }}</strong>
                · {{ message.status || 'unknown' }} · {{ message.created_at }}
                <p>{{ message.body }}</p>
                <p v-if="message.response_content">Reply: {{ message.response_content }}</p>
              </li>
            </ol>
          </article>
          <article>
            <h5>Recent outcomes and next moves</h5>
            <p v-if="!brief?.recent_outcomes.length" class="axon-bridge-panel__empty">No completed or failed delivery outcomes recorded.</p>
            <ol v-else>
              <li v-for="outcome in brief.recent_outcomes" :key="outcome.delivery_id">
                <strong>{{ outcome.provider || 'Unknown worker' }}</strong> · {{ outcome.outcome_state }} · {{ outcome.updated_at }}
                <p v-if="outcome.error_class">{{ outcome.error_class }}</p>
                <p v-if="outcome.response_content">{{ outcome.response_content }}</p>
              </li>
            </ol>
            <p v-for="move in brief?.next_moves ?? []" :key="move.action">Next: {{ move.action }}</p>
          </article>
        </div>
      </section>
      <section aria-label="Worker readiness">
        <h4>Managed worker readiness</h4>
        <p>Only workers with authenticated runtime proof and the required MCP capability can receive work. Presence is never assignment authority.</p>
        <ol class="axon-bridge-panel__readiness">
          <li v-for="agent in agents" :key="agent.agent_instance_id">
            <strong>{{ agent.label }}</strong> · <span :class="agent.assignable ? 'is-ready' : 'is-blocked'">{{ agent.availability }}</span>
            <span v-if="agent.assignable"> · ready for bounded consultative work</span>
            <span v-else> · missing {{ agent.missing.join(', ') }}. {{ agent.remediation }}</span>
          </li>
        </ol>
      </section>
      <section>
        <h4>Join providers</h4>
        <p>Bind Axon-managed Claude and Codex slots. They talk through Axon, not native provider inboxes.</p>
        <div class="axon-bridge-panel__actions">
          <button type="button" :disabled="Boolean(joining)" @click="join('claude')">
            {{ joining === 'claude' ? 'JOINING…' : claudeSlot ? 'CLAUDE JOINED' : 'JOIN CLAUDE' }}
          </button>
          <button type="button" :disabled="Boolean(joining)" @click="join('codex')">
            {{ joining === 'codex' ? 'JOINING…' : codexSlot ? 'CODEX JOINED' : 'JOIN CODEX' }}
          </button>
        </div>
        <ol v-if="participants.length">
          <li v-for="item in participants" :key="item.agent_instance_id">
            <strong>{{ item.provider }}</strong> · {{ item.state }} · {{ item.agent_instance_id }}
          </li>
        </ol>
      </section>
      <form @submit.prevent="sendTalk">
        <label for="bridge-from">From</label>
        <select id="bridge-from" v-model="fromId">
          <option value="" disabled>Select sender</option>
          <option v-for="item in participants" :key="item.agent_instance_id" :value="item.agent_instance_id">
            {{ item.provider }}
          </option>
        </select>
        <label for="bridge-to">To</label>
        <select id="bridge-to" v-model="toId">
          <option value="" disabled>Select target</option>
          <option v-for="item in participants" :key="'to-' + item.agent_instance_id" :value="item.agent_instance_id">
            {{ item.provider }}
          </option>
        </select>
        <label for="bridge-path">About path (optional)</label>
        <input id="bridge-path" v-model="aboutPath" maxlength="500" placeholder="services/control-plane/app/bridge/store.py" />
        <label for="bridge-prompt">Ask or tell</label>
        <textarea id="bridge-prompt" v-model="prompt" maxlength="8000" placeholder="Ask Codex about this path, or tell Claude what you found…" />
        <div class="axon-bridge-panel__actions">
          <button type="submit" :disabled="dispatching || !canTalk">
            {{ dispatching ? 'SENDING…' : 'SEND ON AXON BUS' }}
          </button>
          <button type="button" :disabled="dispatching || !prompt.trim() || !canDispatchClaude" @click="dispatchClaude">
            NEW CLAUDE RUN
          </button>
        </div>
        <p v-if="prompt.trim() && !canTalk" class="axon-bridge-panel__empty">
          A send target must be a managed, assignable worker. Check the missing capability or runtime evidence above.
        </p>
      </form>
      <AxonBridgeEngineeringCenter
        :git="snapshot.git_command_center"
        :github="snapshot.github_operations"
        :safety="snapshot.safety_ledger"
        :autonomy="snapshot.semi_autonomy"
      />
      <section>
        <h4>Commit gate</h4>
        <p>
          <strong>{{ commitGate?.commit_now ? 'Commit now' : 'Do not commit' }}</strong>
          · {{ commitGate?.detail }}
        </p>
        <p v-if="commitGate?.branch">Branch {{ commitGate.branch }}</p>
        <p v-if="commitGate?.reasons?.length">Reasons: {{ commitGate.reasons.join(', ') }}</p>
        <p v-if="commitGate?.dirty_paths?.length">Dirty: {{ commitGate.dirty_paths.join(', ') }}</p>
      </section>
      <section>
        <h4>Conversation</h4>
        <p v-if="!snapshot.conversation?.length">No Axon-bus messages yet. Join Claude and Codex, then send.</p>
        <ol v-else>
          <li v-for="item in snapshot.conversation" :key="item.message_id">
            <strong>{{ item.status || 'queued' }}</strong>
            · {{ item.sender_provider }} → {{ item.target_provider }}
            <span v-if="item.about_path"> · {{ item.about_path }}</span>
            <pre>{{ item.body }}</pre>
            <pre v-if="item.response_content">{{ item.response_content }}</pre>
          </li>
        </ol>
      </section>
      <section>
        <h4>Code attribution</h4>
        <p v-if="!snapshot.path_touches?.length">No path touches recorded. Include an about path when sending.</p>
        <ol v-else>
          <li v-for="item in snapshot.path_touches" :key="item.touch_id">
            <strong>{{ item.provider }}</strong> · {{ item.kind }} · {{ item.path }} · {{ item.created_at }}
          </li>
        </ol>
      </section>
      <section>
        <h4>Axon-managed run records</h4>
        <p v-if="!snapshot.connections.length">No Axon-managed Bridge runs are recorded.</p>
        <ol v-else>
          <li v-for="connection in snapshot.connections" :key="connection.agent_instance_id">
            <strong>{{ connection.provider }}</strong> · {{ connection.connection_class }} · {{ connection.state }}
            <span v-if="connection.last_seen_at"> · last seen {{ connection.last_seen_at }}</span>
          </li>
        </ol>
      </section>
      <section>
        <h4>Workspace tasks</h4>
        <p v-if="!snapshot.tasks.length">No task-ledger entries for this workspace.</p>
        <ol v-else>
          <li v-for="task in snapshot.tasks" :key="task.task_id">
            <strong>{{ task.status }}</strong> · {{ task.goal }}
            <span v-if="task.owner_role"> · owner {{ task.owner_role }}</span>
            <span v-if="task.lease_expires_at"> · lease to {{ task.lease_expires_at }}</span>
          </li>
        </ol>
      </section>
      <section>
        <h4>Delivery history</h4>
        <p v-if="!snapshot.deliveries.length">No live Bridge deliveries for this workspace.</p>
        <ol v-else>
          <li v-for="delivery in snapshot.deliveries" :key="delivery.delivery_id">
            <strong>{{ delivery.status }}</strong> · {{ delivery.connection_class }} · {{ delivery.updated_at }}
            <span v-if="delivery.error_class"> · {{ delivery.error_class }}</span>
            <pre v-if="delivery.response_content">{{ delivery.response_content }}</pre>
          </li>
        </ol>
      </section>
      <section>
        <h4>Bridge event timeline</h4>
        <p v-if="!snapshot.events.length">No Bridge events for this workspace.</p>
        <ol v-else>
          <li v-for="event in snapshot.events" :key="event.sequence">
            <strong>{{ event.event_type }}</strong> · {{ event.actor }} · {{ event.created_at }}
          </li>
        </ol>
      </section>
    </template>
    <p v-else-if="!loading">Bridge is unavailable for this workspace. It requires an enabled server-side workspace grant and authenticated operator session.</p>
  </section>
</template>

<style scoped>
.axon-bridge-panel { display: grid; gap: 16px; min-height: 360px; padding: 20px; color: var(--text-primary, #e9edf7); }
.axon-bridge-panel header { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.axon-bridge-panel p { margin: 0; color: var(--text-secondary, #9ca8bc); }
.axon-bridge-panel h3, .axon-bridge-panel h4 { margin: 2px 0 0; }
.axon-bridge-panel form { display: grid; gap: 8px; max-width: 760px; }
.axon-bridge-panel textarea, .axon-bridge-panel input, .axon-bridge-panel select {
  min-height: 36px; resize: vertical; padding: 8px; color: inherit;
  background: rgba(255,255,255,.04); border: 1px solid rgba(255,255,255,.12);
}
.axon-bridge-panel textarea { min-height: 100px; }
.axon-bridge-panel button { width: max-content; padding: 8px 12px; }
.axon-bridge-panel__actions { display: flex; flex-wrap: wrap; gap: 8px; }
.axon-bridge-panel ol { display: grid; gap: 8px; padding-left: 20px; }
.axon-bridge-panel pre { max-height: 180px; overflow: auto; white-space: pre-wrap; }
.axon-bridge-panel__error { color: #ff9b8e !important; }
.axon-bridge-panel__notice { border-left: 3px solid #d9a94d; padding-left: 10px; }
.axon-bridge-panel__brief { padding: 16px; border: 1px solid rgba(130, 173, 234, .28); border-radius: 10px; background: rgba(77, 116, 176, .08); }
.axon-bridge-panel__section-heading { display: flex; justify-content: space-between; gap: 16px; align-items: start; }
.axon-bridge-panel__section-heading time, .axon-bridge-panel__section-heading span { color: var(--text-secondary, #9ca8bc); font-size: 12px; }
.axon-bridge-panel__grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; margin-top: 12px; }
.axon-bridge-panel__grid article { padding: 12px; border-radius: 8px; background: rgba(255, 255, 255, .025); }
.axon-bridge-panel h5 { margin: 0 0 8px; }
.axon-bridge-panel__empty { color: var(--text-secondary, #9ca8bc); }
.axon-bridge-panel__readiness { list-style: none; padding-left: 0; }
.axon-bridge-panel__readiness li { padding: 8px 0; border-bottom: 1px solid rgba(255,255,255,.08); }
.is-ready { color: #61d394; }
.is-blocked { color: #f1ae65; }
@media (max-width: 680px) { .axon-bridge-panel__section-heading { display: grid; } }
</style>
