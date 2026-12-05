<script lang="ts">
  import { PRESETS, RESOLUTIONS, type Preset, type Resolution } from '../jobs/params';
  import { PRESET_LABELS } from '../labels';
  import { t } from '../state/language.svelte';

  let {
    resolution = $bindable(1024),
    preset = $bindable('all_round'),
    forRig = false,
    prefix = ''
  }: { resolution: Resolution; preset: Preset; forRig?: boolean; prefix?: string } = $props();

  const presetHint = $derived(`${prefix}preset-hint`);
</script>

<div class="grid2">
  <div class="field">
    <label class="label" for={`${prefix}resolution`}>{t('resolutionLabel')}</label>
    <select id={`${prefix}resolution`} bind:value={resolution}>
      {#each RESOLUTIONS as option (option)}
        <option value={option}>{option}</option>
      {/each}
    </select>
  </div>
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
