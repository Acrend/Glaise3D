import { describe, expect, it } from 'vitest';
import type { Job } from '../api/types';
import { topologySteps } from './chain';
import {
  canStudy,
  loopSegments,
  parseDrawings,
  parseObj,
  parseReport,
  rebuildParams,
  redrawParams,
  sameWindows,
  studiesOf,
  studyEntry,
  studyOf,
  windowsToEdit,
  windowsView,
  type RingWindow
} from './topology';

/** A quad and a triangle side by side: the quad must not show its diagonal. */
const OBJ = `# two faces
v 0 0 0
v 1 0 0
v 1 1 0
v 0 1 0
v 2 0 0
f 1 2 3 4
f 2/1/1 5/2/1 -3/3/1
`;

describe('reading the OBJ of a study', () => {
  it('draws polygons as fans but outlines only their own edges', () => {
    const mesh = parseObj(OBJ);
    expect(mesh.positions).toHaveLength(15);
    expect([mesh.faces, mesh.quads]).toEqual([2, 1]);
    expect(Array.from(mesh.triangles)).toEqual([0, 1, 2, 0, 2, 3, 1, 4, 2]);
    const edges = Array.from(mesh.edges);
    const pairs = Array.from({ length: edges.length / 2 }, (_, i) =>
      [edges[2 * i]!, edges[2 * i + 1]!].sort().join('-')
    );
    // Four sides of the quad and the two new sides of the triangle; 1-2 is shared, once.
    expect(pairs.sort()).toEqual(['0-1', '0-3', '1-2', '1-4', '2-3', '2-4']);
    expect(pairs).not.toContain('0-2');
  });

  it('leaves out a face that names a missing vertex', () => {
    const mesh = parseObj('v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\nf 1 2 9\n');
    expect(mesh.faces).toBe(1);
  });

  it('closes each loop and skips one with an index out of the mesh', () => {
    expect(
      Array.from(
        loopSegments(
          [
            [0, 1, 2],
            [0, 1, 99]
          ],
          5
        )
      )
    ).toEqual([0, 1, 1, 2, 2, 0]);
  });
});

const ring = (name: string, extra: Record<string, unknown> = {}) => ({
  name,
  view: 6,
  drawing: 'contour',
  centre: [419, 458],
  axes: [46, 20],
  tilt: -4,
  grid: [8, 4],
  scales: [0.66, 1, 1.45],
  confidence: 0.72,
  disabled: false,
  loops: 2,
  ...extra
});

const REPORT = {
  format: 'glaise3d.topology-report/1',
  model: 'jobs/a/model.glb',
  quads: 720,
  vertices: 745,
  valid: true,
  checks: {
    all_quads: true,
    one_rim: true,
    connected: true,
    manifold: true,
    crossings: 0,
    folded: 0
  },
  irregular_vertices: 4,
  distance_p95: 0.584,
  rings: [ring('left eye'), ring('mouth', { disabled: true, loops: 0, confidence: 0.37 })],
  loops: [
    [12, 40, 41],
    [1, 2, 3, 4]
  ],
  warnings: ['mouth: no clear contour was drawn, its ring was left out', 7]
};

describe('reading the report of a study', () => {
  it('keeps what it shows and drops what is not of its kind', () => {
    const report = parseReport(REPORT)!;
    expect(report.quads).toBe(720);
    expect(report.distanceP95).toBe(0.584);
    expect(report.checks?.all_quads).toBe(true);
    expect(report.rings.map((r) => [r.name, r.disabled, r.loops])).toEqual([
      ['left eye', false, 2],
      ['mouth', true, 0]
    ]);
    expect(report.warnings).toEqual(['mouth: no clear contour was drawn, its ring was left out']);
    expect(parseReport({ ...REPORT, format: 'glaise3d.head/1' })).toBeNull();
    expect(parseReport({ ...REPORT, quads: 'many' })).toBeNull();
    expect(parseReport(null)).toBeNull();
  });

  it('sends the windows back as the build takes them, corrected by the person', () => {
    const { rings } = parseReport(REPORT)!;
    const proposed = windowsToEdit(rings);
    expect(proposed[0]).toEqual({
      name: 'left eye',
      view: 6,
      drawing: 'contour',
      centre: [419, 458],
      axes: [46, 20],
      tilt: -4,
      grid: [8, 4],
      scales: [0.66, 1, 1.45],
      disabled: false
    });
    expect(proposed[1]).toMatchObject({ name: 'mouth', disabled: true });
    expect(sameWindows(proposed, windowsToEdit(rings))).toBe(true);
    const [eye, mouth] = proposed as [RingWindow, RingWindow];
    for (const change of [
      { disabled: true },
      { centre: [420, 458] as [number, number] },
      { axes: [46, 21] as [number, number] },
      { tilt: 0 },
      { drawing: 'front' }
    ]) {
      expect(sameWindows(proposed, [{ ...eye, ...change } as RingWindow, mouth])).toBe(false);
    }
    expect(rebuildParams('jobs/b/topology.json', proposed)).toEqual({
      topology: 'jobs/b/topology.json',
      rings: proposed
    });
  });

  it('reads a refused build: its reason and its windows, without a mesh nor checks', () => {
    const refusal = 'rings, view 6: the window of ring 0 (left eye) leaves the model';
    const report = parseReport({ ...REPORT, refusal, valid: false, quads: 0, checks: null })!;
    expect(report.refusal).toBe(refusal);
    expect(report.checks).toBeNull();
    expect(report.rings).toHaveLength(2);
    expect(parseReport(REPORT)!.refusal).toBeNull();
  });

  it('finds the drawings a bundle names', () => {
    const drawing = { role: 'front', view: 6, picture: 'jobs/d/front.png' };
    expect(parseDrawings({ drawings: [drawing, { role: 'front' }, null] })).toEqual([drawing]);
    expect(parseDrawings({ format: 'glaise3d.topology/1' })).toEqual([]);
  });

  it('reads the view of a picture of the windows from its name', () => {
    expect(windowsView('jobs/c/windows_10.png')).toBe(10);
    expect(windowsView('jobs/c/drawing.png')).toBeNull();
  });
});

function job(id: string, task: string, parent: string | null, created = 0): Job {
  return {
    id,
    task,
    parent,
    creation: 'image',
    source: null,
    state: 'succeeded',
    worker: 'shape',
    params: {},
    result: {
      artefacts: [
        { role: 'model', path: `jobs/${id}/model.glb`, media_type: 'model/gltf-binary', bytes: 1 }
      ],
      metadata: {}
    },
    error: null,
    progress: null,
    created_at: created,
    started_at: created,
    ended_at: created,
    then: []
  } as unknown as Job;
}

describe('the jobs of a study', () => {
  const model = job('model', 'shape.generate', 'image', 1);
  const prepare = job('prep', 'shape.topology_prepare', 'model', 2);
  const drawing = job('draw', 'image.topology', 'prep', 3);
  const first = job('b1', 'shape.topology_build', 'draw', 4);
  const second = job('b2', 'shape.topology_build', 'draw', 5);
  const all = [model, prepare, drawing, first, second];

  it('starts from a finished model and chains the drawings, then the build', () => {
    expect(canStudy(model)).toBe(true);
    expect(canStudy({ ...model, state: 'running' })).toBe(false);
    expect(canStudy(prepare)).toBe(false);
    expect(topologySteps()).toEqual([
      {
        task: 'image.topology',
        params: {},
        param: 'topology',
        role: 'topology',
        then: [{ task: 'shape.topology_build', params: {}, param: 'topology', role: 'topology' }]
      }
    ]);
  });

  it('finds the study of any of its jobs, and shows the newest build or the one chosen', () => {
    const study = studyOf(drawing, all)!;
    expect(study.prepare.id).toBe('prep');
    expect(study.source?.id).toBe('model');
    expect(study.builds.map((b) => b.id)).toEqual(['b1', 'b2']);
    expect(study.shown?.id).toBe('b2');
    expect(studyOf(first, all)?.shown?.id).toBe('b1');
    expect(studyOf(model, all)).toBeUndefined();
  });

  it('lists the studies of a model and opens each on what it has reached', () => {
    expect(studiesOf(model, all).map((j) => j.id)).toEqual(['prep']);
    expect(studyEntry(prepare, all).id).toBe('b2');
    expect(studyEntry(prepare, [model, prepare]).id).toBe('prep');
    const failed = { ...job('b3', 'shape.topology_build', 'draw', 6), state: 'failed' as const };
    expect(studyEntry(prepare, [...all, failed]).id).toBe('b2');
    expect(studyOf(failed, [...all, failed])?.shown?.id).toBe('b3');
  });

  it('keeps the builds of every set of drawings, and shows those of the newest', () => {
    const redrawn = {
      ...job('draw2', 'image.topology', 'prep', 7),
      params: { topology: 'jobs/prep/topology.json' }
    };
    expect(redrawParams(redrawn, 12)).toEqual({ topology: 'jobs/prep/topology.json', seed: 12 });
    expect(redrawParams(drawing, 12)).toBeUndefined();
    // While it draws, the study shows that progress.
    const drawing2 = { ...redrawn, state: 'running' as const };
    expect(studyOf(prepare, [...all, drawing2])?.drawing?.id).toBe('draw2');
    expect(studyOf(prepare, [...all, drawing2])?.shown).toBeUndefined();
    const third = job('b3', 'shape.topology_build', 'draw2', 8);
    const study = studyOf(prepare, [...all, redrawn, third])!;
    expect(study.builds.map((b) => b.id)).toEqual(['b1', 'b2', 'b3']);
    expect([study.shown?.id, study.drawing?.id]).toEqual(['b3', 'draw2']);
    // An older build is shown with the drawings it was made from.
    expect(studyOf(first, [...all, redrawn, third])?.drawing?.id).toBe('draw');
    // Drawings that failed do not hide the mesh made before them.
    const failed = { ...redrawn, state: 'failed' as const };
    expect(studyEntry(prepare, [...all, failed]).id).toBe('b2');
  });
});
