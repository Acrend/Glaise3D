<script lang="ts">
  import TaskModelSelect from './TaskModelSelect.svelte';
  // Offered under a 3D model: asks a worker to give it a skeleton. The rig becomes the selected job.
  import type { Job } from '../api/types';
  import { clipSteps } from '../jobs/chain';
  import { faceCountOf, latentOf, modelOf } from '../jobs/inspect';
  import { RIG_TASK, RIG_TRIES, isHeavyForRig, isOpenForRig, rigParams } from '../jobs/params';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import ClipChainFields from './ClipChainFields.svelte';

  let { job, numbered = false }: { job: Job; numbered?: boolean } = $props();

  let tries = $state<number>(1);
  let sending = $state(false);
  let clips = $state(false);
  let clipTries = $state(1);

  const model = $derived(modelOf(job));
  // A hint, not a block: a heavy model can still be rigged, it just works less well.
  const heavy = $derived(isHeavyForRig(faceCountOf(job.result?.metadata)));
  // Skin weights leak through an opening: an export that kept some can be made again, closed.
  const open = $derived(isOpenForRig(job.result?.metadata.open_edge_count));

  const steps = $derived(clips ? clipSteps(clipTries) : []);
  const overBudget = $derived(system.overBudget(RIG_TASK, steps));

  async function rig(event: SubmitEvent) {
    event.preventDefault();
    if (!model || overBudget || sending) return;
    sending = true;
    await jobs.create(RIG_TASK, rigParams(model.path, tries), t('errorCreate'), steps);
    sending = false;
  }
</script>

{#if model && system.offers(RIG_TASK)}
  <form class="rig-card" onsubmit={rig} aria-labelledby="rig-title">
    <h3 class="rig-head" id="rig-title">
      {#if numbered}<span class="step" aria-hidden="true">1</span>{/if}{t('rigTitle')}
    </h3>
    <p class="hint">{t('rigExplain')}</p>
    <TaskModelSelect task={RIG_TASK} disabled={sending} />
    {#if heavy}
      <!-- Exporting again needs the generation it came from: an assembled character has none. -->
      <p class="hint">{t(latentOf(job) ? 'rigHeavyHint' : 'rigHeavyGeneralHint')}</p>
    {/if}
    <!-- Closing the openings is an export again, which needs the generation the model came from. -->
    {#if open && latentOf(job)}
      <p class="hint">{t('rigOpenHint')}</p>
    {/if}
    <div class="row">
      <div>
        <label class="label" for="rig-tries">{t('triesLabel')}</label>
        <select id="rig-tries" bind:value={tries}>
          {#each RIG_TRIES as option (option)}
            <option value={option}>{option}</option>
          {/each}
        </select>
      </div>
      <button class="btn ghost" type="submit" disabled={overBudget || sending}>
        {t(overBudget ? 'modelDoesNotFit' : 'rigAsk')}
      </button>
    </div>
    <p class="hint">{t('triesHint')}</p>
    <ClipChainFields bind:enabled={clips} bind:tries={clipTries} immediate />
  </form>
{/if}

<style>
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: var(--space-3);
  }

  select {
    width: auto;
    min-width: 5rem;
  }
</style>
