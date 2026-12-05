<script lang="ts">
  // Offered under a 3D model: asks a worker to give it a skeleton. The rig becomes the selected job.
  import type { Job } from '../api/types';
  import { modelOf } from '../jobs/inspect';
  import { RIG_TASK, RIG_TRIES, isHeavyForRig, rigParams } from '../jobs/params';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';

  let { job }: { job: Job } = $props();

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
  <form class="card" onsubmit={rig} aria-labelledby="rig-title">
    <h3 id="rig-title">{t('rigTitle')}</h3>
    <p class="hint">{t('rigExplain')}</p>
    {#if heavy}
      <p class="hint">{t('rigHeavyHint')}</p>
    {/if}
    <div class="row">
      <div>
        <label for="rig-tries">{t('triesLabel')}</label>
        <select id="rig-tries" bind:value={tries}>
          {#each RIG_TRIES as option (option)}
            <option value={option}>{option}</option>
          {/each}
        </select>
      </div>
      <button class="button" type="submit" disabled={sending}>{t('rigAsk')}</button>
    </div>
    <p class="hint">{t('triesHint')}</p>
  </form>
{/if}

<style>
  .card {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: var(--space-3);
    padding: var(--space-4);
    background: var(--surface-raised);
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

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
