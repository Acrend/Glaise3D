// The placement of a character's pieces outlives the card that asked for it. The "Assemble" card
// is only mounted while its creation is shown on the Image or 3D model tab: the user may open the
// Rig tab, another creation or one of the pieces while the assembly worker runs, and the card is
// then gone. The whole placement (the request on its way, the job, the reading of its result and
// the parts that came back) is kept here, per master picture, so the card finds it again.
import { fileUrl } from '../api/client';
import type { Job } from '../api/types';
import { placedParts, type AssemblyPart, type ReadyPiece } from '../assembly/pieces';
import { artByRole } from '../jobs/inspect';
import { stateLabel } from '../labels';
import { t } from './language.svelte';

export interface Placement {
  /** The request that makes the `assembly.place` job is on its way. */
  sending: boolean;
  /** The `assembly.place` job being waited for. */
  pending?: string;
  /** The result of that job, once ended, is being read. */
  reading: boolean;
  /** The pieces sent with the job: its result names them by picture. */
  inputs: ReadyPiece[];
  /** The parts of the last placement that came back, ready for the editor. */
  placed?: AssemblyPart[];
  /** New parts that no card has shown yet: the next card of this character opens the editor. */
  unseen: boolean;
  failure?: string;
}

const byMaster = $state<Record<string, Placement>>({});

async function partsOf(job: Job, inputs: readonly ReadyPiece[]): Promise<AssemblyPart[]> {
  const result = artByRole(job, 'placement');
  if (!result) throw new Error(t('assemblyLoadFailed'));
  const response = await fetch(fileUrl(result.path));
  if (!response.ok) throw new Error(t('assemblyLoadFailed'));
  const parts = placedParts(await response.json(), inputs);
  if (parts.length < 2) throw new Error(t('assemblyLoadFailed'));
  return parts;
}

export const placements = {
  of(masterId: string): Placement | undefined {
    return byMaster[masterId];
  },

  /** Whether a placement of this character is on its way, running or being read. */
  busy(masterId: string): boolean {
    const placement = byMaster[masterId];
    return (
      !!placement && (placement.sending || placement.pending !== undefined || placement.reading)
    );
  },

  /**
   * Starts a placement with these pieces. Returns false when one is already under way. The last
   * result stays until the new one has arrived.
   */
  send(masterId: string, inputs: ReadyPiece[]): boolean {
    if (this.busy(masterId)) return false;
    const placed = byMaster[masterId]?.placed;
    byMaster[masterId] = { sending: true, reading: false, inputs, placed, unseen: false };
    return true;
  },

  /** Records the job the request made, or that none was made (the reason is shown elsewhere). */
  sent(masterId: string, job: string | undefined) {
    const placement = byMaster[masterId];
    if (!placement) return;
    placement.sending = false;
    placement.pending = job;
  },

  /**
   * Reads the result of the ended job of a placement. Only the job waited for is read, and only
   * once, even when several cards see it end.
   */
  async finish(masterId: string, job: Job) {
    const placement = byMaster[masterId];
    if (!placement || placement.pending !== job.id || placement.reading) return;
    placement.reading = true;
    try {
      if (job.state !== 'succeeded') {
        placement.failure = job.error?.message ?? stateLabel(job.state);
        return;
      }
      placement.placed = await partsOf(job, placement.inputs);
      placement.unseen = true;
    } catch {
      placement.failure = t('assemblyLoadFailed');
    } finally {
      placement.pending = undefined;
      placement.reading = false;
    }
  },

  /** The editor has shown the new parts. */
  seen(masterId: string) {
    const placement = byMaster[masterId];
    if (placement) placement.unseen = false;
  },

  /** Stops waiting for jobs that were deleted; the last parts that came back stay. */
  forgetJobs(ids: readonly string[]) {
    for (const placement of Object.values(byMaster)) {
      if (
        placement.pending !== undefined &&
        ids.includes(placement.pending) &&
        !placement.reading
      ) {
        placement.pending = undefined;
      }
    }
  }
};
