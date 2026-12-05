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
      <p class="message">{job.error.message}</p>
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
    background: var(--surface-input);
    border-left: 3px solid var(--danger);
    font-family: var(--font-mono);
    font-size: 0.875rem;
    overflow-wrap: anywhere;
  }
</style>
