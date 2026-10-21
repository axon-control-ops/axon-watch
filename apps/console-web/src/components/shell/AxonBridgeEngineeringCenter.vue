<script setup lang="ts">
import { computed, ref } from 'vue';
import type { BridgeSnapshot } from '../../api/bridge-api';

const props = defineProps<{
  git: BridgeSnapshot['git_command_center'];
  github: BridgeSnapshot['github_operations'];
  safety: BridgeSnapshot['safety_ledger'];
  autonomy: BridgeSnapshot['semi_autonomy'];
}>();

type PathState = 'staged' | 'unstaged' | 'untracked';
const pathFilter = ref('');
const stateFilter = ref<PathState | 'all'>('all');
const states: PathState[] = ['staged', 'unstaged', 'untracked'];
const filteredGroups = computed(() => {
  const query = pathFilter.value.trim().toLocaleLowerCase();
  return Object.entries(props.git?.groups ?? {}).map(([name, paths]) => ({
    name,
    states: states.map((state) => ({
      state,
      paths: stateFilter.value === 'all' || stateFilter.value === state
        ? paths[state].filter((path) => path.toLocaleLowerCase().includes(query))
        : [],
    })).filter((entry) => entry.paths.length > 0),
  })).filter((group) => group.states.length > 0);
});
</script>

<template>
  <section class="engineering" aria-label="Engineering command centre">
    <div class="heading">
      <div><p>Engineering command centre</p><h4>Git, delivery and GitHub evidence</h4></div>
      <span>{{ git?.branch || 'No local branch evidence' }} · {{ git?.generated_at || 'not sampled' }}</span>
    </div>
    <div class="grid">
      <article>
        <h5>Local snapshot</h5>
        <p v-if="git?.counts">
          {{ git.counts.staged }} staged · {{ git.counts.unstaged }} unstaged · {{ git.counts.untracked }} untracked
        </p>
        <p v-else>{{ git?.detail || 'Git snapshot unavailable.' }}</p>
        <p>Upstream: {{ git?.upstream || 'not configured or unavailable' }}</p>
        <p>Ahead: {{ git?.ahead ?? 'unknown' }} · Behind: {{ git?.behind ?? 'unknown' }}</p>
        <p><strong>{{ git?.preflight?.classification ?? 'unavailable' }}</strong></p>
        <p>{{ git?.preflight?.next_safe_action }}</p>
        <ul v-if="git?.preflight?.problems.length">
          <li v-for="problem in git.preflight.problems" :key="problem.class">{{ problem.severity }} · {{ problem.detail }}</li>
        </ul>
        <details v-for="kind in (['conflicts', 'renames', 'deletes'] as const)" :key="kind">
          <summary>{{ kind }} · {{ git?.[kind]?.length ?? 0 }}</summary>
          <ul v-if="git?.[kind]?.length">
            <li v-for="item in git[kind]" :key="item.state + item.path"><code>{{ item.state }} {{ item.path }}</code></li>
          </ul>
          <p v-else>None evidenced.</p>
        </details>
        <details>
          <summary>Candidate commit contents · {{ git?.candidate_commit_contents?.length ?? 'unknown' }}</summary>
          <p v-if="git?.candidate_commit_contents == null">Candidate contents unavailable.</p>
          <p v-else-if="!git.candidate_commit_contents.length">No staged paths.</p>
          <ul v-else>
            <li v-for="item in git.candidate_commit_contents" :key="item.state + item.path"><code>{{ item.state }} {{ item.path }}</code></li>
          </ul>
        </details>
        <details v-if="git?.preflight?.dependency_closure.gaps.length" open>
          <summary>Missing staged dependencies · {{ git.preflight.dependency_closure.gaps.length }}</summary>
          <ul>
            <li v-for="gap in git.preflight.dependency_closure.gaps" :key="gap.source + gap.missing_staged_dependency">
              <code>{{ gap.source }}</code> imports <code>{{ gap.import }}</code>; changed dependency <code>{{ gap.missing_staged_dependency }}</code> is outside the staged set.
            </li>
          </ul>
        </details>
      </article>
      <article>
        <h5>GitHub operations</h5>
        <p>Repository: {{ github?.repository || 'No GitHub origin detected' }}</p>
        <p>Current branch: {{ github?.current_branch || 'unavailable' }} · Default: {{ github?.default_branch || 'unknown' }}</p>
        <p>Pull requests: {{ github?.pull_requests.status ?? 'unavailable' }}</p>
        <p>{{ github?.pull_requests.detail }}</p>
        <div v-for="pr in github?.pull_requests.items ?? []" :key="pr.number" class="pr">
          <p><a v-if="pr.url" :href="pr.url" target="_blank" rel="noopener noreferrer">#{{ pr.number }} {{ pr.title }}</a><strong v-else>#{{ pr.number }} {{ pr.title }}</strong></p>
          <p>Author: {{ pr.author || 'unknown' }} · Base: {{ pr.base_branch || 'unknown' }} · {{ pr.draft ? 'Draft' : 'Open' }}</p>
          <p>Requested reviewers: {{ pr.requested_reviewers?.join(', ') || 'none reported' }}</p>
          <p>Merge state: {{ pr.mergeability || 'unknown' }} · Review decision: {{ pr.review_decision || 'not reported' }}</p>
        </div>
        <p>Checks: {{ github?.checks.status ?? 'unavailable' }} · {{ github?.checks.detail }}</p>
        <ul v-if="github?.checks.items.length">
          <li v-for="(check, index) in github.checks.items" :key="index">{{ check.name || 'Unnamed check' }} · {{ check.status || 'unknown' }} · {{ check.conclusion || 'no conclusion' }}</li>
        </ul>
        <p>Branch protection: {{ github?.branch_protection.status ?? 'unavailable' }} · {{ github?.branch_protection.detail }}</p>
        <ul><li v-for="action in github?.actions ?? []" :key="action">{{ action }}</li></ul>
      </article>
      <article>
        <h5>Safety and autonomy</h5>
        <p><strong>{{ safety?.status ?? 'unavailable' }}</strong> · {{ safety?.detail }}</p>
        <p>{{ safety?.operator_action }}</p>
        <p><strong>{{ autonomy?.phase || 'Autonomy policy unavailable' }}</strong></p>
        <template v-if="autonomy">
          <p>Automatic</p><ul><li v-for="item in autonomy.automatic" :key="item">{{ item }}</li></ul>
          <p>Requires operator</p><ul><li v-for="item in autonomy.requires_operator" :key="item">{{ item }}</li></ul>
          <p>Denied</p><ul><li v-for="item in autonomy.denied" :key="item">{{ item }}</li></ul>
          <p>{{ autonomy.evidence }}</p>
        </template>
      </article>
    </div>
    <section v-if="git?.groups" class="paths" aria-label="Changed paths">
      <h5>Changed paths</h5>
      <div class="filters">
        <label for="bridge-path-filter">Search paths</label>
        <input id="bridge-path-filter" v-model="pathFilter" type="search" placeholder="Filter by path" />
        <label for="bridge-state-filter">State</label>
        <select id="bridge-state-filter" v-model="stateFilter">
          <option value="all">All states</option>
          <option v-for="state in states" :key="state" :value="state">{{ state }}</option>
        </select>
      </div>
      <p v-if="!filteredGroups.length">No changed paths match these filters.</p>
      <details v-for="group in filteredGroups" :key="group.name" :open="Boolean(pathFilter)">
        <summary>{{ group.name }} · {{ group.states.reduce((total, item) => total + item.paths.length, 0) }} matching entries</summary>
        <div v-for="entry in group.states" :key="entry.state">
          <strong>{{ entry.state }} · {{ entry.paths.length }}</strong>
          <ul><li v-for="path in entry.paths" :key="path"><code>{{ path }}</code></li></ul>
        </div>
      </details>
    </section>
  </section>
</template>

<style scoped>
.engineering { padding: 16px; border: 1px solid rgba(130, 173, 234, .28); border-radius: 10px; background: rgba(77, 116, 176, .08); }
.heading { display: flex; justify-content: space-between; gap: 16px; align-items: start; }
.heading span { font-size: 12px; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; margin-top: 12px; }
article { padding: 12px; border-radius: 8px; background: rgba(255, 255, 255, .025); min-width: 0; }
p { margin: 6px 0; color: var(--text-secondary, #9ca8bc); overflow-wrap: anywhere; }
h4, h5 { margin: 0 0 8px; }
ul { padding-left: 20px; overflow-wrap: anywhere; }
details { margin: 8px 0; }
summary { cursor: pointer; }
.pr { margin: 12px 0; }
.paths { margin-top: 16px; }
.filters { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
input, select { min-height: 36px; padding: 8px; color: inherit; background: rgba(255,255,255,.04); border: 1px solid rgba(255,255,255,.12); }
code { overflow-wrap: anywhere; }
@media (max-width: 680px) { .heading { display: grid; } }
</style>
