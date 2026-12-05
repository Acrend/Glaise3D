<script lang="ts">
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
  import { system } from '../state/system.svelte';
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
          modelOptionsParams(settings.options, fields)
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

<StudioDialog title={t('splitPieces')} subtitle={title} {close} wide>
  <div class="split-layout">
    <img class="master" src={fileUrl(image)} alt={title} />
    <form class="block k-image" id={formId} onsubmit={submit}>
      <fieldset class="field">
        <legend class="label">{t('splitting')}</legend>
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
      <fieldset class="field">
        <legend class="label">{t('pieces')}</legend>
        {#each rows as item (item.id)}
          <div class="piece-row">
            <label>
              <input type="checkbox" bind:checked={item.selected} />
              <b>{t(PIECE_LABELS[item.role])}</b>
              {#if mirrorable(item.role)}<small>{t('pieceMirrorHint')}</small>{/if}
            </label>
            <button
              type="button"
              class="btn tiny ghost"
              aria-expanded={item.showPrompt}
              onclick={() => (item.showPrompt = !item.showPrompt)}
            >
              {t(item.showPrompt ? 'close' : 'instructionLabel')}
            </button>
            <button
              type="button"
              class="btn tiny ghost"
              aria-label={t('pieceRemove')}
              onclick={() => (rows = rows.filter((other) => other.id !== item.id))}
            >
              ×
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
                class="wide"
                aria-label={t('instructionLabel')}
                rows="3"
                bind:value={item.prompt}
                placeholder={t('piecePromptHint')}></textarea>
            {/if}
          </div>
        {/each}
        <select aria-label={t('pieceAdd')} onchange={add}>
          <option value="">{t('pieceAdd')}</option>
          {#each PIECE_ROLES as role (role)}<option value={role}>
              {t(PIECE_LABELS[role])}
            </option>{/each}
        </select>
      </fieldset>
      <label class="chain-toggle">
        <input type="checkbox" bind:checked={withModel} />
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
          preset={settings.preset}
          bind:options={settings.options}
        />
      {/if}
      {#if jobs.failure}<p class="error-text" role="alert">{jobs.failure}</p>{/if}
    </form>
  </div>
  {#snippet footer()}
    <div class="foot-row">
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
        {t(overBudget ? 'modelDoesNotFit' : 'pieceSplitGo')}
      </button>
    </div>
  {/snippet}
</StudioDialog>

<style>
  .split-layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 3fr);
    gap: var(--space-4);
    align-items: start;
  }
  .master {
    width: 100%;
    max-height: 53vh;
    object-fit: contain;
    border-radius: var(--r-control);
  }
  .piece-sets {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr));
    gap: var(--space-2);
  }
  .piece-sets button,
  .piece-row {
    border: 1px solid var(--line);
    background: var(--surface-2);
    border-radius: var(--r-control);
    padding: var(--space-2);
  }
  .piece-sets button {
    display: grid;
    gap: var(--space-1);
    text-align: start;
  }
  .piece-sets button.on {
    border-color: var(--accent);
  }
  small {
    color: var(--muted);
  }
  .piece-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto auto;
    align-items: center;
    gap: var(--space-2);
  }
  .piece-row .wide {
    grid-column: 1 / -1;
  }
  @media (max-width: 700px) {
    .split-layout {
      grid-template-columns: minmax(0, 1fr);
    }
    .master {
      width: min(100%, 10rem);
      max-height: 8rem;
      justify-self: center;
    }
  }
</style>
