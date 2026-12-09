<script lang="ts">
  import {
    DEFAULT_MODEL_OPTIONS,
    modelFields,
    modelOptionsParams,
    validModelOptions
  } from '../jobs/model-settings';
  import ModelOptionsFields from './ModelOptionsFields.svelte';
  import type { Job } from '../api/types';
  import { afterModel } from '../jobs/chain';
  import { latentOf } from '../jobs/inspect';
  import { EXPORT_TASK, PRESETS, exportParams, otherPreset, type Preset } from '../jobs/params';
  import { PRESET_LABELS } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { painterMissing, runnableOptions } from '../state/painter';
  import { system } from '../state/system.svelte';

  let { job }: { job: Job } = $props();

  // Exporting with the preset the model already has would change nothing: suggest the other one.
  // svelte-ignore state_referenced_locally
  let preset = $state<Preset>(otherPreset((job.params as { preset?: unknown }).preset));
  let options = $state({ ...DEFAULT_MODEL_OPTIONS });
  const fields = $derived(modelFields(system.schema(EXPORT_TASK)));
  const validOptions = $derived(validModelOptions(options, fields));
  let sending = $state(false);

  // A worker that keeps no latent (or an older job) cannot export again: then there is nothing to offer.
  const latent = $derived(latentOf(job));
  const offered = $derived(system.offers(EXPORT_TASK));

  // The post-process steps follow the export as they follow a generation: each is given the
  // model and the cut-out picture of the job before it.
  const modelOptions = $derived(runnableOptions(options));
  const waiting = $derived(painterMissing(modelOptions));
  const steps = $derived(afterModel(modelOptions));
  const overBudget = $derived(system.overBudget(EXPORT_TASK, steps));

  async function exportAgain(event: SubmitEvent) {
    event.preventDefault();
    if (!latent || !offered || overBudget || !validOptions || waiting || sending) return;
    sending = true;
    await jobs.create(
      EXPORT_TASK,
      { ...exportParams(latent, preset), ...modelOptionsParams(modelOptions, fields) },
      t('errorCreate'),
      steps
    );
    sending = false;
  }
</script>

{#if latent}
  <form class="rig-card" onsubmit={exportAgain} aria-labelledby="export-title">
    <h3 class="rig-head" id="export-title">{t('exportAgainTitle')}</h3>
    <p class="hint">{t('exportAgainHint')}</p>
    <div class="row">
      <div>
        <label class="label" for="export-preset">{t('presetLabel')}</label>
        <select id="export-preset" bind:value={preset}>
          {#each PRESETS as option (option)}
            <option value={option}>{t(PRESET_LABELS[option])}</option>
          {/each}
        </select>
      </div>
    </div>
    <ModelOptionsFields
      task={EXPORT_TASK}
      {preset}
      bind:options
      onPreset={(next) => (preset = next)}
    />
    <div>
      <button
        class="btn ghost"
        type="submit"
        disabled={!offered || overBudget || !validOptions || waiting || sending}
        aria-describedby="export-blocker"
      >
        {t(overBudget ? 'modelDoesNotFit' : 'exportAgain')}
      </button>
    </div>
    <p id="export-blocker" class="hint">
      {offered ? (waiting ? t('projection3dMissing') : '') : t('noWorkerForExport')}
    </p>
  </form>
{/if}

<style>
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: var(--space-3);
    max-width: 100%;
  }

  /* A flex item does not shrink below its content by default: the select of the preset took the
     width of its longest option and pushed out of the card on a narrow phone. */
  .row > div {
    min-width: 0;
    max-width: 100%;
  }

  select {
    width: auto;
    max-width: 100%;
  }
</style>
