<script lang="ts">
  import '../lib/styles/tokens.css';
  import '../lib/styles/base.css';
  import type { Snippet } from 'svelte';
  import { onMount } from 'svelte';
  import { language, t } from '../lib/state/language.svelte';
  import { startLive } from '../lib/state/live';

  let { children }: { children: Snippet } = $props();

  // Screen readers and the browser's hyphenation and spell checking need the real language.
  $effect(() => {
    document.documentElement.lang = language.current;
  });

  onMount(startLive);
</script>

<svelte:head>
  <title>{t('appTitle')}</title>
</svelte:head>

{@render children()}
