<script lang="ts">
  import type { ModelDescriptor } from '../api/types';
  import { selectableChoiceField, type ChoiceParameter } from '../models/choices';
  import { diskSize, roleTitle } from '../models/presentation';
  import { leftToDownloadMb, modelFiles } from '../models/workflows';
  import { choices } from '../state/choices.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import LicenceBadge from './LicenceBadge.svelte';

  let {
    task,
    field = 'model',
    label,
    disabled = false,
    compact = false,
    cards = false,
    secondaryTo
  }: {
    task: string;
    field?: ChoiceParameter;
    label?: Parameters<typeof t>[0];
    disabled?: boolean;
    /** Beside a button in a row of actions: as wide as a model name, not as the row. */
    compact?: boolean;
    /** Radio cards, as the prototype drew the image models: name, licence, one line, size. */
    cards?: boolean;
    secondaryTo?: string;
  } = $props();

  const id = $props.id();
  const context = $derived(system.taskContext(task));
  const options = $derived(selectableChoiceField(context, field));
  const primary = $derived(secondaryTo && system.taskContext(secondaryTo));
  const other = $derived(selectableChoiceField(primary || undefined, field));
  const redundant = $derived(
    options &&
      other &&
      options.role === other.role &&
      options.ids.length === other.ids.length &&
      options.ids.every((id) => other.ids.includes(id))
  );
  const selected = $derived(context && choices.forTask(context, field));
  const model = $derived(context?.worker.manifest?.models.find(({ id }) => id === selected));
  const state = $derived(
    context && selected ? modelFiles(context.worker, selected)?.state : undefined
  );
  const missing = $derived(state === 'missing' || state === 'partial');

  function modelOf(option: string) {
    return context?.worker.manifest?.models.find(({ id }) => id === option);
  }

  /** What a card says under the name: its size on disk, or what is left to download. */
  function cardSize(option: string, model: ModelDescriptor | undefined) {
    if (!model || !context) return undefined;
    const files = modelFiles(context.worker, option);
    const size = files?.state === 'complete' ? files.disk_mb : leftToDownloadMb(model, files);
    return size == null ? undefined : diskSize(size);
  }

  function cardMissing(option: string) {
    if (!context) return false;
    const state = modelFiles(context.worker, option)?.state;
    return state === 'missing' || state === 'partial';
  }

  function optionTitle(id: string, model: ModelDescriptor | undefined) {
    if (!model || !context) return id;
    const files = modelFiles(context.worker, id);
    const size = files?.state === 'complete' ? files.disk_mb : leftToDownloadMb(model, files);
    const title =
      size == null
        ? model.title
        : t('modelOptionDetails', { model: model.title, detail: diskSize(size) });
    return files?.state === 'missing' || files?.state === 'partial'
      ? t('modelOptionDetails', { model: title, detail: t('modelNotDownloaded') })
      : title;
  }
</script>

{#if options && !redundant && cards}
  <fieldset class="model-cards" {disabled}>
    <legend class="label">
      {label ? t(label) : field === 'model' ? t('modelField') : roleTitle(field)}
    </legend>
    <div class="cards">
      {#if options.defaultId === undefined}
        <label class="card" class:on={!selected}>
          <input
            type="radio"
            name={id}
            value=""
            checked={!selected}
            onchange={() => options && choices.set({ [options.role]: '' })}
          />
          <b>{t('modelTaskDefault')}</b>
        </label>
      {/if}
      {#each options.ids as option (option)}
        {@const model = modelOf(option)}
        {@const size = cardSize(option, model)}
        <label class="card" class:on={selected === option}>
          <!-- Named by the title alone: the summary is a description, not part of the name. -->
          <input
            type="radio"
            name={id}
            value={option}
            checked={selected === option}
            aria-labelledby={`${id}-${option}`}
            aria-describedby={model?.summary ? `${id}-${option}-summary` : undefined}
            onchange={() => options && choices.set({ [options.role]: option })}
          />
          <b>
            <span id={`${id}-${option}`}>{model?.title ?? option}</span>
            {#if model}<LicenceBadge use={model.licence.commercial_use} compact />{/if}
          </b>
          {#if model?.summary}<small id={`${id}-${option}-summary`}>{model.summary}</small>{/if}
          {#if size || cardMissing(option)}
            <span class="specs">
              {#if size}<span class="tag num">{size}</span>{/if}
              {#if cardMissing(option)}<span class="tag">{t('modelNotDownloaded')}</span>{/if}
            </span>
          {/if}
        </label>
      {/each}
    </div>
    <button
      type="button"
      class="download-link"
      aria-haspopup="dialog"
      onclick={() => system.openPanel('models', missing && selected ? selected : undefined)}
    >
      <!-- Named as in the list form when the chosen model is the one to download. -->
      {t(missing && selected ? 'modelDownloadInModels' : 'modelsDownloadMore')}
    </button>
  </fieldset>
{:else if options && !redundant}
  <div class="model-choice" class:compact>
    <label class="label" for={id}>
      {label ? t(label) : field === 'model' ? t('modelField') : roleTitle(field)}
    </label>
    <select
      {id}
      value={selected ?? ''}
      aria-describedby={model ? `${id}-licence` : undefined}
      {disabled}
      onchange={(event) => {
        if (options) choices.set({ [options.role]: event.currentTarget.value });
      }}
    >
      {#if options.defaultId === undefined}<option value="">{t('modelTaskDefault')}</option>{/if}
      {#each options.ids as option (option)}
        <option value={option}>
          {optionTitle(
            option,
            context?.worker.manifest?.models.find(({ id }) => id === option)
          )}
        </option>
      {/each}
    </select>
    {#if model}
      <div class="model-licence" id={`${id}-licence`}>
        <LicenceBadge use={model.licence.commercial_use} compact />
      </div>
    {/if}
    {#if missing && selected}
      <button
        type="button"
        class="download-link"
        aria-haspopup="dialog"
        {disabled}
        onclick={() => system.openPanel('models', selected)}
      >
        {t('modelDownloadInModels')}
      </button>
    {/if}
  </div>
{/if}

<style>
  .model-choice {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    min-width: 0;
    width: 100%;
    align-items: center;
    gap: 3px 8px;
  }
  .model-choice.compact {
    flex: 0 1 15rem;
    width: auto;
    max-width: 100%;
  }
  select {
    min-width: 0;
    min-height: 32px;
    height: auto;
    font-size: 0.8125rem;
    text-overflow: ellipsis;
    transition: border-color 0.15s;
  }
  select:hover {
    border-color: var(--line-strong);
  }
  .model-cards {
    display: grid;
    gap: var(--space-2);
    min-width: 0;
    margin: 0;
    padding: 0;
    border: 0;
  }

  /* One card per row, as in the prototype: the line under each name stays readable. */
  .cards {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-2);
  }

  /* The prototype's choice card: the name and its licence, one line, the size; the radio sits in
     the top right corner. */
  .card {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 3px;
    padding: 11px 38px 11px 13px;
    border: 1px solid var(--line);
    border-radius: calc(12px * var(--r));
    background: var(--surface-2);
    cursor: pointer;
    transition:
      border-color 0.15s,
      background 0.15s;
  }

  .card:hover {
    border-color: var(--line-strong);
  }

  .card.on {
    border-color: var(--k, var(--accent));
    background: color-mix(in srgb, var(--k, var(--accent)) 12%, var(--surface));
  }

  .card:has(:focus-visible) {
    outline: 2px solid var(--k, var(--accent));
    outline-offset: 2px;
  }

  .card input {
    position: absolute;
    top: 11px;
    inset-inline-end: 12px;
  }

  .card b {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 8px;
    font-weight: 700;
  }

  .card small {
    color: var(--muted);
    font-size: 0.75rem;
    line-height: 1.4;
  }

  .specs {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 4px;
  }

  .model-cards .download-link {
    grid-column: auto;
  }

  .model-licence,
  .download-link {
    grid-column: 2;
  }
  .download-link {
    justify-self: start;
    color: var(--accent);
    background: none;
    border: 0;
    padding: 2px 0;
    text-align: start;
    text-decoration: underline;
    font-size: 0.75rem;
  }
</style>
