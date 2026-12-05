<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { sourceJobOf } from '../jobs/inspect';
  import { MODEL_REVIEW_TASK } from '../jobs/params';
  import { bySeverity, reviewOf, reviewedModelOf, reviewedPath, verdictOf } from '../jobs/review';
  import { criterionLabel, severityLabel, verdictLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  let { job }: { job: Job } = $props();

  const review = $derived(reviewOf(job));
  const ofModel = $derived(job.task === MODEL_REVIEW_TASK);
  const picture = $derived(reviewedPath(job));
  const source = $derived(ofModel ? reviewedModelOf(job, jobs.list) : sourceJobOf(job, jobs.list));
  const verdict = $derived(review ? verdictOf(review.score) : null);
</script>

<aside class="eval-panel k-eval">
  {#if review && verdict}
    <div class="eval-top">
      <span class="score big {verdict}">{review.score}</span>
      <div>
        <h3>{verdictLabel(verdict)}</h3>
        <p>{t('reviewScoreLabel')} · {t('reviewScore', { score: review.score })}</p>
      </div>
      {#if source}
        <button
          class="icon-btn"
          type="button"
          aria-label={t(ofModel ? 'reviewBackToModel' : 'reviewBackToPicture')}
          title={t(ofModel ? 'reviewBackToModel' : 'reviewBackToPicture')}
          onclick={() => jobs.select(source.id)}
        >
          <Icon name="close" />
        </button>
      {/if}
    </div>

    {#if review.summary}<p>{review.summary}</p>{/if}
    <p class="hint">{t('reviewAdvice')}</p>

    <section>
      <h4>{t('reviewCriteria')}</h4>
      <ul class="criteria">
        {#each review.criteria as criterion (criterion.key)}
          {@const label = criterionLabel(criterion.key, ofModel)}
          <li class="crit">
            <span>{label}</span>
            {#if typeof criterion.mark === 'number'}
              <span class="num">{t('reviewMark', { mark: criterion.mark })}</span>
              <meter
                class="bar"
                min="0"
                max="10"
                low="5"
                high="7.5"
                optimum="10"
                value={criterion.mark}
                aria-label={label}
              ></meter>
            {:else}
              <span class="num na">{t('reviewNotApplicable')}</span>
            {/if}
            {#if criterion.finding}<p class="hint">{criterion.finding}</p>{/if}
          </li>
        {/each}
      </ul>
    </section>

    <section>
      <h4>{t('reviewDefects')}</h4>
      {#if review.defects.length === 0}
        <p class="no-defect">{t('reviewNoDefect')}</p>
      {:else}
        <ul class="defects">
          {#each bySeverity(review.defects) as defect, index (index)}
            <li class="defect">
              <span class="sev {defect.severity}">{severityLabel(defect.severity)}</span>
              <span>{defect.description}</span>
            </li>
          {/each}
        </ul>
      {/if}
    </section>

    {#if review.description}
      <section>
        <h4>{t('reviewSeen')}</h4>
        <p>{review.description}</p>
      </section>
    {/if}

    {#if picture && ofModel}
      <a class="sheet-link" href={fileUrl(picture)} target="_blank" rel="noreferrer">
        <img src={fileUrl(picture)} alt={t('reviewBoardAlt')} />
      </a>
    {/if}
  {:else}
    <p class="hint">{t('reviewUnreadable')}</p>
    {#if source}
      <button class="btn ghost" type="button" onclick={() => jobs.select(source.id)}>
        {t(ofModel ? 'reviewBackToModel' : 'reviewBackToPicture')}
      </button>
    {/if}
  {/if}
</aside>
