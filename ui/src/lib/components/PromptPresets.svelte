<script lang="ts">
  import { PROMPT_SUGGESTIONS } from '../jobs/presets';
  import { t } from '../state/language.svelte';
  import { promptPresets } from '../state/presets.svelte';
  import PresetBar from './PresetBar.svelte';

  // The suggestions of the prototype's Generate window, then the prompts the user kept. A preset
  // is a prompt text: picking one fills the field, and it stays lit while the field says the same.
  let { prompt = $bindable() }: { prompt: string } = $props();

  const texts = $derived([
    ...PROMPT_SUGGESTIONS.map((key) => ({ id: key, text: t(key), label: t(key) })),
    ...promptPresets.list.map((item) => ({ id: item.id, text: item.value, label: item.name }))
  ]);
  const active = $derived(texts.find((item) => item.text === prompt.trim())?.id);
  const kept = $derived(prompt.trim() === '' ? undefined : prompt.trim());
</script>

<PresetBar
  items={texts}
  {active}
  legend={t('promptPresetsLegend')}
  variant="chips"
  value={kept}
  store={promptPresets}
  onpick={(id) => {
    const item = texts.find((candidate) => candidate.id === id);
    if (item) prompt = item.text;
  }}
/>
