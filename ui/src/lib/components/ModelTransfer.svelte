<script lang="ts">
  import type { modelEntry } from '../models/workflows';
  import { language, t } from '../state/language.svelte';

  let {
    fetch,
    title
  }: { fetch: NonNullable<ReturnType<typeof modelEntry>['fetch']>; title: string } = $props();

  const percent = $derived(new Intl.NumberFormat(language.current, { style: 'percent' }));
</script>

{#if fetch.state === 'running'}
  <div class="progress-row">
    <progress
      class="inline-progress"
      max={1}
      value={fetch.progress.fraction}
      aria-label={t('modelDownloadProgress', { model: title })}
    ></progress>
    <span class="num">{percent.format(fetch.progress.fraction)}</span>
  </div>
{:else if fetch.state === 'failed'}
  <p class="error-text" role="alert">{fetch.error?.message ?? t('modelDownloadFailed')}</p>
{:else if fetch.state === 'cancelled'}
  <p class="hint" aria-live="polite">{t('modelDownloadCancelled')}</p>
{/if}

<style>
  .progress-row {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    color: var(--accent);
    font-size: 0.75rem;
  }
  progress {
    flex: 1;
    min-width: 0;
  }
  progress::-webkit-progress-value {
    background: repeating-linear-gradient(
      135deg,
      var(--accent) 0 5px,
      color-mix(in srgb, var(--accent) 65%, var(--surface)) 5px 8px
    );
  }
  progress::-moz-progress-bar {
    background: repeating-linear-gradient(
      135deg,
      var(--accent) 0 5px,
      color-mix(in srgb, var(--accent) 65%, var(--surface)) 5px 8px
    );
  }
</style>
