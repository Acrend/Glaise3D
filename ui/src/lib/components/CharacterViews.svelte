<script lang="ts">
  import { tick } from 'svelte';
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { viewOf } from '../jobs/derived-pictures';
  import { imageOf } from '../jobs/inspect';
  import { IMAGE_CHARACTER_TASK, IMAGE_VIEW_TASK } from '../jobs/params';
  import { VIEW_LABELS, stateLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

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
  async function open(id: string, button: HTMLButtonElement) {
    const stage = button.closest('.stage');
    const focused = document.activeElement === button;
    jobs.select(id);
    if (!focused) return;
    await tick();
    const selected = stage?.querySelector<HTMLButtonElement>(
      '.character-views button[aria-pressed="true"]'
    );
    (selected ?? stage?.querySelector<HTMLButtonElement>('#stage-tabs button.on'))?.focus({
      preventScroll: true
    });
  }
</script>

{#if views.length}
  <div class="character-views" role="group" aria-label={t('characterViews')}>
    {#each views as view (view.id)}
      {@const image = imageOf(view)}
      <button
        type="button"
        class:on={job.id === view.id}
        aria-pressed={job.id === view.id}
        onclick={(event) => void open(view.id, event.currentTarget)}
      >
        <span class="view-thumb">
          {#if image}<img src={fileUrl(image.path)} alt="" loading="lazy" />
          {:else}<Icon name={view.state === 'failed' ? 'warning' : 'image'} />{/if}
        </span>
        <span class="view-name">{t(VIEW_LABELS[viewOf(view)])}</span>
        {#if !image}<small class="visually-hidden">{stateLabel(view.state)}</small>{/if}
      </button>
    {/each}
  </div>
{/if}

<style>
  .character-views {
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: var(--space-1);
    min-width: 0;
  }
  button {
    display: grid;
    justify-items: center;
    gap: 2px;
    min-width: 0;
    padding: var(--space-1);
    border: 1px solid var(--line);
    border-radius: var(--r-control);
    background: var(--surface);
    color: var(--muted);
    transition:
      border-color 0.15s,
      background 0.15s;
  }
  button:hover {
    border-color: var(--line-strong);
    color: var(--text);
  }
  button.on {
    border-color: var(--c-image);
    background: color-mix(in srgb, var(--c-image) 12%, var(--surface));
    color: var(--text);
  }
  .view-thumb {
    display: grid;
    place-items: center;
    width: 100%;
    height: clamp(2.1rem, 7dvh, 3.75rem);
    border-radius: calc(6px * var(--r));
    overflow: hidden;
    background: var(--surface-2);
    color: var(--c-image);
  }
  img {
    width: 100%;
    height: 100%;
    min-height: 0;
    object-fit: contain;
  }
  .view-name {
    font-size: 0.6875rem;
    line-height: 1.2;
    text-align: center;
  }
  @media (min-width: 981px) {
    button {
      width: 4.5rem;
    }
  }
  @media (max-width: 980px) {
    .character-views {
      flex-direction: row;
      flex-wrap: wrap;
    }
    button {
      flex: 0 1 4.3rem;
    }
  }
</style>
