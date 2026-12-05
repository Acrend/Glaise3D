<script lang="ts">
  import { memoryMeters } from '../stage/memory';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';

  const meters = $derived(memoryMeters(system.workers, system.budget));
  const memoryTypes = [
    ['vram', 'memoryVram'],
    ['ram', 'memoryRam']
  ] as const;
  const digits = $derived(new Intl.NumberFormat(language.current, { maximumFractionDigits: 1 }));
</script>

<div class="meters">
  {#each memoryTypes as [id, label] (id)}
    {@const meter = meters[id]}
    {@const used = digits.format(meter.used / 1024)}
    {@const value =
      meter.total === undefined ? used : `${used} / ${digits.format(meter.total / 1024)}`}
    <button
      type="button"
      class="meter"
      aria-haspopup="dialog"
      aria-controls="memory-dialog"
      aria-expanded={system.panel === 'memory'}
      aria-label={`${t(label)} ${value} ${t('memoryUnit')}`}
      onclick={() => system.openPanel('memory')}
      data-mem={id}
      data-over={meter.over ? '1' : '0'}
      title={`${t(label)} ${value} ${t('memoryUnit')}`}
    >
      <span class="meter-head">
        <span><i class="mk"></i>{t(label)}</span>
        <b class="num">{value} <i class="u">{t('memoryUnit')}</i></b>
      </span>
      <span class="bar" aria-hidden="true">
        <i class="fill" style:width={`${meter.fraction * 100}%`}></i>
      </span>
    </button>
  {/each}
</div>

<style>
  .meter {
    border: 1px solid transparent;
    border-radius: var(--r-control);
    background: transparent;
    text-align: start;
    color: var(--text);
    padding-inline: 5px;
  }
  .meter:hover,
  .meter[aria-expanded='true'] {
    border-color: var(--m);
    background: var(--surface-2);
  }
  .meter .bar {
    display: block;
  }
</style>
