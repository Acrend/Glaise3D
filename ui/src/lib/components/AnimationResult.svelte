<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { formatBytes } from '../format';
  import { animationDraftOf } from '../jobs/params';
  import { animationOf, fbxOf } from '../jobs/inspect';
  import { language, t } from '../state/language.svelte';
  import AnimateCard from './AnimateCard.svelte';
  import FactsCard from './FactsCard.svelte';
  import Icon from './Icon.svelte';
  import ModelViewer from './ModelViewer.svelte';

  let { job }: { job: Job } = $props();

  const clip = $derived(animationOf(job));
  const fbx = $derived(fbxOf(job));
  // The rig this clip was made for: another movement is tried on the same one.
  const rig = $derived((job.params as { rig?: unknown }).rig);
</script>

{#if clip}
  <!-- The clip is what was made: the skeleton is there to be asked for. -->
  <ModelViewer url={fileUrl(clip.path)} />

  <div class="card">
    <h3>{t('animationReady')}</h3>
    <dl class="facts">
      <dt>{t('fileSize')}</dt>
      <dd>{formatBytes(clip.bytes, language.current)}</dd>
    </dl>
    <div class="downloads">
      <a class="button primary" href={fileUrl(clip.path)} download={clip.path.split('/').pop()}>
        <Icon name="download" />
        {t('downloadModel')}
      </a>
      {#if fbx}
        <a class="button" href={fileUrl(fbx.path)} download={fbx.path.split('/').pop()}>
          <Icon name="download" />
          {t('downloadFbx')}
        </a>
      {/if}
    </div>
  </div>

  {#if typeof rig === 'string'}
    <AnimateCard {rig} draft={animationDraftOf(job.params)} />
  {/if}

  <FactsCard {job} />
{/if}

<style>
  .card {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: var(--space-3);
    padding: var(--space-4);
    background: var(--surface-raised);
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

  .downloads {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2) var(--space-3);
  }

  .facts {
    display: grid;
    grid-template-columns: max-content 1fr;
    gap: var(--space-1) var(--space-4);
  }

  dt {
    color: var(--text-muted);
  }

  dd {
    margin: 0;
  }
</style>
