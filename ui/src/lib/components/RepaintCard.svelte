<script lang="ts">
  // Offered under a 3D model that was made from a picture: paints the model again from that
  // picture, with UltraTex (non-commercial, colours and materials) or MV-Adapter (colours only).
  // The result is a new version of the model, like an export. Both models are downloaded from the
  // Models window only, so a card that finds the chosen one missing sends the person there instead
  // of starting a job that would fail.
  import type { Job } from '../api/types';
  import { modelOf } from '../jobs/inspect';
  import { selectableChoiceField } from '../models/choices';
  import { REPAINT_TASK, repaintParams, repaintViewSize, repaintsMaterials } from '../jobs/params';
  import { modelFiles } from '../models/workflows';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import LicenceBadge from './LicenceBadge.svelte';
  import RepaintDetail from './RepaintDetail.svelte';
  import TaskModelSelect from './TaskModelSelect.svelte';

  /** `job` is the model to paint again, `picture` the `path` of the picture it was made from. */
  let { job, picture }: { job: Job; picture: string } = $props();

  let materials = $state(true);
  // Off by default: the repaint is the model's painting alone. On, the picture is projected over
  // it where it sees the surface squarely, as the projection of an export does.
  let reproject = $state(false);
  // The side of the painted views when larger than the painter's usual one.
  let viewSize = $state<number | undefined>(undefined);
  let sending = $state(false);

  const file = $derived(modelOf(job));
  const offered = $derived(system.offers(REPAINT_TASK));
  // The licence and the files come from the manifest and the status of the worker, not from here.
  const context = $derived(system.taskContext(REPAINT_TASK));
  const model = $derived(system.taskModel(REPAINT_TASK));
  const filesState = $derived(
    context && model ? modelFiles(context.worker, model.id)?.state : undefined
  );
  const missing = $derived(filesState === 'missing' || filesState === 'partial');
  const paintsMaterials = $derived(repaintsMaterials(model?.id));
  const askedSize = $derived(repaintViewSize(model?.id, viewSize));
  // Larger views need more memory than the painter's own figures say.
  const overBudget = $derived(
    system.overBudget(REPAINT_TASK, [], {
      ...system.choiceParams(REPAINT_TASK),
      ...(askedSize !== undefined && { view_size: askedSize })
    })
  );
  // With a choice of models, the drop-down shows the licence and the download button of the one
  // chosen; the card shows them itself only when there is nothing to choose.
  const choosing = $derived(!!selectableChoiceField(context, 'model'));
  const blocked = $derived(!file || !offered || overBudget || missing || sending);

  async function repaint(event: SubmitEvent) {
    event.preventDefault();
    if (!file || blocked) return;
    sending = true;
    await jobs.create(
      REPAINT_TASK,
      repaintParams(file.path, picture, materials && paintsMaterials, reproject, askedSize),
      t('errorCreate')
    );
    sending = false;
  }
</script>

{#if file}
  <form class="rig-card" onsubmit={repaint} aria-labelledby="repaint-title">
    <h3 class="rig-head" id="repaint-title">{t('repaintTitle')}</h3>
    <p class="hint">{t('repaintHint')}</p>
    <TaskModelSelect task={REPAINT_TASK} disabled={sending} />
    <TaskModelSelect task={REPAINT_TASK} field="rasteriser" label="bakeTitle" disabled={sending} />
    {#if paintsMaterials}
      <label class="chain-toggle">
        <input type="checkbox" role="switch" bind:checked={materials} disabled={sending} />
        {t('repaintMaterials')}
      </label>
    {:else if model}
      <p class="hint">{t('repaintColoursOnly', { model: model.title })}</p>
    {/if}
    <RepaintDetail {model} bind:value={viewSize} disabled={sending} />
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
    {#if model && !choosing}<LicenceBadge use={model.licence.commercial_use} />{/if}
    <div class="actions">
      <button class="btn ghost" type="submit" disabled={blocked} aria-describedby="repaint-blocker">
        {t(overBudget ? 'modelDoesNotFit' : 'repaintAsk')}
      </button>
      {#if missing && model && !choosing}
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
        {t(
          model.licence.commercial_use === 'forbidden' ? 'repaintMissing' : 'repaintMissingAllowed',
          {
            model: model.title
          }
        )}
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
