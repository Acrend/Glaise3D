// The head topology study, experimental: from a textured model of the library, an editable
// all-quad mesh of the head whose edges follow drawings made by the image model. Three jobs make
// it (see `topologySteps`); the model itself is never changed. This module reads what they write:
// the quad mesh (an OBJ), its report, and the place of each job in a study.
import type { Job } from '../api/types';
import { artByRole, artefactsOf, modelOf } from './inspect';
import {
  MODEL_TASKS,
  TOPOLOGY_BUILD_TASK,
  TOPOLOGY_IMAGE_TASK,
  TOPOLOGY_PREPARE_TASK,
  TOPOLOGY_TASKS
} from './params';

export const REPORT_FORMAT = 'glaise3d.topology-report/1';

/** The features a ring is placed round, as the report names them. */
export const RING_NAMES = [
  'left eye',
  'right eye',
  'left nostril',
  'right nostril',
  'mouth',
  'left ear',
  'right ear'
] as const;
export type RingName = (typeof RING_NAMES)[number];

export const isTopologyJob = (job: Job) => TOPOLOGY_TASKS.includes(job.task);

/** Whether a head study can start from `job`: a finished 3D model, which every model task textures. */
export function canStudy(job: Job): boolean {
  return job.state === 'succeeded' && MODEL_TASKS.includes(job.task) && !!modelOf(job);
}

/** The parameters of the preparation: the path of the model studied. */
export function prepareParams(model: string): Record<string, unknown> {
  return { model };
}

// ---------------------------------------------------------------------------------------------
// The quad mesh

/** An OBJ read for display: triangles to draw, and the edges of its polygons to outline. */
export interface PolygonMesh {
  positions: Float32Array;
  /** Fans of each polygon, three indices each: only for the surface, never outlined. */
  triangles: Uint32Array;
  /** Two indices per edge of a polygon, each edge once: no diagonal of a quad among them. */
  edges: Uint32Array;
  faces: number;
  quads: number;
}

/**
 * Reads the `v` and `f` lines of an OBJ. A face index may carry a texture and a normal
 * (`3/1/2`) and may count back from the last vertex (`-1`), as the format allows. A face that
 * names a missing vertex is left out rather than drawn wrong.
 */
export function parseObj(text: string): PolygonMesh {
  const positions: number[] = [];
  const triangles: number[] = [];
  const edges: number[] = [];
  const seen = new Set<string>();
  let faces = 0;
  let quads = 0;
  const lines = text.split('\n');
  for (const line of lines) {
    if (line.startsWith('v ')) {
      const [, x, y, z] = line.trim().split(/\s+/).map(Number);
      positions.push(x ?? 0, y ?? 0, z ?? 0);
    }
  }
  const count = positions.length / 3;
  for (const line of lines) {
    if (!line.startsWith('f ')) continue;
    const ids = line
      .trim()
      .split(/\s+/)
      .slice(1)
      .map((token) => {
        const index = parseInt(token.split('/')[0] ?? '', 10);
        return index < 0 ? count + index : index - 1;
      });
    if (ids.length < 3 || ids.some((id) => !Number.isInteger(id) || id < 0 || id >= count)) {
      continue;
    }
    faces++;
    if (ids.length === 4) quads++;
    for (let i = 1; i + 1 < ids.length; i++) triangles.push(ids[0]!, ids[i]!, ids[i + 1]!);
    ids.forEach((a, i) => {
      const b = ids[(i + 1) % ids.length]!;
      const key = a < b ? `${a} ${b}` : `${b} ${a}`;
      if (seen.has(key)) return;
      seen.add(key);
      edges.push(a, b);
    });
  }
  return {
    positions: new Float32Array(positions),
    triangles: new Uint32Array(triangles),
    edges: new Uint32Array(edges),
    faces,
    quads
  };
}

/** The closed loops as segments, two indices each, closing each loop; bad indices are skipped. */
export function loopSegments(loops: readonly (readonly number[])[], vertices: number): Uint32Array {
  const segments: number[] = [];
  const valid = (id: number | undefined): id is number =>
    Number.isInteger(id) && id! >= 0 && id! < vertices;
  for (const loop of loops) {
    if (loop.length < 3 || !loop.every(valid)) continue;
    loop.forEach((a, i) => segments.push(a, loop[(i + 1) % loop.length]!));
  }
  return new Uint32Array(segments);
}

// ---------------------------------------------------------------------------------------------
// The report

/** A ring window as `shape.topology_build` takes it back, in pixels of the 1024 px views. */
export interface RingWindow {
  name: string;
  view: number;
  drawing: string;
  centre: [number, number];
  axes: [number, number];
  tilt: number;
  grid: [number, number];
  scales: number[];
  disabled: boolean;
}

/** A ring as the report lists it: the window, how sure the build was of it, its loops. */
export interface ReportRing extends RingWindow {
  confidence: number | null;
  loops: number;
}

export interface TopologyChecks {
  all_quads: boolean;
  one_rim: boolean;
  connected: boolean;
  manifold: boolean;
  crossings: number;
  folded: number;
}

export interface TopologyReport {
  /** Why the build gave no mesh, when other windows could avoid it; null when there is a mesh. */
  refusal: string | null;
  quads: number;
  vertices: number;
  valid: boolean;
  /** Null when the build was refused before there was a mesh to check. */
  checks: TopologyChecks | null;
  irregularVertices: number | null;
  /** In thousandths of the height of the model. */
  distanceP95: number | null;
  rings: ReportRing[];
  loops: number[][];
  warnings: string[];
}

type Raw = Record<string, unknown>;
const isObject = (value: unknown): value is Raw =>
  typeof value === 'object' && value !== null && !Array.isArray(value);
const num = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) ? value : null;
function pair(value: unknown): [number, number] | null {
  if (!Array.isArray(value) || value.length !== 2) return null;
  const [a, b] = value.map(num);
  return a === null || b === null || a === undefined || b === undefined ? null : [a, b];
}

function readRing(value: unknown): ReportRing | null {
  if (!isObject(value)) return null;
  const { name, view, drawing, tilt, scales } = value;
  const centre = pair(value.centre);
  const axes = pair(value.axes);
  const grid = pair(value.grid);
  if (typeof name !== 'string' || num(view) === null || typeof drawing !== 'string') return null;
  if (!centre || !axes || !grid || num(tilt) === null || !Array.isArray(scales)) return null;
  const sizes = scales.map(num);
  if (sizes.some((size) => size === null)) return null;
  return {
    name,
    view: view as number,
    drawing,
    centre,
    axes,
    tilt: tilt as number,
    grid,
    scales: sizes as number[],
    disabled: value.disabled === true,
    confidence: num(value.confidence),
    loops: num(value.loops) ?? 0
  };
}

/**
 * The report of a build (format `glaise3d.topology-report/1`), checked enough to be shown. Null
 * when it is not one: the interface then says the study cannot be read rather than guessing.
 */
export function parseReport(value: unknown): TopologyReport | null {
  if (!isObject(value) || value.format !== REPORT_FORMAT) return null;
  const quads = num(value.quads);
  const vertices = num(value.vertices);
  const checks = isObject(value.checks) ? value.checks : null;
  if (quads === null || vertices === null) return null;
  const rings = Array.isArray(value.rings) ? value.rings.map(readRing) : [];
  const loops = Array.isArray(value.loops)
    ? value.loops.filter(
        (loop): loop is number[] => Array.isArray(loop) && loop.every((id) => Number.isInteger(id))
      )
    : [];
  return {
    refusal: typeof value.refusal === 'string' ? value.refusal : null,
    quads,
    vertices,
    valid: value.valid === true,
    checks: checks && {
      all_quads: checks.all_quads === true,
      one_rim: checks.one_rim === true,
      connected: checks.connected === true,
      manifold: checks.manifold === true,
      crossings: num(checks.crossings) ?? 0,
      folded: num(checks.folded) ?? 0
    },
    irregularVertices: num(value.irregular_vertices),
    distanceP95: num(value.distance_p95),
    rings: rings.filter((ring): ring is ReportRing => ring !== null),
    loops,
    warnings: Array.isArray(value.warnings)
      ? value.warnings.filter((warning): warning is string => typeof warning === 'string')
      : []
  };
}

/** The windows of a report, as the build takes them back: without what it measured. */
export function windowsToEdit(rings: readonly ReportRing[]): RingWindow[] {
  return rings.map(({ name, view, drawing, centre, axes, tilt, grid, scales, disabled }) => ({
    name,
    view,
    drawing,
    centre,
    axes,
    tilt,
    grid,
    scales,
    disabled
  }));
}

/** Whether two windows place the same ring: what a person can change, not only the switch. */
export function sameWindow(a: RingWindow, b: RingWindow): boolean {
  return (
    a.name === b.name &&
    a.view === b.view &&
    a.drawing === b.drawing &&
    a.disabled === b.disabled &&
    a.tilt === b.tilt &&
    a.centre.every((value, i) => value === b.centre[i]) &&
    a.axes.every((value, i) => value === b.axes[i])
  );
}

/** Whether two lists of windows are the same: a rebuild would change nothing. */
export function sameWindows(a: readonly RingWindow[], b: readonly RingWindow[]): boolean {
  return (
    a.length === b.length &&
    a.every((window, i) => {
      const other = b[i];
      return !!other && sameWindow(window, other);
    })
  );
}

/** A drawing of the image model, as the bundle of the study lists it. */
export interface Drawing {
  role: string;
  view: number;
  picture: string;
}

/** The drawings a bundle names (`topology.json`), without those it describes badly. */
export function parseDrawings(bundle: unknown): Drawing[] {
  if (!isObject(bundle) || !Array.isArray(bundle.drawings)) return [];
  return bundle.drawings.filter(
    (drawing): drawing is Drawing =>
      isObject(drawing) &&
      typeof drawing.role === 'string' &&
      num(drawing.view) !== null &&
      typeof drawing.picture === 'string'
  );
}

export function rebuildParams(bundle: string, rings: RingWindow[]): Record<string, unknown> {
  return { topology: bundle, rings };
}

// ---------------------------------------------------------------------------------------------
// The jobs of a study

export const meshOf = (job: Job) => artByRole(job, 'topology_mesh');
export const reportOf = (job: Job) => artByRole(job, 'topology_report');
export const windowsOf = (job: Job) =>
  artefactsOf(job).filter((artefact) => artefact.role === 'topology_windows');

/** The view of a picture of the windows, read from its name (`windows_6.png`). */
export function windowsView(path: string): number | null {
  const match = /windows_(\d+)\.[a-z]+$/i.exec(path);
  return match ? Number(match[1]) : null;
}

/** The bundle a build was given: what a rebuild is given again. */
export function bundleOf(build: Job): string | undefined {
  const { topology } = build.params as { topology?: unknown };
  return typeof topology === 'string' && topology !== '' ? topology : undefined;
}

const newestFirst = (a: Job, b: Job) => b.created_at - a.created_at || b.id.localeCompare(a.id);

/** What the head is drawn again with: the same prepared bundle and another seed. */
export function redrawParams(drawing: Job, seed: number): Record<string, unknown> | undefined {
  const topology = bundleOf(drawing);
  return topology ? { topology, seed } : undefined;
}

/**
 * One study: its preparation, the drawings the build shown is made from, its builds from every
 * set of drawings (oldest first) and the one to show.
 */
export interface Study {
  prepare: Job;
  drawing?: Job;
  builds: Job[];
  shown?: Job;
  /** The model studied, when it is among the jobs. */
  source?: Job;
}

/**
 * The study `job` belongs to. The build shown is `job` itself when it is a build, else the newest
 * build that did not fail (the newest of all when every one failed), among those of `job` when it
 * is a set of drawings. Undefined when `job` is not part of a study whose preparation is among
 * `jobs`.
 */
export function studyOf(job: Job, jobs: readonly Job[]): Study | undefined {
  const byId = new Map(jobs.map((candidate) => [candidate.id, candidate]));
  let found: Job | undefined = job;
  for (let depth = 0; found && found.task !== TOPOLOGY_PREPARE_TASK && depth < 4; depth++) {
    found = found.parent ? byId.get(found.parent) : undefined;
  }
  if (!found || found.task !== TOPOLOGY_PREPARE_TASK) return undefined;
  const prepare = found;
  const drawings = jobs
    .filter(
      (candidate) => candidate.task === TOPOLOGY_IMAGE_TASK && candidate.parent === prepare.id
    )
    .sort(newestFirst);
  const drawn = new Set(drawings.map((drawing) => drawing.id));
  const builds = jobs
    .filter(
      (candidate) =>
        candidate.task === TOPOLOGY_BUILD_TASK && !!candidate.parent && drawn.has(candidate.parent)
    )
    .sort(newestFirst)
    .reverse();
  const asked = job.task === TOPOLOGY_IMAGE_TASK ? job : drawings[0];
  // While the head is drawn again, the study shows that progress, not the builds before it.
  const drawingNow = asked?.state === 'queued' || asked?.state === 'running';
  const offered =
    job.task === TOPOLOGY_IMAGE_TASK || drawingNow
      ? builds.filter((build) => build.parent === asked?.id)
      : builds;
  // A correction that failed does not hide the mesh of the build before it.
  const live = offered.filter((build) => ['queued', 'running', 'succeeded'].includes(build.state));
  const shown =
    job.task === TOPOLOGY_BUILD_TASK ? job : (live[live.length - 1] ?? offered[offered.length - 1]);
  const drawing = (shown?.parent ? byId.get(shown.parent) : undefined) ?? asked;
  const source = prepare.parent ? byId.get(prepare.parent) : undefined;
  return { prepare, drawing, builds, shown, source };
}

/** The studies of a model, newest first: the preparations made from it. */
export function studiesOf(model: Job, jobs: readonly Job[]): Job[] {
  return jobs
    .filter((job) => job.task === TOPOLOGY_PREPARE_TASK && job.parent === model.id)
    .sort(newestFirst);
}

/** The job of a study to open: its newest build, or the step it has reached. */
export function studyEntry(prepare: Job, jobs: readonly Job[]): Job {
  const study = studyOf(prepare, jobs);
  return study?.shown ?? study?.drawing ?? prepare;
}
