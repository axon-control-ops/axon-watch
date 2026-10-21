<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';

import { openWatchConnectors } from '../../composables/useIdeEditorStatusBar';
import { buildOperatorQuickGuide, type OperatorQuickGuideActionId } from '../../lib/operator-quick-guide';
import {
  effectiveRequiredConnectorsUnavailable,
  isLegacyConnectorGlanceVisible,
} from '../../lib/connector-glance-view';
import {
  type OperatorCenterView,
} from '../../lib/operator-brain-graph-view';
import {
  operatorAgentSummary,
  operatorExecutionStage,
  operatorLiveFeed,
  operatorRadarTone,
  operatorStatusRail,
} from '../../lib/operator-status-radar-view';
import { shouldHideLiveExecutionFeed, isAutoCompleteRunSummary } from '../../lib/operator-run-strip-view';
import { leftSidebarAttentionBadgeCount } from '../../lib/left-sidebar-mode';
import { kairoPresenceModuleParts } from '../../lib/mockup-shell-view';
import { resolveKairoPresenceState } from '../../lib/kairo-presence';
import {
  formatRunDisplayName,
  formatRunIdentityLabel,
} from '../../lib/run-display';
import {
  runContinueActionLabel,
  shouldOfferRunStop,
} from '../../lib/run-lifecycle-ui';
import {
  kairoConversationPhase,
} from '../../features/kairo-conversation/kairo-conversation-state';
import { useShellStore } from '../../stores/shell';
import {
  operatorTerminalDockActionLabel,
  workbenchTerminalPanelAlive,
  workbenchTerminalPanelAriaLabel,
  workbenchTerminalPanelTitle,
} from '../../lib/workbench-terminal-panel-view';
import ConnectorsRailPanel from './ConnectorsRailPanel.vue';
import OperatorBrainGraphPanel from './OperatorBrainGraphPanel.vue';
import OperatorFleetHealthGrid from './OperatorFleetHealthGrid.vue';
import OperatorIncidentFeedPanel from './OperatorIncidentFeedPanel.vue';
import OperatorRunStripPanel from './OperatorRunStripPanel.vue';
import OperatorStatusRadarPanelHeader from './OperatorStatusRadarPanelHeader.vue';
import OperatorTaskBoardPanel from './OperatorTaskBoardPanel.vue';
import MissionControlLiveOpsPanel from './MissionControlLiveOpsPanel.vue';
import AxonBridgePanel from './AxonBridgePanel.vue';
import OperatorEmailInboxPanel from './OperatorEmailInboxPanel.vue';
import AttentionStackPanel from './AttentionStackPanel.vue';
import LeadReviewOverlay from './LeadReviewOverlay.vue';
import { closeLeadReviewOverlay } from '../../features/lead-review/lead-review-overlay-state';
import { isEmailSignalRead } from '../../lib/email-read-state';

const props = defineProps<{
  terminalVisible: boolean;
}>();

const emit = defineEmits<{
  toggleTerminal: [];
}>();

const shell = useShellStore();

const continueActionLabel = computed(() =>
  runContinueActionLabel({
    phase: shell.primaryActiveRun?.phase,
    agentStreamActive: shell.agentStreamActive,
    mode: shell.primaryActiveRun?.mode,
    pending: shell.runMutationState === 'resuming',
    continueLabel: 'CONTINUE RUN',
    resumeLabel: 'RESUME RUN',
  }),
);

const centerView = computed(() => shell.operatorCenterView);
const brainHeroMode = computed(() => shell.operatorBrainGalaxyActive);

function setCenterView(view: OperatorCenterView): void {
  shell.setOperatorCenterView(view);
}

const workspaceId = computed(() => shell.currentWorkspace?.workspace_id ?? null);
const pendingApprovals = computed(
  () =>
    shell.operatorBriefing?.pending_approvals.count ??
    shell.runtimeSummary?.approvals.pending_count ??
    0,
);

const watchConnected = computed(() => shell.runtimeSummary?.watch.connected ?? false);

const requiredConnectorsUnavailable = computed(() =>
  effectiveRequiredConnectorsUnavailable(shell.connectorsSummary, watchConnected.value),
);

const radarTone = computed(() =>
  operatorRadarTone({
    runtimeSummary: shell.runtimeSummary,
    briefing: shell.operatorBriefing,
    pendingApprovals: pendingApprovals.value,
    requiredConnectorsUnavailable: requiredConnectorsUnavailable.value,
  }),
);

const reviewReadyRuns = computed(() =>
  shell.runs.filter(
    (run) =>
      run.phase === 'review_ready' &&
      run.workspace_id === shell.currentWorkspace?.workspace_id,
  ),
);

const executionStage = computed(() =>
  operatorExecutionStage({
    workspaceId: workspaceId.value,
    runtimeSummary: shell.runtimeSummary,
    briefing: shell.operatorBriefing,
    loadState: shell.briefingLoadState,
    primaryActiveRun: shell.primaryActiveRun,
    workspaceReviewReadyCount: reviewReadyRuns.value.length,
    requiredConnectorsUnavailable: requiredConnectorsUnavailable.value,
  }),
);

const liveFeed = computed(() =>
  operatorLiveFeed({
    historyRows: shell.runHistoryRows,
    currentStep: shell.primaryActiveRun?.current_step ?? null,
    lastAgentMessage: shell.latestWorkspaceAgentOutput,
    advise: executionStage.value.advise,
    hasActiveRun: executionStage.value.hasActiveRun,
  }),
);

const agentSummary = computed(() =>
  operatorAgentSummary({
    historyRows: shell.runHistoryRows,
    currentStep: shell.primaryActiveRun?.current_step ?? null,
    lastAgentMessage: shell.latestWorkspaceAgentOutput,
  }),
);

const statusRail = computed(() =>
  operatorStatusRail({
    workspaceId: workspaceId.value,
    runtimeSummary: shell.runtimeSummary,
    briefing: shell.operatorBriefing,
    pendingApprovals: pendingApprovals.value,
    connectorsLoadState: shell.connectorsLoadState,
    connectorsSummary: shell.connectorsSummary,
  }),
);

function handleStatusRailAction(action: 'focus-connectors'): void {
  if (action === 'focus-connectors') {
    openWatchConnectors(shell);
  }
}

const attentionBadgeCount = computed(() =>
  leftSidebarAttentionBadgeCount({
    pendingApprovals: pendingApprovals.value,
    briefing: shell.operatorBriefing,
    inboxItems: shell.inboxItems,
    inboxLoadState: shell.inboxLoadState,
  }),
);

const openEmailCount = computed(
  () =>
    shell.inboxItems.filter(
      (item) => item.source === 'email' && !isEmailSignalRead(item.signal_id),
    ).length,
);

const dispatchQueuedCount = computed(() => {
  let waiting = 0;
  for (const task of shell.workspaceTasksForCurrentWorkspace) {
    const status = String(task.status ?? '').trim().toLowerCase();
    if (!status || status === 'queued' || status === 'waiting') {
      waiting += 1;
    }
  }
  return waiting;
});
const kairoParts = computed(() => {
  const highSignals =
    shell.operatorBriefing?.top_signals.filter((signal) => signal.severity === 'high').length ??
    0;
  const criticalSignals =
    shell.operatorBriefing?.top_signals.filter((signal) => signal.severity === 'critical')
      .length ?? 0;
  const state = resolveKairoPresenceState({
    pendingApprovals: pendingApprovals.value,
    criticalSignals,
    highSignals,
    openSignals: shell.runtimeSummary?.signals.open_count ?? shell.operatorBriefing?.top_signals.length ?? 0,
    watchConnected: shell.runtimeSummary?.watch.connected ?? false,
    runtimeLoaded: shell.runtimeSummaryLoadState === 'loaded',
  });
  return kairoPresenceModuleParts(state);
});

const showStopAction = computed(() =>
  shouldOfferRunStop(shell.primaryActiveRun?.can_stop),
);

const onlyAutoCompleteReviewBacklog = computed(
  () =>
    reviewReadyRuns.value.length > 0 &&
    reviewReadyRuns.value.every((run) => isAutoCompleteRunSummary(run.summary)) &&
    pendingApprovals.value === 0 &&
    (!shell.primaryActiveRun || shell.primaryActiveRun.phase === 'review_ready'),
);

const showLiveFeed = computed(
  () =>
    !shouldHideLiveExecutionFeed({
      reviewReadyRuns: reviewReadyRuns.value,
      primaryActiveRun: shell.primaryActiveRun,
    }) &&
    (executionStage.value.hasActiveRun ||
      pendingApprovals.value > 0 ||
      shell.runHistoryRows.length > 0),
);

const showMissionStage = computed(
  () =>
    !onlyAutoCompleteReviewBacklog.value &&
    (executionStage.value.hasActiveRun ||
      pendingApprovals.value > 0 ||
      shell.canResumePrimaryRun ||
      shell.canCompletePrimaryRun),
);

const showRunActions = computed(
  () =>
    !onlyAutoCompleteReviewBacklog.value &&
    (showStopAction.value ||
      shell.canResumePrimaryRun ||
      shell.canCompletePrimaryRun ||
      shell.pendingApprovalsCount > 0),
);

const legacyConnectorGlanceVisible = computed(() =>
  isLegacyConnectorGlanceVisible({
    connectorsLoadState: shell.connectorsLoadState,
    items: shell.connectorsItems,
    summary: shell.connectorsSummary,
    watchConnected: shell.runtimeSummary?.watch.connected ?? false,
    layoutMode: shell.layoutMode,
  }),
);

const quickGuide = computed(() =>
  buildOperatorQuickGuide({
    runPhase: shell.primaryActiveRun?.phase ?? null,
    hasActiveRun: executionStage.value.hasActiveRun,
    pendingApprovals: pendingApprovals.value,
    layoutMode: shell.layoutMode,
    terminalVisible: props.terminalVisible,
    legacyConnectorGlanceVisible: legacyConnectorGlanceVisible.value,
    requiredConnectorsUnavailable: requiredConnectorsUnavailable.value,
  }),
);

// Idle Grid stays readable: only attention guides overlay as standalone cards.
const showStandaloneQuickGuide = computed(
  () =>
    !showMissionStage.value &&
    Boolean(quickGuide.value) &&
    quickGuide.value?.tone === 'attention',
);

onMounted(() => {
  if (
    shell.operatorFleetHealthLoadState === 'idle' ||
    shell.operatorFleetHealthLoadState === 'error'
  ) {
    void shell.loadOperatorFleetHealth();
  }
  if (shell.currentWorkspace?.workspace_id) {
    void shell.loadWorkspaceTasks(shell.currentWorkspace.workspace_id);
  }
  // Park the Brain Graph floating orb after stage chrome exists in the DOM.
  // Skip when the operator pinned a custom placement (persisted across refresh).
  window.setTimeout(() => {
    if (
      shell.layoutMode === 'operator' &&
      shell.operatorBrainGalaxyActive &&
      shell.voiceOrbVisible &&
      !shell.voiceOrbUserPinned
    ) {
      shell.requestVoiceOrbSmartDodge({ preferredDock: 'bottom-left' });
    }
  }, 80);
});

watch(
  () => kairoConversationPhase.value,
  (phase) => {
    if (shell.layoutMode !== 'operator') {
      return;
    }
    if (centerView.value === 'graph' || centerView.value === 'vaxon') {
      return;
    }
    if (phase !== 'idle') {
      setCenterView('vaxon');
    }
  },
);

const terminalRunPhase = computed(() => shell.primaryActiveRun?.phase ?? null);

const terminalDockAlive = computed(
  () => !props.terminalVisible && workbenchTerminalPanelAlive(terminalRunPhase.value),
);

const terminalPanelTitle = computed(() =>
  workbenchTerminalPanelTitle(props.terminalVisible, terminalRunPhase.value),
);

const terminalPanelAriaLabel = computed(() =>
  workbenchTerminalPanelAriaLabel(props.terminalVisible, terminalRunPhase.value),
);

const workspaceTerminalLabel = computed(() => {
  if (!workspaceId.value) {
    return 'No workspace selected';
  }

  const workspacePart = shell.runtimeSummary?.watch.connected
    ? `Connected · ${workspaceId.value}`
    : `Workspace · ${workspaceId.value}`;

  if (!props.terminalVisible && terminalRunPhase.value === 'executing') {
    return `Run in progress · ${workspacePart}`;
  }

  if (!props.terminalVisible && terminalRunPhase.value === 'review_ready') {
    return `Review ready · ${workspacePart}`;
  }

  return workspacePart;
});

function toggleTerminal(): void {
  emit('toggleTerminal');
}

function handleOperatorQuickGuideAction(actionId: OperatorQuickGuideActionId): void {
  if (actionId === 'show-terminal') {
    toggleTerminal();
    return;
  }

  if (actionId === 'open-attention') {
    shell.focusAttentionSidebar();
    return;
  }

  if (actionId === 'open-briefing') {
    shell.focusKairoBriefing();
    return;
  }

  if (actionId === 'open-connectors') {
    openWatchConnectors(shell);
    return;
  }

  if (actionId === 'switch-to-ide') {
    shell.setLayoutMode('ide');
  }
}

async function onLeadReviewComplete(planId: string): Promise<void> {
  const closed = await shell.closeCurrentLeadPlanEngagement(planId, 'completed');
  if (closed) {
    closeLeadReviewOverlay();
    await shell.loadOperatorBriefing({ background: true, light: true });
  }
}
</script>

<template>
  <section
    id="operator-mission-control"
    class="center-workbench__operator-status operator-status-radar-panel hud-panel-frame"
    :class="[
      `operator-status-radar-panel--${radarTone}`,
      {
        'operator-status-radar-panel--idle': !executionStage.hasActiveRun,
        'operator-status-radar-panel--terminal-collapsed': !props.terminalVisible,
        'operator-status-radar-panel--emphasized': shell.missionControlEmphasized,
        'operator-status-radar-panel--galaxy-only': brainHeroMode,
        'operator-status-radar-panel--tabbed': !brainHeroMode,
      },
    ]"
    aria-label="Operator mission control"
  >
    <template v-if="brainHeroMode">
      <OperatorBrainGraphPanel
        :terminal-visible="props.terminalVisible"
        @toggle-terminal="toggleTerminal"
        @switch-grid="setCenterView('mission')"
      />
    </template>

    <template v-else>
      <span class="hud-panel-frame__corner hud-panel-frame__corner--tl" aria-hidden="true" />
      <span class="hud-panel-frame__corner hud-panel-frame__corner--tr" aria-hidden="true" />
      <span class="hud-panel-frame__corner hud-panel-frame__corner--bl" aria-hidden="true" />
      <span class="hud-panel-frame__corner hud-panel-frame__corner--br" aria-hidden="true" />

      <OperatorStatusRadarPanelHeader
        :center-view="centerView"
        :radar-tone="radarTone"
        :terminal-visible="props.terminalVisible"
        :terminal-dock-alive="terminalDockAlive"
        :terminal-run-phase="terminalRunPhase"
        :terminal-panel-title="terminalPanelTitle"
        :terminal-panel-aria-label="terminalPanelAriaLabel"
        :kairo-title="kairoParts.title"
        :kairo-subtitle="kairoParts.subtitle"
        :attention-badge-count="attentionBadgeCount"
        :dispatch-queued-count="dispatchQueuedCount"
        :open-email-count="openEmailCount"
        @set-center-view="setCenterView"
        @toggle-terminal="toggleTerminal"
      />

      <div
        class="operator-status-radar-panel__tab-body"
        :class="`operator-status-radar-panel__tab-body--${centerView}`"
        :data-tab="centerView"
      >
        <template v-if="centerView === 'mission'">
          <OperatorFleetHealthGrid />

          <OperatorIncidentFeedPanel />

          <section
            v-if="showStandaloneQuickGuide && quickGuide"
            class="operator-status-radar-panel__guide operator-status-radar-panel__guide--standalone"
            :class="{
              'operator-status-radar-panel__guide--terminal-hidden': !props.terminalVisible,
              'operator-status-radar-panel__guide--attention': quickGuide.tone === 'attention',
            }"
            aria-label="What to do next"
          >
            <div class="operator-status-radar-panel__guide-head">
              <p class="operator-status-radar-panel__guide-title">{{ quickGuide.title }}</p>
              <div
                v-if="quickGuide.actions.length"
                class="operator-status-radar-panel__guide-actions"
                role="group"
                aria-label="Quick actions"
              >
                <button
                  v-for="action in quickGuide.actions"
                  :key="action.id"
                  type="button"
                  class="operator-status-radar-panel__guide-action"
                  @click="handleOperatorQuickGuideAction(action.id)"
                >
                  {{ action.label }}
                </button>
              </div>
            </div>
            <ol class="operator-status-radar-panel__guide-steps">
              <li v-for="(step, index) in quickGuide.steps" :key="index">{{ step }}</li>
            </ol>
          </section>

          <ConnectorsRailPanel />

          <footer class="operator-status-radar-panel__rail" aria-label="Runtime status">
            <component
              :is="item.action ? 'button' : 'div'"
              v-for="item in statusRail"
              :key="item.label"
              class="operator-status-radar-panel__rail-item"
              :class="[
                `operator-status-radar-panel__rail-item--${item.tone}`,
                { 'operator-status-radar-panel__rail-item--action': item.action },
              ]"
              :type="item.action ? 'button' : undefined"
              :title="item.action === 'focus-connectors' ? 'Open Mission Control connectors' : undefined"
              :aria-label="
                item.action === 'focus-connectors'
                  ? `${item.label} ${item.value}. Open Mission Control connectors.`
                  : undefined
              "
              @click="item.action ? handleStatusRailAction(item.action) : undefined"
            >
              <span>{{ item.label }}</span>
              <strong>{{ item.value }}</strong>
            </component>
          </footer>
        </template>

        <template v-else-if="centerView === 'attention'">
          <section
            id="mission-control-attention"
            class="operator-status-radar-panel__attention operator-status-radar-panel__attention--tab"
            aria-label="Attention for current workspace"
          >
            <header class="operator-status-radar-panel__attention-head">
              <p class="operator-status-radar-panel__attention-eyebrow">Attention</p>
              <p class="operator-status-radar-panel__attention-scope">
                {{
                  shell.currentWorkspace?.display_name?.trim() ||
                  shell.currentWorkspace?.workspace_id ||
                  'Current workspace'
                }}
                <template v-if="shell.workspaceAttentionSignalCount > 0">
                  · {{ shell.workspaceAttentionSignalCount }} open
                </template>
              </p>
            </header>
            <AttentionStackPanel variant="sidebar" sections="attention-only" />
          </section>

          <OperatorRunStripPanel />

          <section
            v-if="showMissionStage"
            class="operator-status-radar-panel__stage"
          >
            <div class="operator-status-radar-panel__stage-top">
              <div class="operator-status-radar-panel__stage-identity">
                <span class="operator-status-radar-panel__phase-tag">{{ executionStage.phase }}</span>
                <span v-if="executionStage.hasActiveRun" class="operator-status-radar-panel__run-id">
                  {{ executionStage.displayName }}
                  <span class="operator-status-radar-panel__run-short-id">#{{ executionStage.shortId }}</span>
                </span>
              </div>
              <span v-if="executionStage.hasActiveRun" class="operator-status-radar-panel__elapsed">
                {{ executionStage.elapsed }}
              </span>
            </div>

            <div
              v-if="executionStage.hasActiveRun"
              class="operator-status-radar-panel__progress"
              role="progressbar"
              :aria-valuenow="executionStage.phaseProgress"
              aria-valuemin="0"
              aria-valuemax="100"
              :aria-label="`${executionStage.phase} progress`"
            >
              <span
                class="operator-status-radar-panel__progress-fill"
                :style="{ width: `${executionStage.phaseProgress}%` }"
              />
            </div>

            <p class="operator-status-radar-panel__stage-step">{{ executionStage.currentStep }}</p>
            <p
              v-if="executionStage.hasActiveRun"
              class="operator-status-radar-panel__stage-summary"
            >
              Task: {{ executionStage.summary }}
              <span v-if="executionStage.commandDetail"> · Command: {{ executionStage.commandDetail }}</span>
            </p>

            <p class="operator-status-radar-panel__stage-notice">{{ executionStage.notice }}</p>
            <p class="operator-status-radar-panel__stage-decide">{{ executionStage.decide }}</p>

            <section
              v-if="quickGuide"
              class="operator-status-radar-panel__guide"
              :class="{
                'operator-status-radar-panel__guide--terminal-hidden': !props.terminalVisible,
                'operator-status-radar-panel__guide--attention': quickGuide.tone === 'attention',
              }"
              aria-label="What to do next"
            >
              <div class="operator-status-radar-panel__guide-head">
                <p class="operator-status-radar-panel__guide-title">{{ quickGuide.title }}</p>
                <div
                  v-if="quickGuide.actions.length"
                  class="operator-status-radar-panel__guide-actions"
                  role="group"
                  aria-label="Quick actions"
                >
                  <button
                    v-for="action in quickGuide.actions"
                    :key="action.id"
                    type="button"
                    class="operator-status-radar-panel__guide-action"
                    @click="handleOperatorQuickGuideAction(action.id)"
                  >
                    {{ action.label }}
                  </button>
                </div>
              </div>
              <ol class="operator-status-radar-panel__guide-steps">
                <li v-for="(step, index) in quickGuide.steps" :key="index">{{ step }}</li>
              </ol>
            </section>

            <p v-if="!executionStage.hasActiveRun" class="operator-status-radar-panel__stage-advise">
              {{ executionStage.advise }}
            </p>
          </section>

          <section
            v-if="showLiveFeed"
            class="operator-status-radar-panel__feed"
            aria-label="Live execution feed"
          >
            <header class="operator-status-radar-panel__section-header">
              <span>Live execution</span>
              <span>{{ shell.primaryActiveRun ? formatRunIdentityLabel(shell.primaryActiveRun) : shell.threadStateLabel }}</span>
            </header>
            <ol class="operator-status-radar-panel__feed-list">
              <li
                v-for="item in liveFeed"
                :key="item.id"
                class="operator-status-radar-panel__feed-item"
                :class="`operator-status-radar-panel__feed-item--${item.tone}`"
              >
                <span class="operator-status-radar-panel__feed-marker" aria-hidden="true" />
                <div class="operator-status-radar-panel__feed-copy">
                  <p>{{ item.label }}</p>
                  <span v-if="item.meta">{{ item.meta }}</span>
                </div>
              </li>
            </ol>
          </section>

          <section
            class="operator-status-radar-panel__feed"
            aria-label="Agent summary"
          >
            <header class="operator-status-radar-panel__section-header">
              <span>Agent summary</span>
              <span>{{ shell.primaryActiveRun ? formatRunIdentityLabel(shell.primaryActiveRun) : 'Latest run state' }}</span>
            </header>
            <ol class="operator-status-radar-panel__feed-list">
              <li
                v-for="item in agentSummary"
                :key="item.id"
                class="operator-status-radar-panel__feed-item operator-status-radar-panel__feed-item--info"
              >
                <span class="operator-status-radar-panel__feed-marker" aria-hidden="true" />
                <div class="operator-status-radar-panel__feed-copy">
                  <p>{{ item.label }}</p>
                  <span v-if="item.meta">{{ item.meta }}</span>
                </div>
              </li>
            </ol>
          </section>

          <section v-if="showRunActions || shell.runMutationError" class="operator-status-radar-panel__controls">
            <div v-if="showRunActions" class="operator-status-radar-panel__run-actions run-actions">
              <p
                v-if="shell.primaryActiveRun"
                class="operator-status-radar-panel__run-target"
                :title="shell.primaryActiveRun.summary || shell.primaryActiveRun.run_id"
              >
                Active run · {{ formatRunIdentityLabel(shell.primaryActiveRun) }}
                <span>· {{ shell.primaryActiveRun.phase }}</span>
              </p>
              <button
                v-if="showStopAction"
                type="button"
                class="run-actions__button run-actions__button--primary"
                :disabled="!shell.canStopPrimaryRun"
                :title="
                  shell.primaryActiveRun
                    ? `Stop ${formatRunIdentityLabel(shell.primaryActiveRun)}`
                    : 'Stop active run'
                "
                @click="shell.stopPrimaryRun()"
              >
                {{
                  shell.runMutationState === 'stopping'
                    ? 'STOPPING…'
                    : shell.primaryActiveRun
                      ? `STOP · ${formatRunDisplayName(shell.primaryActiveRun)}`
                      : 'STOP RUN'
                }}
              </button>
              <button
                v-if="shell.canResumePrimaryRun"
                type="button"
                class="run-actions__button run-actions__button--warning"
                :disabled="!shell.canResumePrimaryRun || shell.runMutationPending"
                :title="
                  shell.primaryActiveRun
                    ? `${continueActionLabel} ${formatRunIdentityLabel(shell.primaryActiveRun)}`
                    : continueActionLabel
                "
                @click="shell.resumePrimaryRun()"
              >
                {{
                  shell.primaryActiveRun
                    ? `${continueActionLabel.replace(/ RUN$/i, '')} · ${formatRunDisplayName(shell.primaryActiveRun)}`
                    : continueActionLabel
                }}
              </button>
              <button
                v-if="shell.canCompletePrimaryRun"
                type="button"
                class="run-actions__button run-actions__button--primary"
                :disabled="shell.runMutationPending"
                @click="shell.completePrimaryRun()"
              >
                {{ shell.runMutationState === 'completing' ? 'COMPLETING…' : 'COMPLETE RUN' }}
              </button>
              <template v-if="shell.pendingApprovalsCount > 0">
                <button
                  type="button"
                  class="run-actions__button run-actions__button--primary"
                  :disabled="!shell.canApprovePrimaryRun"
                  @click="shell.approvePrimaryRun()"
                >
                  {{ shell.runMutationState === 'approving' ? 'APPROVING…' : 'APPROVE RUN' }}
                </button>
                <button
                  type="button"
                  class="run-actions__button run-actions__button--danger"
                  :disabled="!shell.canRejectPrimaryRun"
                  @click="shell.rejectPrimaryRun()"
                >
                  {{ shell.runMutationState === 'rejecting' ? 'REJECTING…' : 'REJECT RUN' }}
                </button>
              </template>
            </div>

            <p v-if="shell.runMutationError" class="operator-status-radar-panel__error" role="alert">
              {{ shell.runMutationError }}
            </p>
          </section>
        </template>

        <template v-else-if="centerView === 'dispatch'">
          <OperatorTaskBoardPanel />
        </template>
        <template v-else-if="centerView === 'vaxon'">
          <MissionControlLiveOpsPanel layout="center" />
        </template>
        <template v-else-if="centerView === 'bridge'"><AxonBridgePanel /></template>
        <template v-else-if="centerView === 'email'">
          <OperatorEmailInboxPanel />
        </template>
      </div>

      <button
        v-if="!props.terminalVisible && centerView !== 'vaxon' && centerView !== 'email'"
        type="button"
        class="operator-status-radar-panel__terminal-dock"
        :class="{
          'operator-status-radar-panel__terminal-dock--alive': terminalDockAlive,
          'operator-status-radar-panel__terminal-dock--executing':
            terminalRunPhase === 'executing',
          'operator-status-radar-panel__terminal-dock--review-ready':
            terminalRunPhase === 'review_ready',
        }"
        :title="terminalPanelTitle"
        :aria-label="terminalPanelAriaLabel"
        @click="toggleTerminal"
      >
        <span class="operator-status-radar-panel__terminal-dock-label">
          Terminal dock
          <span
            v-if="terminalDockAlive"
            class="operator-status-radar-panel__terminal-dock-pulse"
            aria-hidden="true"
          />
        </span>
        <span class="operator-status-radar-panel__terminal-dock-copy">{{ workspaceTerminalLabel }}</span>
        <span class="operator-status-radar-panel__terminal-dock-action">
          {{ operatorTerminalDockActionLabel(false) }}
        </span>
      </button>
    </template>

    <LeadReviewOverlay @mark-complete="void onLeadReviewComplete($event)" />
  </section>
</template>
