<script lang="ts">
  import { tick } from 'svelte';
  import type { WorkerInfo } from '../api/types';
  import { language, t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  const kinds = {
    image: ['taskImageGenerate', 'image'],
    shape: ['libraryKind3d', 'model'],
    rig: ['taskRigGenerate', 'rig'],
    judge: ['workerJudge', 'review'],
    animation: ['taskAnimationGenerate', 'play']
  } as const;

  let {
    worker,
    move,
    pending
  }: {
    worker: WorkerInfo;
    move: (action: 'park' | 'unload', name: string) => Promise<void>;
    pending: boolean;
  } = $props();

  const status = $derived(worker.reachable ? worker.status : undefined);
  const where = $derived(status?.model.placement ?? 'none');
  const loaded = $derived(where !== 'none');
  const models = $derived(worker.manifest?.models ?? []);
  const installed = $derived(status?.files?.filter((file) => file.state === 'complete') ?? []);
  const model = $derived(
    loaded
      ? models.find((entry) => entry.id === status?.model.id)
      : (models.find((entry) => entry.id === installed[0]?.model && installed.length === 1) ??
          (models.length === 1 ? models[0] : undefined))
  );
  const title = $derived(model?.title ?? status?.model.id);
  const kind = $derived(kinds[worker.name as keyof typeof kinds]);
  const amount = $derived(
    where === 'gpu' ? status?.memory?.vram_used_mb : status?.memory?.ram_used_mb
  );
  // A worker may report no figure for what it holds (0 or nothing): the model's declared need,
  // marked as an estimate, then says more than "0 GB".
  const estimate = $derived(
    where === 'gpu' ? model?.memory.vram_mb : model?.parked_ram_mb || model?.memory.ram_mb
  );
  const file = $derived(status?.files?.find((entry) => entry.model === model?.id));
  const digits = $derived(new Intl.NumberFormat(language.current, { maximumFractionDigits: 1 }));
  const working = $derived(!!status?.busy || pending);

  function size(amount: number) {
    return t('memorySize', { value: digits.format(amount / 1024), unit: t('memoryUnit') });
  }

  async function act(action: 'park' | 'unload', button: HTMLButtonElement) {
    const wasFocused = document.activeElement === button;
    const dialog = button.closest('dialog');
    await move(action, worker.name);
    await tick();
    if (wasFocused && dialog?.open && document.activeElement === document.body) {
      // The row moves between lists after the worker's new placement arrives.
      const row = Array.from(dialog.querySelectorAll<HTMLLIElement>('li')).find(
        (item) => item.dataset.worker === worker.name
      );
      (row?.querySelector<HTMLButtonElement>('button:not(:disabled)') ?? row)?.focus({
        preventScroll: true
      });
    }
  }
</script>

<li
  class="memory-row"
  data-placement={where}
  data-worker={worker.name}
  aria-label={worker.name}
  tabindex="-1"
>
  <div class="row-main">
    <strong><Icon name={kind?.[1] ?? 'model'} />{kind ? t(kind[0]) : worker.name}</strong>
    {#if title}<span class="model">{title}</span>{/if}
    {#if !worker.reachable}
      <small class="offline">{t('workerUnreachable')}</small>
    {:else if !status}
      <small>{t('memoryStatusUnavailable')}</small>
    {:else if status.busy}
      <small>{t('workerWorking')}</small>
    {:else if !loaded && file?.state === 'missing'}
      <small>{t('filesMissing')}</small>
    {:else if !loaded && file?.state === 'partial'}
      <small>{t('filesPartial')}</small>
    {/if}
  </div>
  {#if loaded}
    {#if amount}
      <span class="row-size num">{size(amount)}</span>
    {:else if estimate}
      <span class="row-size num">{t('memoryEstimate', { size: size(estimate) })}</span>
    {/if}
    <div class="row-actions">
      {#if where === 'gpu'}
        <button
          class="btn tiny ghost"
          type="button"
          disabled={working || model?.parked_ram_mb === 0}
          onclick={(event) => void act('park', event.currentTarget)}
        >
          {t('memoryPark')}
        </button>
      {/if}
      <button
        class="btn tiny ghost"
        type="button"
        disabled={working}
        onclick={(event) => void act('unload', event.currentTarget)}
      >
        {t('memoryUnload')}
      </button>
    </div>
  {/if}
</li>

<style>
  .memory-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 7px 10px;
    padding: 9px 10px;
    min-width: 0;
    border: 1px solid var(--line);
    border-radius: calc(10px * var(--r));
    background: var(--surface-2);
  }
  .memory-row[data-placement='gpu'],
  .memory-row[data-placement='ram'] {
    border-color: color-mix(in srgb, var(--m) 62%, var(--line));
    border-inline-start: 3px solid var(--m);
    background: color-mix(in srgb, var(--m) 9%, var(--surface));
  }
  .row-main {
    display: flex;
    flex: 1 1 150px;
    flex-wrap: wrap;
    align-items: baseline;
    min-width: 0;
    gap: 1px 8px;
    overflow-wrap: anywhere;
  }
  strong {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  strong :global(svg) {
    width: 14px;
    height: 14px;
    color: var(--m, var(--muted));
  }
  .model {
    font-weight: 600;
  }
  [data-placement='none'] .model {
    color: var(--muted);
    font-weight: 500;
  }
  small {
    flex-basis: 100%;
    color: var(--muted);
    font-size: 11.5px;
  }
  .offline {
    color: var(--danger);
  }
  .row-size {
    font-weight: 600;
    white-space: nowrap;
  }
  .row-actions {
    display: flex;
    flex: 1 1 100%;
    flex-wrap: wrap;
    gap: 6px;
  }
  .row-actions .btn {
    height: 28px;
    padding-inline: 9px;
    font-size: 12px;
  }
</style>
