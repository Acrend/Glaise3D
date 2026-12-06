<script lang="ts">
  import type { MessageKey } from '../i18n';
  import { t } from '../state/language.svelte';
  import { view, type View } from '../state/view.svelte';
  import Icon from './Icon.svelte';

  let { showScene, showLibrary }: { showScene: () => void; showLibrary: () => void } = $props();

  const VIEWS = [
    { id: 'studio', label: 'navStudio', icon: 'model' },
    { id: 'library', label: 'navLibrary', icon: 'library' }
  ] as const satisfies readonly { id: View; label: MessageKey; icon: 'model' | 'library' }[];
  function open(event: MouseEvent, id: View) {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    if (id === 'studio') showScene();
    else showLibrary();
  }
</script>

<!-- Plain links: the address changes, so Back and a reload keep the screen. -->
<nav class="seg tiny screens" aria-label={t('navLabel')}>
  {#each VIEWS as { id, label, icon } (id)}
    <a
      href={view.href(id)}
      aria-label={t(label)}
      onclick={(event) => open(event, id)}
      aria-current={view.current === id ? 'page' : undefined}
    >
      <span class="screen-label">{t(label)}</span>
      <span class="screen-icon" aria-hidden="true"><Icon name={icon} /></span>
    </a>
  {/each}
</nav>

<style>
  .screen-icon {
    display: none;
  }
  @media (max-width: 460px) {
    .screen-label {
      display: none;
    }
    .screen-icon {
      display: flex;
    }
  }
</style>
