<script lang="ts">
  import type { Snippet } from 'svelte';
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { viewOf } from '../jobs/derived-pictures';
  import { VIEW_LABELS } from '../labels';
  import { imageOf, jobFileName, jobPrompt } from '../jobs/inspect';
  import {
    IMAGE_CHARACTER_TASK,
    IMAGE_VIEW_TASK,
    IMAGE_TASK,
    IMPORT_TASK,
    SHAPE_TASK
  } from '../jobs/params';
  import { imageDraft } from '../state/draft.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import CharacterViews from './CharacterViews.svelte';
  import Icon from './Icon.svelte';
  import ReviewAction from './ReviewAction.svelte';

  let {
    job,
    generate,
    makeModel,
    reviewing,
    children
  }: {
    job: Job;
    generate: () => void;
    makeModel: (picture: Job) => void;
    reviewing: boolean;
    children: Snippet;
  } = $props();

  const image = $derived(imageOf(job));
  /** Width over height of the picture, read once it is loaded: it sizes the frame around it. */
  let ratio = $state(1);
  const prompt = $derived(jobPrompt(job));
  const fileName = $derived(jobFileName(job));
  const isCharacter = $derived(job.task === IMAGE_CHARACTER_TASK || job.task === IMAGE_VIEW_TASK);
  const alt = $derived(
    isCharacter
      ? t(VIEW_LABELS[viewOf(job)])
      : job.task === IMPORT_TASK
        ? fileName
          ? t('importedAlt', { name: fileName })
          : t('importedAltPlain')
        : prompt
          ? t('imageAlt', { prompt })
          : t('imageAltPlain')
  );

  function reuse() {
    imageDraft.fill(job);
    generate();
  }
</script>

{#if image}
  <div class="view view-image" class:reviewing>
    <div class="picture-board">
      <div class="image-frame">
        <img
          src={fileUrl(image.path)}
          alt={reviewing ? t('reviewPictureAlt') : alt}
          style:--ratio={ratio}
          onload={(event) => {
            const { naturalWidth, naturalHeight } = event.currentTarget as HTMLImageElement;
            if (naturalWidth > 0 && naturalHeight > 0) ratio = naturalWidth / naturalHeight;
          }}
        />
      </div>
      {#if isCharacter}<CharacterViews {job} />{/if}
    </div>
    {#if reviewing}{@render children()}{/if}
    <div class="view-actions">
      <!-- Opens the generation panel on this picture: its 3D model, then its rig and clips. -->
      <button
        class="btn primary"
        type="button"
        aria-haspopup="dialog"
        disabled={!system.offers(SHAPE_TASK)}
        onclick={() => makeModel(job)}
      >
        {t('makeModel')}<Icon name="arrow" />
      </button>
      {#key job.id}<ReviewAction {job} />{/key}
      {#if job.task === IMAGE_TASK}
        <button class="btn ghost" type="button" onclick={reuse}>{t('reuseSettings')}</button>
      {/if}
      <a class="btn ghost" href={fileUrl(image.path)} download={image.path.split('/').pop()}>
        <Icon name="download" />{t('downloadPicture')}
      </a>
    </div>
    {#if !reviewing}{@render children()}{/if}
  </div>
{/if}

<style>
  .picture-board {
    display: flex;
    flex: 1;
    min-height: 0;
    width: 100%;
    align-items: stretch;
    gap: var(--space-2);
  }

  @media (max-width: 980px) {
    .picture-board {
      flex: none;
      flex-direction: column;
    }
  }
</style>
