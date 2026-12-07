<script lang="ts">
  import type { Job } from '../api/types';
  import { asksForConsent } from '../jobs/consent';
  import { stateLabel } from '../labels';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  let { job }: { job: Job } = $props();

  // A clip refused only because its model is not downloaded yet waits for the user's go: it is
  // not a failure, and must not look like one.
  const waiting = $derived(asksForConsent(job));
</script>

<!-- The marker's shape changes with the state as well as its colour, and the word is always there. -->
{#if waiting}
  <span class="badge waiting">
    <Icon name="download" />
    {t('stateWaitingForModel')}
  </span>
{:else}
  <span class="badge {job.state}">
    <span class="marker" aria-hidden="true"></span>
    {stateLabel(job.state)}
  </span>
{/if}

<style>
  .badge {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    font-size: 0.8125rem;
    font-weight: 600;
  }

  .marker {
    width: 0.6rem;
    height: 0.6rem;
    border: 2px solid currentColor;
    border-radius: 50%;
  }

  .waiting {
    color: var(--warn);
  }

  .waiting :global(svg) {
    width: 0.8rem;
    height: 0.8rem;
  }

  .queued {
    color: var(--muted);
  }

  .running {
    color: var(--accent);
  }

  .running .marker {
    background: currentColor;
    animation: pulse 1.4s ease-in-out infinite;
  }

  .succeeded {
    color: var(--ok);
  }

  .succeeded .marker {
    background: currentColor;
  }

  .failed,
  .interrupted {
    color: var(--danger);
  }

  .failed .marker {
    border-radius: 0;
    background: currentColor;
  }

  .interrupted .marker {
    border-radius: 0;
  }

  .cancelled {
    color: var(--muted);
  }

  .cancelled .marker {
    border-radius: 0;
    border-style: dashed;
  }

  @keyframes pulse {
    50% {
      opacity: 0.35;
    }
  }
</style>
