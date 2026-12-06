<script lang="ts">
  import { tick } from 'svelte';
  import { api, fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { derivedCreations } from '../jobs/derived-pictures';
  import { imageOf } from '../jobs/inspect';
  import { jobSummary } from '../labels';
  import { jobToOpen, originOf } from '../library/creations';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  let { job, showDerived = true }: { job: Job; showDerived?: boolean } = $props();
  let sourceStatus = $state<'loading' | 'deleted' | 'failed'>('loading');
  let derivedError = $state(false);
  const origin = $derived(jobs.list.find((item) => item.id === job.creation));
  const sourceId = $derived(job.source ?? origin?.source);
  const source = $derived(jobs.list.find((other) => other.id === sourceId));
  const children = $derived(
    derivedCreations(jobs.list, job.id).sort(
      (a, b) =>
        (originOf(b)?.created_at ?? 0) - (originOf(a)?.created_at ?? 0) || b.id.localeCompare(a.id)
    )
  );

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
  async function open(id: string, button: HTMLButtonElement) {
    const stage = button.closest('.stage');
    const focused = document.activeElement === button;
    jobs.select(id);
    if (!focused) return;
    await tick();
    if (!button.isConnected)
      stage
        ?.querySelector<HTMLButtonElement>('#stage-tabs button.on')
        ?.focus({ preventScroll: true });
  }
</script>

{#if sourceId}
  <div class="lineage" data-testid="picture-source">
    {#if source}
      {@const title = jobSummary(source, jobs.list)}
      {@const picture = imageOf(source)}
      <span class="label">{t('drawnFrom')}</span>
      <button
        class="lineage-link"
        type="button"
        {title}
        aria-label={title}
        onclick={(event) => void open(source.id, event.currentTarget)}
      >
        <span class="lineage-thumb">
          {#if picture}<img src={fileUrl(picture.path)} alt="" loading="lazy" decoding="async" />
          {:else}<Icon name="image" />{/if}
        </span>
        <span class="lineage-title">{title}</span>
        <Icon name="arrow" />
      </button>
    {:else}
      <p class="hint lineage-placeholder" role="status">
        {t(
          sourceStatus === 'loading'
            ? 'sourceLoading'
            : sourceStatus === 'deleted'
              ? 'drawnFromDeleted'
              : 'sourceLoadError'
        )}
      </p>
    {/if}
  </div>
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
          {@const title = jobSummary(first, jobs.list)}
          <button
            class="lineage-link"
            type="button"
            aria-label={title}
            {title}
            onclick={(event) => void open(target.id, event.currentTarget)}
          >
            <span class="lineage-thumb">
              {#if picture}<img
                  src={fileUrl(picture.path)}
                  alt=""
                  loading="lazy"
                  decoding="async"
                />
              {:else}<Icon name="image" />{/if}
            </span>
            <span class="lineage-title">{title}</span>
          </button>
        {/if}
      {/each}
    </div>
  </section>
{/if}

<style>
  .lineage {
    flex: none;
    display: grid;
    gap: var(--space-1);
    padding: var(--space-1) var(--space-2);
  }
  .lineage-placeholder {
    display: flex;
    align-items: center;
    min-height: calc(3rem + var(--space-3));
  }
  .related {
    display: grid;
    gap: var(--space-1);
    max-height: 11.5rem;
    overflow: auto;
    padding: 2px;
  }
  .lineage-link {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    min-width: 0;
    width: 100%;
    padding: var(--space-1);
    color: var(--text);
    text-align: start;
    border: 1px solid var(--line);
    border-radius: var(--r-control);
    background: var(--surface-2);
    transition:
      background 0.15s,
      border-color 0.15s;
  }
  .lineage-link:hover {
    background: color-mix(in srgb, var(--c-image) 9%, var(--surface));
    border-color: var(--c-image);
  }
  .lineage-link:focus-visible {
    outline-offset: -2px;
  }
  .lineage-thumb {
    display: grid;
    flex: none;
    place-items: center;
    width: 2.25rem;
    aspect-ratio: 1;
    color: var(--c-image);
    border-radius: calc(6px * var(--r));
    overflow: hidden;
    background: var(--surface-3);
  }
  .lineage-thumb img {
    width: 100%;
    height: 100%;
    min-height: 0;
    object-fit: cover;
  }
  .lineage-title {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 0.8125rem;
    font-weight: 600;
  }
  .lineage-link > :global(svg) {
    width: 14px;
    height: 14px;
    color: var(--c-image);
  }
</style>
