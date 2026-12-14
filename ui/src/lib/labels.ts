// Words for the states and tasks of jobs. Kept apart from the components because the history,
// the stage and the identity card all need them.
import type { Job, JobState, Severity, Step } from './api/types';
import type { Framing } from './jobs/framing';
import {
  roleOf,
  textParam,
  viewOf,
  type CharacterView,
  type PieceRole
} from './jobs/derived-pictures';
import { planSummary, type PlanKind } from './jobs/chain';
import { formatDuration } from './format';
import { reprojectionAccepted } from './jobs/facts';
import { jobFileName, jobPrompt, modelJobAt, sourceJobOf } from './jobs/inspect';
import {
  ANIMATION_TASK,
  ASSEMBLY_MERGE_TASK,
  IMAGE_CHARACTER_TASK,
  IMAGE_EDIT_TASK,
  IMAGE_PIECE_TASK,
  IMAGE_VIEW_TASK,
  EXPORT_TASK,
  HEAD_PROJECT_TASK,
  IMPORT_TASK,
  MODEL_REVIEW_TASK,
  PROJECT_TASK,
  REPAINT_TASK,
  REVIEW_TASKS,
  RIG_TASK,
  SHAPE_TASK,
  type Preset
} from './jobs/params';
import { reviewOf, reviewedModelOf, type Verdict } from './jobs/review';
import type { MessageKey } from './i18n';
import { language, t } from './state/language.svelte';

const STATE_KEYS = {
  queued: 'stateQueued',
  running: 'stateRunning',
  succeeded: 'stateSucceeded',
  failed: 'stateFailed',
  cancelled: 'stateCancelled',
  interrupted: 'stateInterrupted'
} as const satisfies Record<JobState, MessageKey>;

const TASK_KEYS: Record<string, MessageKey> = {
  'image.generate': 'taskImageGenerate',
  'image.import': 'taskImageImport',
  'image.edit': 'taskImageEdit',
  'image.character': 'taskImageCharacter',
  'image.view': 'taskImageView',
  'image.piece': 'taskImagePiece',
  'assembly.place': 'taskAssemblyPlace',
  'assembly.merge': 'taskAssemblyMerge',
  'shape.generate': 'taskShapeGenerate',
  'shape.export': 'taskShapeExport',
  'shape.repaint': 'taskShapeRepaint',
  'shape.project': 'taskShapeProject',
  'shape.head_cut': 'taskShapeHeadCut',
  'image.head': 'taskImageHead',
  'shape.head_project': 'taskShapeHeadProject',
  'shape.topology_prepare': 'taskTopologyPrepare',
  'image.topology': 'taskTopologyImage',
  'shape.topology_build': 'taskTopologyBuild',
  'image.review': 'taskImageReview',
  'model.review': 'taskModelReview',
  'rig.generate': 'taskRigGenerate',
  'animation.generate': 'taskAnimationGenerate',
  'cloth.garment': 'taskClothGarment',
  'cloth.nedo': 'taskClothNedo',
  'cloth.simulate': 'taskClothSimulate'
};

export const FRAMING_LABELS: Record<Framing, MessageKey> = {
  auto: 'framingAuto',
  object: 'framingObject',
  character: 'framingCharacter',
  creature: 'framingCreature',
  none: 'framingNone'
};

export const VIEW_LABELS: Record<CharacterView | 'front', MessageKey> = {
  front: 'viewFront',
  back: 'viewBack',
  left: 'viewLeft',
  right: 'viewRight'
};

export const PIECE_LABELS: Record<PieceRole, MessageKey> = {
  body: 'pieceBody',
  head_hair: 'pieceHeadHair',
  head: 'pieceHead',
  hair: 'pieceHair',
  torso: 'pieceTorso',
  legs: 'pieceLegs',
  arm: 'pieceArm',
  hand: 'pieceHand',
  foot: 'pieceFoot',
  garment: 'pieceGarment',
  object: 'pieceObject'
};

/** The criteria of a review that have a name here; another one is shown by its key. */
const CRITERION_KEYS: Record<string, MessageKey> = {
  anatomy: 'criterionAnatomy',
  structure: 'criterionStructure',
  cleanliness: 'criterionCleanliness',
  fidelity: 'criterionFidelity',
  ready_for_3d: 'criterionReadyFor3d',
  geometry: 'criterionGeometry',
  all_sides: 'criterionAllSides',
  textures: 'criterionTextures'
};

const SEVERITY_KEYS = {
  blocking: 'severityBlocking',
  major: 'severityMajor',
  minor: 'severityMinor'
} as const satisfies Record<Severity, MessageKey>;

const VERDICT_KEYS = {
  good: 'verdictGood',
  fair: 'verdictFair',
  poor: 'verdictPoor'
} as const satisfies Record<Verdict, MessageKey>;

/**
 * The name of a criterion. `ofModel` says the review is about a 3D model: its fidelity is to the
 * picture it was made from, not to a request.
 */
export function criterionLabel(key: string, ofModel = false): string {
  if (ofModel && key === 'fidelity') return t('criterionFidelityToPicture');
  const message = CRITERION_KEYS[key];
  return message ? t(message) : key;
}

export const severityLabel = (severity: Severity) => t(SEVERITY_KEYS[severity]);
export const verdictLabel = (verdict: Verdict) => t(VERDICT_KEYS[verdict]);

/** The export presets: the long text of the forms, and the short name used inside a sentence. */
export const PRESET_LABELS: Record<Preset, MessageKey> = {
  all_round: 'presetAllRound',
  game: 'presetGame'
};
const PRESET_NAMES: Record<Preset, MessageKey> = {
  all_round: 'presetNameAllRound',
  game: 'presetNameGame'
};

export const stateLabel = (state: JobState) => t(STATE_KEYS[state]);

export function jobProgressLabel(label: string): string {
  return label === 'Settling the garment under gravity' ||
    label === 'Settling the top under gravity'
    ? t('garmentSettling')
    : label;
}

/** A task we have no word for is shown by its name, which is readable enough (`audio.generate`). */
export function taskLabel(task: string): string {
  const key = TASK_KEYS[task];
  return key ? t(key) : task;
}

/** The short name of the export preset a job asked for, when it names one we know. */
function presetName(job: Job): string | null {
  const { preset } = job.params as { preset?: unknown };
  return preset === 'all_round' || preset === 'game' ? t(PRESET_NAMES[preset]) : null;
}

/**
 * What tells the jobs of one creation apart, shown in its line: the settings of a 3D job, the
 * mark of a review. Null for a job that has none worth showing (a picture is alone at the top
 * of its line).
 */
export function variantLabel(job: Job): string | null {
  if (job.task === ASSEMBLY_MERGE_TASK) return t('assembled');
  if (REVIEW_TASKS.includes(job.task)) {
    const review = reviewOf(job);
    return review ? t('reviewScore', { score: review.score }) : null;
  }
  if (job.task === RIG_TASK) {
    const bones = job.result?.metadata.bone_count;
    return typeof bones === 'number' ? t('variantBones', { count: bones }) : null;
  }
  if (job.task === ANIMATION_TASK) {
    const seconds = job.result?.metadata.duration_s;
    if (typeof seconds !== 'number') return null;
    return t('variantClip', { duration: formatDuration(seconds * 1000, language.current) });
  }
  const preset = presetName(job);
  if (job.task === EXPORT_TASK) return preset ? t('variantPreset', { preset }) : null;
  if (job.task === REPAINT_TASK) return t('variantRepainted');
  if (job.task === PROJECT_TASK) {
    // A picture that did not fit the model was left out: the version is the model as it was.
    const left = reprojectionAccepted(job.result?.metadata.reprojection) === false;
    return t(left ? 'variantProjectionLeftOut' : 'variantProjected');
  }
  if (job.task === HEAD_PROJECT_TASK) return t('variantHead');
  if (job.task !== SHAPE_TASK) return null;
  const { resolution } = job.params as { resolution?: unknown };
  if (typeof resolution !== 'number') return preset ? t('variantPreset', { preset }) : null;
  return preset
    ? t('variantShape', { resolution, preset })
    : t('variantResolution', { resolution });
}

/**
 * One line that tells jobs of the same task apart: the prompt, the name of an imported file, or
 * for a 3D model the prompt (or file name) of its image.
 */
export function jobSummary(job: Job, jobs: readonly Job[]): string {
  if (job.task === ASSEMBLY_MERGE_TASK) return t('assembled');
  if (job.task === IMAGE_EDIT_TASK) return textParam(job, 'instruction') || taskLabel(job.task);
  if (job.task === IMAGE_CHARACTER_TASK) return textParam(job, 'subject') || t('framingCharacter');
  if (job.task === IMAGE_VIEW_TASK) return t(VIEW_LABELS[viewOf(job)]);
  if (job.task === IMAGE_PIECE_TASK) {
    const role = roleOf(job);
    const label = role ? t(PIECE_LABELS[role]) : taskLabel(job.task);
    const master = jobs.find((candidate) => candidate.id === job.source) ?? sourceJobOf(job, jobs);
    return master ? t('pieceTitle', { role: label, master: jobSummary(master, jobs) }) : label;
  }
  if (job.task === EXPORT_TASK) {
    const preset = presetName(job);
    return preset ? t('historyExported', { preset }) : t('historyExportedPlain');
  }
  if (job.task === REPAINT_TASK) return t('historyRepainted');
  if (job.task === PROJECT_TASK) return t('historyProjected');
  if (job.task === RIG_TASK) {
    // Named like the model it was made from, when that model is among the loaded jobs.
    const model = modelJobAt(job.params.source_model ?? job.params.model, jobs);
    return model ? jobSummary(model, jobs) : t('historyOfModel');
  }
  const own = jobPrompt(job);
  if (own) return own;
  if (job.task === MODEL_REVIEW_TASK) {
    // Named like the model it judged, when that model is among the loaded jobs.
    const model = reviewedModelOf(job, jobs);
    return model ? jobSummary(model, jobs) : t('historyOfModel');
  }
  if (job.task === IMPORT_TASK) return jobFileName(job) ?? t('historyNoFileName');
  const source = sourceJobOf(job, jobs);
  if (source) {
    if (
      [IMAGE_EDIT_TASK, IMAGE_CHARACTER_TASK, IMAGE_VIEW_TASK, IMAGE_PIECE_TASK].includes(
        source.task
      )
    )
      return jobSummary(source, jobs);
    const prompt = jobPrompt(source);
    if (prompt) return t('historyFromImage', { prompt });
    const name = jobFileName(source);
    if (name) return t('historyFromPicture', { name });
    return t('historyFromImagePlain');
  }
  // Made from a picture whose job is not among the loaded ones (an old picture, a new review).
  const { image } = job.params as { image?: unknown };
  return typeof image === 'string' ? t('historyFromImagePlain') : t('historyNoPrompt');
}

/** How the summary of a chain names one or several of each kind of thing it makes. */
const CHAIN_KEYS = {
  model: ['chainModelOne', 'chainModelMany'],
  projection: ['chainProjectionOne', 'chainProjectionMany'],
  head: ['chainHeadOne', 'chainHeadMany'],
  repaint: ['chainRepaintOne', 'chainRepaintMany'],
  rig: ['chainRigOne', 'chainRigMany'],
  clip: ['chainClipOne', 'chainClipMany'],
  study: ['chainStudyOne', 'chainStudyMany']
} as const satisfies Record<PlanKind, readonly [MessageKey, MessageKey]>;

/** The localized continuation of a job, shared by the composer and progress displays. */
export function chainSummary(steps?: Step[]): string | null {
  const items = planSummary(steps).map(({ kind, count }) =>
    t(CHAIN_KEYS[kind][count === 1 ? 0 : 1], { count })
  );
  if (!items.length) return null;
  const list = new Intl.ListFormat(language.current, { type: 'unit' }).format(items);
  return t('chainSummary', { steps: list });
}
