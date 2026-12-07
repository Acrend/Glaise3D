<script lang="ts">
  import { t } from '../state/language.svelte';

  // A − n + stepper over a short list of allowed values (1, 2, 4 tries), as the prototype drew
  // its counts: one look for every small count, instead of a native drop-down of three numbers.
  // The value is an `<output>`, so a `<label for={id}>` names it.
  let {
    id,
    options,
    value = $bindable(),
    disabled = false
  }: {
    id: string;
    options: readonly number[];
    value: number;
    disabled?: boolean;
  } = $props();

  const index = $derived(options.indexOf(value));

  function step(by: number) {
    const next = options[index + by];
    if (next !== undefined) value = next;
  }
</script>

<div class="stepper">
  <button
    type="button"
    aria-label={t('triesFewer')}
    disabled={disabled || index <= 0}
    onclick={() => step(-1)}
  >
    −
  </button>
  <output {id} class="num" aria-live="polite">{value}</output>
  <button
    type="button"
    aria-label={t('triesMore')}
    disabled={disabled || index >= options.length - 1}
    onclick={() => step(1)}
  >
    +
  </button>
</div>

<style>
  .stepper {
    display: inline-flex;
    align-items: stretch;
    gap: 4px;
    height: 36px;
  }

  output {
    display: grid;
    place-items: center;
    min-width: 2.5rem;
    padding: 0 6px;
    border: 1px solid var(--line);
    border-radius: calc(10px * var(--r));
    background: var(--surface-2);
    font-variant-numeric: tabular-nums;
  }

  button {
    flex: none;
    width: 34px;
    border: 1px solid var(--line);
    border-radius: calc(10px * var(--r));
    background: var(--surface-2);
    color: var(--muted);
    font-size: 16px;
    line-height: 1;
    transition:
      border-color 0.15s,
      color 0.15s;
  }

  button:hover:not(:disabled) {
    border-color: var(--line-strong);
    color: var(--text);
  }

  button:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }
</style>
