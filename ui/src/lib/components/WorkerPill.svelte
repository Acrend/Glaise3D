<script lang="ts">
  import type { Placement, WorkerInfo } from '../api/types';
  import type { MessageKey } from '../i18n';
  import { t } from '../state/language.svelte';

  const PLACEMENT_KEYS = {
    gpu: 'placementGpu',
    ram: 'placementRam',
    none: 'placementNone'
  } as const satisfies Record<Placement, MessageKey>;

  const STATE_KEYS = {
    unreachable: 'workerUnreachable',
    idle: 'workerIdle',
    working: 'workerWorking'
  } as const satisfies Record<string, MessageKey>;

  let { worker }: { worker: WorkerInfo } = $props();

  const state = $derived(
    !worker.reachable ? 'unreachable' : worker.status?.busy ? 'working' : 'idle'
  );
  // Where the model is only means something while the worker answers.
  const placement = $derived(
    worker.reachable && worker.status ? PLACEMENT_KEYS[worker.status.model.placement] : null
  );
</script>

<li class="pill {state}">
  <span class="marker" aria-hidden="true"></span>
  <span class="name">{worker.name}</span>
  <span>{t(STATE_KEYS[state])}</span>
  {#if placement}
    <span class="where">{t(placement)}</span>
  {/if}
</li>

<style>
  .pill {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    padding: 0.2rem var(--space-3);
    background: var(--surface-panel);
    border: 1px solid var(--border-strong);
    border-radius: 999px;
    font-size: 0.8125rem;
    /* A pill wraps as a whole, never inside its own text. */
    white-space: nowrap;
  }

  .name {
    font-weight: 700;
  }

  .where {
    color: var(--text-muted);
  }

  .where::before {
    content: '· ';
  }

  .marker {
    width: 0.6rem;
    height: 0.6rem;
    border: 2px solid var(--text-muted);
    border-radius: 50%;
  }

  .idle .marker {
    border-color: var(--ok);
    background: var(--ok);
  }

  .working .marker {
    border-color: var(--accent-strong);
    background: var(--accent-strong);
    animation: pulse 1.4s ease-in-out infinite;
  }

  .unreachable {
    border-style: dashed;
    color: var(--danger);
  }

  .unreachable .marker {
    border-color: var(--danger);
    border-radius: 0;
  }

  @keyframes pulse {
    50% {
      opacity: 0.35;
    }
  }
</style>
