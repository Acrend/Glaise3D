<script lang="ts">
  import type { EngineInfo, Engines } from '../api/types';
  import { diskSize, roleTitle } from '../models/presentation';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';

  // The engines of the workers, when the control plane starts them without Docker (ADR 0063):
  // one line each, with its state, its size and what may be done to it.
  let { engines }: { engines: Engines } = $props();

  let pending = $state<string>();
  let confirming = $state<string>();
  let failure = $state<{ worker: string; message: string }>();

  const stateLabel = {
    absent: 'engineAbsent',
    installing: 'engineInstalling',
    installed: 'engineInstalled',
    outdated: 'engineOutdated',
    failed: 'engineFailed'
  } as const;

  // The assembly worker has no stage of its own to be named after.
  const title = (worker: string) =>
    worker === 'assembly' ? t('engineAssembly') : roleTitle(worker);

  const blocked = (engine: EngineInfo) => engine.gpu && !engines.driver_supported;
  const busy = (engine: EngineInfo) => pending !== undefined || engine.state === 'installing';

  async function manage(action: 'installEngine' | 'deleteEngine', engine: EngineInfo) {
    pending = engine.worker;
    failure = undefined;
    try {
      await system.manageEngine(action, engine.worker, t('engineActionFailed'));
      confirming = undefined;
    } catch (error) {
      failure = {
        worker: engine.worker,
        message: error instanceof Error ? error.message : t('engineActionFailed')
      };
    } finally {
      pending = undefined;
    }
  }
</script>

<section aria-labelledby="engines-title">
  <div class="section-head">
    <h3 id="engines-title">{t('enginesTitle')}</h3>
    <small>{t('enginesHint')}</small>
  </div>
  {#if !engines.driver_supported}
    <p class="driver-notice" role="alert">
      {engines.driver
        ? t('enginesDriverOld', { version: engines.driver, minimum: engines.driver_minimum })
        : t('enginesDriverMissing', { minimum: engines.driver_minimum })}
    </p>
  {/if}
  <div class="engine-rows">
    {#each engines.engines as engine (engine.worker)}
      <article class="engine" data-engine={engine.worker} data-state={engine.state}>
        <div class="engine-main">
          <h4>{title(engine.worker)}</h4>
          <span class="engine-state" role="status">
            {#if engine.state === 'installed'}<Icon name="check" />
            {:else if engine.state === 'installing'}<span class="pending-ring" aria-hidden="true"
              ></span>
            {:else}<i aria-hidden="true"></i>{/if}
            {t(stateLabel[engine.state])}
          </span>
          {#if engine.disk_mb !== undefined && engine.disk_mb !== null}
            <span class="num size">{diskSize(engine.disk_mb)}</span>
          {/if}
        </div>
        <div class="actions">
          {#if confirming === engine.worker}
            <span class="confirm-text">{t('engineDeleteConfirm')}</span>
            <button class="btn tiny ghost" type="button" onclick={() => (confirming = undefined)}>
              {t('cancel')}
            </button>
            <button
              class="btn tiny ghost danger"
              type="button"
              aria-disabled={busy(engine)}
              onclick={() => manage('deleteEngine', engine)}
            >
              <Icon name="delete" />{t('engineDelete')}
            </button>
          {:else}
            {#if engine.state !== 'installed' && engine.state !== 'installing'}
              <button
                class="btn tiny ghost download"
                type="button"
                aria-disabled={busy(engine) || blocked(engine)}
                onclick={() => !busy(engine) && !blocked(engine) && manage('installEngine', engine)}
              >
                <Icon name="download" />{t(
                  engine.state === 'outdated' ? 'engineUpdate' : 'engineInstall'
                )}
              </button>
            {/if}
            {#if engine.state !== 'absent' && engine.state !== 'installing'}
              <button
                class="btn tiny ghost"
                type="button"
                aria-disabled={busy(engine)}
                onclick={() => !busy(engine) && (confirming = engine.worker)}
              >
                <Icon name="delete" />{t('engineDelete')}
              </button>
            {/if}
          {/if}
        </div>
        {#if engine.progress}
          <div class="detail progress-row">
            <progress
              max={engine.progress.steps}
              value={engine.progress.step - 1}
              aria-label={t('engineProgress', { engine: title(engine.worker) })}
            ></progress>
            <span class="num">
              {t('stepCounter', { step: engine.progress.step, total: engine.progress.steps })}
            </span>
            <small class="step-label">{engine.progress.label}</small>
          </div>
        {/if}
        {#if engine.error}<p class="error-text detail" role="alert">{engine.error}</p>{/if}
        {#if failure?.worker === engine.worker}
          <p class="error-text detail" role="alert">{failure.message}</p>
        {/if}
      </article>
    {/each}
  </div>
</section>

<style>
  .section-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 2px 10px;
    margin-bottom: 10px;
  }
  .section-head h3 {
    font-size: 0.96875rem;
    font-weight: 800;
    letter-spacing: -0.01em;
  }
  .section-head small {
    color: var(--muted);
    font-size: 0.78125rem;
  }
  .driver-notice {
    margin-bottom: 10px;
    padding: 10px 12px;
    border: 1px solid color-mix(in srgb, var(--warn) 55%, transparent);
    border-radius: calc(10px * var(--r));
    background: color-mix(in srgb, var(--warn) 11%, transparent);
    font-size: 0.78125rem;
    line-height: 1.5;
  }
  .engine-rows {
    display: grid;
    gap: 8px;
  }
  .engine {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 6px 12px;
    padding: 8px 14px;
    border: 1px solid var(--line);
    border-radius: calc(12px * var(--r));
    background: var(--surface-2);
  }
  .engine[data-state='installed'] {
    border-color: color-mix(in srgb, var(--accent) 40%, var(--line));
  }
  .engine-main {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 4px 12px;
    min-width: 0;
  }
  .engine-main h4 {
    margin: 0;
    font-size: 0.875rem;
    font-weight: 700;
  }
  .engine-state {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    color: var(--muted);
    font-size: 0.75rem;
  }
  .engine-state .pending-ring {
    width: 13px;
    height: 13px;
    border-width: 2px;
    margin: 0;
  }
  .engine-state i {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    border: 1.5px solid currentColor;
  }
  .size {
    color: var(--faint);
    font-size: 0.75rem;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 6px;
  }
  .confirm-text {
    color: var(--muted);
    font-size: 0.75rem;
  }
  .detail {
    grid-column: 1 / -1;
  }
  .progress-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px var(--space-2);
    color: var(--accent);
    font-size: 0.75rem;
  }
  .progress-row progress {
    flex: 1;
    min-width: 120px;
  }
  .step-label {
    flex-basis: 100%;
    color: var(--muted);
    overflow-wrap: anywhere;
  }
</style>
