<script lang="ts">
  import TaskModelSelect from './TaskModelSelect.svelte';
  import {
    DEFAULT_ADVANCED_MODEL_OPTIONS,
    HEAD_STRENGTH,
    advancedModelOptionsParams,
    modelFields,
    presetFaces,
    presetTextureSize,
    type ModelOptions
  } from '../jobs/model-settings';
  import { factText } from '../jobs/facts';
  import { SECONDARY_PARAMETERS } from '../models/choices';
  import { HEAD_TASKS, type Preset, type Resolution } from '../jobs/params';
  import { CARE_LEVELS, careOf, careSteps } from '../jobs/presets';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import FacesField from './FacesField.svelte';
  import Icon from './Icon.svelte';
  import ModelPresetBar from './ModelPresetBar.svelte';
  import PresetButtons from './PresetButtons.svelte';
  import SliderField from './SliderField.svelte';

  // `onPreset` and `onResolution` let the named presets set what the form above keeps (the export
  // preset, the resolution); a form that has no resolution leaves `resolution` out. `head` offers
  // the projection onto the head only, which only a new generation can chain (ADR 0055).
  let {
    task,
    preset,
    resolution,
    forRig = false,
    head = false,
    options = $bindable(),
    onPreset,
    onResolution
  }: {
    task: string;
    preset: Preset;
    resolution?: Resolution;
    forRig?: boolean;
    head?: boolean;
    options: ModelOptions;
    onPreset: (preset: Preset) => void;
    onResolution?: (resolution: Resolution) => void;
  } = $props();
  const id = $props.id();
  const fields = $derived(modelFields(system.schema(task)));
  const headOffered = $derived(
    head && fields.reproject && HEAD_TASKS.every((name) => system.offers(name))
  );
  const digits = $derived(new Intl.NumberFormat(language.current));
  const care = $derived(careOf(options.geometrySteps));
  const careItems = $derived(
    CARE_LEVELS.map((level) => ({
      id: level.id,
      label: t(level.id === 'standard' ? 'careStandard' : 'careThorough'),
      hint: t('careSteps', { count: level.steps })
    }))
  );
  const hasCleaning = $derived(
    fields.removeHiddenWalls || fields.loosePieces || fields.closeOpenings
  );
  const hasAdvanced = $derived(
    hasCleaning ||
      fields.textureSize ||
      fields.smoothing ||
      fields.sharpness ||
      fields.crispMetal ||
      fields.geometrySteps ||
      fields.geometryGuidance
  );
  const modified = $derived(
    Object.keys(advancedModelOptionsParams(options, fields, forRig)).length > 0
  );
  // An omitted override is valid even when the schema excludes zero from its explicit values.
  const smoothingInput = $derived(
    options.smoothing === 0 &&
      fields.smoothing &&
      (fields.smoothing.min > 0 || fields.smoothing.max < 0)
      ? undefined
      : options.smoothing
  );

  function resetAdvanced() {
    Object.assign(options, DEFAULT_ADVANCED_MODEL_OPTIONS);
  }

  function percent(share: number): number {
    return Number((share * 100).toPrecision(15));
  }

  function setLoosePieces(value: number) {
    options.loosePieces = Number((value / 100).toPrecision(15));
  }
</script>

<ModelPresetBar
  {preset}
  {resolution}
  bind:options
  hasFaces={!!fields.faces}
  {onPreset}
  {onResolution}
/>
<TaskModelSelect {task} />
{#each SECONDARY_PARAMETERS as { name } (name)}
  <TaskModelSelect {task} field={name} />
{/each}

{#if fields.faces || fields.normalMap || fields.straighten || fields.reproject || hasAdvanced}
  <div class="model-options">
    {#if fields.faces}
      <FacesField bind:options {preset} range={fields.faces} />
    {/if}
    {#if fields.geometrySteps}
      <div class="care">
        <PresetButtons
          items={careItems}
          active={care?.id}
          legend={t('careLegend')}
          onpick={(picked) => {
            const level = CARE_LEVELS.find((item) => item.id === picked);
            if (level) options.geometrySteps = careSteps(level);
          }}
        />
        <p class="hint">{t('careHint')}</p>
      </div>
    {/if}
    {#if fields.normalMap}
      <label class="chain-toggle">
        <input
          type="checkbox"
          role="switch"
          bind:checked={options.normalMap}
          aria-describedby={`${id}-normal`}
        />
        {t('normalMap')}
      </label>
      <p class="hint" id={`${id}-normal`}>{t('normalMapHint')}</p>
    {/if}
    {#if fields.straighten}
      <label class="chain-toggle">
        <input
          type="checkbox"
          role="switch"
          bind:checked={options.straighten}
          aria-describedby={`${id}-straighten`}
        />
        {t('straighten')}
      </label>
      <p class="hint" id={`${id}-straighten`}>{t('straightenHint')}</p>
    {/if}
    {#if fields.reproject}
      <label class="chain-toggle">
        <input
          type="checkbox"
          role="switch"
          bind:checked={options.reproject}
          onchange={() => {
            if (options.reproject) options.headProject = false;
          }}
          aria-describedby={`${id}-reproject`}
        />
        {t('reproject')}
      </label>
      <p class="hint" id={`${id}-reproject`}>{t('reprojectHint')}</p>
    {/if}
    {#if headOffered}
      <label class="chain-toggle">
        <input
          type="checkbox"
          role="switch"
          bind:checked={options.headProject}
          onchange={() => {
            if (options.headProject) options.reproject = false;
          }}
          aria-describedby={`${id}-reproject-head`}
        />
        {t('reprojectHead')}
      </label>
      <p class="hint" id={`${id}-reproject-head`}>{t('reprojectHeadHint')}</p>
      {#if options.headProject}
        <div class="field">
          <div class="slider-head">
            <label class="label" for={`${id}-head-strength`}>{t('headStrength')}</label>
            <input
              id={`${id}-head-strength`}
              class="exact"
              type="number"
              min={HEAD_STRENGTH.min}
              max={HEAD_STRENGTH.max}
              step={HEAD_STRENGTH.step}
              bind:value={
                () => options.headStrength,
                (value) => (options.headStrength = value ?? HEAD_STRENGTH.default)
              }
              aria-describedby={`${id}-head-strength-hint`}
            />
          </div>
          <input
            type="range"
            aria-label={t('sliderOf', { name: t('headStrength') })}
            min={HEAD_STRENGTH.min}
            max={HEAD_STRENGTH.max}
            step={HEAD_STRENGTH.step}
            bind:value={options.headStrength}
            aria-describedby={`${id}-head-strength-hint`}
          />
          <p class="hint" id={`${id}-head-strength-hint`}>{t('headStrengthHint')}</p>
        </div>
      {/if}
    {/if}
    {#if hasAdvanced}
      <details class="fiche-card advanced">
        <summary class="rig-head">
          <b>{t('modelAdvanced')}</b>
          {#if modified}<span class="num">{t('modelAdvancedModified')}</span>{/if}
          <Icon name="chevron" />
        </summary>
        <div class="advanced-body">
          {#if hasCleaning}
            <fieldset class="cleaning">
              <legend class="label">{t('modelCleaning')}</legend>
              {#if fields.removeHiddenWalls}
                <div>
                  <label class="chain-toggle">
                    <input
                      type="checkbox"
                      role="switch"
                      bind:checked={options.removeHiddenWalls}
                      aria-describedby={`${id}-hidden-walls-hint`}
                    />
                    {t('modelRemoveHiddenWalls')}
                  </label>
                  <p class="hint" id={`${id}-hidden-walls-hint`}>
                    {t('modelRemoveHiddenWallsHint')}
                  </p>
                </div>
              {/if}
              {#if fields.loosePieces}
                <div class="field">
                  <label class="label" for={`${id}-loose-pieces`}>{t('modelLoosePieces')}</label>
                  <SliderField
                    id={`${id}-loose-pieces`}
                    value={percent(options.loosePieces)}
                    min={percent(fields.loosePieces.min)}
                    max={percent(fields.loosePieces.max)}
                    fieldStep={0.05}
                    exact
                    unit="%"
                    sliderLabel={t('modelLoosePieces')}
                    fieldLabel={t('modelLoosePiecesExact')}
                    increaseLabel={t('modelLoosePiecesMore')}
                    decreaseLabel={t('modelLoosePiecesLess')}
                    valueText={factText('loose_pieces', options.loosePieces, language.current)}
                    describedby={`${id}-loose-pieces-hint`}
                    oninput={setLoosePieces}
                    oncommit={setLoosePieces}
                  />
                  <p class="hint" id={`${id}-loose-pieces-hint`}>{t('modelLoosePiecesHint')}</p>
                </div>
              {/if}
              {#if fields.closeOpenings}
                <div>
                  <label class="chain-toggle">
                    <input
                      type="checkbox"
                      role="switch"
                      bind:checked={
                        () => forRig || options.closeOpenings,
                        (value) => (options.closeOpenings = value)
                      }
                      disabled={forRig}
                      aria-describedby={`${id}-close-openings-hint`}
                    />
                    {t('modelCloseOpenings')}
                  </label>
                  <p class="hint" id={`${id}-close-openings-hint`}>{t('modelCloseOpeningsHint')}</p>
                </div>
              {/if}
            </fieldset>
          {/if}
          {#if fields.textureSize}
            <div class="field">
              <label class="label" for={`${id}-texture-size`}>{t('metaTextureSize')}</label>
              <select id={`${id}-texture-size`} bind:value={options.textureSize}>
                <option value={undefined}>
                  {t('usePreset', { count: digits.format(presetTextureSize(preset)) })}
                </option>
                {#each fields.textureSize as size (size)}
                  <option value={size}>{digits.format(size)}</option>
                {/each}
              </select>
            </div>
          {/if}
          {#if fields.smoothing}
            <div class="field">
              <div class="slider-head">
                <label class="label" for={`${id}-smoothing`}>{t('modelSmoothing')}</label>
                <input
                  id={`${id}-smoothing`}
                  class="exact"
                  type="number"
                  min={fields.smoothing.min}
                  max={fields.smoothing.max}
                  step="1"
                  bind:value={() => smoothingInput, (value) => (options.smoothing = value)}
                  aria-describedby={`${id}-smoothing-hint`}
                />
              </div>
              <input
                type="range"
                aria-label={t('sliderOf', { name: t('modelSmoothing') })}
                min={fields.smoothing.min}
                max={fields.smoothing.max}
                step="1"
                value={smoothingInput ?? 0}
                oninput={(event) => (options.smoothing = Number(event.currentTarget.value))}
                aria-describedby={`${id}-smoothing-hint`}
              />
              <p class="hint" id={`${id}-smoothing-hint`}>{t('modelSmoothingHint')}</p>
            </div>
          {/if}
          {#if fields.sharpness}
            <div class="field">
              <div class="slider-head">
                <label class="label" for={`${id}-sharpness`}>{t('modelSharpness')}</label>
                <input
                  id={`${id}-sharpness`}
                  class="exact"
                  type="number"
                  min={fields.sharpness.min}
                  max={fields.sharpness.max}
                  step="0.05"
                  bind:value={() => options.sharpness, (value) => (options.sharpness = value ?? 0)}
                  aria-describedby={`${id}-sharpness-hint`}
                />
              </div>
              <input
                type="range"
                aria-label={t('sliderOf', { name: t('modelSharpness') })}
                min={fields.sharpness.min}
                max={fields.sharpness.max}
                step="0.05"
                bind:value={options.sharpness}
                aria-describedby={`${id}-sharpness-hint`}
              />
              <p class="hint" id={`${id}-sharpness-hint`}>{t('modelSharpnessHint')}</p>
            </div>
          {/if}
          {#if fields.crispMetal}
            <div>
              <label class="chain-toggle">
                <input
                  type="checkbox"
                  role="switch"
                  bind:checked={options.crispMetal}
                  aria-describedby={`${id}-crisp-metal-hint`}
                />
                {t('modelCrispMetal')}
              </label>
              <p class="hint" id={`${id}-crisp-metal-hint`}>{t('modelCrispMetalHint')}</p>
            </div>
          {/if}
          {#if fields.geometrySteps || fields.geometryGuidance}
            <div class="grid2">
              {#if fields.geometrySteps}
                <div class="field">
                  <label class="label" for={`${id}-geometry-steps`}>
                    {t('modelGeometrySteps')}
                  </label>
                  <input
                    id={`${id}-geometry-steps`}
                    type="number"
                    min={fields.geometrySteps.min}
                    max={fields.geometrySteps.max}
                    step="1"
                    placeholder={digits.format(12)}
                    bind:value={options.geometrySteps}
                    aria-describedby={`${id}-geometry-hint`}
                  />
                </div>
              {/if}
              {#if fields.geometryGuidance}
                <div class="field">
                  <label class="label" for={`${id}-geometry-guidance`}>
                    {t('modelGeometryGuidance')}
                  </label>
                  <input
                    id={`${id}-geometry-guidance`}
                    type="number"
                    min={fields.geometryGuidance.min}
                    max={fields.geometryGuidance.max}
                    step="any"
                    placeholder={digits.format(7.5)}
                    bind:value={options.geometryGuidance}
                    aria-describedby={`${id}-geometry-hint`}
                  />
                </div>
              {/if}
            </div>
            <p class="hint" id={`${id}-geometry-hint`}>{t('modelGeometryHint')}</p>
          {/if}
          <button class="btn tiny ghost" type="button" onclick={resetAdvanced}>
            {t('modelAdvancedReset')}
          </button>
        </div>
      </details>
    {/if}
  </div>
{/if}

<style>
  .model-options {
    display: grid;
    gap: var(--space-2);
  }

  .care {
    display: grid;
    gap: var(--space-1);
  }

  .advanced {
    border-top: 1px solid var(--line);
    padding-top: var(--space-2);
  }

  .advanced-body {
    display: grid;
    gap: var(--space-2);
    margin-top: var(--space-2);
  }

  .advanced-body > button {
    justify-self: start;
  }

  .cleaning {
    display: grid;
    gap: var(--space-2);
    min-width: 0;
    margin: 0;
    padding: 0 0 var(--space-2);
    border: 0;
    border-bottom: 1px solid var(--line);
  }

  .slider-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: var(--space-2);
  }

  /* The exact value beside its label, in sync with the slider under them. */
  .exact {
    width: 5.5rem;
    flex: none;
    text-align: right;
    font-variant-numeric: tabular-nums;
  }

  input[type='range'] {
    width: 100%;
    margin: 0;
  }
</style>
