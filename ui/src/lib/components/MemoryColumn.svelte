<script lang="ts">
  import { type MemoryKind, memoryMeters, memoryReserve } from '../stage/memory';
  import { language, t } from '../state/language.svelte';
  import { memoryPanel } from '../state/memory-panel.svelte';
  import type { Snippet } from 'svelte';
  import SliderField from './SliderField.svelte';

  let {
    kind,
    meter,
    hardware,
    saving,
    save,
    children
  }: {
    kind: MemoryKind;
    meter: ReturnType<typeof memoryMeters>[MemoryKind];
    hardware?: string | null;
    saving: boolean;
    save: (kind: MemoryKind, limit: number) => Promise<void>;
    children: Snippet;
  } = $props();

  let draft = $state<number>();
  const limit = $derived(draft ?? meter.limit);
  const ceiling = $derived(Math.min(4294967295, Math.max(meter.total ?? 0, meter.limit ?? 0)));
  const label = $derived(t(kind === 'vram' ? 'memoryVram' : 'memoryRam'));
  const listTitle = $derived(t(kind === 'vram' ? 'memoryInVram' : 'memoryInRam'));
  const digits = $derived(new Intl.NumberFormat(language.current, { maximumFractionDigits: 1 }));

  function display(amount: number | undefined) {
    return amount === undefined ? t('memoryUnavailable') : digits.format(amount / 1024);
  }

  function size(amount: number) {
    return t('memorySize', { value: display(amount), unit: t('memoryUnit') });
  }

  async function commit(value: number) {
    if (saving || value === meter.limit) {
      draft = undefined;
      return;
    }
    draft = value;
    await save(kind, value);
    draft = undefined;
  }

  function changeWithKeys(event: KeyboardEvent) {
    const direction =
      event.key === 'ArrowRight' || event.key === 'ArrowUp'
        ? 1
        : event.key === 'ArrowLeft' || event.key === 'ArrowDown'
          ? -1
          : 0;
    if (!direction) return;
    event.preventDefault();
    if (saving || limit === undefined) return;
    // Keep exact API limits for the thumb while allowing a useful arrow-key increment.
    const step = kind === 'vram' ? 512 : 1024;
    void commit(Math.min(ceiling, Math.max(0, limit + direction * step)));
  }
</script>

<section
  class="memory-column"
  aria-labelledby={`${kind}-memory-title`}
  data-mem={kind}
  data-highlight={memoryPanel.highlight === kind}
  data-over={meter.over}
  onpointerenter={(event) => {
    if (event.pointerType === 'mouse') memoryPanel.select(kind);
  }}
>
  <div class="column-head">
    <h3 id={`${kind}-memory-title`}><i class="mk"></i>{label}</h3>
    {#if hardware}<small title={hardware}>{hardware}</small>{/if}
    <span class="num">
      {t('memorySize', {
        value: t('memoryUsed', { used: display(meter.used), total: display(meter.total) }),
        unit: t('memoryUnit')
      })}
    </span>
  </div>
  <div class="memory-bar" aria-hidden="true">
    <i class="memory-fill" style:width={`${meter.glaisePercent}%`}></i>
    <i class="memory-other" style:width={`${meter.otherPercent}%`}></i>
    <i class="memory-reserve" style:width={`${meter.reservePercent}%`}></i>
  </div>
  {#if meter.glaise !== undefined || meter.reserve !== undefined}
    <p class="legend">
      {#if meter.glaise !== undefined}
        <span><i class="memory-fill"></i>{t('memoryGlaise', { size: size(meter.glaise) })}</span>
      {/if}
      {#if meter.other !== undefined}
        <span><i class="memory-other"></i>{t('memoryOther', { size: size(meter.other) })}</span>
      {/if}
      {#if meter.reserve !== undefined}
        <span>
          <i class="memory-reserve"></i>{t('memoryReserved', { size: size(meter.reserve) })}
        </span>
      {/if}
    </p>
  {/if}

  {#if limit !== undefined}
    <div class="budget">
      <div class="budget-head">
        <span>{t('memoryLimit')}</span>
        <b class="num">{size(limit)}</b>
      </div>
      {#if meter.total && ceiling > 0}
        <SliderField
          id={`${kind}-budget`}
          value={limit}
          max={ceiling}
          scale={1024}
          fieldStep={kind === 'vram' ? 0.5 : 1}
          unit={t('memoryUnit')}
          sliderLabel={t('memoryLimitForKind', { kind: label })}
          fieldLabel={t('memoryLimitExact', { kind: label })}
          increaseLabel={t('memoryLimitMore', { kind: label })}
          decreaseLabel={t('memoryLimitLess', { kind: label })}
          valueText={size(limit)}
          describedby={`${kind}-budget-remaining`}
          busy={saving}
          oninput={(raw) => (draft = raw)}
          oncommit={(raw) => void commit(raw)}
          oncancel={() => (draft = undefined)}
          onkeydown={changeWithKeys}
        />
        <p id={`${kind}-budget-remaining`}>
          {t('memoryLeaves', { size: size(memoryReserve(meter.total, limit)) })}
        </p>
      {/if}
    </div>
  {/if}
  <h4 id={`${kind}-memory-models`} class="memory-section-title">{listTitle}</h4>
  {@render children()}
  {#if 'vramWithoutModel' in meter && meter.vramWithoutModel > 0}
    <p>
      {t('memoryVramWithoutModel', { size: size(meter.vramWithoutModel) })}
    </p>
  {/if}
</section>

<style>
  .memory-column {
    display: flex;
    flex-direction: column;
    gap: 9px;
    min-width: 0;
    padding: 12px;
    border-radius: calc(13px * var(--r));
    border: 1px solid color-mix(in srgb, var(--m) 45%, var(--line));
    background: color-mix(in srgb, var(--m) 5%, var(--surface));
    transition:
      border-color 0.15s,
      box-shadow 0.15s;
  }
  .memory-column[data-highlight='true'] {
    border-color: var(--m);
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--m) 22%, transparent);
  }
  .column-head,
  .budget-head {
    display: flex;
    align-items: baseline;
    gap: 7px;
  }
  h3 {
    display: inline-flex;
    align-items: baseline;
    gap: 7px;
    color: var(--m);
    font-size: 15px;
    font-weight: 800;
    letter-spacing: 0.03em;
  }
  small {
    color: var(--muted);
    font-size: 12px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .num {
    margin-inline-start: auto;
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
  }
  [data-over='true'] .column-head .num {
    color: var(--danger);
  }
  .memory-bar {
    height: 9px;
  }
  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: 3px 12px;
    color: var(--muted);
    font-size: 11.5px;
    line-height: 1.4;
  }
  .legend i {
    display: inline-block;
    width: 8px;
    height: 8px;
    margin-inline-end: 5px;
    border-radius: calc(2px * var(--r));
  }
  .budget {
    display: flex;
    flex-direction: column;
    gap: 3px;
    margin-top: 2px;
    padding-top: 9px;
    border-top: 1px dashed color-mix(in srgb, var(--m) 32%, var(--line));
  }
  .budget-head {
    font-weight: 600;
  }
  .budget p {
    color: var(--muted);
    font-size: 11.5px;
  }
  h4 {
    margin: 4px 0 0;
    color: var(--m);
  }
</style>
