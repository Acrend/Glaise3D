// English catalogue: the source of truth. `fr.ts` must have exactly the same keys,
// so a missing translation fails the type check instead of showing up in front of a user.
// Texts with `{name}` placeholders are filled in by `translate`.
export const en = {
  appTitle: 'Glaise3D studio',

  // Header
  brandName: 'Glaise3D',
  demoBadge: 'Demo',
  demoExplanation:
    'Demo mode: the results are simulated. No AI model runs and the image and the 3D model are placeholders.',
  workersLabel: 'Workers',
  workerUnreachable: 'unreachable',
  workerIdle: 'idle',
  workerWorking: 'working',
  placementGpu: 'model on GPU',
  placementRam: 'model in RAM',
  placementNone: 'model not loaded',
  languageLabel: 'Language',
  versionLabel: 'Version {version}',
  connectionLost: 'Connection to the server lost. Trying again…',

  // Create panel
  createTitle: 'Create',
  promptLabel: 'Prompt',
  promptPlaceholder: 'A glazed ceramic teapot in deep blue, studio light',
  sizeLegend: 'Size',
  sizeSquare: 'Square, 1024 × 1024',
  sizePortrait: 'Portrait, 832 × 1216',
  sizeLandscape: 'Landscape, 1216 × 832',
  seedLabel: 'Seed (optional)',
  seedHint: 'Leave empty for a random seed, or enter a whole number from 0 to 4294967295.',
  seedInvalid: 'The seed must be a whole number from 0 to 4294967295.',
  generateImage: 'Generate image',
  promptRequired: 'Write a prompt to generate an image.',
  noWorkerForTask: 'No worker offers this task right now. Check that the workers are running.',

  // Stage
  stageTitle: 'Result',
  stageEmptyTitle: 'Nothing selected',
  stageEmpty: 'Write a prompt and generate an image, or pick a job in the history.',
  stateQueued: 'Waiting',
  stateRunning: 'Running',
  stateSucceeded: 'Done',
  stateFailed: 'Failed',
  stateCancelled: 'Cancelled',
  stateInterrupted: 'Interrupted',
  queuedExplanation: 'This job is waiting for its turn: only one GPU job runs at a time.',
  progressLabel: 'Progress',
  stepCounter: 'Step {step} of {total}',
  cancel: 'Cancel',
  cancelling: 'Cancelling…',
  imageAlt: 'Generated image for: {prompt}',
  imageAltPlain: 'Generated image',
  makeModel: 'Make 3D model',
  resolutionLabel: 'Resolution',
  presetLabel: 'Export',
  presetAllRound: 'All-round: 500k triangles, 4K textures',
  presetGame: 'Game: 60k triangles, 2K textures',
  noWorkerForModel: 'No worker offers 3D model generation right now.',
  modelReady: '3D model ready',
  fileSize: 'File size',
  downloadModel: 'Download GLB',
  factsTitle: 'Facts',
  failedText: 'This job failed.',
  cancelledText: 'This job was cancelled.',
  interruptedText: 'The server stopped while this job was running.',
  noErrorDetails: 'The server gave no details.',

  // 3D viewer
  viewerTitle: 'Model viewer',
  viewerLabel: '3D view of the model. Drag to rotate, scroll to zoom.',
  viewerLoading: 'Loading the model…',
  viewerNoWebgl: 'This browser cannot show 3D. You can still download the model.',
  viewerLoadFailed: 'The model could not be displayed. You can still download it.',
  viewerHelp: 'Drag to rotate, scroll to zoom, right-click or Shift and drag to move.',
  viewModeGroup: 'Display mode',
  viewModeTextured: 'Textured',
  viewModeColour: 'Colour',
  viewModeClay: 'Clay',
  viewModeWireframe: 'Wireframe',
  viewResetView: 'Reset view',

  // Facts recorded with a result (`result.metadata`); other keys are shown as received
  metaSeed: 'Seed',
  metaResolution: 'Resolution',
  metaWidth: 'Width',
  metaHeight: 'Height',
  metaFaces: 'Faces',
  metaVertices: 'Vertices',
  metaSourceImage: 'Source image',
  metaPreset: 'Export',
  metaTextureSize: 'Texture size',

  // Identity card
  detailsTitle: 'Identity card',
  detailsModel: 'Model',
  detailsLicence: 'Licence',
  detailsMeasure: 'Measured cost',
  measureDuration: 'Duration',
  measureVram: 'GPU memory peak',
  measureRam: 'RAM peak',
  commercialAllowed: 'Commercial use: allowed',
  commercialConditional: 'Commercial use: conditions apply',
  commercialForbidden: 'Commercial use: forbidden',
  licenceLink: 'Read the licence',
  modelUnknown: 'The model used for this job is not known.',
  unitMebibyte: 'MiB',
  unitGibibyte: 'GiB',

  // History
  historyTitle: 'History',
  historyEmpty: 'No job yet.',
  historyFromImage: 'From the image "{prompt}"',
  historyFromImagePlain: 'From an image',
  historyNoPrompt: 'No prompt',

  // Tasks
  taskImageGenerate: 'Image',
  taskShapeGenerate: '3D model',

  // Errors shown to the user when a request fails
  errorLoad: 'Could not load the data from the server.',
  errorCreate: 'Could not create the job.',
  errorCancel: 'Could not cancel the job.'
};

export type Messages = typeof en;
export type MessageKey = keyof Messages;
