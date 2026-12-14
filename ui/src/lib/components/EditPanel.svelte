<script lang="ts">
  import { imageOf, latentOf, rigOf } from '../jobs/inspect';
  import {
    ANIMATION_TASK,
    EMPTY_ANIMATION_DRAFT,
    IMAGE_TASK,
    animationDraftOf
  } from '../jobs/params';
  import { jobSummary } from '../labels';
  import { stageLine } from '../stage/line';
  import { imageDraft } from '../state/draft.svelte';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { stageTab } from '../state/stage-tab.svelte';
  import AnimateCard from './AnimateCard.svelte';
  import ExportAgain from './ExportAgain.svelte';
  import Icon from './Icon.svelte';
  import MakeModel from './MakeModel.svelte';
  import PiecesCard from './PiecesCard.svelte';
  import RepaintCard from './RepaintCard.svelte';
  import PictureActions from './PictureActions.svelte';
  import ReviewAction from './ReviewAction.svelte';
  import RigCard from './RigCard.svelte';
  import TopologyCard from './TopologyCard.svelte';

  let { close, generate }: { close: () => void; generate: () => void } = $props();

  const job = $derived(jobs.selected);
  const tab = $derived(job && stageTab.of(job));
  const line = $derived(job && stageLine(job, jobs.list));
  const image = $derived(line?.picture && imageOf(line.picture));
  const rig = $derived(line?.rig && rigOf(line.rig));

  function reuse() {
    const picture = line?.picture;
    if (!picture) return;
    imageDraft.fill(picture);
    generate();
  }
</script>

<aside class="panel create" id="panel-edit" aria-labelledby="edit-title" data-tab={tab}>
  <div class="panel-title">
    <div>
      <h2 id="edit-title">{t('edit')}</h2>
      {#if job}<small>{jobSummary(job, jobs.list)}</small>{/if}
    </div>
    <button
      id="btn-edit-close"
      class="icon-btn small"
      type="button"
      aria-label={t('close')}
      onclick={close}
    >
      <Icon name="close" />
    </button>
  </div>
  <div class="panel-scroll">
    {#if job && line}
      {#if tab === 'image' && image}
        {#key image.path}<PictureActions image={image.path} />{/key}
      {/if}
      {#if line.picture && image && (tab === 'image' || tab === 'model')}
        {#key line.picture.id}<PiecesCard master={line.picture} image={image.path} />{/key}
      {/if}
      {#if line.picture && tab === 'image'}
        {#key line.picture.id}<MakeModel job={line.picture} />{/key}
      {/if}

      {#if tab === 'image' && line.picture}
        {#key line.picture.id}
          <div class="edit-actions">
            <ReviewAction job={line.picture} />
            {#if line.picture.task === IMAGE_TASK}
              <button class="btn ghost" type="button" onclick={reuse}>{t('reuseSettings')}</button>
            {/if}
          </div>
        {/key}
      {/if}

      {#if tab === 'model' && line.model}
        {#key line.model.id}
          <ExportAgain job={line.model} />
          <!-- A model with a generation behind it is repainted by the post-processing of Export
               again; this card paints the others (a repaint, a projection, a redrawn head, an
               assembled character) as they are. -->
          {#if image && !latentOf(line.model)}
            <RepaintCard job={line.model} picture={image.path} />
          {/if}
          <TopologyCard job={line.model} />
          <div class="edit-actions"><ReviewAction job={line.model} model /></div>
        {/key}
      {/if}

      {#if tab === 'model' && line.picture}
        {#key line.picture.id}<MakeModel job={line.picture} inModel />{/key}
      {/if}

      {#if tab === 'rig' && line.model}
        {#key line.model.id}<RigCard job={line.model} numbered />{/key}
        {#if rig}
          {#key job.id}
            <AnimateCard
              rig={rig.path}
              draft={job.task === ANIMATION_TASK
                ? animationDraftOf(job.params)
                : EMPTY_ANIMATION_DRAFT}
            />
          {/key}
        {/if}
      {/if}
    {:else}
      <p class="edit-empty">{t('editEmpty')}</p>
    {/if}
  </div>
</aside>
