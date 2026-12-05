<script lang="ts">
  import CreatePanel from '../lib/components/CreatePanel.svelte';
  import CreationLine from '../lib/components/CreationLine.svelte';
  import Header from '../lib/components/Header.svelte';
  import History from '../lib/components/History.svelte';
  import IdentityCard from '../lib/components/IdentityCard.svelte';
  import Library from '../lib/components/Library.svelte';
  import Stage from '../lib/components/Stage.svelte';
  import { jobs } from '../lib/state/jobs.svelte';
  import { t } from '../lib/state/language.svelte';
  import { system } from '../lib/state/system.svelte';
  import { view } from '../lib/state/view.svelte';
</script>

<Header />

{#if !system.connected}
  <p class="notice" role="status">{t('connectionLost')}</p>
{/if}
{#if jobs.failure}
  <p class="notice alert" role="alert">{jobs.failure}</p>
{/if}

{#if view.current === 'library'}
  <main class="library"><Library /></main>
{:else}
  <!-- Source order is the phone order: create, result, history. Desktop puts them in three columns. -->
  <main class="studio">
    <div class="column"><CreatePanel /></div>
    <div class="column"><Stage /><CreationLine /><IdentityCard /></div>
    <div class="column"><History /></div>
  </main>
{/if}

<style>
  .notice {
    margin: 0;
    padding: var(--space-2) var(--space-4);
    background: var(--surface-raised);
    border-bottom: 1px solid var(--border-strong);
    font-size: 0.875rem;
  }

  .alert {
    color: var(--danger);
  }

  .studio {
    display: grid;
    grid-template-columns: minmax(16rem, 20rem) minmax(0, 1fr) minmax(16rem, 20rem);
    align-items: start;
    gap: var(--space-4);
    padding: var(--space-4);
  }

  .library {
    padding: var(--space-4);
  }

  .column {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
    min-width: 0;
  }

  @media (max-width: 62rem) {
    .studio {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
