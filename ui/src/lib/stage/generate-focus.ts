import type { Job } from '../api/types';

/**
 * What the generation panel opens on. Without a focus it makes a new creation from a prompt or a
 * picture; with one it continues a creation: the 3D model of a finished picture (with its rig and
 * clips), or the rig and clips of a finished 3D model. Only the sections that apply are shown.
 */
export type GenerateFocus = { kind: 'model'; picture: Job } | { kind: 'rig'; model: Job };
