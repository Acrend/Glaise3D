<script lang="ts">
  import TaskModelSelect from './TaskModelSelect.svelte';
  import { tick } from 'svelte';
  import { fileUrl } from '../api/client';
  import {
    PIECE_ROLES,
    PIECE_SETS,
    mirrorable,
    namedPiece,
    type PieceRole
  } from '../jobs/derived-pictures';
  import { shapeStep } from '../jobs/chain';
  import { modelFields, modelOptionsParams, validModelOptions } from '../jobs/model-settings';
  import { IMAGE_PIECE_TASK, SHAPE_TASK, shapeParams } from '../jobs/params';
  import { PIECE_LABELS } from '../labels';
  import { readChainSettings } from '../state/chain-settings';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { runnableOptions } from '../state/painter';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import ModelOptionsFields from './ModelOptionsFields.svelte';
  import ModelSettings from './ModelSettings.svelte';
  import StudioDialog from './StudioDialog.svelte';

  let {
    image,
    title,
    needsBlock,
    close
  }: {
    image: string;
    title: string;
    /** True when the whole character has no 3D model yet: the placement measures against one. */
    needsBlock: boolean;
    close: () => void;
  } = $props();
  const formId = $props.id();
  let partFields: HTMLFieldSetElement;
  let addPart: HTMLSelectElement;

  let nextId = 0;
  function row(role: PieceRole) {
    return { id: nextId++, role, selected: true, what: '', prompt: '', showPrompt: false };
  }

  const sets = [
    ['pieceSetBody', 'pieceSetBodyHint'],
    ['pieceSetMannequin', 'pieceSetMannequinHint'],
    ['pieceSetDetail', 'pieceSetDetailHint']
  ] as const;
  let activeSet = $state(0);
  let rows = $state(PIECE_SETS[0].map(row));
  let withModel = $state(true);
  let sending = $state(false);
  const settings = $state(readChainSettings());
  const fields = $derived(modelFields(system.schema(SHAPE_TASK)));
  const steps = $derived(
    withModel
      ? shapeStep(
          settings.resolution,
          settings.preset,
          [],
          // The pieces are assembled from their models: no job follows them, and the 2D
          // projection is the generation's own.
          modelOptionsParams(runnableOptions(settings.options, false), fields)
        )
      : []
  );
  const available = $derived(
    system.offers(IMAGE_PIECE_TASK) && (!withModel || system.offers(SHAPE_TASK))
  );
  const overBudget = $derived(system.overBudget(IMAGE_PIECE_TASK, steps));
  const selected = $derived(rows.filter((item) => item.selected));
  const valid = $derived(
    selected.length > 0 &&
      selected.every((item) => !namedPiece(item.role) || item.what.trim() || item.prompt.trim()) &&
      (!withModel || validModelOptions(settings.options, fields))
  );

  function chooseSet(index: number) {
    activeSet = index;
    rows = (PIECE_SETS[index] ?? PIECE_SETS[0]).map(row);
  }

  function add(event: Event & { currentTarget: HTMLSelectElement }) {
    const role = PIECE_ROLES.find((role) => role === event.currentTarget.value);
    if (role) rows.push(row(role));
    event.currentTarget.value = '';
  }

  async function removeRow(id: number) {
    const index = rows.findIndex((item) => item.id === id);
    rows = rows.filter((item) => item.id !== id);
    await tick();
    const next = partFields.querySelectorAll<HTMLButtonElement>('.remove-part')[index];
    (next ?? addPart).focus();
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (sending || overBudget || !available || !valid) return;
    sending = true;
    const inputs = selected.map(({ role, what, prompt }) => ({
      image,
      role,
      ...(what.trim() && { what: what.trim() }),
      ...(prompt.trim() && { prompt: prompt.trim() })
    }));
    const created = await jobs.createMany(IMAGE_PIECE_TASK, inputs, t('errorCreate'), false, steps);
    if (withModel && needsBlock && created.length === inputs.length) {
      // The whole character in one light block: the assembly places the pieces against it.
      const block = shapeParams(image, settings.resolution, 'game');
      await jobs.createMany(SHAPE_TASK, [block], t('errorCreate'), false);
    }
    sending = false;
    if (created.length === inputs.length) close();
    else {
      const queued = new Set(selected.slice(0, created.length).map((item) => item.id));
      rows = rows.filter((item) => !queued.has(item.id));
    }
  }
</script>

<StudioDialog title={t('splitPieces')} {close} wide flush>
  <div class="split-layout">
    <figure class="master">
      <img src={fileUrl(image)} alt="" />
      <figcaption {title}>{title}</figcaption>
    </figure>
    <form class="split-form k-image" id={formId} onsubmit={submit}>
      <TaskModelSelect task={IMAGE_PIECE_TASK} disabled={sending} />
      <fieldset class="field">
        <legend>{t('splitting')}</legend>
        <div class="piece-sets">
          {#each sets as [label, hint], index (label)}
            <button
              type="button"
              class:on={activeSet === index}
              aria-pressed={activeSet === index}
              onclick={() => chooseSet(index)}
            >
              <b>{t(label)}</b><small>{t(hint)}</small>
            </button>
          {/each}
        </div>
      </fieldset>
      <fieldset class="field part-fields" bind:this={partFields}>
        <legend>{t('pieces')}</legend>
        {#each rows as item (item.id)}
          <div class="piece-row" class:included={item.selected}>
            <label class="part-check">
              <input type="checkbox" bind:checked={item.selected} />
              <span>
                <b>{t(PIECE_LABELS[item.role])}</b>
                {#if mirrorable(item.role)}<small>{t('pieceMirrorHint')}</small>{/if}
              </span>
            </label>
            <button
              type="button"
              class="btn tiny ghost"
              aria-controls={item.showPrompt ? `${formId}-prompt-${item.id}` : undefined}
              aria-expanded={item.showPrompt}
              onclick={() => (item.showPrompt = !item.showPrompt)}
            >
              {t(item.showPrompt ? 'close' : 'instructionLabel')}
            </button>
            <button
              type="button"
              class="icon-btn small remove-part"
              aria-label={t('pieceRemove')}
              title={t('pieceRemove')}
              onclick={() => void removeRow(item.id)}
            >
              <Icon name="close" />
            </button>
            {#if namedPiece(item.role)}
              <label class="field wide">
                <span class="label">{t('pieceDesignation')}</span>
                <input
                  type="text"
                  bind:value={item.what}
                  placeholder={t(
                    item.role === 'garment' ? 'pieceGarmentPlaceholder' : 'pieceObjectPlaceholder'
                  )}
                />
              </label>
            {/if}
            {#if item.showPrompt}
              <textarea
                id={`${formId}-prompt-${item.id}`}
                class="wide"
                aria-label={t('instructionLabel')}
                rows="3"
                bind:value={item.prompt}
                placeholder={t('piecePromptHint')}></textarea>
            {/if}
          </div>
        {/each}
        <select aria-label={t('pieceAdd')} bind:this={addPart} onchange={add}>
          <option value="">{t('pieceAdd')}</option>
          {#each PIECE_ROLES as role (role)}<option value={role}>
              {t(PIECE_LABELS[role])}
            </option>{/each}
        </select>
      </fieldset>
      <section class="model-settings k-3d">
        <label class="chain-toggle">
          <input type="checkbox" role="switch" bind:checked={withModel} />
          {t('pieceMake3d')}
        </label>
        {#if withModel && needsBlock}<p class="hint">{t('pieceBlockHint')}</p>{/if}
        {#if withModel}
          <ModelSettings
            bind:resolution={settings.resolution}
            bind:preset={settings.preset}
            prefix="pieces-"
          />
          <ModelOptionsFields
            task={SHAPE_TASK}
            follow={false}
            preset={settings.preset}
            resolution={settings.resolution}
            bind:options={settings.options}
            onPreset={(next) => (settings.preset = next)}
            onResolution={(next) => (settings.resolution = next)}
          />
        {/if}
      </section>
      {#if jobs.failure}<p class="error-text" role="alert">{jobs.failure}</p>{/if}
    </form>
  </div>
  {#snippet footer()}
    <div class="split-foot">
      <p class="hint">
        {!available
          ? t('noWorkerForTask')
          : !valid
            ? t('pieceSelectHint')
            : t('pieceCount', { count: selected.length })}
      </p>
      <button
        form={formId}
        type="submit"
        class="btn primary"
        disabled={!valid || !available || overBudget || sending}
      >
        {t(overBudget ? 'modelDoesNotFit' : 'pieceSplitGo')}<Icon name="arrow" />
      </button>
    </div>
  {/snippet}
</StudioDialog>

<style>
  .split-layout {
    display: grid;
    grid-template-columns: minmax(0, 27%) minmax(0, 1fr);
    height: clamp(18rem, calc(100dvh - 11rem), 40rem);
  }
  .master {
    display: flex;
    flex-direction: column;
    gap: var(--space-2);
    min-width: 0;
    margin: 0;
    padding: var(--space-4);
    border-inline-end: 1px solid var(--line);
    background: var(--surface-2);
  }
  .master img {
    width: 100%;
    aspect-ratio: 1;
    max-height: 100%;
    object-fit: contain;
    border: 1px solid var(--line);
    border-radius: var(--r-card);
    background: var(--surface);
  }
  figcaption {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
    overflow-wrap: anywhere;
    font-size: 0.875rem;
    font-weight: 700;
  }
  .split-form {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
    padding: var(--space-4);
    overflow: auto;
  }
  .split-form > * {
    flex-shrink: 0;
  }
  legend {
    margin-bottom: var(--space-2);
    color: var(--muted);
    font-size: 0.75rem;
    font-weight: 700;
    letter-spacing: 0.055em;
    text-transform: uppercase;
  }
  .piece-sets {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--space-2);
  }
  .piece-sets button,
  .piece-row {
    border: 1px solid var(--line);
    background: var(--surface-2);
    border-radius: var(--r-control);
    padding: var(--space-2) var(--space-3);
    transition:
      background 0.15s,
      border-color 0.15s;
  }
  .piece-sets button {
    display: grid;
    align-content: start;
    gap: var(--space-1);
    text-align: start;
  }
  .piece-sets button:hover {
    border-color: var(--line-strong);
  }
  .piece-sets button.on {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  small {
    color: var(--muted);
    line-height: 1.35;
  }
  .piece-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto auto;
    align-items: center;
    gap: var(--space-2);
    background: var(--surface);
  }
  .piece-row.included,
  .piece-row:focus-within {
    background: var(--surface-2);
  }
  .part-check {
    display: flex;
    min-width: 0;
    align-items: center;
    gap: var(--space-2);
    cursor: pointer;
  }
  .part-check input {
    flex: none;
    margin: 0;
  }
  .part-check input:focus-visible {
    outline: 2px solid var(--k);
    outline-offset: 2px;
  }
  .part-check span {
    display: grid;
    min-width: 0;
  }
  .piece-row .wide {
    grid-column: 1 / -1;
  }
  .part-fields select {
    max-width: 16rem;
    align-self: start;
  }
  .model-settings {
    display: grid;
    gap: var(--space-3);
    padding: var(--space-3);
    border: 1px solid color-mix(in srgb, var(--k) 38%, var(--line));
    border-radius: var(--r-card);
    background: color-mix(in srgb, var(--k) 5%, var(--surface));
  }
  .split-foot {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    align-items: center;
    gap: var(--space-3);
  }
  .split-foot .btn {
    white-space: normal;
    min-height: 42px;
    height: auto;
  }
  @media (max-width: 700px) {
    .split-layout {
      height: auto;
      grid-template-columns: minmax(0, 1fr);
    }
    .split-form {
      padding: var(--space-3);
      overflow: visible;
    }
    .master {
      display: grid;
      grid-template-columns: minmax(0, 6rem) minmax(0, 1fr);
      align-items: center;
      padding: var(--space-2) var(--space-3);
      border-inline-end: 0;
      border-bottom: 1px solid var(--line);
    }
    .master figcaption {
      -webkit-line-clamp: 3;
      line-clamp: 3;
    }
    .piece-sets {
      grid-template-columns: minmax(0, 1fr);
    }
    .remove-part {
      width: 34px;
      height: 34px;
    }
  }
  @media (max-width: 380px) {
    .piece-row {
      padding-inline: var(--space-2);
      column-gap: var(--space-1);
    }
    .piece-row .btn {
      padding-inline: var(--space-1);
    }
    .split-foot {
      grid-template-columns: minmax(0, 1fr) auto;
    }
  }
</style>
