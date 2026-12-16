---
title: Protocol and API
description: The two contracts of Glaise3D - the worker protocol and the public API - where they are defined, and how to change them.
sidebar:
  order: 2
---

Glaise3D has two contracts, both HTTP and JSON, both at version 1. They are defined once, as Rust
types in the crate `glaise-protocol` ([ADR 0006](../decisions/0006-typed-worker-protocol.md)).
Everything else is generated from them.

| Contract | Between | Generated document |
| --- | --- | --- |
| Worker protocol | The control plane and one model worker | `protocol/worker-v1.openapi.json` |
| Public API | The interface, or any other client, and the control plane | `protocol/api-v1.openapi.json` |

A running control plane also serves the second document at `/api/v1/openapi.json`.

## Worker protocol 1.4

A worker serves one model family, runs one job at a time and keeps its model between jobs. The
control plane decides when a worker runs, parks its model in RAM or unloads it; a worker never
decides that on its own.

| Operation | Purpose |
| --- | --- |
| `GET /v1/manifest` | What the worker offers: tasks with the schema of their parameters, models with their licence and measured memory |
| `GET /v1/status` | Where the model is (GPU, RAM, not loaded) and the current or last job, with its progress |
| `POST /v1/run` | Start a task. Answers at once; the job is followed through `status` |
| `POST /v1/load` | Bring a model to the GPU, as a job |
| `POST /v1/fetch` | Start a `fetch` job to download a model without loading it |
| `POST /v1/files/delete` | Delete, file by file, the cached files of a model that no other installed model of the worker wants; a model reading exactly the same files loses them too (409 when nothing is its own). The worker must be idle and these models out of memory |
| `POST /v1/cancel` | Ask the running job to stop at its next checkpoint |
| `POST /v1/park` | Move the model from VRAM to RAM |
| `POST /v1/unload` | Drop the model from memory |
| `POST /v1/config` | Set the memory limits the worker must respect |

Version 1.2 adds optional `reduced_memory` and `download_mb` to each model. Status can include
the driver's card name, total and free VRAM, and each managed model's file state (`missing`,
`partial` or `complete`) and disk size. The disk size counts only the files the model wants,
including those it shares with another model of the same repository, so `download_mb` minus
`disk_mb` is what is left to fetch. A worker can also report `files_disk_mb`, the space all its
managed files occupy with each shared file counted once, which the interface prefers to adding
the models up. Fetch jobs report their model and progress in status.
The control plane also accepts version 1.1 workers without those fields or operations.

Version 1.3 lets a task run with one of several models
([ADR 0029](../decisions/0029-a-task-runs-with-one-of-several-models.md)): a task lists its
`models`, a run request names its `model`, and a model carries `role`, `variant_of`, `variant`,
`summary` and `access_url`. `config` can carry a `hugging_face_token`
([ADR 0032](../decisions/0032-a-hugging-face-token-entered-in-the-interface.md)).

Version 1.4 lets a model declare `needs`, the figures of its heavier jobs
([ADR 0040](../decisions/0040-a-model-declares-its-memory-per-job-parameter.md)): each entry
names a parameter, a threshold (`at_least`), a full need and an optional reduced need, and
applies to a job whose parameter is a number of at least the threshold. TRELLIS.2 declares
9400 MiB in reduced mode from `resolution` 1536 up.

- **Workers are polled.** The control plane asks for `status` twice a second. A job therefore
  survives a restart of the control plane: it is found again at the next poll. A job that its
  worker no longer knows is reported as `interrupted`, never silently lost.
- **Answers are strict JSON.** `NaN` and `Infinity` are not JSON, and one of them would make the
  whole status unreadable: the Python SDK writes a number that is not finite, such as a measure
  in a result's metadata, as `null`.
- **Files are not sent over HTTP.** The control plane and the workers share a data directory.
  A run request names an output directory inside it; the result lists the files written there.
- **Memory figures travel with the manifest.** The control plane takes the figures that hold for
  the parameters of the job (the largest of the `needs` entries it reaches, or the model's own),
  plans with the full need when it fits the budget and tries the reduced need when declared. It
  sends the effective budget through `/v1/config`. Working workers, including workers fetching
  files, keep their models in place.
- **Only the control plane calls a worker.** A worker has no access control, so it refuses what a
  web page could send: any request with an `Origin` header (403, `forbidden`), which browsers add
  and the control plane never sends, and a POST with a body or a `Content-Type` that is not
  `application/json` (415, `invalid_params`). A page of another site can send a plain-text body
  or a body-less POST without asking first; it cannot do either without `Origin`. A worker listens
  on `127.0.0.1:8000` unless `GLAISE_WORKER_LISTEN` says otherwise; Compose sets `0.0.0.0:8000`
  on its own network, and publishes no worker port
  ([ADR 0043](../decisions/0043-a-worker-answers-only-the-control-plane.md)).

### Several models for one task

The task's `model` is its default. A task may list its supported model IDs in `models`. An
empty or omitted list means the task can only use its default, if it has one. Model descriptors
may include `role` to group interchangeable models, `variant_of` and `variant` to describe a
lighter version such as NF4, and `summary` to explain what the model does well.

Clients select an ID with `params.model` on a job or chain step. The control plane keeps the
choice with the job, validates it when queuing the job or preparing a step, and plans memory
for that model. An invalid choice gives `invalid_params` with the available IDs. The control
plane passes the selected ID as the optional top-level `model` string in `POST /v1/run`.
When that field is omitted, the worker uses the task default. A worker switches away from a
different resident model before loading the one requested. Version 1.2 workers continue to
receive their original run request.

For `rig.generate`, send the GLB path as `source_model` when choosing a rigger. Existing
requests with the GLB path in `model` still use the default rigger. When a chain binds the
GLB to the legacy `model` parameter and also specifies a rigger, the GLB is supplied as
`source_model`.

## Public API

All paths start with `/api/v1`.

| Operation | Purpose |
| --- | --- |
| `GET /access` | Whether a token is required, and whether this client has a session |
| `POST /access` | Give the access token once: answers 204 with a session cookie (none when no token is required) |
| `DELETE /access` | End the session of this client |
| `GET /system` | Version, mode, workers, detected hardware, and the active budget and its origin |
| `PUT /system/budget` | Save a RAM and VRAM budget or clear the saved choice with `{"budget":null}` |
| `POST /workers/{name}/park`, `POST /workers/{name}/unload` | Move an idle worker's model and return its updated status |
| `POST /models/{id}/download` | Start downloading model files and return the worker with HTTP 202 |
| `DELETE /models/{id}/files` | Unload the model if needed, delete its files and return the worker |
| `GET /settings/hugging-face`, `PUT /settings/hugging-face`, `DELETE /settings/hugging-face` | Whether a Hugging Face token is set and where it comes from (it is never given back), set one, forget it |
| `GET /tasks` | Every task a job can be created for |
| `POST /jobs` | Queue a job: a task name, its parameters and, optionally, the steps that follow its success |
| `GET /jobs`, `GET /jobs/{id}` | The latest jobs, or one of them |
| `DELETE /jobs/{id}` | Delete a job, every job made from it, and their files |
| `GET /creations`, `GET /creations/{id}` | The library: each picture with what was made from it, with a text search |
| `POST /jobs/{id}/cancel` | Cancel a queued or running job |
| `POST /imports/image` | Bring a picture in: the body is the file (PNG, JPEG or WebP, 64 MB at most) |
| `GET /imports/prototype`, `POST /imports/prototype` | Whether a library of the prototype is there with how many of its items are already here, and the import of its next items |
| `GET /events` | Live updates as server-sent events (`job`, `workers`, `deleted`) |
| `GET /files/jobs/...` | The files a job produced |

When the control plane was started with an access token
([ADR 0027](../decisions/0027-one-token-opens-the-application-to-another-machine.md)), the three
`/access` routes are the only ones under `/api/v1` served without a session: everything else,
files, events and `openapi.json` included, answers 401 (`unauthorized`). The interface itself and
`/healthz` stay open: they hold nothing private, and the screen that asks for the token needs
them. The right token gives a cookie, `glaise_session` (`HttpOnly`, `SameSite=Strict`, thirty
days, `Secure` when a proxy says the request came over HTTPS), that holds a random session
identifier. Sessions live in the memory of the control plane, sixty-four at most. Five wrong
tokens from one address (the address of the connection, never a forwarded header), or thirty
from all addresses together, within ten minutes, and the next tokens are not compared: the
answer is 429 (`too_many_attempts`) with `Retry-After`, while sessions that already exist keep
working. Gate on or off, a request that is not a plain read (`GET`, `HEAD`, `OPTIONS`) and whose
`Origin` names another host than its `Host` answers 403 (`forbidden`).

System mode is `starting` until every worker has answered, `demo` when one fakes its results,
and `live` otherwise.

The budget is chosen, configured or detected, in that order. Detection uses the first GPU report
taken once no worker has been busy for three seconds and Linux's available RAM, counts the
memory held by workers, and leaves reserves for the rest of the system. It waits for idle
workers because the rig and animation workers run their model in a child process that they do
not report: memory held by a running job would be counted as another program's. Until then a
model job waits in the queue. A simulated GPU comes with 64 GiB of
simulated RAM, so that the demo runs the same on any machine; both are Glaise's alone, so what
its workers hold never changes the detected budget. Clearing a saved choice restores
the configured limits or takes a fresh reading, at once or, while a job runs, when it ends
([ADR 0042](../decisions/0042-the-budget-is-detected-while-no-worker-is-busy.md)).
See [ADR 0024](../decisions/0024-the-memory-budget-is-detected-and-models-are-managed-from-the-interface.md).

The worker and model management routes return 404 for an unknown name or identifier and
409 (`busy`) for a working worker. Downloads appear in `workers` events and worker status.
Clients can refresh `GET /system` on those events and after their own management requests.
Downloads have no creation in the job library.

A job is `queued`, then `running`, then `succeeded`, `failed` or `cancelled`. One GPU job runs
at a time, in arrival order; a job that needs no GPU does not wait behind it.

A picture brought by the user is recorded as a job too: task `image.import`, worker `glaise`,
already `succeeded`, with the picture as its `image` artefact. A file is therefore found, shown
and reused the same way whether a model made it or a person brought it. The control plane names
the stored file itself, from the format it recognises in the first bytes; the name sent by the
client is kept as a fact (`params.file_name`) and never used as a path.

A job may be created with steps (`then`): jobs the control plane creates when it succeeds, each
given one of its files under a parameter the step names. That is how one request asks for a
picture, then its 3D model, its rig and its clips
([ADR 0022](../decisions/0022-a-chain-is-steps-carried-by-a-job.md)). A step may also list more
files of the same job (`files`, a parameter and a role each): a repaint after a generation or an
export is given the model and the cut-out picture (`cut_out`), which both tasks write
([ADR 0056](../decisions/0056-a-chain-step-may-be-given-several-files-of-the-job-before.md)).

Every job says what it was made from: `parent` is the job that wrote the file its parameters name
(the picture of a 3D model, the latent of an export), and `creation` is the first job of that
line. A creation is the set of jobs that share it
([ADR 0018](../decisions/0018-a-creation-is-a-line-of-jobs.md)). `GET /creations` lists the
creations whose first job gave a picture or is still at work. Its parameters add up: `search`
keeps those whose prompt or file name contains the text, `picture` those whose picture was
`generated` or `brought`, `models` those `with` or `without` a finished 3D model, `source`
those drawn from a file of one job, and `sort` orders the list (`updated`, `newest`, `oldest`,
or `mark` for the best reviewed pictures first). The answer holds `limit` creations at most (100
by default, 500 at most) from `offset` on, and `total` says how many the filters let through.

Some pictures are made from a picture and are still an entry of the library of their own: a
picture edited by an instruction, a character taken from a photograph, a piece of a character.
The task says so in the manifest of its worker (`starts_creation`). Such a job has no `parent`
and starts its own creation; it names the job it was drawn from as its `source`, which is a
fact and not a tie: deleting the source leaves it
([ADR 0025](../decisions/0025-a-creation-drawn-from-another-keeps-a-source.md)). The source
cannot be deleted while a job that reads one of its files is queued or running: the answer is
409, as for a job of its own line.

The image worker offers seven tasks. `image.generate` takes a prompt and a `framing` (`auto`,
`object`, `character`, `creature` or `none`) that completes the prompt and decides the format
when no size is given. `image.edit` redraws a picture after an instruction. `image.character`
draws the front view of one person of a photograph, in an A pose, a T pose or the pose of the
photograph; `image.view` draws the back or a side of that front view and stays in its creation.
`image.piece` draws one piece of a character alone (a body, a head, hair, a limb, a garment or
an object), and says in its metadata whether the piece exists twice (`mirror`) and, for hair,
the plain colour (`key`: `green`, `magenta` or `blue`) the head under it was painted with; the
assembly tasks take that name as it is. `image.head` draws the head of a 3D character again,
sharp; it is the middle one of the three jobs that lay the picture onto the head only.
`image.topology` draws over the grey renders of a head topology study, described below.

Those three jobs pass each other a bundle, `head.json` (format `glaise3d.head/1`), that names
their other files: `shape.head_cut` takes a model (`source_model`) and writes the bundle with the
cut (`head_cut`) and the drawing of the head (`head_render`); `image.head` and
`shape.head_project` take the bundle (`head`). The first adds the redrawn picture
(`head_picture`), the second writes the model again, with the same mesh
([ADR 0055](../decisions/0055-the-picture-is-laid-onto-the-head-only-after-the-head-is-drawn-again.md))
but for the eyelids: unless `smooth_eyes` is false, their relief is smoothed where the picture
shows the eyes, and the fact `eyes` says whether it was done, or why not
([ADR 0062](../decisions/0062-the-eyelids-of-a-redrawn-head-are-smoothed-before-it-is-laid.md)).

The head topology study, opt-in and experimental, makes an editable all-quad mesh of the head of
a model beside it, in three jobs that pass each other a bundle, `topology.json` (format
`glaise3d.topology/1`), in the same way
([ADR 0068](../decisions/0068-the-quads-of-a-head-follow-drawings-of-the-image-model.md)).
`shape.topology_prepare` takes a model (`model`) and writes the bundle (`topology`), the cameras
(`topology_settings`), the depth buffers and the disk the head is flattened onto
(`topology_data`), the textured front picture (`topology_face`) and the grey renders the image
model draws over (`topology_render`); the bundle lists the drawings asked for. `image.topology`
takes the bundle (`topology`) and a `seed` (0 unless given), draws each of them (`topology_drawing`)
and writes the bundle again with its drawings. `shape.topology_build` takes that bundle and,
optionally, the ring windows to use instead of those it proposes from the face (`rings`, each
with its name, view, drawing, centre, axes, tilt, grid and scales, in pixels of the 1024-pixel
views, and `disabled`); it writes the mesh (`topology_mesh`, `head_quads.obj`), its report
(`topology_report`, format `glaise3d.topology-report/1`) and the drawings with the windows on
them (`topology_windows`). Both shape tasks run on the CPU lane. When a window leaves the model,
two windows overlap or the mesh fails the geometry checks, the job succeeds without a mesh: the
`refusal` of the report says why, and its windows can be corrected and sent back. A study that
cannot be made at all fails its job. Both sentences name the stage, and the view when there is one.

The two tasks of the shape worker take, beside a preset, a number of faces (`faces`, from 2,000
to 4,000,000), `normal_map` (the detail the reduction loses is baked into a normal map) and
`straighten` (the model is turned to face the front, by its symmetry). The last two are on
unless told otherwise. Fine settings are neutral unless given: `texture_size` (1024, 2048 or
4096), `smoothing` (0 to 40 passes that remove the grain of the voxels), `sharpness` (0 to 1,
on the base colour texture) and `crisp_metal` (an undecided metal map is pushed to metal or not
metal). A generation also takes `geometry_steps` (4 to 50, the model's own is 12) and
`geometry_guidance` (1 to 12, the model's own is 7.5); the texture keeps the model's sampling.
Both, and `shape.repaint` and `shape.project`, take `rasteriser`: what draws the textures, the
views and the projection of the picture, the worker's own or nvdiffrast where the worker holds it
([ADR 0039](../decisions/0039-nvdiffrast-may-be-added-by-who-builds-the-worker.md)).

Three more tasks of the shape worker write a model again with other textures, the mesh kept:
`shape.repaint` paints every side, `shape.project` projects the picture where it sees the
surface, and `shape.head_project` lays the redrawn head. The first two take the model
(`source_model`) and the picture it was made from (`source_picture`). A repaint also takes
`view_size`, the side of its six painted views in pixels, among those its painter offers
(UltraTex 1024, 1536 or 2048, MV-Adapter 768 or 1024; left out, the first): larger views give a
sharper texture, and the painter declares the memory they take as `needs` of that parameter. A
projection whose picture does not fit the model succeeds with the texture unchanged and says so
in its `reprojection` fact, as an export does. Every task that writes a
model also writes the cut-out picture beside it, as its `cut_out` artefact, so these tasks follow
one another in a chain in any order
([ADR 0060](../decisions/0060-the-textures-of-a-model-are-post-processed-by-steps-run-in-the-order-chosen.md)).

A library of the prototype is imported as finished jobs
([ADR 0026](../decisions/0026-a-prototype-library-is-imported-as-finished-jobs.md)). The folder
is named by `GLAISE_PROTOTYPE_LIBRARY` and only ever read. `POST /imports/prototype` imports
the next items (ten by default, fifty at most) and says how many remain: a client calls it
until none does. Each picture, 3D model, rig and clip of an item becomes a job of the worker
`glaise` with the task that would have made it, its file copied, and `imported_from` in its
metadata; an item already here is never imported twice.

A quality review is a job like the others
([ADR 0019](../decisions/0019-the-judge-is-a-worker-around-llama-cpp.md)): the task `image.review`
names a picture, and its result carries no file but a `Review` under `metadata.review`. A
`Review` has a `score` from 0 to 100, a mark from 0 to 10 and a finding for each criterion (no
mark when the criterion does not apply), the defects found with their severity (`blocking`,
`major`, `minor`), a description, a summary and the language they are written in. The score is
the weighted mean of the marks, capped at 65 by a major defect and at 35 by a blocking one. A
review advises: the control plane reads it for one thing only, to put the best marks first when
a person asks for that order of the library, and nothing is hidden or refused because of it.

A 3D model is reviewed on pictures of it
([ADR 0020](../decisions/0020-the-maker-of-a-model-draws-its-views.md)). Every export writes,
beside the model, an artefact of role `views`: one PNG board that shows the model from six sides
with its colours, then in plain clay. The task `model.review` names a board, optionally the
picture the model was made from, and answers with a `Review` on the criteria of a model.

Both review tasks accept an optional `params.model` in `POST /api/v1/jobs`. The default is
`qwen3.5-9b`. Choose `gemma-4-12b` or `qwen3.8-27b` for another opinion. The judge worker stops
the current llama.cpp server before loading a different judge.

Errors carry a stable `code` for programs (`invalid_params`, `not_found`, `conflict`, `busy`,
`out_of_memory`, `model_missing`, `worker_unavailable`, `interrupted`, `unauthorized`,
`forbidden`, `too_many_attempts`, `internal`) and a `message` for people. `unauthorized`,
`forbidden` and `too_many_attempts` come from the access gate: only the control plane answers
them.

`model_missing` is how a model asks before it is downloaded
([ADR 0021](../decisions/0021-rig-and-animation-workers.md)). A task whose model forbids
commercial use takes a boolean parameter `download`, false by default. When the files of the
model are not on the machine and `download` is false, the job fails at once with this code; the
interface shows the licence and offers to start the same task again with `download` true. The
code came with version 1.1 of the worker protocol. Asking for a download in the Models window
also grants consent after showing the licence.

The same record defines the tasks of the rig and animation workers. `rig.generate` takes the
path of a GLB model and writes the artefacts `rig` (the model with a skeleton and skin weights)
and `fbx`; `animation.generate` takes the path of a rig and a sentence, and writes `animation`
(the rig with one clip) and `fbx`.

The assembly worker has no model; its two tasks run on the CPU lane. `assembly.place` takes the
picture of a character (`master`, and optionally its cutout `master_cutout` and a one-block model
`block`) and the GLB of each of its pieces with their role, and writes `placement` (a JSON file:
per piece a position, a rotation, a scale, a 4x4 matrix row by row and a note, plus a mirrored
twin for an arm, a hand or a foot, and what was measured). `assembly.merge` takes 2 to 12 GLB
files, each with an optional 4x4 matrix, and writes `model`: one GLB with one mesh, one material
and one texture atlas, and `views`, the same board of six views, in colour then in clay, as the
shape worker writes (drawn with NumPy alone). A parameter can hold a list of objects; a path
inside them is checked like any other.

## Changing a contract

1. Edit the types in `crates/glaise-protocol`.
2. Run `task protocol:generate`. It rewrites both OpenAPI documents, the TypeScript types under
   `ui/src/lib/api/` and the Python types in the worker SDK.
3. Commit the generated files with the change. CI fails when they are out of date, and reviewers
   read the difference in `protocol/` to see what the change does to the contract.

Adding a field is a minor change. Removing or renaming one, or changing its meaning, is a major
change: it needs a new version of the paths (`/v2/...`) and a decision record.

## The simulated worker

`glaise-mock-worker` implements the worker protocol in full, with simulated durations and small
real files (an SVG picture, a binary glTF model, the same model with a chain of bones and a clip
that rocks them) or ready-made answers (three reviews, chosen by the path of the picture). Its
animation profile asks before its pretended download, as the real worker does. It is what the
demo runs and what the tests of the control plane drive, so the code path that is tested is the
one that ships. A real worker replaces it by answering the same operations.
