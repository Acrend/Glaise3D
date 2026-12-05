<script lang="ts">
  // Offered under a 3D model: asks a worker to give it a skeleton. The rig becomes the selected job.
  import type { Job } from '../api/types';
  import { modelOf } from '../jobs/inspect';
  import { RIG_TASK, RIG_TRIES, isHeavyForRig, rigParams } from '../jobs/params';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';

  let { job, numbered = false }: { job: Job; numbered?: boolean } = $props();

  let tries = $state<number>(1);
  let sending = $state(false);

  const model = $derived(modelOf(job));
  // A hint, not a block: a heavy model can still be rigged, it just works less well.
  const heavy = $derived(isHeavyForRig(job.result?.metadata.face_count));

  async function rig(event: SubmitEvent) {
    event.preventDefault();
    if (!model || sending) return;
    sending = true;
    await jobs.create(RIG_TASK, rigParams(model.path, tries), t('errorCreate'));
    sending = false;
  }
</script>

{#if model && system.offers(RIG_TASK)}
  <form class="rig-card" onsubmit={rig} aria-labelledby="rig-title">
    <h3 class="rig-head" id="rig-title">
      {#if numbered}<span class="step" aria-hidden="true">1</span>{/if}{t('rigTitle')}
    </h3>
    <p class="hint">{t('rigExplain')}</p>
    {#if heavy}
      <p class="hint">{t('rigHeavyHint')}</p>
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
      <button class="btn ghost" type="submit" disabled={sending}>{t('rigAsk')}</button>
    </div>
    <p class="hint">{t('triesHint')}</p>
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
