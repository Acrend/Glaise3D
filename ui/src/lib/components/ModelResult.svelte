<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { formatBytes } from '../format';
  import type { MessageKey } from '../i18n';
  import { factText, shownFacts } from '../jobs/facts';
  import { modelOf, referenceOf, viewsOf } from '../jobs/inspect';
  import { MODEL_REVIEW_TASK, modelReviewParams } from '../jobs/params';
  import { latestReview, verdictOf } from '../jobs/review';
  import { PRESET_LABELS, verdictLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import ExportAgain from './ExportAgain.svelte';
  import ModelViewer from './ModelViewer.svelte';

  // Facts a worker is known to report. Any other key is shown as it came.
  const FACT_LABELS: Record<string, MessageKey> = {
    seed: 'metaSeed',
    resolution: 'metaResolution',
    width: 'metaWidth',
    height: 'metaHeight',
    face_count: 'metaFaces',
    vertex_count: 'metaVertices',
    preset: 'metaPreset',
    texture_size: 'metaTextureSize',
    raw_face_count: 'metaRawFaces',
    uv_coverage: 'metaUvCoverage'
  };

  let { job }: { job: Job } = $props();

  const model = $derived(modelOf(job));
  const facts = $derived(shownFacts(job.result?.metadata));
  // The board that shows the model from six sides: what a person skims and what a judge reads.
  const views = $derived(viewsOf(job));
  const reviewed = $derived(views ? latestReview(jobs.list, views.path) : null);
  let asking = $state(false);

  /** Asks a vision model to look at the views; the review becomes the selected job. */
  async function askReview() {
    if (!views || asking) return;
    asking = true;
    const reference = referenceOf(job, jobs.list);
    const params = modelReviewParams(
      views.path,
      reference?.image ?? null,
      reference?.request ?? null,
      language.current
    );
    await jobs.create(MODEL_REVIEW_TASK, params, t('errorCreate'));
    asking = false;
  }

  function factLabel(key: string): string {
    const label = FACT_LABELS[key];
    return label ? t(label) : key;
  }

  function factValue(key: string, value: unknown): string {
    // A preset is a keyword of the protocol: show the words the forms use for it.
    if (key === 'preset' && (value === 'all_round' || value === 'game')) {
      return t(PRESET_LABELS[value]);
    }
    return factText(key, value, language.current);
  }
</script>

{#if model}
  <ModelViewer url={fileUrl(model.path)} />

  <div class="card">
    <h3>{t('modelReady')}</h3>
    <dl class="facts">
      <dt>{t('fileSize')}</dt>
      <dd>{formatBytes(model.bytes, language.current)}</dd>
    </dl>
    <a class="button primary" href={fileUrl(model.path)} download={model.path.split('/').pop()}>
      <Icon name="download" />
      {t('downloadModel')}
    </a>
  </div>

  {#if views}
    <div class="card">
      <h3>{t('viewsTitle')}</h3>
      <a class="views" href={fileUrl(views.path)} target="_blank" rel="noreferrer">
        <img src={fileUrl(views.path)} alt={t('viewsAlt')} loading="lazy" />
      </a>
      {#if reviewed}
        <p class="reviewed">
          <span>{t('reviewLatest', { score: reviewed.review.score })}</span>
          <span class="hint">{verdictLabel(verdictOf(reviewed.review.score))}</span>
          <button class="link" type="button" onclick={() => jobs.select(reviewed.job.id)}>
            {t('reviewOpen')}
          </button>
        </p>
      {/if}
      <!-- Offered only when a judge is there: without one the button would be a dead end. -->
      {#if system.offers(MODEL_REVIEW_TASK)}
        <button class="button" type="button" onclick={askReview} disabled={asking}>
          {reviewed ? t('reviewAgain') : t('modelReviewAsk')}
        </button>
      {/if}
    </div>
  {/if}

  <ExportAgain {job} />

  {#if facts.length > 0}
    <div class="card">
      <h3>{t('factsTitle')}</h3>
      <dl class="facts">
        {#each facts as [key, value] (key)}
          <dt>{factLabel(key)}</dt>
          <dd>{factValue(key, value)}</dd>
        {/each}
      </dl>
    </div>
  {/if}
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

  .views {
    display: block;
    width: 100%;
    max-width: 30rem;
  }

  .views img {
    display: block;
    width: 100%;
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

  .reviewed {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: var(--space-2) var(--space-3);
  }

  .link {
    padding: 0;
    background: none;
    border: 0;
    color: var(--accent);
    font: inherit;
    text-decoration: underline;
    cursor: pointer;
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
    min-width: 0;
    overflow-wrap: anywhere;
    font-variant-numeric: tabular-nums;
  }
</style>
