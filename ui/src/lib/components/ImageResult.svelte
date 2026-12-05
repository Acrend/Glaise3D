<script lang="ts">
  import type { Snippet } from 'svelte';
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { imageOf, jobFileName, jobPrompt } from '../jobs/inspect';
  import { IMAGE_TASK, IMPORT_TASK, SHAPE_TASK, draftOf } from '../jobs/params';
  import { imageDraft } from '../state/draft.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import ReviewAction from './ReviewAction.svelte';

  let {
    job,
    generate,
    reviewing,
    budgetBlocked,
    children
  }: {
    job: Job;
    generate: () => void;
    reviewing: boolean;
    budgetBlocked: boolean;
    children: Snippet;
  } = $props();

  const image = $derived(imageOf(job));
  const prompt = $derived(jobPrompt(job));
  const fileName = $derived(jobFileName(job));
  const alt = $derived(
    job.task === IMPORT_TASK
      ? fileName
        ? t('importedAlt', { name: fileName })
        : t('importedAltPlain')
      : prompt
        ? t('imageAlt', { prompt })
        : t('imageAltPlain')
  );

  function reuse() {
    imageDraft.fill(draftOf(job.params, job.result?.metadata));
    generate();
  }
</script>

{#if image}
  <div class="view view-image" class:reviewing>
    <div class="image-frame">
      <img src={fileUrl(image.path)} alt={reviewing ? t('reviewPictureAlt') : alt} />
    </div>
    {#if reviewing}{@render children()}{/if}
    <div class="view-actions">
      <button
        class="btn primary"
        type="submit"
        form="make-3d"
        disabled={!system.offers(SHAPE_TASK) || budgetBlocked}
        aria-describedby="make-blocker"
      >
        {t(budgetBlocked ? 'modelDoesNotFit' : 'makeModel')}<Icon name="arrow" />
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
