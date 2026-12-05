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
    <div
      class="meter"
      data-mem={id}
      data-over={meter.over ? '1' : '0'}
      title={`${t(label)} ${value} ${t('memoryUnit')}`}
    >
      <div class="meter-head">
        <span><i class="mk"></i>{t(label)}</span>
        <b class="num">{value} <i class="u">{t('memoryUnit')}</i></b>
      </div>
      <div class="bar" aria-hidden="true">
        <i class="fill" style:width={`${meter.fraction * 100}%`}></i>
      </div>
    </div>
  {/each}
</div>
