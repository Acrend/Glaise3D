import type { Creation, Job } from '../api/types';
import {
  latestShape,
  pieceShape,
  roleOf,
  textParam,
  type PieceRole
} from '../jobs/derived-pictures';
import { artByRole } from '../jobs/inspect';
import { ASSEMBLY_MERGE_TASK, IMAGE_PIECE_TASK } from '../jobs/params';
import { originOf } from '../library/creations';
import { stageLine } from '../stage/line';
import { composeTransform, isTransform, roundTransform, type Transform } from './transforms';

export const ATLAS_SIZES = [1024, 2048, 4096] as const;
export type Atlas = (typeof ATLAS_SIZES)[number];
// Both assembly tasks accept at most twelve inputs.
export const ASSEMBLY_LIMIT = 12;

interface ModelFiles {
  model?: string;
  cutout?: string;
}

function modelFiles(shape: Job | undefined): ModelFiles {
  if (!shape || shape.state !== 'succeeded') return {};
  return { model: artByRole(shape, 'model')?.path, cutout: artByRole(shape, 'cut_out')?.path };
}

export function masterFiles(jobs: readonly Job[], picture: Job) {
  const blockJob = stageLine(picture, jobs).models.findLast(
    (job) => job.task !== ASSEMBLY_MERGE_TASK && stageLine(job, jobs).picture?.id === picture.id
  );
  const block = blockJob && artByRole(blockJob, 'model')?.path;
  const master_cutout = latestShape(jobs, picture)
    .filter((job) => job.state === 'succeeded')
    .map((job) => artByRole(job, 'cut_out')?.path)
    .find((path) => path !== undefined);
  return { ...(block && { block }), ...(master_cutout && { master_cutout }) };
}

export interface Piece {
  picture: Job;
  role: PieceRole;
  shape?: Job;
  model?: string;
  cutout?: string;
  key?: string;
  designation: string;
}

export function piecesOf(creations: readonly Creation[]): Piece[] {
  return creations.flatMap((creation) => {
    const picture = originOf(creation);
    if (!picture || picture.task !== IMAGE_PIECE_TASK) return [];
    const role = roleOf(picture);
    if (!role) return [];
    const shape = pieceShape(creation.jobs, picture);
    const key = picture.result?.metadata.key;
    return [
      {
        picture,
        role,
        shape,
        ...modelFiles(shape),
        key: typeof key === 'string' ? key : undefined,
        designation: textParam(picture, 'what')
      }
    ];
  });
}

export type ReadyPiece = Piece & { model: string };

export function hasPieceModel(piece: Piece): piece is ReadyPiece {
  return typeof piece.model === 'string';
}

export function readyPieces(pieces: readonly Piece[]): ReadyPiece[] {
  const distinct = new Map<string, ReadyPiece>();
  const newestFirst = [...pieces].sort(
    (a, b) =>
      b.picture.created_at - a.picture.created_at || b.picture.id.localeCompare(a.picture.id)
  );
  for (const piece of newestFirst) {
    if (!hasPieceModel(piece)) continue;
    const slot = JSON.stringify([piece.role, piece.designation.toLowerCase()]);
    if (!distinct.has(slot)) distinct.set(slot, piece);
  }
  return [...distinct.values()].reverse();
}

export function placementParams(
  master: string,
  picture: Job,
  jobs: readonly Job[],
  pieces: readonly ReadyPiece[]
) {
  return {
    master,
    ...masterFiles(jobs, picture),
    pieces: pieces.map(({ picture, model, role, cutout, key }) => ({
      id: picture.id,
      model,
      role,
      ...(cutout && { cutout }),
      ...(key && { key })
    }))
  };
}

export interface AssemblyPart {
  id: string;
  role: PieceRole;
  model: string;
  key?: string;
  /** The transparent picture of the piece: the merge reads the colours of hair from it. */
  cutout?: string;
  thumbnail?: string;
  designation: string;
  transform: Transform;
}

export function placedParts(result: unknown, inputs: readonly ReadyPiece[]): AssemblyPart[] {
  if (
    !result ||
    typeof result !== 'object' ||
    !('pieces' in result) ||
    !Array.isArray(result.pieces)
  )
    return [];
  const counts = new Map<string, number>();
  const parts: AssemblyPart[] = [];
  for (const entry of result.pieces) {
    if (!isTransform(entry)) return [];
    const id = (entry as Transform & { id?: unknown }).id;
    const input = inputs.find((piece) => piece.picture.id === id);
    if (!input) return [];
    const index = counts.get(input.picture.id) ?? 0;
    counts.set(input.picture.id, index + 1);
    parts.push({
      id: `${input.picture.id}:${index}`,
      role: input.role,
      model: input.model,
      key: input.key,
      cutout: input.cutout,
      thumbnail: artByRole(input.picture, 'image')?.path,
      designation: input.designation,
      transform: roundTransform(entry)
    });
  }
  return inputs.every((input) => counts.has(input.picture.id)) ? parts : [];
}

export function mergeParams(master: string, parts: readonly AssemblyPart[], atlas: Atlas) {
  return {
    master,
    atlas,
    pieces: parts.map(({ model, role, key, cutout, transform }) => ({
      model,
      role,
      ...(key && { key }),
      ...(cutout && { cutout }),
      matrix: composeTransform(transform)
    }))
  };
}
