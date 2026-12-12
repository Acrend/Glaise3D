<script lang="ts">
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';

  // Where a stage has no worker because its engine is not installed (ADR 0063): the engine is
  // offered there, without a trip to the Models window. Shows nothing when the workers do not
  // run from engines, or when this one is installed.
  let { worker }: { worker: string } = $props();

  let pending = $state(false);
  let failure = $state('');

  const engine = $derived(system.engines?.engines.find((entry) => entry.worker === worker));
  const blocked = $derived(!!engine?.gpu && !system.engines?.driver_supported);

  async function install() {
    if (pending || blocked) return;
    pending = true;
    failure = '';
    try {
      await system.manageEngine('installEngine', worker, t('engineActionFailed'));
    } catch (error) {
      failure = error instanceof Error ? error.message : t('engineActionFailed');
    } finally {
      pending = false;
    }
  }
</script>

{#if engine && engine.state !== 'installed'}
  <div class="engine-offer" role="group" aria-label={t('engineMissing')}>
    {#if engine.state === 'installing'}
      <p class="hint" aria-live="polite">
        {t('engineInstallingHere', {
          step: engine.progress?.step ?? 1,
          total: engine.progress?.steps ?? 1
        })}
      </p>
    {:else}
      <p class="hint">{t(engine.state === 'outdated' ? 'engineOutdatedHere' : 'engineMissing')}</p>
      <button
        class="btn tiny ghost"
        type="button"
        aria-disabled={pending || blocked}
        onclick={install}
      >
        <Icon name="download" />{t(engine.state === 'outdated' ? 'engineUpdate' : 'engineInstall')}
      </button>
    {/if}
    {#if engine.error && engine.state === 'failed'}
      <p class="error-text" role="alert">{engine.error}</p>
    {/if}
    {#if failure}<p class="error-text" role="alert">{failure}</p>{/if}
  </div>
{/if}

<style>
  .engine-offer {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 10px;
  }
  .engine-offer .hint {
    margin: 0;
  }
  .error-text {
    flex-basis: 100%;
  }
</style>
