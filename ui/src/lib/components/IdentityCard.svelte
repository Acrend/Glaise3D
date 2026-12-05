<script lang="ts">
  import { formatDuration, formatMebibytes } from '../format';
  import { modelUsedBy } from '../jobs/inspect';
  import { lineLicence } from '../jobs/licence';
  import { IMPORT_TASK } from '../jobs/params';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import LicenceBadge from './LicenceBadge.svelte';

  const job = $derived(jobs.selected);
  const model = $derived(job ? modelUsedBy(job, system.workers) : undefined);
  // The result is as restricted as the strictest model of its line, not only its own.
  const licence = $derived(job ? lineLicence(job, jobs.list, system.workers) : null);
  const measure = $derived(job?.result?.measure);

  const units = $derived({ mebibyte: t('unitMebibyte'), gibibyte: t('unitGibibyte') });
</script>

{#if job}
  <section class="panel" aria-labelledby="identity-title">
    <h2 id="identity-title">{t('detailsTitle')}</h2>

    {#if model}
      <dl class="facts">
        <dt>{t('detailsModel')}</dt>
        <dd>
          {model.title}
          <span class="id">{model.id}</span>
        </dd>

        <dt>{t('detailsLicence')}</dt>
        <dd class="licence">
          <span>{model.licence.name}</span>
          <LicenceBadge use={model.licence.commercial_use} />
          {#if model.licence.url}
            <a href={model.licence.url} target="_blank" rel="noopener noreferrer">
              {t('licenceLink')}
            </a>
          {/if}
        </dd>
      </dl>
    {:else if job.task === IMPORT_TASK}
      <p class="hint">{t('modelImported')}</p>
    {:else}
      <p class="hint">{t('modelUnknown')}</p>
    {/if}

    {#if licence}
      <dl class="facts">
        <dt>{t('detailsUse')}</dt>
        <dd class="licence">
          <LicenceBadge use={licence.use} />
          <!-- Named only when it is not the model of this very job, which is shown above. -->
          {#if licence.from.id !== job.id}
            <span class="hint">{t('detailsUseFrom', { model: licence.model.title })}</span>
          {/if}
        </dd>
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
{/if}

<style>
  .facts {
    display: grid;
    grid-template-columns: max-content 1fr;
    gap: var(--space-2) var(--space-4);
    align-items: baseline;
  }

  dt {
    color: var(--text-muted);
  }

  dd {
    margin: 0;
    min-width: 0;
    overflow-wrap: anywhere;
  }

  .id {
    margin-left: var(--space-2);
    font-family: var(--font-mono);
    font-size: 0.8125rem;
    color: var(--text-muted);
  }

  .licence {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2) var(--space-3);
  }
</style>
