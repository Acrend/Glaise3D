<script lang="ts">
  import { modelFields, presetFaces, type ModelOptions } from '../jobs/model-settings';
  import type { Preset } from '../jobs/params';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';

  let {
    task,
    preset,
    options = $bindable()
  }: { task: string; preset: Preset; options: ModelOptions } = $props();
  const id = $props.id();
  const fields = $derived(modelFields(system.schema(task)));
  const digits = $derived(new Intl.NumberFormat(language.current));
</script>

{#if fields.faces || fields.normalMap || fields.straighten || fields.reproject}
  <div class="model-options">
    {#if fields.faces}
      <div class="grid2">
        <div class="field">
          <label class="label" for={`${id}-count`}>{t('facesTarget')}</label>
          <select id={`${id}-count`} bind:value={options.count}>
            <option value="preset">
              {t('facesPreset', { count: digits.format(presetFaces(preset)) })}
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
            />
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
  </div>
{/if}

<style>
  .model-options {
    display: grid;
    gap: var(--space-2);
  }
</style>
