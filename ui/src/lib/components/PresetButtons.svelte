<script module lang="ts">
  export interface PresetItem {
    id: string;
    label: string;
    /** One line: what the choice means for the result. */
    hint?: string;
    /** Figures shown as small tags under the hint. */
    specs?: string[];
  }
</script>

<script lang="ts">
  import { t } from '../state/language.svelte';

  // `cards` explain themselves with a hint, `tiles` are a short row of choices with a figure
  // underneath, `chips` are single-line suggestions. When nothing is active the values were set by
  // hand: the legend says "Custom" instead of leaving every button off without a word.
  let {
    items,
    active,
    legend,
    variant = 'tiles',
    disabled = false,
    showCustom = true,
    onpick
  }: {
    items: readonly PresetItem[];
    active: string | undefined;
    legend: string;
    variant?: 'cards' | 'tiles' | 'chips';
    disabled?: boolean;
    showCustom?: boolean;
    onpick: (id: string) => void;
  } = $props();
  const id = $props.id();
</script>

<div class="presets" role="group" aria-labelledby={`${id}-legend`}>
  <div class="legend">
    <span class="label" id={`${id}-legend`}>{legend}</span>
    {#if showCustom && active === undefined}<span class="tag">{t('presetCustom')}</span>{/if}
  </div>
  <div class="row {variant}">
    {#each items as item (item.id)}
      <button
        type="button"
        class:on={item.id === active}
        aria-pressed={item.id === active}
        {disabled}
        onclick={() => onpick(item.id)}
      >
        <b>{item.label}</b>
        {#if item.hint}<small class:num={variant === 'tiles'}>{item.hint}</small>{/if}
        {#if item.specs?.length}
          <span class="specs">
            {#each item.specs as spec (spec)}<span class="tag">{spec}</span>{/each}
          </span>
        {/if}
      </button>
    {/each}
  </div>
</div>

<style>
  /* One column that may shrink below the width of its content: with the implicit `auto` column,
     a row of chips took the width of its longest nowrap label and pushed out of a narrow card,
     and the ellipsis of a chip never applied. */
  .presets {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-1);
    min-width: 0;
  }

  .legend {
    display: flex;
    align-items: center;
    gap: var(--space-2);
  }

  .row {
    display: grid;
    gap: 8px;
  }

  .row.cards {
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 12.5rem), 1fr));
  }

  .row.tiles {
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 6.5rem), 1fr));
  }

  .row.chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }

  button {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 3px;
    min-width: 0;
    text-align: start;
    background: var(--surface-2);
    color: var(--text);
    border: 1px solid var(--line);
    border-radius: calc(12px * var(--r));
    transition:
      border-color 0.15s,
      background 0.15s,
      color 0.15s;
  }

  button:hover:not(:disabled) {
    border-color: var(--line-strong);
  }

  button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  button.on {
    border-color: var(--k, var(--accent));
    background: color-mix(in srgb, var(--k, var(--accent)) 12%, transparent);
  }

  b {
    font-weight: 700;
  }

  small {
    color: var(--muted);
    font-size: 12px;
    line-height: 1.4;
  }

  .specs {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 4px;
  }

  /* The radio dot of the prototype's cards. */
  .cards button {
    padding: 11px 38px 11px 13px;
  }

  .cards button::after {
    content: '';
    position: absolute;
    top: 13px;
    inset-inline-end: 13px;
    width: 16px;
    height: 16px;
    border-radius: 50%;
    border: 1.5px solid var(--line-strong);
  }

  .cards button.on::after {
    border-color: var(--k, var(--accent));
    background: radial-gradient(circle, var(--k, var(--accent)) 0 4px, transparent 4.5px);
  }

  .tiles button {
    align-items: center;
    justify-content: center;
    padding: 9px 10px;
    text-align: center;
  }

  .chips button {
    flex-direction: row;
    align-items: center;
    max-width: 100%;
    height: 30px;
    padding: 0 12px;
    border-radius: var(--r-pill);
    font-size: 13px;
  }

  .chips b {
    overflow: hidden;
    font-weight: 500;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .chips button.on {
    color: var(--k, var(--accent));
  }

  .tag {
    padding: 1px 6px;
    border-radius: calc(5px * var(--r));
    background: var(--surface-3);
    color: var(--muted);
    font: 500 10.5px var(--font-num);
  }

  .num {
    font-family: var(--font-num);
  }
</style>
