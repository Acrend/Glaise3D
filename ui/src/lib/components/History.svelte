<script lang="ts">
  import { fileUrl } from '../api/client';
  import { formatRelativeTime } from '../format';
  import { imageOf } from '../jobs/inspect';
  import { jobSummary, taskLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import Icon from './Icon.svelte';
  import StateBadge from './StateBadge.svelte';

  let { hidden, showScene }: { hidden: boolean; showScene: () => void } = $props();

  let now = $state(Date.now());
  $effect(() => {
    if (hidden) return;
    now = Date.now();
    const timer = setInterval(() => (now = Date.now()), 30_000);
    return () => clearInterval(timer);
  });

  const covers = $derived(
    new Map(
      jobs.list.filter((job) => job.id === job.creation).map((job) => [job.creation, imageOf(job)])
    )
  );
</script>

<section class="library-content" aria-label={t('historyTitle')} {hidden}>
  {#if jobs.list.length === 0}
    <p class="lib-empty">{t('historyEmpty')}</p>
  {:else}
    <ul class="lib-list" role="list">
      {#each jobs.list as job (job.id)}
        {@const cover = covers.get(job.creation)}
        <li>
          <button
            type="button"
            class="lib-item"
            class:on={job.id === jobs.selectedId}
            aria-current={job.id === jobs.selectedId ? 'true' : undefined}
            onclick={() => {
              jobs.select(job.id);
              showScene();
            }}
          >
            <span class="lib-thumb">
              {#if cover}<img src={fileUrl(cover.path)} alt="" loading="lazy" decoding="async" />
              {:else}<Icon name="image" />{/if}
            </span>
            <span class="lib-meta">
              <span class="lib-title">{taskLabel(job.task)}</span>
              <span class="history-summary">{jobSummary(job, jobs.list)}</span>
              <StateBadge state={job.state} />
              <time class="lib-time" datetime={new Date(job.created_at).toISOString()}>
                {formatRelativeTime(job.created_at, now, language.current)}
              </time>
            </span>
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</section>
