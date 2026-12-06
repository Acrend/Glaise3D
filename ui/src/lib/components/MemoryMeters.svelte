<script lang="ts">
  import { memoryKinds, memoryMeters } from '../stage/memory';
  import { language, t } from '../state/language.svelte';
  import { memoryPanel } from '../state/memory-panel.svelte';
  import { system } from '../state/system.svelte';

  const meters = $derived(
    memoryMeters(system.workers, system.budget, system.hardware, system.mode)
  );
  const digits = $derived(new Intl.NumberFormat(language.current, { maximumFractionDigits: 1 }));

  function display(amount: number | undefined) {
    return amount === undefined ? t('memoryUnavailable') : digits.format(amount / 1024);
  }
</script>

<div class="meters" data-open={memoryPanel.open}>
  {#each memoryKinds as kind (kind)}
    {@const meter = meters[kind]}
    {@const label = t(kind === 'vram' ? 'memoryVram' : 'memoryRam')}
    {@const value = t('memoryUsed', { used: display(meter.used), total: display(meter.total) })}
    {@const name = t('memoryGauge', { kind: label, value, unit: t('memoryUnit') })}
    <button
      type="button"
      class="meter"
      aria-haspopup="dialog"
      aria-controls="memory-dialog"
      aria-expanded={memoryPanel.open}
      aria-label={name}
      data-mem={kind}
      data-active={memoryPanel.open && memoryPanel.highlight === kind}
      data-over={meter.over}
      title={name}
      onpointerenter={(event) => memoryPanel.hover(kind, event.currentTarget, event)}
      onpointerleave={memoryPanel.leave}
      onclick={(event) => {
        if (memoryPanel.pinned) memoryPanel.close();
        else memoryPanel.pin(event.currentTarget, kind);
      }}
    >
      <span class="meter-head">
        <span><i class="mk"></i>{label}</span>
        <b class="num">{value} <span class="meter-unit">{t('memoryUnit')}</span></b>
      </span>
      <span class="memory-bar" aria-hidden="true">
        <i class="memory-fill" style:width={`${meter.usedPercent}%`}></i>
        <i class="memory-reserve" style:width={`${meter.reservePercent}%`}></i>
      </span>
    </button>
  {/each}
</div>
