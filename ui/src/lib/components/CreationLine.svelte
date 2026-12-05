<script lang="ts">
  import { taskLabel, variantLabel } from '../labels';
  import { lineOf } from '../library/creations';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import DeleteJob from './DeleteJob.svelte';
  import StateBadge from './StateBadge.svelte';

  const job = $derived(jobs.selected);
  const entries = $derived(job ? lineOf(jobs.list, job.creation) : []);
</script>

<!-- The picture the selected job belongs to and everything made from it: the way from a
     model back to its picture, and across to its other versions. -->
{#if job}
  <section class="panel" aria-labelledby="line-title">
    <h2 id="line-title">{t('lineTitle')}</h2>

    <ul class="line">
      {#each entries as entry (entry.job.id)}
        {@const variant = variantLabel(entry.job)}
        <li style:margin-left="calc({entry.depth} * var(--space-4))">
          <button
            type="button"
            class="entry"
            aria-current={entry.job.id === job.id ? 'true' : undefined}
            onclick={() => jobs.select(entry.job.id)}
          >
            <span class="what">
              <span class="task">{taskLabel(entry.job.task)}</span>
              {#if variant}
                <span class="variant">{variant}</span>
              {/if}
            </span>
            <StateBadge state={entry.job.state} />
          </button>
        </li>
      {/each}
    </ul>

    <!-- A new job gets a fresh question: a deletion half asked must not follow the selection. -->
    {#key job.id}
      <DeleteJob {job} />
    {/key}
  </section>
{/if}

<style>
  .line {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
  }

  .entry {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-1) var(--space-3);
    width: 100%;
    padding: var(--space-2) var(--space-3);
    background: var(--surface-raised);
    border: 1px solid var(--border);
    border-radius: var(--radius-small);
    text-align: left;
    cursor: pointer;
  }

  .entry:hover {
    border-color: var(--text-muted);
  }

  /* Same mark as the selected job of the history. */
  .entry[aria-current='true'] {
    border-color: var(--accent);
    box-shadow: inset 4px 0 0 var(--accent);
  }

  .what {
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  .task {
    font-weight: 600;
  }

  .variant {
    font-size: 0.8125rem;
    color: var(--text-muted);
  }
</style>
