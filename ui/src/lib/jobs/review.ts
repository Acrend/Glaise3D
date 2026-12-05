// Reading the quality review a job carries. A review advises: these functions only read it,
// nothing here hides or sorts a result because of its mark.
import type { CriterionMark, Defect, Job, Review, Severity } from '../api/types';
import { REVIEW_TASK } from './params';

/** The key of the review in the metadata of a result, as the protocol names it. */
const REVIEW_KEY = 'review';

const SEVERITIES: readonly Severity[] = ['blocking', 'major', 'minor'];

function isCriterion(value: unknown): value is CriterionMark {
  const criterion = value as Partial<CriterionMark> | null;
  return (
    typeof criterion?.key === 'string' &&
    typeof criterion.weight === 'number' &&
    typeof criterion.finding === 'string' &&
    (criterion.mark === undefined || criterion.mark === null || typeof criterion.mark === 'number')
  );
}

function isDefect(value: unknown): value is Defect {
  const defect = value as Partial<Defect> | null;
  return (
    typeof defect?.description === 'string' && SEVERITIES.includes(defect.severity as Severity)
  );
}

/**
 * The review of a succeeded review job, or null. The metadata of a result is free-form for the
 * API, so its shape is checked here once instead of being trusted by every component.
 */
export function reviewOf(job: Job): Review | null {
  const review = job.result?.metadata[REVIEW_KEY] as Partial<Review> | undefined;
  if (typeof review?.score !== 'number') return null;
  if (!Array.isArray(review.criteria) || !review.criteria.every(isCriterion)) return null;
  if (!Array.isArray(review.defects) || !review.defects.every(isDefect)) return null;
  return {
    score: review.score,
    criteria: review.criteria,
    defects: review.defects,
    description: typeof review.description === 'string' ? review.description : '',
    summary: typeof review.summary === 'string' ? review.summary : '',
    language: typeof review.language === 'string' ? review.language : ''
  };
}

/** One word for a mark out of 100. The thresholds are those the prototype settled on. */
export type Verdict = 'good' | 'fair' | 'poor';

export function verdictOf(score: number): Verdict {
  return score >= 75 ? 'good' : score >= 50 ? 'fair' : 'poor';
}

/** The path of the picture a review job was asked to judge. */
export function reviewedPath(job: Job): string | null {
  const { image } = job.params as { image?: unknown };
  return job.task === REVIEW_TASK && typeof image === 'string' ? image : null;
}

/**
 * The latest finished review of the picture at `path` among `jobs` (in any order), with the
 * job that carries it.
 */
export function latestReview(
  jobs: readonly Job[],
  path: string
): { job: Job; review: Review } | null {
  const newestFirst = jobs
    .filter((job) => reviewedPath(job) === path)
    .sort((a, b) => b.created_at - a.created_at);
  for (const job of newestFirst) {
    const review = reviewOf(job);
    if (review) return { job, review };
  }
  return null;
}

/** Defects, worst first; defects of the same severity keep the order the model gave them. */
export function bySeverity(defects: readonly Defect[]): Defect[] {
  return [...defects].sort(
    (a, b) => SEVERITIES.indexOf(a.severity) - SEVERITIES.indexOf(b.severity)
  );
}
