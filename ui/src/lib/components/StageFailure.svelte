<script lang="ts">
  import type { Job } from '../api/types';
  import { asksForConsent } from '../jobs/consent';
  import { t } from '../state/language.svelte';
  import DownloadConsent from './DownloadConsent.svelte';

  let { job }: { job: Job } = $props();

  const summary = $derived(
    job.state === 'cancelled'
      ? t('cancelledText')
      : job.state === 'interrupted'
        ? t('interruptedText')
        : t('failedText')
  );
</script>

<!-- Not a failure the person has to read: a question they can answer. -->
{#if asksForConsent(job)}
  <DownloadConsent {job} />
{:else}
  <div class="failure">
    <p>{summary}</p>
    {#if job.error}
      <!-- The server's text is English; this failure has a message in every language. -->
      <p class="message">
        {job.error.code === 'worker_unavailable' ? t('workerUnavailableText') : job.error.message}
      </p>
    {:else if job.state !== 'cancelled'}
      <p class="hint">{t('noErrorDetails')}</p>
    {/if}
  </div>
{/if}

<style>
  .failure {
    display: flex;
    flex-direction: column;
    gap: var(--space-2);
  }

  .message {
    padding: var(--space-3);
    background: var(--surface-2);
    border-inline-start: 3px solid var(--danger);
    font-family: var(--font-num);
    font-size: 0.875rem;
    overflow-wrap: anywhere;
  }
</style>
