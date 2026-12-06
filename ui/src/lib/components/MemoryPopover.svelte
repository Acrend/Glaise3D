<script lang="ts">
  import { MediaQuery } from 'svelte/reactivity';
  import type { BudgetOrigin, MemoryNeed, WorkerInfo } from '../api/types';
  import type { MessageKey } from '../i18n';
  import { memoryKinds, type MemoryKind, memoryMeters } from '../stage/memory';
  import { t } from '../state/language.svelte';
  import { memoryPanel } from '../state/memory-panel.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import MemoryColumn from './MemoryColumn.svelte';
  import MemoryWorker from './MemoryWorker.svelte';

  const origins = {
    chosen: 'budgetChosen',
    configured: 'budgetConfigured',
    detected: 'budgetDetected'
  } as const satisfies Record<BudgetOrigin, MessageKey>;
  const outsideMemory = [
    ['disk', 'memoryDiskOnly'],
    ['none', 'memoryNotLoaded'],
    ['offline', 'memoryUnavailableWorkers']
  ] as const;

  const phone = new MediaQuery('(max-width: 980px)');
  const meters = $derived(
    memoryMeters(system.workers, system.budget, system.hardware, system.mode)
  );
  const groups = $derived.by(() => {
    const lists: Record<'gpu' | 'ram' | 'disk' | 'none' | 'offline', WorkerInfo[]> = {
      gpu: [],
      ram: [],
      disk: [],
      none: [],
      offline: []
    };
    for (const worker of system.workers) {
      if (worker.manifest?.models.length === 0) continue;
      const status = worker.status;
      if (!worker.reachable || !status) lists.offline.push(worker);
      else if (status.model.placement !== 'none') lists[status.model.placement].push(worker);
      else if (status.files?.some((file) => file.state === 'complete')) lists.disk.push(worker);
      else lists.none.push(worker);
    }
    return lists;
  });

  let dialog: HTMLDialogElement;
  let closeButton = $state<HTMLButtonElement>();
  let saving = $state(false);
  let pending = $state<string[]>([]);
  let failure = $state('');

  $effect(() => {
    if (system.panel === 'models') memoryPanel.close();
  });

  $effect(() => {
    if (phone.current && memoryPanel.open && !memoryPanel.pinned) memoryPanel.close();
  });

  $effect(() => {
    if (!memoryPanel.open) {
      if (dialog.open) dialog.close();
      failure = '';
      return;
    }
    if (dialog.open && dialog.matches(':modal') !== phone.current) dialog.close();
    if (!dialog.open) {
      // Desktop previews stay outside the modal layer and leave focus on their trigger.
      if (phone.current) dialog.showModal();
      else dialog.open = true;
    }
    if (memoryPanel.pinned && !dialog.contains(document.activeElement)) {
      closeButton?.focus({ preventScroll: true });
    }
  });

  function close() {
    const restoreFocus = memoryPanel.pinned || dialog.contains(document.activeElement);
    dialog.close();
    memoryPanel.close(restoreFocus);
  }

  function escape(event: KeyboardEvent) {
    if (event.key !== 'Escape' || !memoryPanel.open) return;
    if (!dialog.matches(':modal') && document.querySelector('dialog:modal')) return;
    event.preventDefault();
    close();
  }

  function outside(event: MouseEvent) {
    if (
      memoryPanel.open &&
      event.target instanceof Element &&
      !event.target.closest('#memory-dialog, [aria-controls="memory-dialog"]')
    ) {
      memoryPanel.close();
    }
  }

  async function save(budget: MemoryNeed | null) {
    if (saving) return;
    saving = true;
    failure = '';
    try {
      await system.chooseBudget(budget, t('memoryActionFailed'));
    } catch (error) {
      failure = error instanceof Error ? error.message : t('memoryActionFailed');
    } finally {
      saving = false;
    }
  }

  async function saveLimit(kind: MemoryKind, value: number) {
    const budget = system.budget;
    if (budget) await save({ ...budget, [kind === 'vram' ? 'vram_mb' : 'ram_mb']: value });
  }

  async function move(action: 'park' | 'unload', name: string) {
    if (pending.includes(name)) return;
    pending = [...pending, name];
    failure = '';
    try {
      await system.manageWorker(action, name, t('memoryActionFailed'));
    } catch (error) {
      failure = error instanceof Error ? error.message : t('memoryActionFailed');
    } finally {
      pending = pending.filter((worker) => worker !== name);
    }
  }
</script>

<svelte:window onkeydown={escape} onclick={outside} />

<dialog
  bind:this={dialog}
  id="memory-dialog"
  class="memory-popover"
  aria-labelledby="memory-dialog-title"
  aria-describedby="memory-dialog-description"
  oncancel={(event) => {
    event.preventDefault();
    close();
  }}
  onpointerenter={memoryPanel.hold}
  onpointerleave={memoryPanel.leave}
  onfocusin={(event) => {
    if (!memoryPanel.pinned && event.target instanceof Element && !event.target.closest('header')) {
      memoryPanel.pin();
    }
  }}
>
  {#if memoryPanel.open}
    <header class="memory-top">
      <div>
        <h2 id="memory-dialog-title">{t('memoryPanel')}</h2>
        <small id="memory-dialog-description">{t('memoryDescription')}</small>
      </div>
      <button
        class="icon-btn memory-pin"
        type="button"
        aria-label={t('memoryPin')}
        aria-pressed={memoryPanel.pinned}
        title={t('memoryPin')}
        onclick={() => {
          if (memoryPanel.pinned) memoryPanel.unpin();
          else memoryPanel.pin();
        }}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M9 4h6l-1 6 3 3H7l3-3zM12 13v7" />
        </svg>
      </button>
      <button
        bind:this={closeButton}
        class="icon-btn"
        type="button"
        aria-label={t('close')}
        onclick={close}
      >
        <Icon name="close" />
      </button>
    </header>
    <div class="memory-body">
      <div class="memory-columns">
        {#each memoryKinds as kind (kind)}
          {@const workers = groups[kind === 'vram' ? 'gpu' : 'ram']}
          <MemoryColumn
            {kind}
            meter={meters[kind]}
            hardware={kind === 'vram' ? system.hardware?.gpu : t('memorySystemRam')}
            {saving}
            save={saveLimit}
          >
            {#if workers.length}
              {@render workerList(workers, `${kind}-memory-models`)}
            {:else}
              <p class="memory-empty">
                {t(kind === 'vram' ? 'memoryEmptyVram' : 'memoryEmptyRam')}
              </p>
            {/if}
          </MemoryColumn>
        {/each}
      </div>
      <div class="budget-meta">
        {#if system.budgetOrigin}<span role="status">{t(origins[system.budgetOrigin])}</span>{/if}
        <button
          type="button"
          aria-label={t('budgetReset')}
          aria-disabled={saving}
          onclick={() => void save(null)}
        >
          {t('memoryAutomatic')}
        </button>
      </div>
      {#each outsideMemory as [group, title] (group)}
        {#if groups[group].length}
          <section class="memory-out">
            <h3 id={`memory-${group}`} class="memory-section-title">{t(title)}</h3>
            {@render workerList(groups[group], `memory-${group}`)}
          </section>
        {/if}
      {/each}
      {#if failure}<p class="error-text" role="alert">{failure}</p>{/if}
    </div>
  {/if}
</dialog>

{#snippet workerList(workers: readonly WorkerInfo[], label: string)}
  <ul class="memory-list" aria-labelledby={label}>
    {#each workers as worker (worker.name)}
      <MemoryWorker {worker} {move} pending={pending.includes(worker.name)} />
    {/each}
  </ul>
{/snippet}

<style>
  .memory-popover {
    position: fixed;
    z-index: 45;
    inset: 62px 12px auto auto;
    margin: 0;
    padding: 0;
    width: min(720px, calc(100vw - 24px));
    max-height: calc(100dvh - 74px);
    border-radius: calc(16px * var(--r));
    border: 1px solid var(--line-strong);
    background: var(--surface);
    color: var(--text);
    box-shadow: var(--shadow);
    font-size: 12.5px;
    overflow: hidden;
  }
  .memory-popover[open] {
    display: flex;
    flex-direction: column;
    animation: rise 0.16s cubic-bezier(0.2, 0.8, 0.2, 1);
  }
  .memory-top {
    flex: none;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 12px 12px 10px 16px;
    border-bottom: 1px solid var(--line);
  }
  .memory-top > div {
    flex: 1;
    min-width: 0;
  }
  h2 {
    font-size: 16px;
    font-weight: 800;
  }
  .memory-top small {
    color: var(--muted);
    font-size: 12px;
  }
  .memory-top .icon-btn {
    width: 30px;
    height: 30px;
    flex: none;
  }
  .memory-top .icon-btn svg,
  .memory-top .icon-btn :global(.icon) {
    width: 14px;
    height: 14px;
  }
  .memory-pin[aria-pressed='true'] {
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--accent);
  }
  .memory-body {
    min-height: 0;
    overflow: auto;
    overscroll-behavior: contain;
    padding: 14px 16px 16px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .memory-columns {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .memory-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 6px;
  }
  .memory-empty {
    padding: 12px 10px;
    border: 1px dashed var(--line-strong);
    border-radius: calc(10px * var(--r));
    color: var(--muted);
    font-size: 12px;
    text-align: center;
  }
  .budget-meta {
    display: flex;
    align-items: baseline;
    justify-content: flex-end;
    flex-wrap: wrap;
    gap: 4px 10px;
    margin-top: -7px;
    color: var(--muted);
    font-size: 11.5px;
  }
  .budget-meta button {
    border: 0;
    border-radius: var(--r-control);
    padding: 2px 4px;
    color: var(--muted);
    background: transparent;
    text-decoration: underline;
    text-underline-offset: 2px;
  }
  .budget-meta button:hover {
    color: var(--accent);
  }
  .budget-meta button[aria-disabled='true'] {
    cursor: wait;
  }
  .memory-out {
    display: grid;
    gap: 7px;
  }
  .memory-out .memory-list {
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 270px), 1fr));
  }
  @media (max-width: 980px) {
    .memory-popover {
      inset: 0;
      width: 100%;
      height: 100dvh;
      max-width: none;
      max-height: none;
      padding-top: env(safe-area-inset-top);
      border: 0;
      border-radius: 0;
    }
    .memory-popover[open] {
      animation: none;
    }
    .memory-columns,
    .memory-out .memory-list {
      grid-template-columns: minmax(0, 1fr);
    }
    .memory-body {
      padding: 12px 12px calc(16px + env(safe-area-inset-bottom));
    }
    .memory-top .icon-btn {
      width: 38px;
      height: 38px;
    }
    .memory-top .memory-pin {
      display: none;
    }
  }
</style>
