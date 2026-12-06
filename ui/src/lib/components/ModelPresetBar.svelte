<script lang="ts">
  import {
    BUILT_IN_MODEL_PRESETS,
    type BuiltInModelPreset,
    applyModelPreset,
    matchesModelPreset,
    modelPresetOf,
    type ModelPresetValue
  } from '../jobs/presets';
  import type { ModelOptions } from '../jobs/model-settings';
  import type { Preset, Resolution } from '../jobs/params';
  import type { MessageKey } from '../i18n';
  import { language, t } from '../state/language.svelte';
  import { modelPresets } from '../state/presets.svelte';
  import PresetBar from './PresetBar.svelte';
  import type { PresetItem } from './PresetButtons.svelte';

  // The named settings of a 3D model: the prototype's three exports, then the user's own. Picking
  // one sets the export preset, the resolution (when the form has one) and the options at once.
  let {
    preset,
    resolution,
    options = $bindable(),
    hasFaces,
    onPreset,
    onResolution
  }: {
    preset: Preset;
    resolution?: Resolution;
    options: ModelOptions;
    /** Whether the task takes a number of faces: without it the three built-in presets blur. */
    hasFaces: boolean;
    onPreset: (preset: Preset) => void;
    onResolution?: (resolution: Resolution) => void;
  } = $props();

  const digits = $derived(new Intl.NumberFormat(language.current));
  const names: Record<BuiltInModelPreset['id'], [MessageKey, MessageKey]> = {
    all_round: ['modelPresetAllRound', 'modelPresetAllRoundHint'],
    game: ['modelPresetGame', 'modelPresetGameHint'],
    rig: ['modelPresetRig', 'modelPresetRigHint']
  };

  function specs(value: ModelPresetValue) {
    return [
      t('presetSpecFaces', { count: digits.format(value.faces) }),
      t('presetSpecTexture', { size: value.textureSize / 1024 })
    ];
  }

  const builtIn = $derived(
    BUILT_IN_MODEL_PRESETS.filter((item) => hasFaces || item.id !== 'rig').map((item) => ({
      id: item.id,
      value: item.value,
      label: t(names[item.id][0]),
      hint: t(names[item.id][1]),
      specs: specs(item.value)
    }))
  );
  const own = $derived(
    modelPresets.list.map((item) => ({
      id: item.id,
      value: item.value,
      label: item.name,
      specs: specs(item.value)
    }))
  );
  const items: PresetItem[] = $derived([...builtIn, ...own]);
  const active = $derived(
    [...builtIn, ...own].find((item) => matchesModelPreset(item.value, preset, resolution, options))
      ?.id
  );
  const current = $derived(modelPresetOf(preset, resolution, options));

  function pick(id: string) {
    const value = [...builtIn, ...own].find((item) => item.id === id)?.value;
    if (!value) return;
    onPreset(value.preset);
    if (value.resolution !== undefined) onResolution?.(value.resolution);
    options = applyModelPreset(value, options);
  }
</script>

<PresetBar
  {items}
  {active}
  legend={t('modelPresetsLegend')}
  variant="cards"
  value={current}
  store={modelPresets}
  onpick={pick}
/>
