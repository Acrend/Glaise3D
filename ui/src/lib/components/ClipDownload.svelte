<script lang="ts">
  import type { Job } from '../api/types';
  import { animationOf } from '../jobs/inspect';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  let { clips, picture }: { clips: Job[]; picture?: Job } = $props();

  const finished = $derived(
    clips.filter((clip) => clip.state === 'succeeded' && animationOf(clip))
  );
  let busy = $state(false);
  let failed = $state(false);

  async function download() {
    if (busy || finished.length < 2) return;
    const files = finished;
    const source = picture;
    busy = true;
    failed = false;
    try {
      const { downloadClips } = await import('../export/downloads');
      await downloadClips(files, source);
    } catch {
      failed = true;
    } finally {
      busy = false;
    }
  }
</script>

{#if finished.length >= 2}
  <button class="btn ghost" type="button" disabled={busy} aria-busy={busy} onclick={download}>
    <Icon name="download" />{t('downloadAllClips')}
  </button>
  {#if busy}<p class="hint" role="status">{t('preparingDownload')}</p>{/if}
  {#if failed}<p class="error-text" role="alert">{t('errorDownloadClips')}</p>{/if}
{/if}
