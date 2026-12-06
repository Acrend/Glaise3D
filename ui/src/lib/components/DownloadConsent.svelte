<script lang="ts">
  // Shown instead of a plain failure when an animation could not start because its model is not
  // on the machine. Downloading is the user's choice and nothing of that choice is remembered:
  // the button sends the same job again with `download`, and the files on disk are the answer.
  import type { Job } from '../api/types';
  import { paramsWithDownload, refusedClipsOf } from '../jobs/consent';
  import { modelOfTask, modelUsedBy } from '../jobs/inspect';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import LicenceBadge from './LicenceBadge.svelte';

  let { job }: { job: Job } = $props();

  let sending = $state(false);

  const model = $derived(modelUsedBy(job, system.workers) ?? modelOfTask(job.task, system.workers));

  const overBudget = $derived(system.overBudget(job.task, [], job.params));
  const refused = $derived(refusedClipsOf(job, jobs.list));

  async function download() {
    if (overBudget || sending || !refused.length) return;
    sending = true;
    try {
      await jobs.createMany(
        job.task,
        refused.map((clip) => {
          const used = modelUsedBy(clip, system.workers);
          return { ...(used && { model: used.id }), ...paramsWithDownload(clip) };
        }),
        t('errorCreate')
      );
    } finally {
      sending = false;
    }
  }
</script>

<div class="rig-card" role="group" aria-labelledby="consent-title">
  <h3 id="consent-title">{t('consentTitle')}</h3>
  <p>{t('consentText')}</p>
  {#if model}
    <dl class="facts">
      <dt>{t('detailsModel')}</dt>
      <dd>{model.title}</dd>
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
  {/if}
  {#if refused.length}
    <button class="btn primary" type="button" onclick={download} disabled={overBudget || sending}>
      {t(overBudget ? 'modelDoesNotFit' : 'consentAsk')}
    </button>
    {#if refused.length > 1}
      <p class="hint">{t('consentRetryMany', { count: refused.length })}</p>
    {/if}
  {:else}
    <p class="hint">{t('consentAlreadyRetried')}</p>
  {/if}
  <button
    class="btn ghost"
    type="button"
    aria-haspopup="dialog"
    aria-controls="models-dialog"
    onclick={() => system.openPanel('models')}
  >
    {t('modelsOpen')}
  </button>
</div>

<style>
  .facts {
    display: grid;
    grid-template-columns: max-content 1fr;
    gap: var(--space-1) var(--space-4);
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

  .licence {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2) var(--space-3);
  }
</style>
