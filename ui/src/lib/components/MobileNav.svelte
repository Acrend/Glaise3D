<script lang="ts">
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  let {
    current,
    select
  }: {
    current: 'create' | 'stage' | 'library';
    select: (tab: 'create' | 'stage' | 'library') => void;
  } = $props();
  const tabs = [
    ['create', 'edit', 'edit'],
    ['stage', 'scene', 'model'],
    ['library', 'navLibrary', 'library']
  ] as const;
</script>

<nav class="mnav" aria-label={t('mobileNav')}>
  {#each tabs as [id, label, icon] (id)}
    <button
      class:on={current === id}
      type="button"
      aria-current={current === id ? 'true' : undefined}
      onclick={() => select(id)}
    >
      <Icon name={icon} />{t(label)}
    </button>
  {/each}
</nav>
