<script lang="ts">
  import { effectiveFaces, faceLevelOf, faceLevelsWithin, type FaceLevel } from '../jobs/presets';
  import type { ModelOptions } from '../jobs/model-settings';
  import type { Preset } from '../jobs/params';
  import type { MessageKey } from '../i18n';
  import { language, t } from '../state/language.svelte';
  import PresetButtons from './PresetButtons.svelte';

  // One control for the number of faces: big buttons for the usual counts, the exact number under
  // them. Both read and write the same value, so they cannot disagree; a number that is no button
  // lights none and the legend says "Custom".
  let {
    options = $bindable(),
    preset,
    range
  }: { options: ModelOptions; preset: Preset; range: { min: number; max: number } } = $props();
  const id = $props.id();
  const digits = $derived(new Intl.NumberFormat(language.current));
  const faces = $derived(effectiveFaces(options, preset));
  const heavy = $derived(faces !== undefined && faces > 500000);
  const names: Record<FaceLevel['id'], MessageKey> = {
    rig: 'faceLevelRig',
    game: 'faceLevelGame',
    all_round: 'faceLevelAllRound',
    high: 'faceLevelHigh',
    very_high: 'faceLevelVeryHigh',
    maximum: 'faceLevelMaximum'
  };
  const items = $derived(
    faceLevelsWithin(range).map((level) => ({
      id: String(level.faces),
      label: t(names[level.id]),
      hint: digits.format(level.faces)
    }))
  );

  function set(value: number | undefined) {
    options.count = 'custom';
    options.faces = value;
  }
</script>

<div class="faces">
  <PresetButtons
    {items}
    active={faceLevelOf(faces) && String(faces)}
    legend={t('facesLegend')}
    onpick={(picked) => set(Number(picked))}
  />
  <div class="field">
    <label class="label" for={`${id}-faces`}>{t('facesExact')}</label>
    <input
      id={`${id}-faces`}
      type="number"
      min={range.min}
      max={range.max}
      step="1"
      required
      value={faces}
      oninput={(event) => {
        const text = event.currentTarget.value;
        set(text === '' ? undefined : Number(text));
      }}
      aria-describedby={heavy ? `${id}-heavy-faces` : undefined}
    />
    {#if heavy}
      <p class="hint" id={`${id}-heavy-faces`}>{t('heavyFacesHint')}</p>
    {/if}
  </div>
</div>

<style>
  .faces {
    display: grid;
    gap: var(--space-2);
  }
</style>
