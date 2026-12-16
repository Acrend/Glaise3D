<script lang="ts">
  import type { Job } from '../api/types';
  import type { TextileFitting } from '../stage/fitting';
  import type { GenerateFocus } from '../stage/generate-focus';
  import { imageOf, viewsOf } from '../jobs/inspect';
  import {
    isClothSimulation,
    EXPORT_TASK,
    RETEXTURE_TASKS,
    REVIEW_TASKS,
    RIG_TASK
  } from '../jobs/params';
  import { latestReview, verdictOf } from '../jobs/review';
  import { jobSummary, taskLabel } from '../labels';
  import { STAGE_TABS, stageLine, tabOf, type StageTab } from '../stage/line';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { sources } from '../state/sources.svelte';
  import { stageTab } from '../state/stage-tab.svelte';
  import { system } from '../state/system.svelte';
  import ClothSide from './ClothSide.svelte';
  import CreationLine from './CreationLine.svelte';
  import FactsCard from './FactsCard.svelte';
  import IdentityCard from './IdentityCard.svelte';
  import Icon from './Icon.svelte';
  import ImageResult from './ImageResult.svelte';
  import LicencePopover from './LicencePopover.svelte';
  import ModelSide from './ModelSide.svelte';
  import PictureLineage from './PictureLineage.svelte';
  import ModelViewer from './ModelViewer.svelte';
  import ReviewResult from './ReviewResult.svelte';
  import RigSide from './RigSide.svelte';
  import StageFailure from './StageFailure.svelte';
  import StageProgress from './StageProgress.svelte';
  import StateBadge from './StateBadge.svelte';
  import TopologyStudy from './TopologyStudy.svelte';
  import { isTopologyJob } from '../jobs/topology';

  let {
    active,
    generate,
    edit,
    continueWith
  }: {
    active: boolean;
    generate: () => void;
    edit: () => void;
    continueWith: (focus: GenerateFocus) => void;
  } = $props();

  const labels = {
    image: 'taskImageGenerate',
    model: 'taskShapeGenerate',
    rig: 'stageRig',
    cloth: 'stageCloth'
  } as const;
  const colours = { image: 'k-image', model: 'k-3d', rig: 'k-rig', cloth: 'k-cloth' } as const;
  const job = $derived(jobs.selected);
  const tab = $derived(job ? stageTab.of(job) : 'image');
  const line = $derived(job && stageLine(job, jobs.list));
  const reviewing = $derived(!!job && REVIEW_TASKS.includes(job.task) && job.state === 'succeeded');
  // A head topology study has a view of its own: the model it studies is not shown under it.
  const studying = $derived(!!job && isTopologyJob(job));
  const preview = $derived(
    studying
      ? undefined
      : tab === 'cloth'
        ? line?.rig &&
          (job && isClothSimulation(job.task) && job.state === 'succeeded' ? job : line.rig)
        : job?.state !== 'succeeded'
          ? undefined
          : tab === 'model'
            ? line?.model
            : tab === 'rig'
              ? job
              : undefined
  );
  let fitting = $state.raw<{ rig: string; value: TextileFitting }>();
  let screenshots = $state.raw<Record<string, string>>({});
  let unavailable = $state.raw<string[]>([]);

  function showFitting() {
    const rig = line?.rig;
    if (!rig || job?.id === rig.id) return;
    jobs.select(rig.id);
    stageTab.open('cloth', rig);
  }
  function showScreenshot(id: string, screenshot: string) {
    if (screenshots[id] !== screenshot) screenshots = { ...screenshots, [id]: screenshot };
  }
  function showUnavailable(ids: string[]) {
    if (ids.length !== unavailable.length || ids.some((id, i) => id !== unavailable[i]))
      unavailable = ids;
  }
  let comparing = $state(false);
  let right = $state<string>();
  let comparedCreation = $state<string>();
  const comparison = $derived(
    comparing && preview && tab === 'model' && job?.creation === comparedCreation
      ? (line?.models.find((model) => model.id === right && model.id !== preview?.id) ??
          line?.models.findLast((model) => model.id !== preview?.id))
      : undefined
  );

  function toggleComparison() {
    if (comparison) {
      comparing = false;
      return;
    }
    right = undefined;
    comparedCreation = job?.creation;
    comparing = true;
  }

  const target = $derived(
    tab === 'model' && line?.model
      ? viewsOf(line.model)
      : tab === 'image' && line?.picture
        ? imageOf(line.picture)
        : undefined
  );
  const reviewed = $derived(target && latestReview(jobs.list, target.path));
  const use = $derived(job && sources.useOf(job));
  // The pieces of an assembled character were made in other creations: their jobs are fetched
  // so that the licence counts their models.
  $effect(() => {
    if (use?.unknown.length) sources.load(use.unknown, t('errorLoad'));
  });
  const origin = $derived(job && jobs.list.find((item) => item.id === job.creation));
  const title = $derived(job && jobSummary(origin ?? line?.picture ?? job, jobs.list));
  const pending = $derived(job?.state === 'queued' || job?.state === 'running');

  $effect(() => stageTab.follow(job));

  // The rig tab opens on a model without a rig only where a worker can rig it.
  function tabTarget(next: StageTab) {
    const target = line?.jobForTab(next);
    if (next === 'rig' && target && tabOf(target) !== 'rig' && !system.offers(RIG_TASK)) return;
    return target;
  }

  function selectTab(next: StageTab) {
    const target = tabTarget(next);
    if (!target) return;
    jobs.select(target.id);
    stageTab.open(next, target);
  }
</script>

{#snippet details(job: Job)}
  <IdentityCard {job} />
  <CreationLine />
  <FactsCard {job} />
{/snippet}

<section class="stage" data-kind={job ? tab : undefined} aria-label={t('stageTitle')}>
  {#if job}
    <div class="stage-top">
      <div id="stage-tabs" class="seg pill" role="group" aria-label={t('stageTabs')}>
        {#each STAGE_TABS as option (option)}
          <button
            type="button"
            class={colours[option]}
            class:on={tab === option}
            aria-pressed={tab === option}
            aria-label={t(labels[option])}
            disabled={!tabTarget(option)}
            onclick={() => selectTab(option)}
          >
            <Icon name={option} />
            {#if option === 'rig'}
              <span>{t('taskRigGenerate')}<span class="tab-long">{t('stageRigSuffix')}</span></span>
            {:else if option === 'cloth'}
              <span class="tab-long">{t('stageCloth')}</span><span class="cloth-compact">
                {t('stageClothShort')}
              </span>
            {:else}
              {t(labels[option])}
            {/if}
          </button>
        {/each}
      </div>
      {#if use && (use.licence || use.unsure)}
        <LicencePopover {use} />
      {/if}
      {#if reviewed && !reviewing}
        <button
          class="score-badge"
          type="button"
          aria-label={t('reviewOpen')}
          onclick={() => jobs.select(reviewed.job.id)}
        >
          <span class="score {verdictOf(reviewed.review.score)}">{reviewed.review.score}</span>
          <span class="badge-text">{t('reviewLatest', { score: reviewed.review.score })}</span>
        </button>
      {/if}
      <span class="stage-title" {title}>{title}</span>
    </div>
    <div class="stage-state" aria-live="polite">
      {#if reviewing || job.task === EXPORT_TASK || RETEXTURE_TASKS.includes(job.task)}<span>
          {taskLabel(job.task)}
        </span>{/if}
      <StateBadge {job} />
    </div>
  {/if}

  <ModelViewer
    job={preview}
    tab={tab === 'image' ? 'model' : tab}
    {active}
    {comparison}
    fitting={fitting?.rig === line?.rig?.id ? fitting?.value : undefined}
    onThumbnail={showScreenshot}
    onUnavailable={showUnavailable}
  >
    {#snippet children(play)}
      {#if preview && line}
        {#if tab === 'rig'}<RigSide job={preview} {line} {play} />
        {:else if tab === 'cloth' && line.rig}
          {@const rig = line.rig}
          {#key rig.id}
            <ClothSide
              job={job ?? preview}
              {line}
              {play}
              {screenshots}
              {unavailable}
              tryOn={showFitting}
              fitting={(value) => (fitting = { rig: rig.id, value })}
            />
          {/key}
        {:else}<ModelSide
            model={preview}
            {line}
            {edit}
            rig={() => preview && continueWith({ kind: 'rig', model: preview })}
            {comparison}
            {toggleComparison}
            compareWith={(id) => (right = id)}
          />{/if}
      {/if}
    {/snippet}
  </ModelViewer>

  {#if !job}
    <div class="empty">
      <svg class="empty-art" viewBox="0 0 200 200" aria-hidden="true">
        <path d="M100 28l62 35v74l-62 35-62-35V63zM38 63l62 35 62-35M100 98v74" opacity=".35" />
        <path d="M100 58l34 19v40l-34 19-34-19V77zM66 77l34 19 34-19M100 96v40" />
      </svg>
      <h1>{t('stageEmptyHeading')}</h1>
      <p>{t('stageEmptyLead')}</p>
      <button
        id="btn-empty-gen"
        class="btn primary"
        type="button"
        aria-haspopup="dialog"
        onclick={generate}
      >
        <Icon name="plus" />{t('generate')}
      </button>
    </div>
  {:else if studying}
    <TopologyStudy {job} />
  {:else if job.state !== 'succeeded' && tab !== 'cloth'}
    <div class="view status-view">
      {#if pending}
        {#key job.id}<StageProgress {job} />{/key}
      {:else}
        <div class="pending stage-failure">
          {#key job.id}<StageFailure {job} />{/key}
        </div>
      {/if}
      <aside class="stage-side">
        {@render details(job)}
      </aside>
    </div>
  {:else if tab === 'image' && line?.picture}
    {#key line.picture.id}
      <ImageResult
        job={line.picture}
        {generate}
        makeModel={(picture) => continueWith({ kind: 'model', picture })}
        {reviewing}
      >
        <aside class="stage-side image-side">
          {#if reviewing}
            {#key job.id}<ReviewResult {job} />{/key}
          {/if}
          <PictureLineage job={line.picture} />
          {@render details(job)}
        </aside>
      </ImageResult>
    {/key}
  {:else if reviewing}
    {#key job.id}<ReviewResult {job} />{/key}
  {/if}
</section>
