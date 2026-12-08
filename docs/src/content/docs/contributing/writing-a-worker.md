---
title: Writing a worker
description: How to build a model worker on the Python SDK - what you write, what the SDK does, how to run and test it, and the rules.
sidebar:
  order: 4
---

A worker is a small HTTP server that runs one kind of model for the control plane, following the
[worker protocol](../architecture/protocol.md). The Python SDK (`workers/sdk`, package
`glaise_worker`) implements that protocol for you with the standard library only, so it installs
next to any pinned model environment ([ADR 0016](../decisions/0016-worker-sdk-without-dependencies.md)).

## What you write

The complete example is [`workers/examples/demo_worker.py`](https://github.com/Acrend/Glaise3D/blob/main/workers/examples/demo_worker.py).
It reduces to four pieces.

**Parameters**, as a dataclass. The SDK turns it into the JSON Schema of the manifest and checks
every request against it before a job starts.

```python
@dataclass
class GenerateParams:
    prompt: str = field(metadata={"min_length": 1, "description": "What to draw"})
    width: int = field(default=512, metadata={"minimum": 64, "maximum": 2048})
    seed: int | None = field(default=None, metadata={"minimum": 0, "maximum": 4294967295})
```

Supported types: `str`, `int`, `float`, `bool`, `Literal[...]`, `X | None`, `list[X]` of those, and
another dataclass, checked the same way (a list of objects is `list[Piece]`).
Metadata keys: `description`, `minimum`, `maximum`, `multiple_of`, `min_length`, `max_length`. A
field without a default is required. Anything else needs a decision record first.

**The worker**: a name, the models it can load with their measured memory and licence, and three
memory operations.

```python
class ImageWorker(Worker):
    name = "image"
    models = [Model(id="flux-3-klein", title="FLUX 3 Klein", vram_mb=11800, ram_mb=40000,
                    parked_ram_mb=20000,
                    licence=Licence(name="FLUX Non-Commercial License", commercial_use="conditional"))]

    def load(self, model, job): ...  # bring the model to the GPU, from RAM or from disk
    def park(self): ...              # GPU -> RAM
    def unload(self): ...            # drop it
```

When a parameter changes the peak, declare the heavier jobs as `needs`: figures that hold from
a value of the parameter up, measured like the others
([ADR 0040](../decisions/0040-a-model-declares-its-memory-per-job-parameter.md)). The control
plane plans each job with the largest figures among the entries its parameters reach.

```python
Model(..., vram_mb=15500, ram_mb=37500, reduced_vram_mb=5800, reduced_ram_mb=37500,
      needs=(Need("resolution", 1536, vram_mb=15500, ram_mb=37500,
                  reduced_vram_mb=9400, reduced_ram_mb=37500),))
```

**A task**: a method with the parameters and the job. It reports progress, writes files into
`job.output_dir` and returns a result.

```python
    @task("image.generate", title="Generate an image", model="flux-3-klein")
    def generate(self, params: GenerateParams, job: Job) -> Result:
        job.progress("sampling", "Sampling", step=3, total=20, fraction=0.4)
        path = job.output_dir / "image.png"
        ...
        return job.result(artefacts=[job.artefact("image", path, "image/png")], metadata={"seed": 7})
```

**An entry point**: `serve(ImageWorker())`. It reads `GLAISE_WORKER_LISTEN` (default
`127.0.0.1:8000`, this machine only) and `GLAISE_DATA_DIR`. A worker has no access control: its
image sets `GLAISE_WORKER_LISTEN=0.0.0.0:8000` so that the control plane reaches it over the
Compose network, whose ports are not published. Run on your own machine, keep the default.

### Several models for one task

Declare each model in the worker's `models` list, and pass the selectable IDs to the task.

```python
@task("image.generate", title="Generate an image", models=("image-base", "image-nf4"))
def generate(self, params: GenerateParams, job: Job) -> Result:
    ...
```

The first ID is the default. To choose another default, pass it as `model` and include it in
`models`. The SDK adds the optional `model` selector to the parameter schema and strips it before
building the dataclass. Use a distinct name for inputs such as a source GLB. The handler can
read the selected `Model` as `job.model`, and `load(model, job)` receives the same model. If the
worker holds another model, the SDK calls `unload()` before calling `load()`.

Set `role` on interchangeable models, such as `image`, and use `summary` for one sentence about
what each model does well. A lighter model can also declare `variant_of="image-base"` and
`variant="nf4"`. See the [demo worker](https://github.com/Acrend/Glaise3D/blob/main/workers/examples/demo_worker.py)
for both declarations.

## What the SDK does for you

- Serves the ten operations, with errors as an HTTP status and an `ErrorInfo` body. A stack
  trace never reaches the client; it goes to the log.
- Builds the manifest from the class and refuses bad parameters (unknown key, missing, wrong type,
  out of range) with `invalid_params` and a message that names the field.
- Runs one job at a time on its own thread and answers `409 conflict` to anything that would
  change a busy worker. Cancellation is always acknowledged.
- Tracks where the model is (`gpu`, `ram`, `none`). Before a task whose model is not on the GPU it
  calls your `load` inside the job, as the stage `loading`; after a failed load or an
  out-of-memory it calls `unload` and reports `none`. If your model lives in something that can
  stop on its own (a child process), override `model_gone()`: while it returns true the SDK
  reports `none` and loads the model again before the next job that needs it.
- Maps exceptions: `Cancelled` gives a `cancelled` job, `MemoryError` or any exception named
  `OutOfMemoryError` (PyTorch's) gives `out_of_memory`, `InvalidParams` gives `invalid_params`,
  `ModelMissing` gives `model_missing`, anything else gives `internal`.
- Measures duration and the RAM peak of the process. Override `vram_used_mb()` to report VRAM, and
  `reset_vram_peak()` with `vram_peak_mb()` to report the VRAM peak of each job (the default peak
  is the value at the end of the job).
- After every job and every unload, runs `gc.collect()` and glibc's `malloc_trim`: the prototype
  kept tens of GB of RAM in the allocator after models were unloaded.
- Stores the memory budgets as `self.vram_budget_mb` and `self.ram_budget_mb` and calls
  `on_config()` when they change.

## Helpers for the usual chores

Four things model workers end up needing are in the SDK, so that they are written and tested
once. The image and the shape workers use the first three, the rig and the animation workers the
last one.

**A file given as a parameter.** `job.input_file(params.image, "image")` returns the path of a
file another job produced. It refuses, with `invalid_params` and the name of the parameter, an
absolute path, a path that leaves the data directory (also through a link) and a file that does
not exist.

**The model's files.** `glaise_worker.weights` downloads from the Hugging Face Hub what is
missing and nothing else:

```python
from glaise_worker.weights import Repo, ensure

REPOS = [Repo("microsoft/TRELLIS.2-4B", folders=("ckpts/",), files=("pipeline.json",),
              revision="af44b45f2e35a493886929c6d786e563ec68364d")]

def load(self, model, job):
    (folder,) = ensure(job, REPOS)   # reports progress, honours a cancellation between files
```

A repository counts as present only when every wanted file is there with its expected size, and
once it is, `ensure` does not touch the network. Pin `revision` when the repository holds code
that is executed. A gated repository fails with a sentence that tells the user where to ask for
access. The worker lists `huggingface_hub` in its own dependencies: the SDK imports it only when
a download starts.

A file published outside the Hub, such as a compiled extension that may not be in the image, is
an `Archive`: a zip archive (a wheel is one) at an address, with its SHA-256. Declare it in
`Model(archives=...)` instead of `repos`; `glaise_worker.archives.ensure(job, archives)` downloads
it into the models volume, resuming an interrupted download, deletes it unless its SHA-256
matches, and unpacks it into a folder of its own, whose path it returns
([ADR 0057](../decisions/0057-nvdiffrast-is-downloaded-like-a-model.md)). The Models window
downloads, reports and deletes it as it does a repository.

A model that a person must agree to before it is fetched (one that forbids commercial use, see
[ADR 0021](../decisions/0021-rig-and-animation-workers.md)) gives its task a boolean parameter
`download`, false by default, and passes it on: `ensure(job, REPOS, download=params["download"])`.
With `download` false nothing is fetched: when files are missing, `ensure` raises `ModelMissing`
before it touches the network, the job fails with `model_missing`, and the interface asks.

**GPU memory.** `glaise_worker.torch_memory` gives `reserved_mb()`, `reset_peak()`,
`peak_reserved_mb()` and `empty_cache()` for a model that runs on PyTorch. It never imports
PyTorch itself: it uses the one your worker has imported and answers zero before. What is free on
the whole card comes from `glaise_worker.gpu.free_vram_mb()`, which asks the driver: PyTorch's own
figure misses the memory of other processes under WSL2.

**A tool run as a child process.** Some models come as a command line with an environment of
their own. `glaise_worker.child.run(command, cwd, job.check, name="SkinTokens", env={...})` runs
one to its end: every line it prints goes to the log and to `on_line` if you give one, a
cancelled job kills the whole process group within a moment, and a bad exit code raises
`ChildFailed` with the last lines printed. Its temporary files go to `cwd / "tmp"`: run it in a
folder you remove after the job.

## Run and test a worker

```sh
PYTHONPATH=workers/sdk/src GLAISE_DATA_DIR=data/demo python workers/examples/demo_worker.py
curl http://localhost:8000/v1/manifest
```

Point the control plane at it with `GLAISE_WORKERS=demo=http://localhost:8000` and the same
`GLAISE_DATA_DIR` as the worker: they share that directory. Only the control plane may call a
worker: the SDK answers 403 to a request that carries an `Origin` header, which a browser adds to
what a web page sends, and 415 to a POST whose body is not `application/json`: try an operation
with `curl -H 'Content-Type: application/json' -d '{...}'`.

The tests start the demo worker on a free port, drive it over real HTTP and check every answer
against `protocol/worker-v1.openapi.json`.
Do the same for yours: copy `workers/sdk/tests/conftest.py` and assert what your task promises.

| Command | Effect |
| --- | --- |
| `task test:python` | pytest on the SDK (Python 3.10 and the newest supported one) and on each worker |
| `task lint:python` | ruff, a check that the generated `protocol.py` is current, and that the lock files of the rig and animation tools match their manifests |
| `task fmt` | Formats Rust, interface and Python |

`protocol.py` is generated from the protocol document by `task protocol:generate`. Never edit it.

## Rules

- **One job at a time.** Do not start threads that outlive your task, and call `job.progress` or
  `job.check` often enough that a cancellation is honoured within a second or two.
- **Never write outside the data directory.** Write in `job.output_dir`; `job.artefact` refuses a
  file anywhere else. Read inputs through `job.input_file`.
- **Report licences honestly.** Users see the name and the commercial-use flag of each model. When
  in doubt, choose `conditional` and link the text.
- **Declare real memory figures.** The control plane plans what must leave the GPU from them.
- **Keep dependencies in the model's environment**, not in the SDK. The SDK stays standard library.
