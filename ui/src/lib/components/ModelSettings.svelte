<script lang="ts">
  import { PRESETS, RESOLUTIONS, type Preset, type Resolution } from '../jobs/params';
  import { PRESET_LABELS } from '../labels';
  import { t } from '../state/language.svelte';
  import PresetButtons from './PresetButtons.svelte';

  let {
    resolution = $bindable(1024),
    preset = $bindable('all_round'),
    forRig = false,
    prefix = ''
  }: { resolution: Resolution; preset: Preset; forRig?: boolean; prefix?: string } = $props();

  const presetHint = $derived(`${prefix}preset-hint`);
  // The names and figures of the prototype's "Finesse de la géométrie".
  const names = { 512: 'detailFast', 1024: 'detailStandard', 1536: 'detailMaximum' } as const;
  const items = $derived(
    RESOLUTIONS.map((option) => ({
      id: String(option),
      label: t(names[option]),
      hint: option === 1536 ? `1536 · ${t('detailMaximumHint')}` : String(option)
    }))
  );
</script>

<PresetButtons
  {items}
  active={String(resolution)}
  legend={t('detailLegend')}
  showCustom={false}
  onpick={(picked) => {
    resolution = RESOLUTIONS.find((option) => String(option) === picked) ?? resolution;
  }}
/>
<div class="grid2">
  <div class="field">
    <label class="label" for={`${prefix}preset`}>{t('presetLabel')}</label>
    <select
      id={`${prefix}preset`}
      value={forRig ? 'game' : preset}
      disabled={forRig}
      aria-describedby={forRig ? presetHint : undefined}
      onchange={(event) => {
        preset = PRESETS.find((option) => option === event.currentTarget.value) ?? preset;
      }}
    >
      {#each PRESETS as option (option)}
        <option value={option}>{t(PRESET_LABELS[option])}</option>
      {/each}
    </select>
    {#if forRig}<p id={presetHint} class="hint">{t('chainGameRequired')}</p>{/if}
  </div>
</div>
