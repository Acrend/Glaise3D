<script lang="ts">
  import '@fontsource-variable/manrope';
  import '@fontsource-variable/jetbrains-mono';
  import '@fontsource-variable/fraunces';
  import '../lib/styles/tokens.css';
  import '../lib/styles/base.css';
  import '../lib/styles/topbar.css';
  import '../lib/styles/layout.css';
  import '../lib/styles/stage.css';
  import '../lib/styles/library.css';
  import '../lib/styles/cards.css';
  import '../lib/styles/dialogs.css';
  import '../lib/styles/phone.css';
  import type { Snippet } from 'svelte';
  import { onMount } from 'svelte';
  import { language, t } from '../lib/state/language.svelte';
  import { startLive } from '../lib/state/live';
  import { view } from '../lib/state/view.svelte';

  let { children }: { children: Snippet } = $props();

  // Screen readers and the browser's hyphenation and spell checking need the real language.
  $effect(() => {
    document.documentElement.lang = language.current;
  });

  onMount(() => {
    const stopLive = startLive();
    const stopView = view.start();
    return () => {
      stopLive();
      stopView();
    };
  });
</script>

<svelte:head>
  <title>{t('appTitle')}</title>
</svelte:head>

{@render children()}
