<script lang="ts">
  // Offered under a finished 3D model: starts a head topology study, an experimental and opt-in
  // feature. Three jobs make an editable all-quad mesh of the head whose edges follow drawings of
  // the image model; the model itself is never changed. The drawings take the image model chosen
  // in the interface, like any picture.
  import type { Job } from '../api/types';
  import { topologySteps } from '../jobs/chain';
  import { modelOf } from '../jobs/inspect';
  import { TOPOLOGY_IMAGE_TASK, TOPOLOGY_PREPARE_TASK, TOPOLOGY_TASKS } from '../jobs/params';
  import { canStudy, prepareParams } from '../jobs/topology';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import TaskModelSelect from './TaskModelSelect.svelte';

  let { job }: { job: Job } = $props();

  let sending = $state(false);
  const file = $derived(canStudy(job) ? modelOf(job) : undefined);
  const offered = $derived(TOPOLOGY_TASKS.every((task) => system.offers(task)));
  const steps = topologySteps();
  const overBudget = $derived(system.overBudget(TOPOLOGY_PREPARE_TASK, steps));
  const blocked = $derived(!file || !offered || overBudget || sending);

  async function study(event: SubmitEvent) {
    event.preventDefault();
    if (!file || blocked) return;
    sending = true;
    await jobs.create(TOPOLOGY_PREPARE_TASK, prepareParams(file.path), t('errorCreate'), steps);
    sending = false;
  }
</script>

{#if file && offered}
  <form class="rig-card" onsubmit={study} aria-labelledby="topology-title">
    <div class="rig-head">
      <h3 id="topology-title">{t('topologyTitle')}</h3>
      <span class="tag experimental">{t('experimental')}</span>
    </div>
    <p class="hint">{t('topologyHint')}</p>
    <TaskModelSelect task={TOPOLOGY_IMAGE_TASK} disabled={sending} />
    <div>
      <button class="btn ghost" type="submit" disabled={blocked}>
        {t(overBudget ? 'modelDoesNotFit' : 'topologyStart')}
      </button>
    </div>
    <p class="hint">{t('topologyKeepsModel')}</p>
  </form>
{/if}

<style>
  .experimental {
    margin-inline-start: auto;
    color: var(--accent);
    background: var(--accent-soft);
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
</style>
