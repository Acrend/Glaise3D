<script lang="ts" generics="T">
  import { onMount, tick } from 'svelte';
  import type { OwnPreset } from '../jobs/presets';
  import { t } from '../state/language.svelte';
  import PresetButtons, { type PresetItem } from './PresetButtons.svelte';

  // A row of presets (the built-in ones first, then the user's own), and what lets him keep the
  // current settings under a name, rename a preset of his and delete it. The buttons themselves
  // are `PresetButtons`; the caller says which one is active, because only it knows what a match is.
  let {
    items,
    active,
    legend,
    variant,
    value,
    store,
    onpick
  }: {
    items: readonly PresetItem[];
    active: string | undefined;
    legend: string;
    variant: 'cards' | 'chips';
    /** What "Save as preset" would keep; undefined when there is nothing worth keeping. */
    value: T | undefined;
    store: {
      list: OwnPreset<T>[];
      restore: () => void;
      save: (name: string, value: T) => string | undefined;
      rename: (id: string, name: string) => void;
      remove: (id: string) => void;
    };
    onpick: (id: string) => void;
  } = $props();
  const id = $props.id();
  let mode = $state<'idle' | 'save' | 'rename'>('idle');
  let name = $state('');
  let field: HTMLInputElement | undefined = $state();
  const own = $derived(store.list.find((item) => item.id === active));

  onMount(() => store.restore());

  async function begin(next: 'save' | 'rename') {
    mode = next;
    name = next === 'rename' ? (own?.name ?? '') : '';
    await tick();
    field?.focus();
  }

  function commit() {
    if (mode === 'save' && value !== undefined) store.save(name, value);
    else if (mode === 'rename' && own) store.rename(own.id, name);
    mode = 'idle';
  }

  function keys(event: KeyboardEvent) {
    // Enter must not submit the form this row may sit in; Escape must not close the dialog.
    if (event.key === 'Enter') {
      event.preventDefault();
      commit();
    } else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      mode = 'idle';
    }
  }
</script>

<div class="preset-bar">
  <PresetButtons {items} {active} {legend} {variant} showCustom={variant === 'cards'} {onpick} />
  {#if mode === 'idle'}
    <div class="manage">
      <button
        class="btn tiny ghost"
        type="button"
        disabled={value === undefined}
        onclick={() => begin('save')}
      >
        {t('presetSave')}
      </button>
      {#if own}
        <button
          class="btn tiny ghost"
          type="button"
          aria-label={t('presetRenameNamed', { name: own.name })}
          onclick={() => begin('rename')}
        >
          {t('presetRename')}
        </button>
        <button
          class="btn tiny ghost"
          type="button"
          aria-label={t('presetDeleteNamed', { name: own.name })}
          onclick={() => store.remove(own.id)}
        >
          {t('deleteAction')}
        </button>
      {/if}
    </div>
  {:else}
    <div class="manage">
      <label class="visually-hidden" for={`${id}-name`}>{t('presetName')}</label>
      <input
        id={`${id}-name`}
        bind:this={field}
        bind:value={name}
        type="text"
        maxlength="40"
        autocomplete="off"
        placeholder={t('presetName')}
        onkeydown={keys}
      />
      <button class="btn tiny" type="button" disabled={name.trim() === ''} onclick={commit}>
        {t('presetKeep')}
      </button>
      <button class="btn tiny ghost" type="button" onclick={() => (mode = 'idle')}>
        {t('cancel')}
      </button>
    </div>
  {/if}
</div>

<style>
  .preset-bar {
    display: grid;
    gap: var(--space-2);
    min-width: 0;
  }

  .manage {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2);
  }

  input {
    flex: 1 1 10rem;
    min-width: 0;
  }
</style>
