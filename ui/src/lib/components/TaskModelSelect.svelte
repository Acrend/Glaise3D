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
    secondaryTo
  }: {
    task: string;
    field?: ChoiceParameter;
    label?: Parameters<typeof t>[0];
    disabled?: boolean;
    /** Beside a button in a row of actions: as wide as a model name, not as the row. */
    compact?: boolean;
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

{#if options && !redundant}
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
    text-align: left;
    text-decoration: underline;
    font-size: 0.75rem;
  }
</style>
