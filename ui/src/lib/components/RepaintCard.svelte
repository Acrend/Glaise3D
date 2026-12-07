<script lang="ts">
  // Offered under a 3D model that was made from a picture: paints the model again from that
  // picture. The result is a new version of the model, like an export. The model that does it
  // forbids commercial use and is downloaded from the Models window only, so a card that finds it
  // missing sends the person there instead of starting a job that would fail.
  import type { Job } from '../api/types';
  import { modelOf } from '../jobs/inspect';
  import { REPAINT_TASK, repaintParams } from '../jobs/params';
  import { modelFiles } from '../models/workflows';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import LicenceBadge from './LicenceBadge.svelte';

  /** `job` is the model to paint again, `picture` the `path` of the picture it was made from. */
  let { job, picture }: { job: Job; picture: string } = $props();

  let materials = $state(true);
  // Off by default: the repaint is UltraTex's painting alone. On, the picture is projected over
  // it where it sees the surface squarely, as the projection of an export does.
  let reproject = $state(false);
  let sending = $state(false);

  const file = $derived(modelOf(job));
  const offered = $derived(system.offers(REPAINT_TASK));
  const overBudget = $derived(system.overBudget(REPAINT_TASK));
  // The licence and the files come from the manifest and the status of the worker, not from here.
  const context = $derived(system.taskContext(REPAINT_TASK));
  const model = $derived(system.taskModel(REPAINT_TASK));
  const filesState = $derived(
    context && model ? modelFiles(context.worker, model.id)?.state : undefined
  );
  const missing = $derived(filesState === 'missing' || filesState === 'partial');
  const blocked = $derived(!file || !offered || overBudget || missing || sending);

  async function repaint(event: SubmitEvent) {
    event.preventDefault();
    if (!file || blocked) return;
    sending = true;
    await jobs.create(
      REPAINT_TASK,
      repaintParams(file.path, picture, materials, reproject),
      t('errorCreate')
    );
    sending = false;
  }
</script>

{#if file}
  <form class="rig-card" onsubmit={repaint} aria-labelledby="repaint-title">
    <h3 class="rig-head" id="repaint-title">{t('repaintTitle')}</h3>
    <p class="hint">{t('repaintHint')}</p>
    <label class="chain-toggle">
      <input type="checkbox" role="switch" bind:checked={materials} disabled={sending} />
      {t('repaintMaterials')}
    </label>
    <label class="chain-toggle">
      <input
        type="checkbox"
        role="switch"
        bind:checked={reproject}
        disabled={sending}
        aria-describedby="repaint-reproject-hint"
      />
      {t('repaintReproject')}
    </label>
    <p class="hint" id="repaint-reproject-hint">{t('repaintReprojectHint')}</p>
    {#if model}<LicenceBadge use={model.licence.commercial_use} />{/if}
    <div class="actions">
      <button class="btn ghost" type="submit" disabled={blocked} aria-describedby="repaint-blocker">
        {t(overBudget ? 'modelDoesNotFit' : 'repaintAsk')}
      </button>
      {#if missing && model}
        <button
          class="btn ghost"
          type="button"
          aria-haspopup="dialog"
          onclick={() => system.openPanel('models', model.id)}
        >
          {t('modelDownloadInModels')}
        </button>
      {/if}
    </div>
    <p id="repaint-blocker" class="hint">
      {#if !offered}
        {t('noWorkerForRepaint')}
      {:else if missing && model}
        {t('repaintMissing', { model: model.title })}
      {/if}
    </p>
  </form>
{/if}

<style>
  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2) var(--space-3);
  }
</style>
