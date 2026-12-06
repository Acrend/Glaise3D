<script lang="ts">
  import type { Snippet } from 'svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';

  let {
    panel,
    title,
    subtitle,
    children,
    footer
  }: {
    panel: 'memory' | 'models';
    title: string;
    subtitle?: string;
    children: Snippet;
    footer?: Snippet;
  } = $props();

  let dialog: HTMLDialogElement;
  let returnTo: HTMLElement | null = null;

  $effect(() => {
    if (system.panel === panel && !dialog.open) {
      returnTo = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      dialog.showModal();
    } else if (system.panel !== panel && dialog.open) {
      dialog.close();
    }
  });

  function closed() {
    system.closePanel(panel);
    if (returnTo?.getClientRects().length) returnTo.focus();
  }

  function backdrop(event: MouseEvent) {
    if (event.target === dialog) dialog.close();
  }
</script>

<dialog
  bind:this={dialog}
  id={`${panel}-dialog`}
  class="management-dialog"
  class:memory-popover={panel === 'memory'}
  aria-labelledby={`${panel}-dialog-title`}
  onclick={backdrop}
  onclose={closed}
>
  <header class="gen-head">
    <div>
      <h2 id={`${panel}-dialog-title`}>{title}</h2>
      {#if subtitle}<small>{subtitle}</small>{/if}
    </div>
    <button class="icon-btn" type="button" aria-label={t('close')} onclick={() => dialog.close()}>
      <Icon name="close" />
    </button>
  </header>
  <div class="management-body">
    {@render children()}
  </div>
  {#if footer}{@render footer()}{/if}
</dialog>

<style>
  .management-dialog {
    width: min(70rem, calc(100vw - 48px));
    height: min(42rem, calc(100dvh - 48px));
    background: var(--surface);
    color: var(--text);
    border: 1px solid var(--line-strong);
    border-radius: calc(18px * var(--r));
    box-shadow: var(--shadow);
    overflow: hidden;
    padding: 0;
  }
  .management-dialog[open] {
    display: flex;
    flex-direction: column;
    animation: rise 0.16s cubic-bezier(0.2, 0.8, 0.2, 1);
  }
  #models-dialog {
    height: min(880px, calc(100dvh - 48px));
    border-color: var(--line);
  }
  #models-dialog::backdrop {
    background: color-mix(in srgb, var(--bg) 62%, transparent);
  }
  .management-dialog::backdrop {
    background: rgb(0 0 0 / 55%);
  }
  .memory-popover {
    position: fixed;
    inset: 64px 14px auto auto;
    margin: 0;
    width: min(720px, calc(100vw - 28px));
    height: min(36rem, calc(100dvh - 78px));
  }
  .memory-popover::backdrop {
    background: transparent;
  }
  .management-body {
    flex: 1;
    min-height: 0;
    overflow: auto;
    scrollbar-gutter: stable;
    overscroll-behavior: contain;
    padding: 16px 20px 20px;
  }
  @media (max-width: 980px) {
    #models-dialog > .management-body {
      padding: 12px;
    }
  }
  @media (max-width: 700px) {
    #models-dialog {
      inset: env(safe-area-inset-top) 0 0;
      height: auto;
      border: 0;
      border-radius: 0;
    }
  }
  @media (max-width: 700px) {
    .management-dialog,
    .memory-popover {
      position: fixed;
      inset: max(8px, env(safe-area-inset-top)) 8px max(8px, env(safe-area-inset-bottom));
      margin: 0;
      width: auto;
      max-width: none;
      height: auto;
      max-height: none;
    }
    .memory-popover::backdrop {
      background: rgb(0 0 0 / 55%);
    }
    .management-body {
      padding: 12px;
    }
  }
</style>
