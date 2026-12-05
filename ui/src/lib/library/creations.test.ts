import { describe, expect, it } from 'vitest';
import type { Creation, Job } from '../api/types';
import {
  DEFAULT_VIEW,
  applyCreation,
  applyJobToCreations,
  arrange,
  belongs,
  coverOf,
  descendantCount,
  isNarrowed,
  jobToOpen,
  lineOf,
  matchesSearch,
  originOf,
  removeJobsFromCreations,
  summaryOf,
  unreviewed
} from './creations';

const picture = { role: 'image', path: 'jobs/x/image.png', media_type: 'image/png', bytes: 10 };
const glb = { role: 'model', path: 'jobs/x/model.glb', media_type: 'model/gltf-binary', bytes: 20 };

function job(id: string, created_at: number, overrides: Partial<Job> = {}): Job {
  return {
    id,
    task: 'image.generate',
    params: {},
    state: 'succeeded',
    worker: 'image',
    created_at,
    creation: id,
    result: { artefacts: [picture], metadata: {} },
    ...overrides
  };
}

/** A job made from `parent`, in its creation; a finished 3D model unless told otherwise. */
function madeFrom(parent: Job, id: string, created_at: number, overrides: Partial<Job> = {}): Job {
  return job(id, created_at, {
    task: 'shape.generate',
    worker: 'shape',
    parent: parent.id,
    creation: parent.creation,
    result: { artefacts: [glb], metadata: {} },
    ...overrides
  });
}

function creation(first: Job, ...others: Job[]): Creation {
  const jobs = [first, ...others];
  return { id: first.id, jobs, updated_at: Math.max(...jobs.map((j) => j.created_at)) };
}

const ids = (creations: readonly Creation[] | null) => creations?.map((c) => c.id);
/** The jobs of the creation that comes first in the list. */
const top = (creations: readonly Creation[] | null) => creations?.[0]?.jobs ?? [];

/** A finished review of the picture of `parent`, with the given overall mark. */
function reviewOf(parent: Job, id: string, created_at: number, score: number): Job {
  return madeFrom(parent, id, created_at, {
    task: 'image.review',
    params: { image: picture.path },
    result: {
      artefacts: [],
      metadata: { review: { score, criteria: [], defects: [], description: '', summary: '' } }
    }
  });
}

const teapot = job('teapot', 10);
const teapotModel = madeFrom(teapot, 'teapot-model', 20);
const teapotExport = madeFrom(teapotModel, 'teapot-export', 40, { task: 'shape.export' });
const cat = job('cat', 30);

describe('applyJobToCreations', () => {
  it('starts a creation with a first job', () => {
    const result = applyJobToCreations([creation(teapot)], cat);
    expect(ids(result)).toEqual(['cat', 'teapot']);
  });

  it('adds a job to its creation, which comes back to the top', () => {
    const result = applyJobToCreations([creation(cat), creation(teapot)], teapotModel);
    expect(ids(result)).toEqual(['cat', 'teapot']);
    const later = applyJobToCreations(result ?? [], teapotExport);
    expect(ids(later)).toEqual(['teapot', 'cat']);
    expect(top(later).map((j) => j.id)).toEqual(['teapot', 'teapot-model', 'teapot-export']);
    expect(later?.[0]?.updated_at).toBe(40);
  });

  it('replaces a job it already knows, without taking an ended job back', () => {
    const running = madeFrom(teapot, 'teapot-model', 20, { state: 'running', result: null });
    const started = applyJobToCreations([creation(teapot)], running) ?? [];
    const finished = applyJobToCreations(started, teapotModel) ?? [];
    expect(top(finished).map((j) => j.state)).toEqual(['succeeded', 'succeeded']);
    const late = applyJobToCreations(finished, running);
    expect(top(late).map((j) => j.state)).toEqual(['succeeded', 'succeeded']);
  });

  it('lists a first job at work, and drops the creation if it ends with nothing', () => {
    const running = job('new', 50, { state: 'running', result: null });
    const started = applyJobToCreations([creation(cat)], running);
    expect(ids(started)).toEqual(['new', 'cat']);
    const cancelled = applyJobToCreations(started ?? [], { ...running, state: 'cancelled' });
    expect(ids(cancelled)).toEqual(['cat']);
    expect(ids(applyJobToCreations([], { ...running, state: 'failed' }))).toEqual([]);
  });

  it('asks for the creation when a later job arrives for one it does not know', () => {
    expect(applyJobToCreations([creation(cat)], teapotModel)).toBeNull();
  });

  it('leaves its input untouched', () => {
    const before = [creation(teapot)];
    applyJobToCreations(before, teapotModel);
    expect(top(before)).toHaveLength(1);
  });
});

describe('applyCreation', () => {
  it('replaces what was known of a creation and keeps the order', () => {
    const known = [creation(cat), creation(teapot)];
    const result = applyCreation(known, creation(teapot, teapotModel, teapotExport));
    expect(ids(result)).toEqual(['teapot', 'cat']);
    expect(top(result)).toHaveLength(3);
  });
});

describe('removeJobsFromCreations', () => {
  const library = [creation(teapot, teapotModel, teapotExport), creation(cat)];

  it('removes jobs from their creation and dates it again', () => {
    const result = removeJobsFromCreations(library, ['teapot-model', 'teapot-export']);
    expect(ids(result)).toEqual(['teapot', 'cat']);
    expect(top(result).map((j) => j.id)).toEqual(['teapot']);
    expect(result[0]?.updated_at).toBe(10);
  });

  it('drops a creation with its first job', () => {
    expect(ids(removeJobsFromCreations(library, ['cat']))).toEqual(['teapot']);
  });

  it('keeps creations that are not concerned as they are', () => {
    expect(removeJobsFromCreations(library, ['cat'])[0]).toBe(library[0]);
  });
});

describe('a view of the library', () => {
  const brought = job('brought', 20, { task: 'image.import', worker: 'glaise' });
  const failedModel = madeFrom(brought, 'brought-model', 45, { state: 'failed', result: null });
  const library = [
    creation(teapot, teapotModel, teapotExport),
    creation(brought, failedModel),
    creation(cat)
  ];
  const shown = (view: Partial<typeof DEFAULT_VIEW>) =>
    ids(arrange(library, { ...DEFAULT_VIEW, ...view }));

  it('shows everything, latest activity first, when nothing is asked', () => {
    expect(shown({})).toEqual(['brought', 'teapot', 'cat']);
    expect(isNarrowed(DEFAULT_VIEW)).toBe(false);
  });

  it('narrows by where the picture came from', () => {
    expect(shown({ picture: 'brought' })).toEqual(['brought']);
    expect(shown({ picture: 'generated' })).toEqual(['teapot', 'cat']);
    expect(isNarrowed({ ...DEFAULT_VIEW, picture: 'brought' })).toBe(true);
  });

  it('narrows by finished 3D models: a failed one does not count', () => {
    expect(shown({ models: 'with' })).toEqual(['teapot']);
    expect(shown({ models: 'without' })).toEqual(['brought', 'cat']);
  });

  it('adds the filters and the search up', () => {
    expect(shown({ models: 'without', picture: 'generated' })).toEqual(['cat']);
    expect(shown({ models: 'without', search: 'nothing like it' })).toEqual([]);
    expect(isNarrowed({ ...DEFAULT_VIEW, search: '  ' })).toBe(false);
  });

  it('orders by when creations started, either way', () => {
    expect(shown({ order: 'newest' })).toEqual(['cat', 'brought', 'teapot']);
    expect(shown({ order: 'oldest' })).toEqual(['teapot', 'brought', 'cat']);
  });

  it('never shows a creation whose first job gave nothing', () => {
    const dead = creation(job('dead', 99, { state: 'cancelled', result: null }));
    expect(belongs(dead, DEFAULT_VIEW)).toBe(false);
  });

  it('drops a creation from a view the moment it stops matching', () => {
    const view = { ...DEFAULT_VIEW, models: 'without' as const };
    const catModel = madeFrom(cat, 'cat-model', 70, { state: 'running', result: null });
    const working = applyJobToCreations([creation(cat)], catModel, view);
    expect(ids(working)).toEqual(['cat']);
    const done = applyJobToCreations(
      working ?? [],
      { ...catModel, state: 'succeeded', result: { artefacts: [glb], metadata: {} } },
      view
    );
    expect(ids(done)).toEqual([]);
  });
});

describe('matchesSearch', () => {
  const origin = job('a', 1, { params: { prompt: 'A blue Teapot', seed: 7, file_name: 'x.png' } });

  it('looks for the text in the text parameters, whatever the case', () => {
    expect(matchesSearch(origin, 'teapot')).toBe(true);
    expect(matchesSearch(origin, '  BLUE ')).toBe(true);
    expect(matchesSearch(origin, 'X.PNG')).toBe(true);
    expect(matchesSearch(origin, 'kettle')).toBe(false);
  });

  it('does not read numbers or the names of parameters', () => {
    expect(matchesSearch(origin, '7')).toBe(false);
    expect(matchesSearch(origin, 'prompt')).toBe(false);
  });

  it('accepts everything when there is nothing to look for', () => {
    expect(matchesSearch(origin, '   ')).toBe(true);
  });
});

describe('what a creation shows', () => {
  it('is covered by the picture of its first job', () => {
    const whole = creation(teapot, teapotModel);
    expect(originOf(whole)).toBe(teapot);
    expect(coverOf(whole)).toEqual(picture);
    const waiting = creation(job('new', 1, { state: 'queued', result: null }));
    expect(coverOf(waiting)).toBeUndefined();
  });

  it('counts finished models and jobs at work', () => {
    const failed = madeFrom(teapot, 'failed', 50, { state: 'failed', result: null });
    const running = madeFrom(teapot, 'running', 60, { state: 'running', result: null });
    const whole = creation(teapot, teapotModel, teapotExport, failed, running);
    expect(summaryOf(whole)).toEqual({ models: 2, working: 1, score: null });
    expect(summaryOf(creation(cat))).toEqual({ models: 0, working: 0, score: null });
  });

  it('does not count a rig or a clip as one more model, and opens the latest of them', () => {
    const rigFile = { ...glb, role: 'rig', path: 'jobs/r/rig.glb' };
    const clipFile = { ...glb, role: 'animation', path: 'jobs/c/animation.glb' };
    const rig = madeFrom(teapotModel, 'rig', 70, {
      task: 'rig.generate',
      result: { artefacts: [rigFile], metadata: {} }
    });
    const clip = madeFrom(rig, 'clip', 80, {
      task: 'animation.generate',
      result: { artefacts: [clipFile], metadata: {} }
    });
    const whole = creation(teapot, teapotModel, rig, clip);
    expect(summaryOf(whole).models).toBe(1);
    expect(jobToOpen(whole)?.id).toBe('clip');
  });

  it('can be read best mark first, the creations never reviewed last', () => {
    const fair = creation(teapot, reviewOf(teapot, 'r1', 50, 95), reviewOf(teapot, 'r2', 60, 61));
    const good = creation(cat, reviewOf(cat, 'r3', 70, 88));
    const unread = creation(job('dog', 80));
    const older = creation(job('owl', 5));
    const view = { ...DEFAULT_VIEW, order: 'mark' as const };
    expect(ids(arrange([unread, older, fair, good], view))).toEqual([
      'cat',
      'teapot',
      'dog',
      'owl'
    ]);
  });

  it('lists the pictures that still wait for a review, as many as one click may ask', () => {
    const reviewed = creation(teapot, reviewOf(teapot, 'r1', 50, 80));
    const asked = creation(
      job('dog', 60, { params: { prompt: 'a dog' } }),
      madeFrom(job('dog', 60), 'dog-review', 70, {
        task: 'image.review',
        params: { image: picture.path },
        state: 'running',
        result: null
      })
    );
    const waiting = creation(job('owl', 80, { params: { prompt: ' an owl ' } }));
    const brought = creation(job('file', 90, { task: 'image.import' }));
    const noPicture = creation(job('slow', 95, { state: 'running', result: null }));
    const all = [reviewed, asked, waiting, brought, noPicture];
    expect(unreviewed(all)).toEqual([
      { image: picture.path, request: 'an owl' },
      { image: picture.path, request: null }
    ]);
    expect(unreviewed(all, 1)).toHaveLength(1);
  });

  it('carries the mark of the latest review of its picture', () => {
    const first = reviewOf(teapot, 'first-review', 50, 61);
    const second = reviewOf(teapot, 'second-review', 70, 88);
    expect(summaryOf(creation(teapot, first, second)).score).toBe(88);
    // A review is not a model, and it is not what a creation opens on.
    expect(summaryOf(creation(teapot, first)).models).toBe(0);
    expect(jobToOpen(creation(teapot, first, second))?.id).toBe('teapot');
  });
});

describe('jobToOpen', () => {
  it('prefers what is at work, then the latest model, then the latest result', () => {
    const running = madeFrom(teapot, 'running', 60, { state: 'running', result: null });
    const failed = madeFrom(teapot, 'failed', 50, { state: 'failed', result: null });
    expect(jobToOpen(creation(teapot, teapotModel, teapotExport, failed, running))?.id).toBe(
      'running'
    );
    expect(jobToOpen(creation(teapot, teapotModel, teapotExport, failed))?.id).toBe(
      'teapot-export'
    );
    expect(jobToOpen(creation(teapot, failed))?.id).toBe('teapot');
    const onlyFailed = job('broken', 1, { state: 'failed', result: null });
    expect(jobToOpen(creation(onlyFailed))?.id).toBe('broken');
  });
});

describe('lineOf', () => {
  it('reads a creation as a tree, each job followed by what was made from it', () => {
    const second = madeFrom(teapot, 'teapot-model-2', 30);
    const jobs = [cat, teapotExport, second, teapotModel, teapot];
    expect(lineOf(jobs, 'teapot').map((entry) => [entry.job.id, entry.depth])).toEqual([
      ['teapot', 0],
      ['teapot-model', 1],
      ['teapot-export', 2],
      ['teapot-model-2', 1]
    ]);
  });

  it('shows a job whose parent is not known at the top level', () => {
    expect(lineOf([teapotExport], 'teapot').map((entry) => entry.depth)).toEqual([0]);
  });
});

describe('descendantCount', () => {
  it('counts everything made from a job, directly or not', () => {
    const jobs = [teapot, teapotModel, teapotExport, cat];
    expect(descendantCount(jobs, 'teapot')).toBe(2);
    expect(descendantCount(jobs, 'teapot-model')).toBe(1);
    expect(descendantCount(jobs, 'cat')).toBe(0);
  });
});
