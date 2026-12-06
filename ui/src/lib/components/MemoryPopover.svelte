<script lang="ts">
  import { tick } from 'svelte';
  import type { BudgetOrigin, MemoryNeed, Placement } from '../api/types';
  import type { MessageKey } from '../i18n';
  import { memoryMeters } from '../stage/memory';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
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
    if (saving) return;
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

  async function move(action: 'park' | 'unload', name: string, button: HTMLButtonElement) {
    const row = button.closest('li');
    const wasFocused = document.activeElement === button;
    pending = [...pending, name];
    failure = '';
    try {
      await system.manageWorker(action, name, t('memoryActionFailed'));
    } catch (error) {
      failure = error instanceof Error ? error.message : t('memoryActionFailed');
    } finally {
      pending = pending.filter((worker) => worker !== name);
      await tick();
      if (wasFocused && document.activeElement === document.body && system.panel === 'memory') {
        (row?.querySelector<HTMLButtonElement>('button:not(:disabled)') ?? row)?.focus({
          preventScroll: true
        });
      }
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
      {#snippet budgetField(kind: 'vram' | 'ram')}
        {@const isVram = kind === 'vram'}
        {@const label = t(isVram ? 'memoryVram' : 'memoryRam')}
        {@const meter = meters[kind]}
        {@const capacity = isVram ? system.hardware?.vram_total_mb : system.hardware?.ram_total_mb}
        <div class="memory-stat" data-mem={kind} data-over={meter.over ? '1' : '0'}>
          <div class="stat-head">
            <strong><i aria-hidden="true"></i>{label}</strong>
            <span class="num">
              {t('memoryUsed', { used: size(meter.used), budget: size(meter.total) })}
            </span>
          </div>
          <span class="hardware">
            {isVram ? (system.hardware?.gpu ?? t('memoryGpuUnknown')) : t('memorySystemRam')}
            {#if capacity != null}<span> · {size(capacity)}</span>{/if}
          </span>
          <progress class="inline-progress" max={1} value={meter.fraction} aria-label={label}
          ></progress>
          <label class="field budget-field" for={`${kind}-budget`}>
            <span class="label">{t(isVram ? 'budgetVramMb' : 'budgetRamMb')}</span>
            <span class="number-field">
              {#if isVram}
                <input
                  id="vram-budget"
                  type="number"
                  min="0"
                  max="4294967295"
                  step="1"
                  required
                  readonly={saving}
                  oninput={() => (editing = true)}
                  bind:value={vram}
                />
              {:else}
                <input
                  id="ram-budget"
                  type="number"
                  min="0"
                  max="4294967295"
                  step="1"
                  required
                  readonly={saving}
                  oninput={() => (editing = true)}
                  bind:value={ram}
                />
              {/if}
            </span>
          </label>
        </div>
      {/snippet}
      {@render budgetField('vram')}
      {@render budgetField('ram')}
    </div>
    <div class="actions">
      <button class="btn tiny primary" type="submit" aria-disabled={saving}>
        {t('budgetSave')}
      </button>
      <button
        class="btn tiny ghost"
        type="button"
        aria-disabled={saving}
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
      <li data-where={status ? placement : 'offline'} aria-label={worker.name} tabindex="-1">
        <Icon name={!status ? 'warning' : placement === 'none' ? 'disk' : 'memory'} />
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
            onclick={(event) => void move('park', worker.name, event.currentTarget)}
          >
            {t('memoryPark')}
          </button>
          <button
            class="btn tiny ghost"
            type="button"
            disabled={blocked || placement === 'none'}
            onclick={(event) => void move('unload', worker.name, event.currentTarget)}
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
    font-size: 15px;
  }
  .budget,
  .memory-workers {
    display: grid;
    gap: var(--space-2);
  }
  .budget-head,
  .stat-head,
  .actions {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: var(--space-2);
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
    gap: var(--space-3);
  }
  .memory-stat {
    display: grid;
    gap: var(--space-1);
    align-content: start;
    min-width: 0;
    padding: var(--space-3);
    border: 1px solid color-mix(in srgb, var(--m) 45%, var(--line));
    border-radius: var(--r-card);
    background: color-mix(in srgb, var(--m) 5%, var(--surface));
  }
  .stat-head strong,
  .placement,
  .memory-workers li > :global(svg) {
    color: var(--m, var(--muted));
  }
  .stat-head strong {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .stat-head strong i {
    width: 7px;
    height: 7px;
    border-radius: 2px;
    background: currentColor;
  }
  .hardware {
    color: var(--muted);
    font-size: 12px;
    overflow-wrap: anywhere;
  }
  progress {
    --progress-color: var(--m);
    margin-block: 4px;
  }
  [data-over='1'] progress {
    --progress-color: var(--danger);
  }
  [data-over='1'] .stat-head .num {
    color: var(--danger);
  }
  .budget-field {
    padding-top: var(--space-2);
    border-top: 1px dashed color-mix(in srgb, var(--m) 32%, var(--line));
  }
  .number-field input:focus {
    border-color: var(--m);
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--m) 20%, transparent);
  }
  .budget .actions [aria-disabled='true'] {
    opacity: 0.45;
    cursor: not-allowed;
  }
  .workers-title {
    margin: var(--space-4) 0 var(--space-2);
  }
  .memory-workers li {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) minmax(0, 1fr) auto;
    gap: var(--space-2);
    align-items: center;
    padding: var(--space-2) var(--space-3);
    border: 1px solid color-mix(in srgb, var(--m, var(--line)) 35%, var(--line));
    border-inline-start: 3px solid var(--m, var(--line-strong));
    border-radius: var(--r-control);
    background: color-mix(in srgb, var(--m, var(--surface-2)) 8%, var(--surface-2));
    transition:
      border-color 0.15s,
      background 0.15s;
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
    .memory-columns {
      grid-template-columns: minmax(0, 1fr);
    }
    .memory-workers li {
      grid-template-columns: auto minmax(0, 1fr) minmax(0, 1fr);
    }
    .memory-workers .actions {
      grid-column: 2 / -1;
    }
  }
</style>
