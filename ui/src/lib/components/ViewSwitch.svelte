<script lang="ts">
  import { t } from '../state/language.svelte';
  import { view, type View } from '../state/view.svelte';

  let { showScene, showLibrary }: { showScene: () => void; showLibrary: () => void } = $props();

  const VIEWS = [
    { id: 'studio', label: 'navStudio' },
    { id: 'library', label: 'navLibrary' }
  ] as const satisfies readonly { id: View; label: string }[];
  function open(event: MouseEvent, id: View) {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    if (id === 'studio') showScene();
    else showLibrary();
  }
</script>

<!-- Plain links: the address changes, so Back and a reload keep the screen. -->
<nav class="seg tiny screens" aria-label={t('navLabel')}>
  {#each VIEWS as { id, label } (id)}
    <a
      href={view.href(id)}
      onclick={(event) => open(event, id)}
      aria-current={view.current === id ? 'page' : undefined}
    >
      {t(label)}
    </a>
  {/each}
</nav>
