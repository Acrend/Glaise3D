// Builders for the parameters of the tasks the interface starts. The shapes follow the
// `params_schema` that each worker publishes.

export const IMAGE_TASK = 'image.generate';
export const IMAGE_EDIT_TASK = 'image.edit';
export const IMAGE_CHARACTER_TASK = 'image.character';
export const IMAGE_VIEW_TASK = 'image.view';
export const IMAGE_PIECE_TASK = 'image.piece';
export const ASSEMBLY_PLACE_TASK = 'assembly.place';
export const ASSEMBLY_MERGE_TASK = 'assembly.merge';
export const SHAPE_TASK = 'shape.generate';
/** Not started with parameters: the interface sends the file itself (see `api.importImage`). */
export const IMPORT_TASK = 'image.import';
export const EXPORT_TASK = 'shape.export';
/** Paints a finished 3D model again from its picture: a new version of the model. */
export const REPAINT_TASK = 'shape.repaint';
/**
 * Projects the picture onto a finished 3D model, as a generation does while it bakes: a new
 * version of the model (ADR 0060).
 */
export const PROJECT_TASK = 'shape.project';
/** A vision model looks at a picture and marks it, criterion by criterion. */
export const REVIEW_TASK = 'image.review';
export const MODEL_REVIEW_TASK = 'model.review';
/**
 * The picture laid onto the head of a character only (ADR 0055): the head is cut and drawn
 * alone, drawn again sharp, then laid back onto the model, which is a new version of it.
 */
export const HEAD_CUT_TASK = 'shape.head_cut';
export const HEAD_IMAGE_TASK = 'image.head';
export const HEAD_PROJECT_TASK = 'shape.head_project';
export const HEAD_TASKS: readonly string[] = [HEAD_CUT_TASK, HEAD_IMAGE_TASK, HEAD_PROJECT_TASK];
/**
 * The head topology study, experimental: the head of a textured model is prepared, drawn over by
 * the image model, then built as an editable all-quad mesh. The model itself is never changed:
 * the study is a result of its own, under the model.
 */
export const TOPOLOGY_PREPARE_TASK = 'shape.topology_prepare';
export const TOPOLOGY_IMAGE_TASK = 'image.topology';
export const TOPOLOGY_BUILD_TASK = 'shape.topology_build';
export const TOPOLOGY_TASKS: readonly string[] = [
  TOPOLOGY_PREPARE_TASK,
  TOPOLOGY_IMAGE_TASK,
  TOPOLOGY_BUILD_TASK
];
/** A skeleton and skin weights for a 3D model. */
export const RIG_TASK = 'rig.generate';
/** A clip, made from a sentence, for a rigged model. */
export const ANIMATION_TASK = 'animation.generate';
/** The tasks whose result is a review, of a picture or of a 3D model. */
export const REVIEW_TASKS: readonly string[] = [REVIEW_TASK, MODEL_REVIEW_TASK];

/** Tasks whose result is a picture, and tasks whose result is a 3D model. */
export const IMAGE_TASKS: readonly string[] = [
  IMAGE_TASK,
  IMPORT_TASK,
  IMAGE_EDIT_TASK,
  IMAGE_CHARACTER_TASK,
  IMAGE_PIECE_TASK,
  IMAGE_VIEW_TASK
];
export const MODEL_TASKS: readonly string[] = [
  SHAPE_TASK,
  EXPORT_TASK,
  REPAINT_TASK,
  PROJECT_TASK,
  HEAD_PROJECT_TASK,
  ASSEMBLY_MERGE_TASK
];
/** The tasks that write a model again with other textures: each is a version of that model. */
export const RETEXTURE_TASKS: readonly string[] = [REPAINT_TASK, PROJECT_TASK, HEAD_PROJECT_TASK];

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
  size: ImageSize | undefined,
  seed?: number
): Record<string, unknown> {
  return {
    prompt: prompt.trim(),
    ...(size && IMAGE_SIZES[size]),
    ...(seed === undefined ? {} : { seed })
  };
}

/**
 * How many images one click may ask for: several let a person keep the best before going 3D.
 * Each one is a job in the queue, so the ceiling keeps one click from filling it for an hour.
 */
export const MAX_BATCH = 16;

/** The number of images typed in the form, or 'invalid' unless it is a whole number in range. */
export function batchCount(text: string): number | 'invalid' {
  const trimmed = text.trim();
  if (!/^\d+$/.test(trimmed)) return 'invalid';
  const count = Number(trimmed);
  return count >= 1 && count <= MAX_BATCH ? count : 'invalid';
}

/**
 * The parameters of `count` images of one prompt. Without a seed each image gets a random one.
 * With a seed they get that seed and the ones after it: the first is the image the seed alone
 * gives, and the whole batch can be made again.
 */
export function imageBatch(
  prompt: string,
  size: ImageSize | undefined,
  seed: number | undefined,
  count: number
): Record<string, unknown>[] {
  return Array.from({ length: count }, (_, index) =>
    imageParams(prompt, size, seed === undefined ? undefined : (seed + index) % (MAX_SEED + 1))
  );
}

/** What the form of the Create panel holds. */
export interface ImageDraft {
  prompt: string;
  size: ImageSize;
  seedText: string;
}

export const EMPTY_DRAFT: ImageDraft = { prompt: '', size: 'square', seedText: '' };

/**
 * The form that would make an image again, read from its job: its prompt, its size, and the
 * seed the worker reports (a job queued without a seed was given one).
 */
export function draftOf(params: unknown, metadata: unknown): ImageDraft {
  const asked = (params ?? {}) as { prompt?: unknown; width?: unknown; height?: unknown };
  const used = (metadata ?? {}) as { seed?: unknown };
  const sizes = Object.entries(IMAGE_SIZES) as [ImageSize, { width: number; height: number }][];
  const size = sizes.find(([, s]) => s.width === asked.width && s.height === asked.height)?.[0];
  const seed = used.seed ?? (params as { seed?: unknown } | null)?.seed;
  return {
    prompt: typeof asked.prompt === 'string' ? asked.prompt : '',
    size: size ?? EMPTY_DRAFT.size,
    seedText: typeof seed === 'number' && Number.isInteger(seed) ? String(seed) : ''
  };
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

/**
 * `model` is the `path` of the model artefact to paint again and `picture` the path of the
 * picture it was made from. The model comes first among the files a job names: the new version
 * descends from the model, not from the picture.
 */
/**
 * The repaint models that paint the base colour only. MV-Adapter paints six colour views and no
 * metal or roughness; the worker ignores `materials` for it, so the card does not offer it.
 */
const COLOUR_ONLY_REPAINTERS: ReadonlySet<string> = new Set(['mv-adapter']);

/** Whether the repaint model `id` can paint metalness and roughness as well as colour. */
export function repaintsMaterials(id: string | undefined): boolean {
  return !id || !COLOUR_ONLY_REPAINTERS.has(id);
}

/**
 * The sides each repaint model can paint its six views at, in pixels, its usual one first (the
 * `SIDES` of the shape worker). Larger views give a sharper texture and need more memory, which
 * the model declares in its `needs`.
 */
const REPAINT_VIEW_SIZES: Readonly<Record<string, readonly number[]>> = {
  ultratex: [1024, 1536, 2048],
  'mv-adapter': [768, 1024]
};

export function repaintViewSizes(id: string | undefined): readonly number[] {
  return (id !== undefined && REPAINT_VIEW_SIZES[id]) || [];
}

/**
 * The view size to ask the repaint model `id` for: `wanted` when it is one of its larger sizes,
 * nothing otherwise. The usual size is not asked for: the worker paints at it by itself, and a
 * size kept from another painter is not passed on to one that does not offer it.
 */
export function repaintViewSize(
  id: string | undefined,
  wanted: number | undefined
): number | undefined {
  return wanted !== undefined && repaintViewSizes(id).indexOf(wanted) > 0 ? wanted : undefined;
}

export function repaintParams(
  model: string,
  picture: string,
  materials: boolean,
  reproject: boolean,
  viewSize?: number
): Record<string, unknown> {
  return {
    source_model: model,
    source_picture: picture,
    materials,
    reproject,
    ...(viewSize !== undefined && { view_size: viewSize })
  };
}

/** Picture formats the control plane accepts, as media types and as file extensions. */
export const PICTURE_TYPES = ['image/png', 'image/jpeg', 'image/webp'] as const;
export const PICTURE_ACCEPT = [...PICTURE_TYPES, '.png', '.jpg', '.jpeg', '.webp'].join(',');

/** The interface can have more translations than the judge can write a review in. */
export function reviewLanguage(locale: string, schema: unknown): string {
  const field = (
    schema as { properties?: { language?: { enum?: unknown; default?: unknown } } } | undefined
  )?.properties?.language;
  if (!Array.isArray(field?.enum)) return locale;
  if (field.enum.includes(locale)) return locale;
  const base = locale.split('-')[0];
  if (base && field.enum.includes(base)) return base;
  return typeof field.default === 'string' && field.enum.includes(field.default)
    ? field.default
    : (field.enum.find((option): option is string => typeof option === 'string') ?? locale);
}

/**
 * `image` is the `path` of an image artefact; `request` is what the picture was asked to show,
 * when a prompt made it; `language` is the one the review should be written in.
 */
export function reviewParams(
  image: string,
  request: string | null,
  language: string
): Record<string, unknown> {
  return { image, language, ...(request ? { request } : {}) };
}

/**
 * `board` is the `path` of the views artefact of a 3D model; `reference` the path of the picture
 * the model was made from and `request` what that picture was asked to show, when they are
 * known; `language` is the one the review should be written in.
 */
export function modelReviewParams(
  board: string,
  reference: string | null,
  request: string | null,
  language: string
): Record<string, unknown> {
  return { board, language, ...(reference ? { reference } : {}), ...(request ? { request } : {}) };
}

/** How many draws a rig and a clip may be given: the best is kept, and more take longer. */
export const RIG_TRIES = [1, 2, 3] as const;
export const ANIMATION_TRIES = [1, 2, 4] as const;
export const MAX_MOVEMENT_LENGTH = 500;

/** A model with more faces than this is heavier than a rig likes: the game preset has 60,000. */
export const RIG_FACE_LIMIT = 60000;

/** `sourceModel` is the path of the source GLB artefact. */
export function rigParams(sourceModel: string, tries: number) {
  return { source_model: sourceModel, tries };
}

/**
 * `rig` is the `path` of a rig artefact and `prompt` says the movement. `download` is only ever
 * sent as true, after the user agreed: absent, the worker refuses to fetch its model.
 */
export function animationParams(
  rig: string,
  prompt: string,
  tries: number,
  loop: boolean,
  download = false
): Record<string, unknown> {
  return { rig, prompt: prompt.trim(), tries, loop, ...(download ? { download: true } : {}) };
}

/** What the form of the Animate card holds. */
export interface AnimationDraft {
  prompt: string;
  tries: number;
  loop: boolean;
}

export const EMPTY_ANIMATION_DRAFT: AnimationDraft = { prompt: '', tries: 1, loop: false };

/** The form that would make a clip again, read from the parameters of its job. */
export function animationDraftOf(params: unknown): AnimationDraft {
  const asked = (params ?? {}) as { prompt?: unknown; tries?: unknown; loop?: unknown };
  const tries = ANIMATION_TRIES.find((option) => option === asked.tries);
  return {
    prompt: typeof asked.prompt === 'string' ? asked.prompt : EMPTY_ANIMATION_DRAFT.prompt,
    tries: tries ?? EMPTY_ANIMATION_DRAFT.tries,
    loop: asked.loop === true
  };
}

/** True when a model of `faceCount` faces is heavy enough that rigging it is not advised. */
export function isHeavyForRig(faceCount: unknown): boolean {
  return typeof faceCount === 'number' && faceCount > RIG_FACE_LIMIT;
}

/** Whether a 3D model reports openings, through which the skin weights of a rig leak. */
export function isOpenForRig(openEdgeCount: unknown): boolean {
  return typeof openEdgeCount === 'number' && openEdgeCount > 0;
}

/** Cuts one garment to a rig at rest, coloured from a generated 3D model of it (ADR 0061). */
export const CLOTH_GARMENT_TASK = 'cloth.garment';
/** Drapes garments on the character of a clip and writes the clip again with them. */
export const CLOTH_SIMULATE_TASK = 'cloth.simulate';
export const CLOTH_NEDO_TASK = 'cloth.nedo';
export const isClothSimulation = (task: string) =>
  task === CLOTH_SIMULATE_TASK || task === CLOTH_NEDO_TASK;
export const CLOTH_TASKS: readonly string[] = [
  CLOTH_GARMENT_TASK,
  CLOTH_SIMULATE_TASK,
  CLOTH_NEDO_TASK
];
