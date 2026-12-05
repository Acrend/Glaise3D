// Builders for the parameters of the tasks the interface starts. The shapes follow the
// `params_schema` that each worker publishes.

export const IMAGE_TASK = 'image.generate';
export const SHAPE_TASK = 'shape.generate';
/** Not started with parameters: the interface sends the file itself (see `api.importImage`). */
export const IMPORT_TASK = 'image.import';
export const EXPORT_TASK = 'shape.export';

/** Tasks whose result is a picture, and tasks whose result is a 3D model. */
export const IMAGE_TASKS: readonly string[] = [IMAGE_TASK, IMPORT_TASK];
export const MODEL_TASKS: readonly string[] = [SHAPE_TASK, EXPORT_TASK];

/** Image sizes offered to the user, as width and height in pixels. */
export const IMAGE_SIZES = {
  square: { width: 1024, height: 1024 },
  portrait: { width: 832, height: 1216 },
  landscape: { width: 1216, height: 832 }
} as const;
export type ImageSize = keyof typeof IMAGE_SIZES;

export const RESOLUTIONS = [512, 1024, 1536] as const;
export type Resolution = (typeof RESOLUTIONS)[number];

/** Seeds are 32-bit: larger numbers lose precision in JavaScript and would not reproduce a result. */
export const MAX_SEED = 4294967295;

/** Reads the seed field: empty means "random" (undefined), anything but a whole number is invalid. */
export function parseSeed(text: string): { seed?: number } | 'invalid' {
  const trimmed = text.trim();
  if (trimmed === '') return {};
  const seed = Number(trimmed);
  return Number.isInteger(seed) && seed >= 0 && seed <= MAX_SEED ? { seed } : 'invalid';
}

export function imageParams(
  prompt: string,
  size: ImageSize,
  seed?: number
): Record<string, unknown> {
  return { prompt: prompt.trim(), ...IMAGE_SIZES[size], ...(seed === undefined ? {} : { seed }) };
}

/**
 * How heavy the exported file is: `all_round` keeps the detail (500,000 triangles, 4K textures),
 * `game` is light enough for a real-time engine (60,000 triangles, 2K textures).
 */
export const PRESETS = ['all_round', 'game'] as const;
export type Preset = (typeof PRESETS)[number];

/** `image` is the `path` of an image artefact. */
export function shapeParams(
  image: string,
  resolution: Resolution,
  preset: Preset
): Record<string, unknown> {
  return { image, resolution, preset };
}

/** The preset to suggest for an export of a model made with `used`: the one it was not made with. */
export function otherPreset(used: unknown): Preset {
  return used === 'game' ? 'all_round' : 'game';
}

/** `latent` is the `path` of the latent artefact a generation kept; see `latentOf`. */
export function exportParams(latent: string, preset: Preset): Record<string, unknown> {
  return { latent, preset };
}

/** Picture formats the control plane accepts, as media types and as file extensions. */
export const PICTURE_TYPES = ['image/png', 'image/jpeg', 'image/webp'] as const;
export const PICTURE_ACCEPT = [...PICTURE_TYPES, '.png', '.jpg', '.jpeg', '.webp'].join(',');
