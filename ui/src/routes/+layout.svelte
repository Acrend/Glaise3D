<script lang="ts">
  import '@fontsource-variable/manrope';
  import '@fontsource-variable/jetbrains-mono';
  import '@fontsource-variable/fraunces';
  import '../lib/styles/tokens.css';
  import '../lib/styles/base.css';
  import '../lib/styles/controls.css';
  import '../lib/styles/topbar.css';
  import '../lib/styles/layout.css';
  import '../lib/styles/stage.css';
  import '../lib/styles/library.css';
  import '../lib/styles/cards.css';
  import '../lib/styles/dialogs.css';
  import '../lib/styles/skins.css';
  import '../lib/styles/phone.css';
  import type { Snippet } from 'svelte';
  import { onMount, untrack } from 'svelte';
  import { choices } from '../lib/state/choices.svelte';
  import { api } from '../lib/api/client';
  import AccessGate from '../lib/components/AccessGate.svelte';
  import { access } from '../lib/state/access.svelte';
  import { language, t } from '../lib/state/language.svelte';
  import { startLive } from '../lib/state/live';
  import { view } from '../lib/state/view.svelte';

  /** Delay before asking the control plane again whether a token is required. */
  const ACCESS_RETRY_MS = 3000;

  let { children }: { children: Snippet } = $props();
  let unreachable = $state(false);

  // Screen readers and the browser's hyphenation and spell checking need the real language.
  $effect(() => {
    document.documentElement.lang = language.current;
  });

  // Before anything else, ask whether this browser may use the API (ADR 0027).
  onMount(() => {
    choices.restore();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const check = async () => {
      try {
        access.settle(await api.access(t('errorLoad')));
        unreachable = false;
      } catch {
        unreachable = true;
        if (!stopped) timer = setTimeout(check, ACCESS_RETRY_MS);
      }
    };
    void check();
    const stopView = view.start();
    return () => {
      stopped = true;
      clearTimeout(timer);
      stopView();
    };
  });

  // Data and the event stream only while the API may be used; locking the browser stops both.
  $effect(() => {
    if (access.inside) return untrack(startLive);
  });
</script>

<svelte:head>
  <title>{t('appTitle')}</title>
</svelte:head>

{#if access.inside}
  {@render children()}
{:else if access.status === 'locked'}
  <AccessGate />
{:else if unreachable}
  <p class="notice" role="status">{t('connectionLost')}</p>
{/if}
