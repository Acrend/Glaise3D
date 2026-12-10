<script lang="ts">
  // The form of one garment in the Textile animation tab. To add one, the user writes what the
  // garment is (its picture and 3D model are drawn from these words) and sets how it is cut and
  // how the cloth behaves. To change one, only the settings show: the garment is cut again from
  // the same 3D model.
  import type { MessageKey } from '../i18n/en';
  import {
    DEFAULT_SETTINGS,
    GARMENT_LAYERS,
    SETTING_RANGES,
    settingsOf,
    type GarmentSettings,
    type GarmentSlot,
    type RangedSetting
  } from '../stage/cloth';
  import { t } from '../state/language.svelte';
  import ChoiceStepper from './ChoiceStepper.svelte';
  import SliderField from './SliderField.svelte';

  let {
    slot,
    initial = DEFAULT_SETTINGS,
    asksWords,
    blocked,
    submit,
    cancel
  }: {
    slot: GarmentSlot;
    initial?: GarmentSettings;
    /** True to add a garment (the words are asked), false to cut one again. */
    asksWords: boolean;
    /** Why the form cannot be sent now (a model that does not fit), if it cannot. */
    blocked?: string;
    submit: (words: string, settings: GarmentSettings) => Promise<boolean>;
    cancel: () => void;
  } = $props();
  const id = $props.id();

  // svelte-ignore state_referenced_locally
  let settings = $state<GarmentSettings>({ ...initial });
  let words = $state('');
  let sending = $state(false);

  const ready = $derived(!sending && !blocked && (!asksWords || words.trim() !== ''));

  const NAMES: Record<RangedSetting, MessageKey> = {
    length: 'garmentLength',
    fullness: 'garmentFullness',
    pleats: 'garmentPleats',
    easeMm: 'garmentEase',
    roughness: 'garmentRoughness',
    sheen: 'garmentSheen',
    stiffness: 'garmentStiffness',
    weight: 'garmentWeight'
  };
  const HINTS: Record<RangedSetting, MessageKey> = {
    length: 'garmentLengthHint',
    fullness: 'garmentFullnessHint',
    pleats: 'garmentPleatsHint',
    easeMm: 'garmentEaseHint',
    roughness: 'garmentRoughnessHint',
    sheen: 'garmentSheenHint',
    stiffness: 'garmentStiffnessHint',
    weight: 'garmentWeightHint'
  };
  const unitOf = (key: RangedSetting) =>
    key === 'easeMm' ? t('unitMillimetre') : key === 'pleats' ? '' : '%';

  async function send(event: SubmitEvent) {
    event.preventDefault();
    if (!ready) return;
    sending = true;
    try {
      if (await submit(words.trim(), $state.snapshot(settings))) words = '';
    } finally {
      sending = false;
    }
  }
</script>

<form
  class="garment-form"
  onsubmit={send}
  aria-label={t(asksWords ? 'garmentAdd' : 'garmentRecut')}
>
  {#if asksWords}
    <div class="field">
      <label class="label" for={`${id}-words`}>{t('garmentWordsLabel')}</label>
      <textarea
        id={`${id}-words`}
        rows="2"
        maxlength="300"
        bind:value={words}
        placeholder={t(`garmentWordsPlaceholder_${slot}`)}
        disabled={sending}></textarea>
      <small class="hint">{t('garmentWordsHint')}</small>
    </div>
  {/if}
  {#each settingsOf(slot) as key (key)}
    {@const range = SETTING_RANGES[key]}
    <div class="field">
      <label class="label" for={`${id}-${key}`}>{t(NAMES[key])}</label>
      <SliderField
        id={`${id}-${key}`}
        value={settings[key]}
        min={range.min}
        max={range.max}
        fieldStep={range.step}
        unit={unitOf(key)}
        sliderLabel={t(NAMES[key])}
        fieldLabel={t(NAMES[key])}
        increaseLabel={t('garmentMore', { name: t(NAMES[key]) })}
        decreaseLabel={t('garmentLess', { name: t(NAMES[key]) })}
        describedby={`${id}-${key}-hint`}
        busy={sending}
        oninput={(raw) => (settings[key] = raw)}
        oncommit={(raw) => (settings[key] = raw)}
      />
      <small class="hint" id={`${id}-${key}-hint`}>{t(HINTS[key])}</small>
    </div>
  {/each}
  {#if slot === 'upper'}
    <label class="chain-toggle">
      <input type="checkbox" role="switch" bind:checked={settings.straps} disabled={sending} />
      {t('garmentStraps')}
    </label>
  {/if}
  <div class="field layer">
    <label class="label" for={`${id}-layer`}>{t('garmentLayer')}</label>
    <ChoiceStepper
      id={`${id}-layer`}
      options={GARMENT_LAYERS}
      bind:value={settings.layer}
      disabled={sending}
    />
    <small class="hint">{t('garmentLayerHint')}</small>
  </div>
  <div class="row">
    <button class="btn ghost" type="button" disabled={sending} onclick={cancel}>
      {t('cancel')}
    </button>
    <button class="btn primary" type="submit" disabled={!ready}>
      {blocked ?? t(asksWords ? 'garmentMake' : 'garmentRecut')}
    </button>
  </div>
</form>

<style>
  .garment-form {
    display: grid;
    gap: var(--space-3);
    margin-top: var(--space-2);
    padding: var(--space-3);
    border: 1px solid var(--line);
    border-radius: calc(12px * var(--r));
    background: color-mix(in srgb, var(--surface-2) 70%, transparent);
  }

  .hint {
    color: var(--muted);
    font-size: 12px;
    line-height: 1.4;
  }

  .layer {
    max-width: 14rem;
  }

  .row {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: var(--space-2);
  }
</style>
