// Short names for the shapes of the API. They are all derived from the generated schema,
// so there is no hand-written copy that could drift from the protocol.
import type { components } from './schema';

type Schemas = components['schemas'];

export type AccessState = Schemas['AccessState'];
export type BudgetOrigin = Schemas['BudgetOrigin'];
export type HuggingFaceState = Schemas['HuggingFaceState'];
export type FilesState = Schemas['FilesState'];
export type MemoryNeed = Schemas['MemoryNeed'];
export type Artefact = Schemas['Artefact'];
export type CommercialUse = Schemas['CommercialUse'];
export type Creation = Schemas['Creation'];
export type CriterionMark = Schemas['CriterionMark'];
export type CreationOrder = Schemas['CreationOrder'];
export type Defect = Schemas['Defect'];
export type EngineInfo = Schemas['EngineInfo'];
export type Engines = Schemas['Engines'];
export type Job = Schemas['Job'];
export type JobState = Schemas['JobState'];
export type Licence = Schemas['Licence'];
export type ModelDescriptor = Schemas['ModelDescriptor'];
export type ModelFilter = Schemas['ModelFilter'];
export type PictureOrigin = Schemas['PictureOrigin'];
export type Placement = Schemas['Placement'];
export type Review = Schemas['Review'];
export type Severity = Schemas['Severity'];
export type StreamEvent = Schemas['Event'];
export type Step = Schemas['Step'];
export type SystemInfo = Schemas['SystemInfo'];
export type TaskDescriptor = Schemas['TaskDescriptor'];
export type TaskInfo = Schemas['TaskInfo'];
export type WorkerInfo = Schemas['WorkerInfo'];
