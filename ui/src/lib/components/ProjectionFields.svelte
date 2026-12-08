<script lang="ts">
  // How the textures of a new model are made, in two choices that read top to bottom:
  // - Bake: the engine that draws the textures, the views and the projection (the worker's own
  //   rasteriser, or nvdiffrast where the worker has it). It serves the 2D and the 3D projection.
  // - Projection: none; 2D, the picture projected onto what it sees (a sharp front); the head
  //   only, drawn again sharp and laid back (ADR 0055); or 3D, every side painted again by
  //   UltraTex or MV-Adapter, a repaint that follows the model as a step.
  // The form around it chains the head's jobs (`headSteps`) or the repaint (`afterModel`), and
  // blocks while the painter is missing.
  import { selectableChoiceField, taskChoiceFields } from '../models/choices';
  import {
    HEAD_STRENGTH,
    PROJECTIONS,
    projectionOf,
    withProjection,
    type ModelOptions,
    type Projection
  } from '../jobs/model-settings';
  import { HEAD_TASKS, REPAINT_TASK } from '../jobs/params';
  import { t } from '../state/language.svelte';
  import { painter } from '../state/painter';
  import { system } from '../state/system.svelte';
  import LicenceBadge from './LicenceBadge.svelte';
  import PresetButtons from './PresetButtons.svelte';
  import TaskModelSelect from './TaskModelSelect.svelte';

  // `task` is the task that makes the model (a generation or an export); `head` offers the head
  // only, which only a new generation can chain; `repaint` is false where nothing can follow the
  // model (the pieces of a character are assembled from the models).
  let {
    task,
    options = $bindable(),
    head = false,
    repaint = true
  }: { task: string; options: ModelOptions; head?: boolean; repaint?: boolean } = $props();
  const id = $props.id();

  const context = $derived(system.taskContext(task));
  const engines = $derived(context && taskChoiceFields(context).rasteriser);
  const onlyEngine = $derived(
    engines?.ids.length === 1
      ? context?.worker.manifest?.models.find((model) => model.id === engines.ids[0])
      : undefined
  );
  const offered = $derived(repaint && system.offers(REPAINT_TASK));
  const headOffered = $derived(head && HEAD_TASKS.every((name) => system.offers(name)));
  // A choice this form cannot make shows as what will run: the picture is then not projected.
  const chosen = $derived.by(() => {
    const projection = projectionOf(options);
    if (projection === '3d' && !offered) return options.reproject ? '2d' : 'none';
    if (projection === 'head' && !headOffered) return 'none';
    return projection;
  });
  const paint = $derived(painter());
  // With a choice of painters, their cards show each one's licence; with one, it is named here.
  const choosingPainter = $derived(
    !!selectableChoiceField(system.taskContext(REPAINT_TASK), 'model')
  );

  const labels = {
    none: ['projectionNone', 'projectionNoneHint'],
    '2d': ['projection2d', 'projection2dHint'],
    head: ['projectionHead', 'reprojectHeadHint'],
    '3d': ['projection3d', 'projection3dHint']
  } as const;
  const shown = (projection: Projection) =>
    projection === '3d' ? offered : projection === 'head' ? headOffered : true;
  const items = $derived(
    PROJECTIONS.filter(shown).map((projection) => ({
      id: projection,
      label: t(labels[projection][0]),
      hint: t(labels[projection][1])
    }))
  );

  function pick(projection: string) {
    Object.assign(options, withProjection(options, projection as Projection));
  }
</script>

<div class="projection">
  {#if onlyEngine}
    <p class="engine" aria-describedby={`${id}-bake`}>
      <span class="label">{t('bakeTitle')}</span>
      <b>{onlyEngine.title}</b>
      <LicenceBadge use={onlyEngine.licence.commercial_use} compact />
    </p>
  {:else if engines}
    <TaskModelSelect {task} field="rasteriser" cards label="bakeTitle" />
  {/if}
  {#if engines}<p class="hint" id={`${id}-bake`}>{t('bakeHint')}</p>{/if}

  <PresetButtons
    {items}
    active={chosen}
    legend={t('projectionTitle')}
    variant="cards"
    showCustom={false}
    onpick={pick}
  />

  {#if chosen === 'head'}
    <div class="paint">
      <div class="slider-head">
        <label class="label" for={`${id}-head-strength`}>{t('headStrength')}</label>
        <input
          id={`${id}-head-strength`}
          class="exact"
          type="number"
          min={HEAD_STRENGTH.min}
          max={HEAD_STRENGTH.max}
          step={HEAD_STRENGTH.step}
          bind:value={
            () => options.headStrength,
            (value) => (options.headStrength = value ?? HEAD_STRENGTH.default)
          }
          aria-describedby={`${id}-head-strength-hint`}
        />
      </div>
      <input
        type="range"
        aria-label={t('sliderOf', { name: t('headStrength') })}
        min={HEAD_STRENGTH.min}
        max={HEAD_STRENGTH.max}
        step={HEAD_STRENGTH.step}
        bind:value={options.headStrength}
        aria-describedby={`${id}-head-strength-hint`}
      />
      <p class="hint" id={`${id}-head-strength-hint`}>{t('headStrengthHint')}</p>
    </div>
  {:else if chosen === '3d'}
    <div class="paint">
      <TaskModelSelect task={REPAINT_TASK} cards label="repaintPainter" />
      {#if paint.model && !choosingPainter}
        <p class="engine">
          <span class="label">{t('repaintPainter')}</span>
          <b>{paint.model.title}</b>
          <LicenceBadge use={paint.model.licence.commercial_use} compact />
        </p>
      {/if}
      {#if paint.paintsMaterials}
        <label class="chain-toggle">
          <input type="checkbox" role="switch" bind:checked={options.repaintMaterials} />
          {t('repaintMaterials')}
        </label>
      {:else if paint.model}
        <p class="hint">{t('repaintColoursOnly', { model: paint.model.title })}</p>
      {/if}
      <label class="chain-toggle">
        <input
          type="checkbox"
          role="switch"
          bind:checked={options.repaintOnTop}
          aria-describedby={`${id}-on-top`}
        />
        {t('repaintOnTop')}
      </label>
      <p class="hint" id={`${id}-on-top`}>{t('repaintReprojectHint')}</p>
      {#if paint.missing && paint.model}
        <p class="hint" role="status">
          {t(
            paint.model.licence.commercial_use === 'forbidden'
              ? 'repaintMissing'
              : 'repaintMissingAllowed',
            { model: paint.model.title }
          )}
        </p>
        <!-- With a choice of painters, their cards already lead to the Models window. -->
        {#if !choosingPainter}
          <button
            class="btn ghost"
            type="button"
            aria-haspopup="dialog"
            onclick={() => paint.model && system.openPanel('models', paint.model.id)}
          >
            {t('modelDownloadInModels')}
          </button>
        {/if}
      {:else}
        <p class="hint">{t('projection3dWaits')}</p>
      {/if}
    </div>
  {/if}
</div>

<style>
  .projection {
    display: grid;
    gap: var(--space-2);
    min-width: 0;
  }
  .engine {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2);
    margin: 0;
  }
  .paint {
    display: grid;
    gap: var(--space-2);
    padding-left: var(--space-3);
    border-left: 2px solid var(--line);
  }
  .paint > .btn {
    justify-self: start;
  }

  /* The strength of the head's redrawing, as the sliders of the model options draw it. */
  .slider-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: var(--space-2);
  }
  .exact {
    width: 5.5rem;
    flex: none;
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  input[type='range'] {
    width: 100%;
    margin: 0;
  }
</style>
