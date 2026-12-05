<script lang="ts">
  import type { Snippet } from 'svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';

  let { panel, title, children }: { panel: 'memory' | 'models'; title: string; children: Snippet } =
    $props();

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
  <div class="gen-head">
    <div><h2 id={`${panel}-dialog-title`}>{title}</h2></div>
    <button class="icon-btn" type="button" aria-label={t('close')} onclick={() => dialog.close()}>
      <Icon name="close" />
    </button>
  </div>
  <div class="management-body">
    {@render children()}
  </div>
</dialog>

<style>
  .management-dialog {
    width: min(1050px, calc(100vw - 32px));
    max-height: min(850px, calc(100dvh - 40px));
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
  }
  .management-dialog::backdrop {
    background: rgb(0 0 0 / 55%);
  }
  .memory-popover {
    position: fixed;
    inset: 64px 14px auto auto;
    margin: 0;
    width: min(720px, calc(100vw - 28px));
    max-height: calc(100dvh - 78px);
  }
  .memory-popover::backdrop {
    background: transparent;
  }
  .management-body {
    flex: 1;
    min-height: 0;
    overflow: auto;
    overscroll-behavior: contain;
    padding: 16px 20px 20px;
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
