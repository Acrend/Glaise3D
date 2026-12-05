<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { sourceJobOf } from '../jobs/inspect';
  import { MODEL_REVIEW_TASK } from '../jobs/params';
  import { bySeverity, reviewOf, reviewedModelOf, reviewedPath, verdictOf } from '../jobs/review';
  import { criterionLabel, severityLabel, verdictLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';

  let { job }: { job: Job } = $props();

  const review = $derived(reviewOf(job));
  // A review of a 3D model was made on the board of its views; a review of a picture, on it.
  const ofModel = $derived(job.task === MODEL_REVIEW_TASK);
  const picture = $derived(reviewedPath(job));
  // The job of what was reviewed, when it is among the loaded ones: the way back to it.
  const source = $derived(ofModel ? reviewedModelOf(job, jobs.list) : sourceJobOf(job, jobs.list));
  const verdict = $derived(review ? verdictOf(review.score) : null);
</script>

{#if review && verdict}
  <div class="overview">
    {#if picture && ofModel}
      <!-- A board holds twelve views: it opens full size beside the review. -->
      <a class="board" href={fileUrl(picture)} target="_blank" rel="noreferrer">
        <img src={fileUrl(picture)} alt={t('reviewBoardAlt')} />
      </a>
    {:else if picture}
      <img class="picture" src={fileUrl(picture)} alt={t('reviewPictureAlt')} />
    {/if}
    <div class="verdict">
      <p class="score {verdict}">
        <span class="label">{t('reviewScoreLabel')}</span>
        <strong>{review.score}</strong>
        <span class="scale">/ 100</span>
        <span class="word">{verdictLabel(verdict)}</span>
      </p>
      {#if review.summary}
        <p>{review.summary}</p>
      {/if}
      <p class="hint">{t('reviewAdvice')}</p>
      {#if source}
        <div>
          <button class="button" type="button" onclick={() => jobs.select(source.id)}>
            {ofModel ? t('reviewBackToModel') : t('reviewBackToPicture')}
          </button>
        </div>
      {/if}
    </div>
  </div>

  <div class="card">
    <h3>{t('reviewDefects')}</h3>
    {#if review.defects.length === 0}
      <p class="hint">{t('reviewNoDefect')}</p>
    {:else}
      <ul class="defects">
        {#each bySeverity(review.defects) as defect, index (index)}
          <li>
            <span class="severity {defect.severity}">{severityLabel(defect.severity)}</span>
            <span>{defect.description}</span>
          </li>
        {/each}
      </ul>
    {/if}
  </div>

  <div class="card">
    <h3>{t('reviewCriteria')}</h3>
    <ul class="criteria">
      {#each review.criteria as criterion (criterion.key)}
        {@const marked = typeof criterion.mark === 'number'}
        <li>
          <div class="criterion">
            <span class="name">{criterionLabel(criterion.key, ofModel)}</span>
            {#if marked}
              <meter
                min="0"
                max="10"
                low="5"
                high="7.5"
                optimum="10"
                value={criterion.mark}
                aria-label={criterionLabel(criterion.key, ofModel)}
              ></meter>
              <span class="mark">{t('reviewMark', { mark: criterion.mark ?? 0 })}</span>
            {:else}
              <span class="mark hint">{t('reviewNotApplicable')}</span>
            {/if}
          </div>
          {#if criterion.finding}
            <p class="hint">{criterion.finding}</p>
          {/if}
        </li>
      {/each}
    </ul>
  </div>

  {#if review.description}
    <div class="card">
      <h3>{t('reviewSeen')}</h3>
      <p>{review.description}</p>
    </div>
  {/if}
{:else}
  <p class="hint">{t('reviewUnreadable')}</p>
{/if}

<style>
  .overview {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-4);
    align-items: flex-start;
  }

  .picture {
    width: 12rem;
    max-width: 100%;
    aspect-ratio: 1;
    object-fit: contain;
    background: var(--surface-input);
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

  .board {
    width: 15rem;
    max-width: 100%;
  }

  .board img {
    display: block;
    width: 100%;
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

  .verdict {
    flex: 1 1 16rem;
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    min-width: 0;
  }

  .score {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: var(--space-2);
  }

  .score .label {
    flex-basis: 100%;
    color: var(--text-muted);
  }

  .score strong {
    font-size: 2.5rem;
    line-height: 1;
    font-variant-numeric: tabular-nums;
  }

  .score .scale {
    color: var(--text-muted);
  }

  /* The word carries the verdict; the colour only repeats it. */
  .score .word {
    margin-left: var(--space-2);
    padding: 0 var(--space-2);
    border: 1px solid currentcolor;
    border-radius: var(--radius-small);
  }

  .good .word {
    color: var(--ok);
  }

  .fair .word {
    color: var(--warn);
  }

  .poor .word {
    color: var(--danger);
  }

  .card {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    padding: var(--space-4);
    background: var(--surface-raised);
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

  ul {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .defects li {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
    align-items: baseline;
  }

  .severity {
    padding: 0 var(--space-2);
    border: 1px solid currentcolor;
    border-radius: var(--radius-small);
    font-size: 0.875rem;
    white-space: nowrap;
  }

  .severity.blocking {
    color: var(--danger);
  }

  .severity.major {
    color: var(--warn);
  }

  .severity.minor {
    color: var(--text-muted);
  }

  .criterion {
    display: grid;
    grid-template-columns: minmax(8rem, 1fr) minmax(4rem, 10rem) 4.5rem;
    gap: var(--space-3);
    align-items: center;
  }

  .criterion .mark {
    grid-column: 3;
    text-align: right;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }

  /* Without a mark there is no meter: the words take its place and the mark's. */
  .criterion .mark.hint {
    grid-column: 2 / 4;
  }

  meter {
    width: 100%;
  }
</style>
