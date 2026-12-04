<script lang="ts">
  import { formatRelativeTime } from '../format';
  import { jobSummary, taskLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import StateBadge from './StateBadge.svelte';

  // Relative times age while nobody touches the page: refresh them every 30 seconds.
  let now = $state(Date.now());
  $effect(() => {
    const timer = setInterval(() => (now = Date.now()), 30_000);
    return () => clearInterval(timer);
  });
</script>

<section class="panel" aria-labelledby="history-title">
  <h2 id="history-title">{t('historyTitle')}</h2>

  {#if jobs.list.length === 0}
    <p class="hint">{t('historyEmpty')}</p>
  {:else}
    <ul class="jobs">
      {#each jobs.list as job (job.id)}
        <li>
          <button
            type="button"
            class="job"
            aria-current={job.id === jobs.selectedId ? 'true' : undefined}
            onclick={() => jobs.select(job.id)}
          >
            <span class="top">
              <StateBadge state={job.state} />
              <time datetime={new Date(job.created_at).toISOString()}>
                {formatRelativeTime(job.created_at, now, language.current)}
              </time>
            </span>
            <span class="task">{taskLabel(job.task)}</span>
            <span class="excerpt">{jobSummary(job, jobs.list)}</span>
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</section>

<style>
  .jobs {
    display: flex;
    flex-direction: column;
    gap: var(--space-2);
  }

  .job {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    width: 100%;
    padding: var(--space-3);
    background: var(--surface-raised);
    border: 1px solid var(--border);
    border-radius: var(--radius-small);
    text-align: left;
    cursor: pointer;
  }

  .job:hover {
    border-color: var(--text-muted);
  }

  /* The selected job: a thicker accent border and a bar, visible without colour perception too. */
  .job[aria-current='true'] {
    border-color: var(--accent);
    box-shadow: inset 4px 0 0 var(--accent);
  }

  .top {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: var(--space-2);
  }

  time {
    font-size: 0.8125rem;
    color: var(--text-muted);
  }

  .task {
    font-weight: 600;
  }

  .excerpt {
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    overflow-wrap: anywhere;
    color: var(--text-muted);
    font-size: 0.875rem;
  }
</style>
