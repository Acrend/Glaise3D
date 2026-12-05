<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { formatBytes } from '../format';
  import { EMPTY_ANIMATION_DRAFT } from '../jobs/params';
  import { fbxOf, rigOf } from '../jobs/inspect';
  import { language, t } from '../state/language.svelte';
  import AnimateCard from './AnimateCard.svelte';
  import FactsCard from './FactsCard.svelte';
  import Icon from './Icon.svelte';
  import ModelViewer from './ModelViewer.svelte';

  let { job }: { job: Job } = $props();

  const rig = $derived(rigOf(job));
  const fbx = $derived(fbxOf(job));
</script>

{#if rig}
  <!-- The skeleton is what was made: it starts shown. -->
  <ModelViewer url={fileUrl(rig.path)} showSkeleton />

  <div class="card">
    <h3>{t('rigReady')}</h3>
    <dl class="facts">
      <dt>{t('fileSize')}</dt>
      <dd>{formatBytes(rig.bytes, language.current)}</dd>
    </dl>
    <div class="downloads">
      <a class="button primary" href={fileUrl(rig.path)} download={rig.path.split('/').pop()}>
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

  <AnimateCard rig={rig.path} draft={EMPTY_ANIMATION_DRAFT} />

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
