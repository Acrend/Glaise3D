<script lang="ts">
  import { memoryKinds, memoryMeters } from '../stage/memory';
  import { language, t } from '../state/language.svelte';
  import { memoryPanel } from '../state/memory-panel.svelte';
  import { system } from '../state/system.svelte';

  const meters = $derived(
    memoryMeters(system.workers, system.budget, system.hardware, system.mode)
  );
  const digits = $derived(new Intl.NumberFormat(language.current, { maximumFractionDigits: 1 }));

  const name = $derived(
    memoryKinds
      .map((kind) => {
        const meter = meters[kind];
        const value = t('memoryUsed', { used: display(meter.used), total: display(meter.total) });
        return t('memoryGauge', {
          kind: t(kind === 'vram' ? 'memoryVram' : 'memoryRam'),
          value,
          unit: t('memoryUnit')
        });
      })
      .join(', ')
  );

  function highlighted(target: EventTarget | null) {
    const half = target instanceof Element ? target.closest<HTMLElement>('.meter') : null;
    return half?.dataset.mem === 'ram' ? 'ram' : 'vram';
  }

  function display(amount: number | undefined) {
    return amount === undefined ? t('memoryUnavailable') : digits.format(amount / 1024);
  }
</script>

<!-- One control opens the panel; each half only decides which column the panel highlights. -->
<button
  type="button"
  class="meters"
  aria-haspopup="dialog"
  aria-controls="memory-dialog"
  aria-expanded={memoryPanel.open}
  aria-label={name}
  title={name}
  data-open={memoryPanel.open}
  onpointerleave={memoryPanel.leave}
  onclick={(event) => {
    if (memoryPanel.pinned) memoryPanel.close();
    else memoryPanel.pin(event.currentTarget, highlighted(event.target));
  }}
>
  {#each memoryKinds as kind (kind)}
    {@const meter = meters[kind]}
    {@const label = t(kind === 'vram' ? 'memoryVram' : 'memoryRam')}
    {@const value = t('memoryUsed', { used: display(meter.used), total: display(meter.total) })}
    <span
      class="meter"
      data-mem={kind}
      data-active={memoryPanel.open && memoryPanel.highlight === kind}
      data-over={meter.over}
      role="presentation"
      onpointerenter={(event) => memoryPanel.hover(kind, event.currentTarget.parentElement!, event)}
    >
      <span class="meter-head">
        <span><i class="mk"></i>{label}</span>
        <b class="num">{value} <span class="meter-unit">{t('memoryUnit')}</span></b>
      </span>
      <span class="memory-bar" aria-hidden="true">
        <i class="memory-fill" style:width={`${meter.usedPercent}%`}></i>
        <i class="memory-reserve" style:width={`${meter.reservePercent}%`}></i>
      </span>
    </span>
  {/each}
</button>
