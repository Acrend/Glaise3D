<script lang="ts">
  import { system } from '../state/system.svelte';
  import { t } from '../state/language.svelte';
  import DemoBadge from './DemoBadge.svelte';
  import LanguageSwitch from './LanguageSwitch.svelte';
  import ViewSwitch from './ViewSwitch.svelte';
  import WorkerPill from './WorkerPill.svelte';
</script>

<header class="header">
  <div class="brand">
    <img src="/logo.svg" alt="" width="28" height="28" />
    <span class="name">{t('brandName')}</span>
    {#if system.mode === 'demo'}
      <DemoBadge />
    {/if}
  </div>

  <ViewSwitch />

  <ul class="workers" aria-label={t('workersLabel')}>
    {#each system.workers as worker (worker.name)}
      <WorkerPill {worker} />
    {/each}
  </ul>

  <div class="end">
    <LanguageSwitch />
    {#if system.version}
      <span class="version">{t('versionLabel', { version: system.version })}</span>
    {/if}
  </div>
</header>

<style>
  .header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-3) var(--space-5);
    min-width: 0;
    padding: var(--space-3) var(--space-4);
    background: var(--surface-panel);
    border-bottom: 2px solid var(--accent);
  }

  .brand {
    display: flex;
    align-items: center;
    gap: var(--space-3);
  }

  .name {
    font-size: 1.125rem;
    font-weight: 700;
  }

  .workers {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
    flex: 1;
  }

  .end {
    display: flex;
    align-items: center;
    gap: var(--space-4);
    margin-left: auto;
  }

  .version {
    font-family: var(--font-mono);
    font-size: 0.8125rem;
    color: var(--text-muted);
    white-space: nowrap;
  }

  /* On a phone the header is three rows: logo and language switch, the screens, then the
     worker pills. `.end` dissolves so its children can be placed as items of the header itself. */
  @media (max-width: 40rem) {
    .brand {
      order: 1;
    }

    .end {
      display: contents;
    }

    .end > :global(.switch) {
      order: 2;
      margin-left: auto;
    }

    .header > :global(.views) {
      order: 3;
      flex-basis: 100%;
    }

    .workers {
      order: 4;
      flex-basis: 100%;
    }

    .version {
      order: 5;
    }
  }

  /* No room left for the version beside the pills: it stays visible on the desktop header. */
  @media (max-width: 30rem) {
    .version {
      display: none;
    }
  }
</style>
