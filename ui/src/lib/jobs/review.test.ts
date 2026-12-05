import { describe, expect, it } from 'vitest';
import type { Job, Review } from '../api/types';
import {
  bySeverity,
  latestReview,
  reviewOf,
  reviewedModelOf,
  reviewedPath,
  verdictOf
} from './review';

const REVIEW: Review = {
  score: 78,
  criteria: [
    { key: 'anatomy', weight: 3, mark: null, finding: 'No living being.' },
    { key: 'structure', weight: 3, mark: 8, finding: 'Holds together.' }
  ],
  defects: [{ severity: 'minor', description: 'A soft shadow.' }],
  description: 'A teapot.',
  summary: 'Good.',
  language: 'en'
};

function job(id: string, overrides: Partial<Job> = {}): Job {
  return {
    id,
    task: 'image.review',
    worker: 'judge',
    lane: 'gpu',
    state: 'succeeded',
    params: { image: 'jobs/picture/image.png' },
    creation: 'picture',
    parent: 'picture',
    created_at: 1,
    result: { artefacts: [], metadata: { review: REVIEW } },
    ...overrides
  } as Job;
}

describe('reviewOf', () => {
  it('reads the review of a finished review job', () => {
    expect(reviewOf(job('a'))).toEqual(REVIEW);
  });

  it('gives nothing for a job without a result or without a review', () => {
    expect(reviewOf(job('a', { result: undefined, state: 'running' }))).toBeNull();
    expect(reviewOf(job('a', { result: { artefacts: [], metadata: {} } }))).toBeNull();
  });

  it('refuses a review that does not have the shape of one', () => {
    const broken = (review: unknown) =>
      reviewOf(job('a', { result: { artefacts: [], metadata: { review } } }));
    expect(broken('good')).toBeNull();
    expect(broken({ ...REVIEW, score: 'high' })).toBeNull();
    expect(broken({ ...REVIEW, criteria: [{ key: 'anatomy' }] })).toBeNull();
    expect(broken({ ...REVIEW, defects: [{ severity: 'fatal', description: 'x' }] })).toBeNull();
  });

  it('keeps a review whose texts are missing', () => {
    const { summary: _summary, ...rest } = REVIEW;
    const read = reviewOf(job('a', { result: { artefacts: [], metadata: { review: rest } } }));
    expect(read?.summary).toBe('');
  });
});

describe('verdictOf', () => {
  it('names a mark', () => {
    expect([100, 75, 74, 50, 49, 0].map(verdictOf)).toEqual([
      'good',
      'good',
      'fair',
      'fair',
      'poor',
      'poor'
    ]);
  });
});

describe('latestReview', () => {
  it('finds the newest finished review of a picture', () => {
    const jobs = [
      job('old', { created_at: 1 }),
      job('new', { created_at: 3 }),
      job('running', { created_at: 4, state: 'running', result: undefined }),
      job('other', { created_at: 5, params: { image: 'jobs/other/image.png' } })
    ];
    expect(latestReview(jobs, 'jobs/picture/image.png')?.job.id).toBe('new');
    expect(latestReview(jobs, 'jobs/none/image.png')).toBeNull();
  });

  it('only looks at review jobs', () => {
    const shape = job('shape', { task: 'shape.generate' });
    expect(reviewedPath(shape)).toBeNull();
    expect(latestReview([shape], 'jobs/picture/image.png')).toBeNull();
  });
});

describe('bySeverity', () => {
  it('puts the worst defects first and keeps the order within a severity', () => {
    const sorted = bySeverity([
      { severity: 'minor', description: 'a' },
      { severity: 'blocking', description: 'b' },
      { severity: 'minor', description: 'c' },
      { severity: 'major', description: 'd' }
    ]);
    expect(sorted.map((defect) => defect.description)).toEqual(['b', 'd', 'a', 'c']);
  });
});

describe('the review of a 3D model', () => {
  const board = { role: 'views', path: 'jobs/model/views.png', media_type: 'image/png', bytes: 1 };
  const model = job('model', {
    task: 'shape.generate',
    params: { image: 'jobs/picture/image.png' },
    result: { artefacts: [board], metadata: {} }
  });
  const review = job('model-review', {
    task: 'model.review',
    params: { board: board.path, reference: 'jobs/picture/image.png' },
    parent: 'model'
  });

  it('is about the board of views, not about the picture it was compared with', () => {
    expect(reviewedPath(review)).toBe(board.path);
    expect(latestReview([review, job('a')], board.path)?.job.id).toBe('model-review');
    // The picture keeps its own reviews: the review of the model is not one of them.
    expect(latestReview([review], 'jobs/picture/image.png')).toBeNull();
  });

  it('leads back to the job of the model', () => {
    expect(reviewedModelOf(review, [job('a'), model])).toBe(model);
    expect(reviewedModelOf(review, [job('a')])).toBeUndefined();
    expect(reviewedModelOf(job('a'), [model])).toBeUndefined();
  });
});
