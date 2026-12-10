<script lang="ts">
  // How large the painter paints each of its six views. A view shows the whole model, so its side
  // is what limits the detail of a repainted texture: a larger one is sharper and takes more GPU
  // memory, which the button says. Shown only for a painter that offers more than one size.
  import type { ModelDescriptor } from '../api/types';
  import { formatMebibytes } from '../format';
  import { repaintViewSize, repaintViewSizes } from '../jobs/params';
  import { jobNeed } from '../stage/memory';
  import { language, t } from '../state/language.svelte';
  import PresetButtons from './PresetButtons.svelte';

  /** `value` is the side asked for, undefined for the painter's usual one. */
  let {
    model,
    value = $bindable(),
    disabled = false
  }: {
    model: ModelDescriptor | undefined;
    value: number | undefined;
    disabled?: boolean;
  } = $props();

  const names = ['repaintDetailStandard', 'repaintDetailFine', 'repaintDetailFinest'] as const;
  const sizes = $derived(repaintViewSizes(model?.id));
  const units = $derived({ mebibyte: t('unitMebibyte'), gibibyte: t('unitGibibyte') });
  const items = $derived(
    sizes.map((size, index) => ({
      id: String(size),
      label: t(names[Math.min(index, names.length - 1)] ?? names[0]),
      hint: model ? `${size} px · ${vram(model, size)}` : `${size} px`
    }))
  );
  function vram(painter: ModelDescriptor, size: number): string {
    const need = jobNeed(painter, { view_size: size }).full.vram_mb;
    return formatMebibytes(need, language.current, units);
  }

  // A size kept from another painter counts as the usual one, as it does when the job is sent.
  const active = $derived(String(repaintViewSize(model?.id, value) ?? sizes[0]));
</script>

{#if sizes.length > 1}
  <PresetButtons
    {items}
    {active}
    legend={t('repaintDetail')}
    showCustom={false}
    {disabled}
    onpick={(picked) => {
      const size = sizes.find((option) => String(option) === picked);
      value = size === sizes[0] ? undefined : size;
    }}
  />
  <p class="hint">{t('repaintDetailHint')}</p>
{/if}
