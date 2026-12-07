<script lang="ts">
  import {
    FORMATS,
    FRAMINGS,
    heldObject,
    resolveFraming,
    type FramingSettings
  } from '../jobs/framing';
  import { FRAMING_LABELS } from '../labels';
  import { t } from '../state/language.svelte';

  let { settings = $bindable(), prompt }: { settings: FramingSettings; prompt: string } = $props();
  const resolved = $derived(resolveFraming(prompt, settings.framing));
  const held = $derived(heldObject(prompt, settings.framing));
  const formatLabels = {
    auto: 'imageFormatAuto',
    square: 'imageFormatSquare',
    portrait: 'imageFormatPortrait',
    landscape: 'imageFormatLandscape'
  } as const;
  const hints = {
    object: 'framingObjectHint',
    character: 'framingCharacterHint',
    creature: 'framingCreatureHint',
    none: 'framingNoneHint'
  } as const;

  function formatLabel(format: (typeof FORMATS)[number]) {
    if (settings.definition === 'standard' && format === 'square') return t('sizeSquare');
    if (settings.definition === 'standard' && format === 'landscape') return t('sizeLandscape');
    return t(formatLabels[format]);
  }
</script>

<fieldset class="field">
  <legend class="label">{t('framingLegend')}</legend>
  <p class="hint">{t('framingHint')}</p>
  <div class="framing-options">
    {#each FRAMINGS as option (option)}
      <label class:on={settings.framing === option}>
        <input
          type="radio"
          name="framing"
          value={option}
          bind:group={settings.framing}
          aria-label={t(FRAMING_LABELS[option])}
        />
        <b>{t(FRAMING_LABELS[option])}</b>
        <small>
          {option === 'auto'
            ? prompt.trim()
              ? '→ ' + t(FRAMING_LABELS[resolved])
              : t('framingByPrompt')
            : t(hints[option])}
        </small>
      </label>
    {/each}
  </div>
  {#if held}
    <p class="held-warning" role="status">
      <strong>{t('heldWord', { word: held })}</strong>
      {t('heldWarning')}
    </p>
  {/if}
</fieldset>

<fieldset class="field sizes">
  <legend class="label">{t('imageFormat')}</legend>
  <div class="seg">
    {#each FORMATS as format (format)}
      <label class:on={settings.format === format}>
        <input type="radio" name="size" value={format} bind:group={settings.format} />
        {formatLabel(format)}
      </label>
    {/each}
  </div>
</fieldset>

<fieldset class="field sizes">
  <legend class="label">{t('imageDefinition')}</legend>
  <div class="seg">
    {#each ['standard', 'high'] as const as definition (definition)}
      <label class:on={settings.definition === definition}>
        <input
          type="radio"
          name="image-definition"
          value={definition}
          bind:group={settings.definition}
        />
        {t(definition === 'standard' ? 'imageStandard' : 'imageHigh')}
      </label>
    {/each}
  </div>
</fieldset>

<style>
  .framing-options {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 7.5rem), 1fr));
    gap: var(--space-2);
  }

  .framing-options label {
    display: grid;
    grid-template-columns: auto 1fr;
    align-items: center;
    column-gap: var(--space-2);
    padding: var(--space-2);
    border: 1px solid var(--line);
    border-radius: var(--r-control);
    cursor: pointer;
    background: var(--surface-2);
    transition:
      background 0.15s,
      border-color 0.15s;
  }

  .framing-options input {
    margin: 0;
  }

  .framing-options label:hover {
    border-color: var(--line-strong);
  }

  .framing-options label:has(:focus-visible) {
    outline: 2px solid var(--k, var(--accent));
    outline-offset: 2px;
  }

  .framing-options label.on {
    border-color: var(--k, var(--accent));
    background: color-mix(in srgb, var(--k, var(--accent)) 12%, var(--surface));
  }

  small {
    grid-column: 2;
    color: var(--muted);
  }

  .sizes .seg {
    flex-wrap: wrap;
  }

  .held-warning {
    padding: var(--space-2) var(--space-3);
    border-inline-start: 3px solid var(--warn);
    border-radius: var(--r-control);
    background: color-mix(in srgb, var(--warn) 9%, var(--surface-2));
  }
  @media (max-width: 560px) {
    .sizes .seg {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }
</style>
