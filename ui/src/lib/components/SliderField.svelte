<script lang="ts">
  import { clampToGrid, shownValue, typedValue } from '../slider-field';
  import Icon from './Icon.svelte';

  // A slider for the rough gesture and a number field for the exact value, bound to one value.
  // The parent owns the value: `oninput` follows the drag, `oncommit` fires on release, on the
  // arrows, and on Enter or blur after the user typed a figure, so a form can save once per
  // decision. `scale` is how many raw units make one displayed unit (1024 shows megabytes as
  // gigabytes).
  let {
    id,
    value,
    min = 0,
    max,
    scale = 1,
    fieldStep = 1,
    exact = false,
    unit,
    sliderLabel,
    fieldLabel,
    increaseLabel,
    decreaseLabel,
    valueText,
    describedby,
    busy = false,
    oninput,
    oncommit,
    oncancel,
    onkeydown
  }: {
    id: string;
    value: number;
    min?: number;
    max: number;
    scale?: number;
    fieldStep?: number;
    /** Let the number field accept values between slider steps. */
    exact?: boolean;
    unit: string;
    sliderLabel: string;
    fieldLabel: string;
    increaseLabel: string;
    decreaseLabel: string;
    valueText?: string;
    describedby?: string;
    busy?: boolean;
    oninput?: (raw: number) => void;
    oncommit: (raw: number) => void;
    oncancel?: () => void;
    onkeydown?: (event: KeyboardEvent) => void;
  } = $props();

  // The slider and arrow buttons step by `fieldStep` displayed units. The number field usually
  // snaps to that grid as well, so a figure from the server never shows as 23.17. Exact mode
  // displays and accepts values between steps.
  const grid = $derived(fieldStep * scale);
  const field = $derived({ min, max, scale, grid });
  const shown = (raw: number) => (exact ? String(raw / scale) : shownValue(raw, field));
  // `bind:value` on a number field writes a number, or null once emptied.
  let text = $state<string | number | null>('');
  let editing = false;
  // Whether the user typed since the field took focus: only a typed figure is saved.
  let typed = false;

  // Follow the value while nobody types in the field, so a drag or a refused save shows at once.
  $effect(() => {
    const next = shown(value);
    if (!editing) text = next;
  });

  const clampToRange = (raw: number) => Math.min(max, Math.max(min, raw));

  // Exact mode keeps a typed figure between the steps, held inside the bounds.
  function typedExact(): number | undefined {
    if (!typed) return undefined;
    const parsed = Number.parseFloat(String(text));
    return Number.isNaN(parsed) ? undefined : clampToRange(parsed * scale);
  }

  function commitText() {
    editing = false;
    const raw = exact ? typedExact() : typedValue(text, typed, field);
    typed = false;
    if (raw === undefined || (exact && raw === value)) text = shown(value);
    else oncommit(raw);
  }

  function nudge(direction: 1 | -1) {
    if (busy) return;
    const next = value + direction * grid;
    oncommit(exact ? clampToRange(Number(next.toPrecision(15))) : clampToGrid(next, field));
  }
</script>

<div
  class="slider-field"
  style:--range-progress={`${max > min ? (100 * (value - min)) / (max - min) : 0}%`}
>
  <input
    {id}
    type="range"
    {min}
    {max}
    step={grid}
    {value}
    aria-label={sliderLabel}
    aria-valuetext={valueText}
    aria-describedby={describedby}
    aria-disabled={busy}
    onpointerdown={(event) => {
      if (busy) event.preventDefault();
    }}
    oninput={(event) => {
      if (busy) event.currentTarget.valueAsNumber = value;
      else oninput?.(event.currentTarget.valueAsNumber);
    }}
    onchange={(event) => oncommit(event.currentTarget.valueAsNumber)}
    onpointercancel={oncancel}
    {onkeydown}
  />
  <div class="exact">
    <input
      type="number"
      inputmode="decimal"
      min={exact ? undefined : min / scale}
      max={exact ? undefined : max / scale}
      step={exact ? 'any' : fieldStep}
      bind:value={text}
      readonly={busy}
      aria-label={fieldLabel}
      aria-describedby={exact ? describedby : undefined}
      onfocus={() => {
        editing = true;
        typed = false;
      }}
      oninput={() => {
        typed = true;
        // After Enter saved a figure, typing again is editing again.
        if (exact) editing = true;
      }}
      onblur={commitText}
      onkeydown={(event) => {
        if (event.key !== 'Enter') return;
        event.preventDefault();
        commitText();
      }}
    />
    <span class="unit">{unit}</span>
    <span class="arrows">
      <button
        type="button"
        class="up"
        aria-label={increaseLabel}
        disabled={busy || value >= max}
        onclick={() => nudge(1)}
      >
        <Icon name="chevron" />
      </button>
      <button
        type="button"
        aria-label={decreaseLabel}
        disabled={busy || value <= min}
        onclick={() => nudge(-1)}
      >
        <Icon name="chevron" />
      </button>
    </span>
  </div>
</div>

<style>
  .slider-field {
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
  }
  .slider-field > input[type='range'] {
    flex: 1 1 auto;
    min-width: 0;
  }
  .exact {
    flex: none;
    display: flex;
    align-items: center;
    gap: 6px;
    padding-inline-start: 2px;
    border: 1px solid var(--line-strong);
    border-radius: calc(9px * var(--r));
    background: var(--surface-2);
    transition:
      border-color 0.15s,
      box-shadow 0.15s;
  }
  .exact:hover {
    border-color: var(--faint);
  }
  .exact:focus-within {
    border-color: var(--m, var(--accent));
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--m, var(--accent)) 20%, transparent);
  }
  .exact input {
    width: 4.2em;
    padding: 5px 2px 5px 8px;
    border: 0;
    background: transparent;
    box-shadow: none;
    text-align: end;
    font: 600 13px var(--font-num);
    font-variant-numeric: tabular-nums;
    appearance: textfield;
  }
  .exact input::-webkit-inner-spin-button,
  .exact input::-webkit-outer-spin-button {
    appearance: none;
    margin: 0;
  }
  .unit {
    color: var(--muted);
    font-size: 12px;
  }
  .arrows {
    display: flex;
    flex-direction: column;
    align-self: stretch;
    border-inline-start: 1px solid var(--line);
  }
  .arrows button {
    flex: 1;
    display: grid;
    place-items: center;
    width: 24px;
    min-height: 14px;
    padding: 0;
    border: 0;
    background: transparent;
    color: var(--muted);
  }
  .arrows button:first-child {
    border-start-end-radius: calc(8px * var(--r));
  }
  .arrows button:last-child {
    border-end-end-radius: calc(8px * var(--r));
    border-top: 1px solid var(--line);
  }
  .arrows button:hover:not(:disabled) {
    background: color-mix(in srgb, var(--m, var(--accent)) 16%, transparent);
    color: var(--text);
  }
  .arrows button:disabled {
    opacity: 0.35;
    cursor: not-allowed;
  }
  .arrows :global(svg) {
    width: 12px;
    height: 12px;
    stroke-width: 2.4;
  }
  .up :global(svg) {
    transform: rotate(180deg);
  }
</style>
