<script lang="ts">
  import { onMount, type Snippet } from 'svelte';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  let {
    title,
    subtitle,
    close,
    children,
    footer,
    returnFocus,
    flush = false,
    wide = false
  }: {
    title: string;
    subtitle?: string;
    close: () => void;
    children: Snippet;
    footer?: Snippet;
    returnFocus?: HTMLElement;
    flush?: boolean;
    wide?: boolean;
  } = $props();

  let dialog: HTMLDialogElement;
  const heading = $props.id();

  onMount(() => {
    const previous = returnFocus ?? document.activeElement;
    dialog.showModal();
    return () => {
      if (dialog.open) dialog.close();
      if (previous instanceof HTMLElement && previous.getClientRects().length) previous.focus();
    };
  });

  function backdrop(event: MouseEvent) {
    if (event.target === dialog) dialog.close();
  }
</script>

<dialog
  class="gen-modal studio-dialog"
  class:wide
  bind:this={dialog}
  aria-labelledby={heading}
  onclose={close}
  onclick={backdrop}
>
  <header class="gen-head">
    <div>
      <h2 id={heading}>{title}</h2>
      {#if subtitle}<small>{subtitle}</small>{/if}
    </div>
    <button class="icon-btn" type="button" aria-label={t('close')} onclick={() => dialog.close()}>
      <Icon name="close" />
    </button>
  </header>
  <div class="gen-body" class:flush>{@render children()}</div>
  {#if footer}<footer class="panel-foot">{@render footer()}</footer>{/if}
</dialog>

<style>
  .studio-dialog {
    width: min(660px, calc(100vw - 24px));
    max-height: calc(100dvh - 24px);
  }

  .wide {
    width: min(73.75rem, calc(100vw - 48px));
  }

  .flush {
    gap: 0;
    padding: 0;
    overscroll-behavior: contain;
  }

  @media (max-width: 980px) {
    .studio-dialog {
      width: 100vw;
      max-height: 100dvh;
    }
  }
</style>
