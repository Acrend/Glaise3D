<script lang="ts">
  import type { JobState } from '../api/types';
  import { stateLabel } from '../labels';

  let { state }: { state: JobState } = $props();
</script>

<!-- The marker's shape changes with the state as well as its colour, and the word is always there. -->
<span class="badge {state}">
  <span class="marker" aria-hidden="true"></span>
  {stateLabel(state)}
</span>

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

  .queued {
    color: var(--text-muted);
  }

  .running {
    color: var(--accent-strong);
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
    color: var(--text-muted);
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
