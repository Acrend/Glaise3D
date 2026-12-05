<script lang="ts">
  import { t } from '../state/language.svelte';
  import { view, type View } from '../state/view.svelte';

  const VIEWS = [
    { id: 'studio', label: 'navStudio' },
    { id: 'library', label: 'navLibrary' }
  ] as const satisfies readonly { id: View; label: string }[];
</script>

<!-- Plain links: the address changes, so Back and a reload keep the screen. -->
<nav class="views" aria-label={t('navLabel')}>
  {#each VIEWS as { id, label } (id)}
    <a href={view.href(id)} aria-current={view.current === id ? 'page' : undefined}>{t(label)}</a>
  {/each}
</nav>

<style>
  .views {
    display: flex;
    gap: var(--space-1);
    padding: var(--space-1);
    background: var(--surface-input);
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

  a {
    flex: 1;
    padding: var(--space-1) var(--space-3);
    text-align: center;
    border-radius: var(--radius-small);
    color: var(--text-muted);
    font-weight: 600;
    text-decoration: none;
  }

  a:hover {
    color: var(--text);
  }

  /* The current screen: a filled tab, and bold enough to tell without colour. */
  a[aria-current='page'] {
    background: var(--surface-raised);
    color: var(--text);
    box-shadow: inset 0 -2px 0 var(--accent);
  }
</style>
