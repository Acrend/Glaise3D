<script lang="ts">
  import type { BudgetOrigin, MemoryNeed, Placement } from '../api/types';
  import type { MessageKey } from '../i18n';
  import { memoryMeters } from '../stage/memory';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import ManagementDialog from './ManagementDialog.svelte';

  const origins = {
    chosen: 'budgetChosen',
    configured: 'budgetConfigured',
    detected: 'budgetDetected'
  } as const satisfies Record<BudgetOrigin, MessageKey>;
  const placements = {
    gpu: 'placementGpu',
    ram: 'placementRam',
    none: 'placementNone'
  } as const satisfies Record<Placement, MessageKey>;
  const meters = $derived(memoryMeters(system.workers, system.budget));
  const digits = $derived(new Intl.NumberFormat(language.current, { maximumFractionDigits: 1 }));

  let vram = $state<number | undefined>();
  let ram = $state<number | undefined>();
  let saving = $state(false);
  let editing = $state(false);
  let pending = $state<string[]>([]);
  let failure = $state('');

  $effect(() => {
    if (system.panel === 'memory' && !editing) syncDraft();
  });

  $effect(() => {
    if (system.panel !== 'memory') {
      editing = false;
      failure = '';
    }
  });

  function syncDraft() {
    vram = system.budget?.vram_mb;
    ram = system.budget?.ram_mb;
  }

  function size(amount: number | null | undefined): string {
    return amount == null
      ? t('memoryUnknown')
      : t('memoryGib', { value: digits.format(amount / 1024) });
  }

  async function save(budget: MemoryNeed | null) {
    saving = true;
    failure = '';
    try {
      await system.chooseBudget(budget, t('memoryActionFailed'));
      editing = false;
      syncDraft();
    } catch (error) {
      failure = error instanceof Error ? error.message : t('memoryActionFailed');
    } finally {
      saving = false;
    }
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    if (vram !== undefined && ram !== undefined && !saving) {
      void save({ vram_mb: vram, ram_mb: ram });
    }
  }

  async function move(action: 'park' | 'unload', name: string) {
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

<ManagementDialog panel="memory" title={t('memoryPanel')}>
  <form class="budget" onsubmit={submit}>
    <div class="budget-head">
      <h3>{t('memoryBudget')}</h3>
      <span class="origin" role="status">
        {system.budgetOrigin ? t(origins[system.budgetOrigin]) : t('memoryUnknown')}
      </span>
    </div>
    <div class="memory-columns">
      <div class="memory-stat" data-mem="vram">
        <div class="stat-head">
          <strong>{t('memoryVram')}</strong>
          <span class="num">{size(system.hardware?.vram_total_mb)}</span>
        </div>
        <span class="hardware">{system.hardware?.gpu ?? t('memoryGpuUnknown')}</span>
        <progress max={1} value={meters.vram.fraction} aria-label={t('memoryVram')}></progress>
        <label for="vram-budget">{t('budgetVramMb')}</label>
        <input
          id="vram-budget"
          type="number"
          min="0"
          max="4294967295"
          step="1"
          required
          disabled={saving}
          oninput={() => (editing = true)}
          bind:value={vram}
        />
      </div>
      <div class="memory-stat" data-mem="ram">
        <div class="stat-head">
          <strong>{t('memoryRam')}</strong>
          <span class="num">{size(system.hardware?.ram_total_mb)}</span>
        </div>
        <span class="hardware">{t('memorySystemRam')}</span>
        <progress max={1} value={meters.ram.fraction} aria-label={t('memoryRam')}></progress>
        <label for="ram-budget">{t('budgetRamMb')}</label>
        <input
          id="ram-budget"
          type="number"
          min="0"
          max="4294967295"
          step="1"
          required
          disabled={saving}
          oninput={() => (editing = true)}
          bind:value={ram}
        />
      </div>
    </div>
    <div class="actions">
      <button class="btn tiny primary" type="submit" disabled={saving}>{t('budgetSave')}</button>
      <button
        class="btn tiny ghost"
        type="button"
        disabled={saving}
        onclick={() => void save(null)}
      >
        {t('budgetReset')}
      </button>
    </div>
  </form>

  {#if failure}<p class="error-text" role="alert">{failure}</p>{/if}
  <h3 class="workers-title">{t('workersLabel')}</h3>
  <ul class="memory-workers" aria-label={t('workersLabel')}>
    {#each system.workers.filter((worker) => worker.manifest?.models.length !== 0) as worker (worker.name)}
      {@const status = worker.status}
      {@const model = worker.manifest?.models.find((model) => model.id === status?.model.id)}
      {@const title = model?.title ?? status?.model.id ?? worker.manifest?.models[0]?.title}
      {@const placement = status?.model.placement ?? 'none'}
      {@const blocked = !status || status.busy || pending.includes(worker.name)}
      <li data-where={placement} aria-label={worker.name}>
        <div class="worker-model">
          <strong>{worker.name}</strong>
          {#if title}<span>{title}</span>{/if}
        </div>
        <div class="worker-memory">
          <span class="placement">
            {status ? t(placements[placement]) : t('workerUnreachable')}
          </span>
          {#if status?.memory}
            <span class="num">
              {t('memoryHeld', {
                vram: size(status.memory.vram_used_mb),
                ram: size(status.memory.ram_used_mb)
              })}
            </span>
          {/if}
        </div>
        <div class="actions">
          <button
            class="btn tiny ghost"
            type="button"
            disabled={blocked || placement !== 'gpu' || model?.parked_ram_mb === 0}
            onclick={() => void move('park', worker.name)}
          >
            {t('memoryPark')}
          </button>
          <button
            class="btn tiny ghost"
            type="button"
            disabled={blocked || placement === 'none'}
            onclick={() => void move('unload', worker.name)}
          >
            {t('memoryUnload')}
          </button>
        </div>
      </li>
    {/each}
  </ul>
</ManagementDialog>

<style>
  h3 {
    margin: 0;
    font-size: 15px;
  }
  .budget,
  .memory-workers {
    display: grid;
    gap: 10px;
  }
  .budget-head,
  .stat-head,
  .actions {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
  }
  .budget-head,
  .stat-head {
    justify-content: space-between;
  }
  .origin {
    border: 1px solid var(--line-strong);
    border-radius: var(--r-pill);
    padding: 2px 9px;
    color: var(--muted);
    font-size: 12px;
  }
  .memory-columns {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }
  .memory-stat {
    display: grid;
    gap: 5px;
    align-content: start;
    border: 1px solid color-mix(in srgb, var(--m), var(--line) 55%);
    border-radius: var(--r-control);
    background: color-mix(in srgb, var(--m) 5%, var(--surface-2));
    padding: 10px 12px;
  }
  .stat-head strong,
  .placement {
    color: var(--m, var(--muted));
  }
  .hardware,
  label {
    color: var(--muted);
    font-size: 12px;
  }
  progress {
    width: 100%;
    height: 7px;
    accent-color: var(--m);
    margin: 3px 0;
  }
  .workers-title {
    margin: 16px 0 8px;
  }
  .memory-workers {
    list-style: none;
    padding: 0;
    margin: 0;
  }
  .memory-workers li {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
    gap: 8px;
    align-items: center;
    border: 1px solid var(--line);
    border-inline-start: 2px solid var(--m, var(--line-strong));
    border-radius: var(--r-control);
    background: var(--surface-2);
    padding: 8px 10px;
  }
  .worker-model,
  .worker-memory {
    display: grid;
    overflow-wrap: anywhere;
  }
  .worker-model span,
  .worker-memory .num {
    color: var(--muted);
    font-size: 12px;
  }
  @media (max-width: 600px) {
    .memory-workers li {
      grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    }
    .memory-workers .actions {
      grid-column: 1 / -1;
    }
  }
</style>
