<script lang="ts">
  import TaskModelSelect from './TaskModelSelect.svelte';
  import {
    DEFAULT_ADVANCED_MODEL_OPTIONS,
    advancedModelOptionsParams,
    modelFields,
    presetFaces,
    presetTextureSize,
    type ModelOptions
  } from '../jobs/model-settings';
  import type { Preset } from '../jobs/params';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';

  let {
    task,
    preset,
    options = $bindable()
  }: { task: string; preset: Preset; options: ModelOptions } = $props();
  const id = $props.id();
  const fields = $derived(modelFields(system.schema(task)));
  const digits = $derived(new Intl.NumberFormat(language.current));
  const heavyFaces = $derived(options.faces !== undefined && options.faces > 500000);
  const hasAdvanced = $derived(
    fields.textureSize ||
      fields.smoothing ||
      fields.sharpness ||
      fields.crispMetal ||
      fields.geometrySteps ||
      fields.geometryGuidance
  );
  const modified = $derived(Object.keys(advancedModelOptionsParams(options, fields)).length > 0);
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
</script>

<TaskModelSelect {task} />
<TaskModelSelect {task} field="cutout" />

{#if fields.faces || fields.normalMap || fields.straighten || fields.reproject || hasAdvanced}
  <div class="model-options">
    {#if fields.faces}
      <div class="grid2">
        <div class="field">
          <label class="label" for={`${id}-count`}>{t('facesTarget')}</label>
          <select id={`${id}-count`} bind:value={options.count}>
            <option value="preset">
              {t('usePreset', { count: digits.format(presetFaces(preset)) })}
            </option>
            <option value="custom">{t('facesCustom')}</option>
          </select>
        </div>
        {#if options.count === 'custom'}
          <div class="field">
            <label class="label" for={`${id}-faces`}>{t('metaFaces')}</label>
            <input
              id={`${id}-faces`}
              type="number"
              min={fields.faces.min}
              max={fields.faces.max}
              step="1"
              required
              bind:value={options.faces}
              aria-describedby={heavyFaces ? `${id}-heavy-faces` : undefined}
            />
            {#if heavyFaces}
              <p class="hint" id={`${id}-heavy-faces`}>{t('heavyFacesHint')}</p>
            {/if}
          </div>
        {/if}
      </div>
    {/if}
    {#if fields.normalMap}
      <label class="chain-toggle">
        <input type="checkbox" bind:checked={options.normalMap} aria-describedby={`${id}-normal`} />
        {t('normalMap')}
      </label>
      <p class="hint" id={`${id}-normal`}>{t('normalMapHint')}</p>
    {/if}
    {#if fields.straighten}
      <label class="chain-toggle">
        <input
          type="checkbox"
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
          bind:checked={options.reproject}
          aria-describedby={`${id}-reproject`}
        />
        {t('reproject')}
      </label>
      <p class="hint" id={`${id}-reproject`}>{t('reprojectHint')}</p>
    {/if}
    {#if hasAdvanced}
      <details class="fiche-card advanced">
        <summary class="rig-head">
          <b>{t('modelAdvanced')}</b>
          {#if modified}<span class="num">{t('modelAdvancedModified')}</span>{/if}
          <Icon name="chevron" />
        </summary>
        <div class="advanced-body">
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
              <label class="label" for={`${id}-smoothing`}>{t('modelSmoothing')}</label>
              <input
                id={`${id}-smoothing`}
                type="number"
                min={fields.smoothing.min}
                max={fields.smoothing.max}
                step="1"
                bind:value={() => smoothingInput, (value) => (options.smoothing = value)}
                aria-describedby={`${id}-smoothing-hint`}
              />
              <p class="hint" id={`${id}-smoothing-hint`}>{t('modelSmoothingHint')}</p>
            </div>
          {/if}
          {#if fields.sharpness}
            <div class="field">
              <div class="sharpness-label">
                <label class="label" for={`${id}-sharpness`}>{t('modelSharpness')}</label>
                <output class="num" for={`${id}-sharpness`}>
                  {digits.format(options.sharpness)}
                </output>
              </div>
              <input
                id={`${id}-sharpness`}
                type="range"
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

  .sharpness-label {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: var(--space-2);
  }

  input[type='range'] {
    width: 100%;
    margin: 0;
    accent-color: var(--accent);
  }
</style>
