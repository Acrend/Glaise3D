<script lang="ts">
  import { api, fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { derivedCreations } from '../jobs/derived-pictures';
  import { imageOf } from '../jobs/inspect';
  import { jobSummary } from '../labels';
  import { jobToOpen, originOf } from '../library/creations';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';

  let { job, showDerived = true }: { job: Job; showDerived?: boolean } = $props();
  let sourceStatus = $state<'loading' | 'deleted' | 'failed'>('loading');
  let derivedError = $state(false);
  const origin = $derived(jobs.list.find((item) => item.id === job.creation));
  const sourceId = $derived(job.source ?? origin?.source);
  const source = $derived(jobs.list.find((other) => other.id === sourceId));
  const children = $derived(derivedCreations(jobs.list, job.id));

  $effect(() => {
    const id = sourceId;
    if (!id || source) return;
    let current = true;
    sourceStatus = 'loading';
    void api
      .job(id, t('sourceLoadError'))
      .then((found) => {
        if (!current) return;
        if (found) jobs.show([found], undefined);
        else sourceStatus = 'deleted';
      })
      .catch(() => {
        if (current) sourceStatus = 'failed';
      });
    return () => {
      current = false;
    };
  });

  $effect(() => {
    const id = job.id;
    let current = true;
    derivedError = false;
    void api
      .derived(id, t('errorLoad'))
      .then((creations) => {
        if (current)
          jobs.show(
            creations.flatMap((creation) => creation.jobs),
            undefined
          );
      })
      .catch(() => {
        if (current) derivedError = true;
      });
    return () => {
      current = false;
    };
  });
</script>

{#if source}
  <p class="hint lineage" data-testid="picture-source">
    {t('drawnFrom')}
    <button class="btn tiny ghost" type="button" onclick={() => jobs.select(source.id)}>
      {jobSummary(source, jobs.list)}
    </button>
  </p>
{:else if sourceId && sourceStatus !== 'loading'}
  <p class="hint lineage" data-testid="picture-source">
    {t(sourceStatus === 'deleted' ? 'drawnFromDeleted' : 'sourceLoadError')}
  </p>
{/if}
{#if showDerived && (children.length || derivedError)}
  <section class="rig-card" aria-label={t('drawnFromThis')}>
    <h3>{t('drawnFromThis')}</h3>
    {#if derivedError}<p class="error-text" role="status">{t('errorLoad')}</p>{/if}
    <div class="related">
      {#each children as creation (creation.id)}
        {@const first = originOf(creation)}
        {@const picture = first && imageOf(first)}
        {@const target = jobToOpen(creation)}
        {#if first && target}
          <button class="related-picture" type="button" onclick={() => jobs.select(target.id)}>
            {#if picture}<img src={fileUrl(picture.path)} alt="" loading="lazy" />{/if}
            <span>{jobSummary(first, jobs.list)}</span>
          </button>
        {/if}
      {/each}
    </div>
  </section>
{/if}

<style>
  .lineage {
    padding: var(--space-2) var(--space-3);
  }
  .related {
    display: flex;
    gap: var(--space-2);
    overflow-x: auto;
    padding: 2px;
  }
  .related-picture {
    flex: 0 0 6rem;
    display: grid;
    align-content: start;
    gap: var(--space-1);
    text-align: start;
    min-width: 0;
  }
  .related-picture img {
    width: 100%;
    aspect-ratio: 1;
    object-fit: cover;
    border-radius: var(--r-control);
  }
  .related-picture span {
    overflow-wrap: anywhere;
    font-size: 0.75rem;
  }
</style>
