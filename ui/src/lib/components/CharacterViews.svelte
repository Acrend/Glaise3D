<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { viewOf } from '../jobs/derived-pictures';
  import { imageOf } from '../jobs/inspect';
  import { IMAGE_CHARACTER_TASK, IMAGE_VIEW_TASK } from '../jobs/params';
  import { VIEW_LABELS, stateLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';

  let { job }: { job: Job } = $props();
  const views = $derived(
    jobs.list
      .filter(
        (other) =>
          other.creation === job.creation &&
          (other.task === IMAGE_CHARACTER_TASK || other.task === IMAGE_VIEW_TASK)
      )
      .sort((a, b) => a.created_at - b.created_at || a.id.localeCompare(b.id))
  );
</script>

{#if views.length}
  <div class="character-views" role="group" aria-label={t('characterViews')}>
    {#each views as view (view.id)}
      {@const image = imageOf(view)}
      <button
        type="button"
        class:on={job.id === view.id}
        aria-pressed={job.id === view.id}
        onclick={() => jobs.select(view.id)}
      >
        {#if image}<img src={fileUrl(image.path)} alt="" loading="lazy" />{/if}
        <span>{t(VIEW_LABELS[viewOf(view)])}</span>
        {#if !image}<small>{stateLabel(view.state)}</small>{/if}
      </button>
    {/each}
  </div>
{/if}

<style>
  .character-views {
    display: flex;
    flex-direction: column;
    justify-content: center;
    flex-wrap: wrap;
    gap: var(--space-2);
  }
  button {
    display: grid;
    justify-items: center;
    gap: var(--space-1);
    padding: var(--space-1);
    min-width: 4.25rem;
    border: 1px solid var(--line);
    border-radius: var(--r-control);
    background: var(--surface);
  }
  button.on {
    border-color: var(--accent);
  }
  img {
    width: 2.4rem;
    height: 3.6rem;
    object-fit: contain;
  }
  span,
  small {
    font-size: 0.75rem;
  }
  @media (max-width: 980px) {
    .character-views {
      flex-direction: row;
    }
  }
</style>
