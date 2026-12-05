<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Artefact, Job } from '../api/types';
  import type { ModelFormat } from '../export/model';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  let { job, picture, glb }: { job: Job; picture?: Job; glb: Artefact } = $props();

  const menuId = $props.id();
  let open = $state(false);
  let busy = $state(false);
  let failed = $state(false);
  let trigger: HTMLButtonElement;
  let control: HTMLDivElement;

  async function exportAs(format: ModelFormat) {
    if (busy) return;
    const model = job;
    const source = picture;
    busy = true;
    failed = false;
    try {
      const { downloadModel } = await import('../export/model');
      await downloadModel(format, model, source);
    } catch {
      failed = true;
    } finally {
      busy = false;
    }
  }

  function escape(event: KeyboardEvent) {
    if (event.key !== 'Escape' || !open || !control.contains(document.activeElement)) return;
    event.preventDefault();
    open = false;
    trigger.focus();
  }
</script>

<svelte:window onkeydown={escape} />

<div class="field" role="group" aria-label={t('downloadFormats')} bind:this={control}>
  <button
    class="btn primary"
    type="button"
    bind:this={trigger}
    aria-expanded={open}
    aria-controls={menuId}
    onclick={() => (open = !open)}
  >
    <Icon name="download" />{t('downloadFormats')}<Icon name="chevron" />
  </button>
  <div class="download-formats" id={menuId} hidden={!open} aria-busy={busy}>
    <a
      class="btn tiny ghost"
      href={fileUrl(glb.path)}
      download={glb.path.split('/').pop()}
      aria-label={t('downloadModel')}
    >
      {t('downloadGlbShort')}
    </a>
    <button class="btn tiny ghost" type="button" disabled={busy} onclick={() => exportAs('obj')}>
      {t('downloadObj')}
    </button>
    <button class="btn tiny ghost" type="button" disabled={busy} onclick={() => exportAs('stl')}>
      {t('downloadStl')}
    </button>
  </div>
  {#if busy}<p class="hint" role="status">{t('preparingDownload')}</p>{/if}
  {#if failed}<p class="error-text" role="alert">{t('errorDownloadModel')}</p>{/if}
</div>

<style>
  /* A primary button grows along its row; here the row is a column, and it must keep its height. */
  .field > .btn {
    flex: none;
  }

  .download-formats {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }

  .download-formats .btn {
    flex: 1;
  }
</style>
