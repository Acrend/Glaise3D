<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { formatBytes } from '../format';
  import { fbxOf } from '../jobs/inspect';
  import { ANIMATION_TASK, RIG_TASK } from '../jobs/params';
  import { previewOf } from '../stage/line';
  import { language, t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  let { job }: { job: Job } = $props();
  const glb = $derived(previewOf(job));
  const fbx = $derived(fbxOf(job));
</script>

{#if glb}
  <p class="result-ready">
    <strong>
      {t(
        job.task === RIG_TASK
          ? 'rigReady'
          : job.task === ANIMATION_TASK
            ? 'animationReady'
            : 'modelReady'
      )}
    </strong>
    <span class="num">{formatBytes(glb.bytes, language.current)}</span>
  </p>
  <div class="downloads">
    <a class="btn primary" href={fileUrl(glb.path)} download={glb.path.split('/').pop()}>
      <Icon name="download" />{t('downloadModel')}
    </a>
    {#if fbx}
      <a class="btn ghost" href={fileUrl(fbx.path)} download={fbx.path.split('/').pop()}>
        <Icon name="download" />{t('downloadFbx')}
      </a>
    {/if}
  </div>
{/if}
