<script lang="ts">
  // How the textures of a new model are made, in two blocks that read top to bottom:
  // - Bake: the engine that draws the textures, the views and the projections (the worker's own
  //   rasteriser, or nvdiffrast where the worker has it).
  // - Post-processing (ADR 0060): what is done to the textures once the model is made. Three
  //   steps, each ticked or not: 2D, the picture projected onto what it sees (a sharp front);
  //   the head, drawn again sharp and laid back (ADR 0055); 3D, every side painted again by
  //   UltraTex or MV-Adapter. The ticked ones run from top to bottom, each on the model the one
  //   before it wrote, and the arrows of a row change its place.
  // The form around it chains the steps (`afterModel`) and blocks while the painter is missing.
  import { tick } from 'svelte';
  import { selectableChoiceField, taskChoiceFields } from '../models/choices';
  import { HEAD_STRENGTH, type ModelOptions } from '../jobs/model-settings';
  import { REPAINT_TASK } from '../jobs/params';
  import {
    POST_STEPS,
    moved,
    runnable,
    tickedSteps,
    toggled,
    type PostStep
  } from '../jobs/post-process';
  import { t } from '../state/language.svelte';
  import { painter, postAbilities } from '../state/painter';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import LicenceBadge from './LicenceBadge.svelte';
  import RepaintDetail from './RepaintDetail.svelte';
  import TaskModelSelect from './TaskModelSelect.svelte';

  // `task` is the task that makes the model (a generation or an export). `follow` is false where
  // no job can follow the model (the pieces of a character are assembled from their models):
  // the 2D projection of the generation itself is then the only step.
  let {
    task,
    options = $bindable(),
    follow = true
  }: { task: string; options: ModelOptions; follow?: boolean } = $props();
  const id = $props.id();

  const context = $derived(system.taskContext(task));
  const engines = $derived(context && taskChoiceFields(context).rasteriser);
  const onlyEngine = $derived(
    engines?.ids.length === 1
      ? context?.worker.manifest?.models.find((model) => model.id === engines.ids[0])
      : undefined
  );

  const abilities = $derived(postAbilities(follow));
  // A step no worker offers has no row: there is nothing the person could do with it.
  const shown = $derived(
    POST_STEPS.filter(
      (step) => step === '2d' || (step === 'head' ? abilities.head : abilities.repaint)
    )
  );
  const rows = $derived(options.post.filter((entry) => shown.includes(entry.step)));
  // What will run, in its order: the numbers of the rows. A ticked step that this machine cannot
  // chain keeps its tick and says why under it.
  const planned = $derived(tickedSteps(runnable(options.post, abilities)));
  const ordered = $derived(rows.length > 1);

  const paint = $derived(painter());
  // With a choice of painters, their cards show each one's licence; with one, it is named here.
  const choosingPainter = $derived(
    !!selectableChoiceField(system.taskContext(REPAINT_TASK), 'model')
  );

  const labels = {
    '2d': ['projection2d', 'projection2dHint'],
    head: ['projectionHead', 'reprojectHeadHint'],
    '3d': ['projection3d', 'projection3dHint']
  } as const;

  function set(step: PostStep, on: boolean) {
    options.post = toggled(options.post, step, on);
  }

  // The row moves in the page with its buttons: the focus is put back on the arrow that was
  // pressed, or on the other one when the row reached the end of the list.
  async function move(step: PostStep, by: -1 | 1, pressed: HTMLButtonElement) {
    options.post = moved(options.post, step, by, shown);
    await tick();
    const other = pressed.parentElement?.querySelector<HTMLButtonElement>('button:not(:disabled)');
    (pressed.disabled ? other : pressed)?.focus();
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

  <div class="post" role="group" aria-labelledby={`${id}-title`}>
    <span class="label" id={`${id}-title`}>{t('postProcessTitle')}</span>
    {#if ordered}<p class="hint">{t('postProcessHint')}</p>{/if}
    <ol class="rows">
      {#each rows as entry, index (entry.step)}
        {@const name = t(labels[entry.step][0])}
        {@const position = planned.indexOf(entry.step) + 1}
        <li class="row" class:on={entry.on} data-step={entry.step}>
          {#if ordered}
            <!-- The numbered badge of the cards (`.step`), dashed while the row is off. -->
            <span class="step" class:off={!position}>
              {#if position}
                <span class="visually-hidden" id={`${id}-${entry.step}-position`}>
                  {t('postProcessPosition', { position })}
                </span>
                <span aria-hidden="true">{position}</span>
              {/if}
            </span>
          {/if}
          <div class="what">
            <label class="chain-toggle">
              <input
                type="checkbox"
                role="switch"
                checked={entry.on}
                aria-describedby={`${ordered && position ? `${id}-${entry.step}-position ` : ''}${id}-${entry.step}-hint`}
                onchange={(event) => set(entry.step, event.currentTarget.checked)}
              />
              {name}
            </label>
            <small id={`${id}-${entry.step}-hint`}>{t(labels[entry.step][1])}</small>
            {#if entry.on && !position}
              <p class="hint" role="status">{t('postProcessOlderWorker')}</p>
            {:else if entry.on && entry.step === '2d' && ordered}
              <span class="tag">
                {t(position === 1 ? 'postProcessInside' : 'postProcessOwnStep')}
              </span>
            {/if}
          </div>
          {#if ordered}
            <div class="moves">
              <button
                class="btn tiny ghost up"
                type="button"
                aria-label={t('postProcessMoveUp', { name })}
                disabled={index === 0}
                onclick={(event) => move(entry.step, -1, event.currentTarget)}
              >
                <Icon name="chevron" />
              </button>
              <button
                class="btn tiny ghost"
                type="button"
                aria-label={t('postProcessMoveDown', { name })}
                disabled={index === rows.length - 1}
                onclick={(event) => move(entry.step, 1, event.currentTarget)}
              >
                <Icon name="chevron" />
              </button>
            </div>
          {/if}

          {#if entry.on && entry.step === 'head'}
            <div class="settings">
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
              <label class="chain-toggle">
                <input
                  type="checkbox"
                  role="switch"
                  bind:checked={options.smoothEyes}
                  aria-describedby={`${id}-smooth-eyes-hint`}
                />
                {t('smoothEyes')}
              </label>
              <p class="hint" id={`${id}-smooth-eyes-hint`}>{t('smoothEyesHint')}</p>
            </div>
          {:else if entry.on && entry.step === '3d'}
            <div class="settings">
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
              <RepaintDetail model={paint.model} bind:value={options.repaintViewSize} />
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
              {/if}
            </div>
          {/if}
        </li>
      {/each}
    </ol>
  </div>
</div>

<style>
  .projection,
  .post {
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

  .rows {
    display: grid;
    gap: 8px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  /* A row: its place in the order, what it does, the arrows; its settings underneath. Drawn as
     the cards of a choice are, lit when the step is ticked. */
  .row {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
    align-items: start;
    gap: var(--space-2) var(--space-3);
    padding: var(--space-3);
    background: var(--surface-2);
    border: 1px solid var(--line);
    border-radius: calc(12px * var(--r));
    transition:
      border-color 0.15s,
      background 0.15s;
  }
  .row.on {
    border-color: var(--accent);
    background: color-mix(in srgb, var(--accent) 12%, transparent);
  }
  .step.off {
    background: none;
    border: 1px dashed var(--line-strong);
  }
  .what {
    display: grid;
    justify-items: start;
    gap: 3px;
    min-width: 0;
  }
  .what small {
    color: var(--muted);
    font-size: 12px;
    line-height: 1.4;
  }
  .moves {
    display: flex;
    gap: 4px;
  }
  .moves .btn {
    width: 30px;
    padding: 0;
  }
  .moves .up :global(svg) {
    transform: rotate(180deg);
  }
  .settings {
    grid-column: 1 / -1;
    display: grid;
    gap: var(--space-2);
    padding-top: var(--space-2);
    border-top: 1px solid var(--line);
    min-width: 0;
  }
  .settings > .btn {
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
