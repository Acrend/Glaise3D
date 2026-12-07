<script lang="ts">
  import { formatDuration, formatMebibytes } from '../format';
  import type { MessageKey } from '../i18n';
  import { factText, shapeCleaningFacts, shapeSettingFacts } from '../jobs/facts';
  import { jobModelId, modelUsedBy } from '../jobs/inspect';
  import { IMPORT_TASK } from '../jobs/params';
  import type { Job } from '../api/types';
  import Icon from './Icon.svelte';
  import { language, t } from '../state/language.svelte';
  import { sources } from '../state/sources.svelte';
  import { system } from '../state/system.svelte';
  import LicenceBadge from './LicenceBadge.svelte';

  const SETTING_LABELS = {
    texture_size: 'metaTextureSize',
    smoothing: 'modelSmoothing',
    sharpness: 'modelSharpness',
    crisp_metal: 'modelCrispMetal',
    remove_hidden_walls: 'modelHiddenWallsKept',
    loose_pieces: 'modelLoosePieces',
    close_openings: 'modelOpeningsClosed',
    hidden_face_count: 'metaHiddenFaces',
    open_edge_count: 'metaOpenEdges'
  } satisfies Record<string, MessageKey>;

  let { job }: { job: Job } = $props();
  const model = $derived(job ? modelUsedBy(job, system.workers) : undefined);
  // The result is as restricted as the strictest model it was made from, not only its own.
  const use = $derived(job ? sources.useOf(job) : null);
  const licence = $derived(use?.licence ?? null);
  const measure = $derived(job?.result?.measure);
  const shapeFacts = $derived(
    job
      ? [
          ...shapeSettingFacts(job.task, job.result?.metadata, job.params),
          ...shapeCleaningFacts(job.task, job.result?.metadata)
        ]
      : []
  );

  const units = $derived({ mebibyte: t('unitMebibyte'), gibibyte: t('unitGibibyte') });
</script>

{#if job}
  <details class="rig-card fiche-card" open>
    <summary class="rig-head" id="identity-title">
      <b>{t('detailsTitle')}</b><Icon name="chevron" />
    </summary>
    <section class="fiche-body" aria-labelledby="identity-title">
      {#if job.task.startsWith('assembly.')}
        <p class="hint">{t('modelFreeAssembly')}</p>
      {:else if model}
        <dl class="facts">
          <dt>{t('detailsModel')}</dt>
          <dd>
            {model.title}
            <span class="id">{model.id}</span>
          </dd>

          <dt>{t('detailsLicence')}</dt>
          <dd class="licence">
            <span class="licence-name">{model.licence.name}</span>
            <LicenceBadge use={model.licence.commercial_use} compact />
            {#if model.licence.url}
              <a href={model.licence.url} target="_blank" rel="noopener noreferrer">
                {t('licenceLink')}
              </a>
            {/if}
          </dd>
        </dl>
      {:else if jobModelId(job)}
        <dl class="facts">
          <dt>{t('detailsModel')}</dt>
          <dd class="id">{jobModelId(job)}</dd>
        </dl>
      {:else if job.task === IMPORT_TASK}
        <p class="hint">{t('modelImported')}</p>
      {:else}
        <p class="hint">{t('modelUnknown')}</p>
      {/if}

      {#if licence || use?.unsure}
        <dl class="facts">
          <dt>{t('detailsUse')}</dt>
          <dd class="licence">
            {#if licence}
              <LicenceBadge use={licence.use} compact />
              <!-- Named only when it is not the model of this very job, which is shown above. -->
              {#if licence.from.id !== job.id}
                <span class="hint">{t('detailsUseFrom', { model: licence.model.title })}</span>
              {/if}
            {:else}
              <!-- Not "allowed": the model that is missing may be the one that restricts. -->
              <LicenceBadge use="conditional" label={t('commercialUnknown')} compact />
            {/if}
            {#if use?.unsure}
              <span class="hint">{t('detailsUseUnsure')}</span>
            {/if}
          </dd>
        </dl>
      {/if}

      {#if shapeFacts.length}
        <dl class="facts">
          {#each shapeFacts as [key, value] (key)}
            <dt>{t(SETTING_LABELS[key])}</dt>
            <dd>
              {typeof value === 'boolean'
                ? t(value ? 'yes' : 'no')
                : factText(key, value, language.current)}
            </dd>
          {/each}
        </dl>
      {/if}

      {#if measure}
        <h3>{t('detailsMeasure')}</h3>
        <dl class="facts">
          <dt>{t('measureDuration')}</dt>
          <dd>{formatDuration(measure.duration_ms, language.current)}</dd>
          <dt>{t('measureVram')}</dt>
          <!-- A worker that cannot tell reports 0 (the judge's model lives in another process):
             "0 MiB" would read as a measure. -->
          <dd>
            {measure.vram_peak_mb > 0
              ? formatMebibytes(measure.vram_peak_mb, language.current, units)
              : t('measureUnknown')}
          </dd>
          <dt>{t('measureRam')}</dt>
          <dd>{formatMebibytes(measure.ram_peak_mb, language.current, units)}</dd>
        </dl>
      {/if}
    </section>
  </details>
{/if}

<style>
  .facts {
    display: grid;
    grid-template-columns: fit-content(44%) minmax(0, 1fr);
    gap: var(--space-1) var(--space-3);
    align-items: baseline;
  }

  dt {
    color: var(--muted);
  }

  dd {
    margin: 0;
    min-width: 0;
    overflow-wrap: anywhere;
  }

  .id {
    display: block;
    font-family: var(--font-num);
    font-size: 0.8125rem;
    color: var(--muted);
  }

  .licence {
    display: flex;
    grid-column: 1 / -1;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-1) var(--space-2);
    padding-bottom: var(--space-1);
  }
  .licence-name {
    flex-basis: 100%;
  }
</style>
