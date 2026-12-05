// Short names for the shapes of the API. They are all derived from the generated schema,
// so there is no hand-written copy that could drift from the protocol.
import type { components } from './schema';

type Schemas = components['schemas'];

export type Artefact = Schemas['Artefact'];
export type CommercialUse = Schemas['CommercialUse'];
export type Creation = Schemas['Creation'];
export type Job = Schemas['Job'];
export type JobState = Schemas['JobState'];
export type Licence = Schemas['Licence'];
export type ModelDescriptor = Schemas['ModelDescriptor'];
export type Placement = Schemas['Placement'];
export type StreamEvent = Schemas['Event'];
export type SystemInfo = Schemas['SystemInfo'];
export type TaskInfo = Schemas['TaskInfo'];
export type WorkerInfo = Schemas['WorkerInfo'];
