<script lang="ts">
  import { api } from '../api/client';
  import { importProgress, type ImportProgress, type PrototypeLibrary } from '../library/prototype';
  import { library } from '../state/library.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import StudioDialog from './StudioDialog.svelte';

  let status = $state<PrototypeLibrary>();
  let progress = $state<ImportProgress>();
  let open = $state(false);
  let running = $state(false);
  let stop = $state(false);
  let error = $state<string>();
  const total = $derived(status?.items ?? 0);
  const canContinue = $derived((progress?.remaining ?? 0) > 0);
  const resuming = $derived(stop || !!error || (progress?.imported ?? 0) > (status?.imported ?? 0));

  $effect(() => {
    if (!system.connected) return;
    let active = true;
    void api
      .prototypeLibrary(t('prototypeError'))
      .then((answer) => {
        if (active) status = answer;
      })
      .catch(() => {
        if (active) status = undefined;
      });
    return () => {
      active = false;
    };
  });

  function show() {
    if (!status || !status.available || !status.items) return;
    if (!progress) {
      progress = {
        imported: status.imported,
        skipped: [],
        remaining: Math.max(0, status.items - status.imported)
      };
    }
    open = true;
  }

  function close() {
    stop = true;
    open = false;
  }

  async function run() {
    if (running || !progress?.remaining) return;
    running = true;
    stop = false;
    error = undefined;
    let limit = 10;
    try {
      while (!stop && progress.remaining > 0) {
        const batch = await api.importPrototype(limit, t('prototypeError'));
        progress = importProgress(progress, batch);
        // Failed items can come back in the next batch. A larger batch can reach items after them.
        if (batch.remaining > 0 && !batch.imported.length) {
          if (limit === 50) {
            error = t('prototypeStalled');
            break;
          }
          limit = 50;
        }
      }
    } catch (reason) {
      error = reason instanceof Error ? reason.message : t('prototypeError');
    } finally {
      running = false;
      void library.refresh(t('errorLoad'));
      void recount();
    }
  }

  // Another tab may have imported items meanwhile, which this one never counted: the server
  // knows how many are here.
  async function recount() {
    try {
      const answer = await api.prototypeLibrary(t('prototypeError'));
      status = answer;
      if (progress) progress.imported = answer.imported;
    } catch {
      // The count of this tab stays: it is only short of what another tab did.
    }
  }
</script>

{#if status?.available && total > 0}
  <button class="btn tiny ghost" type="button" aria-haspopup="dialog" onclick={show}>
    {t('prototypeImport')}
  </button>
{/if}

{#if open && status && progress}
  <StudioDialog title={t('prototypeImport')} {close}>
    <section class="block k-image">
      <p>{t('prototypeCount', { count: total })}</p>
      <p>{t('prototypeImportedCount', { count: progress.imported })}</p>
      <label class="field">
        <span class="label">{t('prototypeProgress')}</span>
        <progress
          value={Math.min(total, Math.max(progress.imported, total - progress.remaining))}
          max={total}
        ></progress>
      </label>
      {#if progress.remaining === 0}<p role="status">{t('prototypeDone')}</p>{/if}
      {#if error}<p role="alert" class="error-text">{error}</p>{/if}
      {#if progress.skipped.length}
        <h3>{t('prototypeSkipped')}</h3>
        <ul>
          {#each progress.skipped as item (item.item)}
            <li><b>{item.item}</b> · {item.reason}</li>
          {/each}
        </ul>
      {/if}
    </section>
    {#snippet footer()}
      <div class="foot-row">
        {#if running}
          <button type="button" class="btn ghost" disabled={stop} onclick={() => (stop = true)}>
            {t('prototypeStop')}
          </button>
        {:else if canContinue}
          <button type="button" class="btn primary" onclick={run}>
            {t(resuming ? 'prototypeResume' : 'prototypeStart')}
          </button>
        {/if}
      </div>
    {/snippet}
  </StudioDialog>
{/if}

<style>
  progress {
    width: 100%;
    accent-color: var(--accent);
  }
  ul {
    padding-inline-start: var(--space-4);
    overflow-wrap: anywhere;
  }
</style>
