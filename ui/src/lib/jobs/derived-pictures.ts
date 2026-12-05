import type { Creation, Job, Step } from '../api/types';
import { artByRole } from './inspect';
import { IMAGE_VIEW_TASK, SHAPE_TASK } from './params';

export const CHARACTER_VIEWS = ['back', 'left', 'right'] as const;
export type CharacterView = (typeof CHARACTER_VIEWS)[number];
export type Pose = 'a' | 't' | 'original';

export const PIECE_ROLES = [
  'body',
  'head_hair',
  'head',
  'hair',
  'torso',
  'legs',
  'arm',
  'hand',
  'foot',
  'garment',
  'object'
] as const;
export type PieceRole = (typeof PIECE_ROLES)[number];
export const PIECE_SETS = [
  ['body', 'head_hair'],
  ['body', 'head', 'hair'],
  ['head', 'hair', 'torso', 'legs', 'arm', 'hand', 'foot']
] as const satisfies readonly (readonly PieceRole[])[];

export function textParam(job: Job, name: string) {
  const value = job.params[name];
  return typeof value === 'string' ? value.trim() : '';
}

export function roleOf(job: Job): PieceRole | undefined {
  return PIECE_ROLES.find((role) => role === job.params.role);
}

export function namedPiece(role: PieceRole) {
  return role === 'garment' || role === 'object';
}

export function mirrorable(role: PieceRole) {
  return role === 'arm' || role === 'hand' || role === 'foot';
}

export function viewSteps(views: readonly CharacterView[], pose: Pose): Step[] {
  return views.map((view) => ({
    task: IMAGE_VIEW_TASK,
    params: { view, pose },
    param: 'image',
    role: 'image'
  }));
}

export function viewOf(job: Job) {
  return CHARACTER_VIEWS.find((view) => view === job.params.view) ?? 'front';
}

export function derivedCreations(known: readonly Job[], source: string): Creation[] {
  const byId = new Map(
    known
      .filter((job) => job.id === job.creation && job.source === source)
      .map((job) => [job.id, [] as Job[]])
  );
  for (const job of known) byId.get(job.creation)?.push(job);
  return [...byId]
    .map(([id, jobs]) => {
      jobs.sort((a, b) => a.created_at - b.created_at || a.id.localeCompare(b.id));
      return { id, jobs, updated_at: jobs.at(-1)?.created_at ?? 0 };
    })
    .sort((a, b) => b.updated_at - a.updated_at || b.id.localeCompare(a.id));
}

export function latestShape(known: readonly Job[], picture: Job) {
  return known
    .filter((job) => job.parent === picture.id && job.task === SHAPE_TASK)
    .sort((a, b) => b.created_at - a.created_at || b.id.localeCompare(a.id));
}

export function pieceShape(known: readonly Job[], picture: Job) {
  const shapes = latestShape(known, picture);
  return shapes.find((job) => job.state === 'succeeded' && artByRole(job, 'model')) ?? shapes[0];
}

export function renewedSeed(previous: unknown, random: number) {
  return previous === random ? (random + 1) >>> 0 : random;
}
