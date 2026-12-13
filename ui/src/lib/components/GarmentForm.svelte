<script lang="ts">
  // The form of one garment in the Textile animation tab. To add one, the user writes what the
  // garment is (its picture and 3D model are drawn from these words) and sets how it is cut and
  // how the cloth behaves. To change one, only the settings show: the garment is cut again from
  // the same 3D model.
  import type { MessageKey } from '../i18n/en';
  import {
    DEFAULT_SETTINGS,
    fabrics,
    fabricNames,
    fabricOf,
    GARMENT_LAYERS,
    SETTING_RANGES,
    settingsOf,
    type GarmentSettings,
    type GarmentSlot,
    type RangedSetting
  } from '../stage/cloth';
  import { untrack } from 'svelte';
  import { t } from '../state/language.svelte';
  import {
    basesFor,
    presets,
    cutKeys,
    applyPreset,
    compatiblePattern,
    designFor,
    garmentDesign,
    patternZones,
    suggest,
    readDesign
  } from '../stage/pattern';
  import PatternEditor from './PatternEditor.svelte';
  import ChoiceStepper from './ChoiceStepper.svelte';
  import SliderField from './SliderField.svelte';

  let {
    slot,
    initial = DEFAULT_SETTINGS,
    asksWords,
    blocked,
    preview,
    changeSlot,
    initialWords = '',
    submit,
    cancel
  }: {
    slot: GarmentSlot;
    initial?: GarmentSettings;
    /** True to add a garment (the words are asked), false to cut one again. */
    asksWords: boolean;
    /** Why the form cannot be sent now (a model that does not fit), if it cannot. */
    blocked?: string;
    preview: (settings?: GarmentSettings) => void;
    changeSlot?: (slot: GarmentSlot, words: string, settings: GarmentSettings) => void;
    initialWords?: string;
    submit: (words: string, settings: GarmentSettings) => Promise<boolean>;
    cancel: () => void;
  } = $props();
  const id = $props.id();

  // svelte-ignore state_referenced_locally
  let settings = $state<GarmentSettings>({ ...initial });
  let words = $state(untrack(() => initialWords));
  // svelte-ignore state_referenced_locally
  let design = $state(garmentDesign(slot, initial.pattern));
  let advanced = $state(false);
  let manual = $state(false);
  let presetWords = $state('');
  const available = $derived(presets.filter((p) => basesFor(slot).includes(p.base)));
  const activePreset = $derived(
    available.find((item) => {
      if (
        item.base !== design.base ||
        settings.length !== item.length ||
        settings.fullness !== item.fullness ||
        settings.pleats !== item.pleats ||
        settings.straps !== item.straps
      )
        return false;
      const target = applyPreset(item).design;
      return (
        cutKeys.every((key) => design[key] === target[key]) &&
        design.sleeve === target.sleeve &&
        design.open === target.open &&
        design.hood === target.hood &&
        design.collar === target.collar &&
        design.cuffs === target.cuffs &&
        design.belt === target.belt
      );
    })
  );
  let lastProposal = $state(untrack(() => initialWords));
  const suggested = $derived(suggest(words, slot));
  const wrongSlot = $derived(asksWords && suggested.slot !== slot ? suggested.slot : undefined);
  const compatible = $derived(compatiblePattern(slot, design));
  const valid = $derived.by(() => {
    try {
      readDesign(JSON.stringify(design));
      return true;
    } catch {
      return false;
    }
  });
  const zones = $derived(patternZones(slot, design));
  const shapeKeys = $derived(
    settingsOf(
      design.base === 'lower' || design.base === 'dress' || design.base === 'coat'
        ? 'lower'
        : design.base === 'upper'
          ? 'upper'
          : 'back'
    ).filter((key) => !['roughness', 'sheen', 'stiffness', 'weight'].includes(key))
  );
  const materialKeys = ['roughness', 'sheen', 'stiffness', 'weight'] as const;
  const fabric = $derived(fabricOf(settings));
  // Keep the chosen pattern visible while fitting it. Importing or suggesting a
  // different design replaces the object and restores automatic recognition.
  let selection = $state.raw<{ design: typeof design; key: string }>();
  const selected = $derived(
    selection?.design === design ? selection.key : (activePreset?.key ?? design.base)
  );
  function pick(key: string) {
    const item = available.find((p) => p.key === key);
    const base = basesFor(slot).find((b) => b === key);
    if (item) apply(applyPreset(item));
    else if (base) design = { ...designFor(base), panels: design.panels, seams: design.seams };
    else return;
    selection = { design, key };
    manual = true;
    if (asksWords && (!words.trim() || words === presetWords)) {
      presetWords = item ? t(`cutPreset_${item.key}`) : '';
      words = presetWords;
    }
  }
  function apply(proposal: ReturnType<typeof suggest>) {
    const { design: next, length, fullness, pleats, straps } = proposal;
    design = { ...next, panels: design.panels, seams: design.seams };
    Object.assign(settings, { length, fullness, pleats, straps });
  }
  function move() {
    if (!wrongSlot) return;
    changeSlot?.(wrongSlot, words, {
      ...values(),
      pattern: JSON.stringify({ ...suggested.design, panels: design.panels, seams: design.seams }),
      length: suggested.length,
      pleats: suggested.pleats,
      straps: suggested.straps,
      fullness: suggested.fullness
    });
  }
  function propose() {
    lastProposal = words;
    const proposal = suggest(words, slot);
    if (proposal.slot !== slot) return;
    apply(proposal);
  }
  function values() {
    return { ...$state.snapshot(settings), pattern: JSON.stringify($state.snapshot(design)) };
  }
  $effect(() => {
    const next = valid ? values() : undefined;
    untrack(() => preview(next));
  });
  let sending = $state(false);

  const ready = $derived(
    !sending &&
      valid &&
      compatible &&
      !wrongSlot &&
      (design.base !== 'custom' || design.panels.length > 0) &&
      !blocked &&
      (!asksWords || words.trim() !== '')
  );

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
      if (await submit(words.trim(), values())) words = '';
    } finally {
      sending = false;
    }
  }
</script>

{#snippet slider(key: RangedSetting)}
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
{/snippet}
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
        onblur={() => {
          if (!manual && words && words !== lastProposal) propose();
        }}
        placeholder={t(`garmentWordsPlaceholder_${slot}`)}
        disabled={sending}></textarea>
      <small class="hint">{t('garmentWordsHint')}</small>
    </div>
  {/if}
  <details open>
    <summary>{t('clothCut')} <small>{t(`cutBase_${design.base}`)}</small></summary>
    <label class="base">
      {t('cutBase')}
      <select value={selected} disabled={sending} onchange={(e) => pick(e.currentTarget.value)}>
        <optgroup label={t('cutBasics')}>
          {#each basesFor(slot) as base (base)}
            <option value={base}>{t(`cutBase_${base}`)}</option>
          {/each}
        </optgroup>
        {#each basesFor(slot) as base (base)}
          {@const choices = available.filter((item) => item.base === base)}
          {#if choices.length}
            <optgroup label={t(`cutBase_${base}`)}>
              {#each choices as item (item.key)}
                <option value={item.key}>{t(`cutPreset_${item.key}`)}</option>
              {/each}
            </optgroup>
          {/if}
        {/each}
      </select>
    </label>
    {#if wrongSlot}
      <p class="hint" role="status">
        {t('garmentWrongSlot', { slot: t(`garmentSlot_${wrongSlot}`) })}
      </p>
      <button class="btn ghost" type="button" onclick={move}>
        {t('garmentMoveTo', { slot: t(`garmentSlot_${wrongSlot}`) })}
      </button>
    {:else if !compatible}
      <p class="hint" role="status">{t('garmentPatternOutsideZone')}</p>
    {/if}
    {#if zones.length > 1}
      <small class="hint">
        {t('garmentCoverage', { zones: zones.map((zone) => t(`garmentSlot_${zone}`)).join(', ') })}
      </small>
    {/if}
    {#if asksWords}<button
        type="button"
        class="btn ghost small"
        disabled={!words.trim() || !!wrongSlot}
        onclick={() => {
          propose();
          manual = false;
        }}
      >
        {t('cutSuggest')}
      </button>{/if}
    {#if ['shirt', 'suit', 'coat', 'dress'].includes(design.base)}
      <label class="sleeve">
        {t('cutSleeve')}
        {Math.round(design.sleeve * 100)}%<input
          type="range"
          min="0"
          max="1"
          step=".02"
          bind:value={design.sleeve}
        />
      </label>
      <label><input type="checkbox" bind:checked={design.open} />{t('cutOpen')}</label>
    {/if}
    {#if ['shirt', 'suit', 'coat', 'dress', 'pants'].includes(design.base)}
      {#if design.base !== 'pants'}<label>
          <input type="checkbox" bind:checked={design.collar} />{t('cutCollar')}
        </label>{/if}
      <label><input type="checkbox" bind:checked={design.belt} />{t('cutBelt')}</label>
      <label><input type="checkbox" bind:checked={design.cuffs} />{t('cutCuffs')}</label>
    {/if}
    {#if zones.includes('upper') || zones.includes('back')}<label>
        <input type="checkbox" bind:checked={design.hood} />{t('cutHood')}
      </label>{/if}
    {#if design.base !== 'custom'}<label>
        <input type="checkbox" bind:checked={advanced} />{t('cutPanels')} ({design.panels.length})
      </label>{/if}
    {#if advanced || design.base === 'custom'}<PatternEditor bind:design {slot} />{/if}
    {#if !valid}<p role="alert">{t('cutInvalid')}</p>{/if}
    <p class="hint">{t('garmentLiveHint')}</p>
    {#each shapeKeys as key (key)}{@render slider(key)}
    {/each}
    {#if design.base === 'upper'}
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
  </details>
  <details open>
    <summary>
      {t('clothFabric')} <small>{fabric ? t(`fabric_${fabric}`) : t('clothCustom')}</small>
    </summary>
    <div class="fabrics">
      {#each fabricNames as name}
        <button
          type="button"
          class="btn ghost small"
          aria-pressed={fabric === name}
          onclick={() => Object.assign(settings, fabrics[name])}
        >
          {t(`fabric_${name}`)}
        </button>
      {/each}
    </div>
    <p class="hint">{t('clothFabricHint')}</p>
    <details>
      <summary>{t('clothFine')}</summary>
      {#each materialKeys as key}{@render slider(key)}{/each}
    </details>
  </details>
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
  details {
    min-width: 0;
    border-top: 1px solid var(--line);
    padding-top: 10px;
  }
  summary {
    font-weight: 700;
    cursor: pointer;
    font-size: 0.88rem;
  }
  summary small {
    color: var(--muted);
    float: inline-end;
    font-weight: 500;
  }
  details > :global(* + *) {
    margin-block-start: 10px;
  }
  details > label {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 0.84rem;
    flex-wrap: wrap;
  }
  .base select,
  .sleeve input {
    flex: 1;
    min-width: 0;
  }
  .base select {
    background: var(--surface);
    color: inherit;
    border: 1px solid var(--line);
    border-radius: 8px;
    padding: 7px;
  }
  .fabrics {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 6px;
  }
  .fabrics button[aria-pressed='true'] {
    border-color: var(--c-cloth);
    background: color-mix(in srgb, var(--c-cloth) 14%, var(--surface));
  }
  input {
    accent-color: var(--c-cloth);
  }
  .garment-form {
    grid-template-columns: minmax(0, 1fr);
  }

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
