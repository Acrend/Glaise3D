---
title: Troubleshooting
description: The failures a first user meets - the GPU, memory, missing models, workers, ports, long builds, imports and refusals to start - what they mean and what to do.
sidebar:
  order: 6
---

## Get the logs first

From the folder of `compose.yaml`:

```sh
docker compose logs
```

Add a service name to read one (`glaise` is the control plane; the workers are `image`, `shape`,
`judge`, `rig`, `animation` and `assembly`), for example `docker compose logs shape`. `task
logs` follows them. Put the relevant lines in a bug report.

## The GPU is not seen by Docker

**What you see:** with the real workers, a worker container does not start or exits at once, or
shows as unreachable in the interface.

**Why:** `compose.gpu.yaml` asks Docker for the GPU. That needs the NVIDIA driver and the NVIDIA
Container Toolkit on the host.

**What to do:** read `docker compose logs` for the worker, and check the driver and the toolkit
against the [hardware page](hardware.md) and [Installing](installing.md). Without a GPU, use the
demo.

## A job fails with "out of memory", or a model "does not fit"

**What you see:** a job fails with the error `out_of_memory` and a message of the form "the model
needs 20480 MB of VRAM and 24576 MB of RAM, the budget is 16384 MB and 65536 MB". When the model
has a reduced mode, the message adds "in reduced mode; full mode needs … MB of VRAM and … MB of
RAM". In the interface, the Models window marks the model "Model exceeds memory budget", and a
chain of jobs says "A model in this chain exceeds the memory budget."

**Why:** the control plane plans memory before it starts a job, so that a job that is bound to
fail does not start. The model asks for more than the budget, which is detected from the card
and the machine's RAM unless you set it.

**What to do:**

- Open the **Memory** panel (from the gauges). It shows the budget, with its origin (Detected,
  Configured, Chosen), and what holds memory. **Park in RAM** or **Unload** the model of an idle
  worker.
- Close other programs that hold video memory, then look at the panel again: the budget is
  detected from what is free.
- If the detected budget is too cautious, raise **Limit for Glaise** in the panel, with the
  slider or the exact value; **Automatic** undoes it. The same two values can be set with
  `GLAISE_VRAM_BUDGET_MB` and `GLAISE_RAM_BUDGET_MB`, both or neither.
- Some jobs need more than others of the same model: in reduced mode, TRELLIS.2 needs 9400 MiB
  of VRAM to generate on a 1536 grid, where 512 and 1024 need 5800 MiB. Choose a smaller grid,
  and the job may fit.
- A model that needs more than the card has cannot run. What each stage needs, and what is
  untried below 32 GB of VRAM, is on the [hardware page](hardware.md).

## A model is missing, or needs your agreement

**What you see:** a job fails with the error `model_missing` and the message "The files of … are
not on this machine. Start the task again with `download` set to true to fetch them." For the
animation model, the interface shows "The animation model must be downloaded first" with the
button "Download and animate".

**Why:** a job may not download a model unless it is allowed to. UniMate forbids commercial use,
so it is only downloaded when you agree.

**What to do:** in the animation screen press "Download and animate", or open the Models window
and press **Download** for the model. A download may fail ("The download failed.") or be
cancelled: start it again. When the message says that a repository "does not hold" a file
because it "changed since this version of the application was written", starting again will not
help: the files moved upstream, and only a newer release of Glaise3D reads them, see
[Upgrading](upgrading.md). TRELLIS.2 also needs a Hugging Face token once you have
accepted the licence of DINOv3: enter it in the Models window ("Add your Hugging Face token" under
a refused download) or set `HF_TOKEN`, see [Installing](installing.md).

## A worker shows as unreachable

**What you see:** the pill of a worker at the top says "unreachable", the interface says
"Connection to the server lost. Trying again…" when it is the server itself, or a job fails
because its worker did not answer or did not take its settings ("its worker stopped answering",
"its worker refuses its settings" or "the worker was probably restarted" in the API).

**Why:** the control plane polls its workers, thirty seconds of grace by default
(`GLAISE_WORKER_GRACE_S`). A running job fails when its worker has been silent for longer. A
waiting job fails when its worker has been silent, or idle and refusing the memory budget and
the Hugging Face token it is sent, for longer: otherwise it would hold the jobs behind it, which
then go on. The log of the control plane (`docker compose logs glaise`) says why a worker refused
its settings.

**What to do:** wait a moment, then `docker compose logs <worker>` to see whether it crashed (for
example for lack of memory) and `docker compose ps` to see whether it runs. Start again the job
that failed.

## The port is taken

**What you see:** Docker refuses to start the application because the port is already in use.

**Why:** something else on the machine uses port 7900.

**What to do:** set another port in `.env`, for example `GLAISE_PORT=7901`, then start again and
open that port. The application is published on `127.0.0.1` only.

## The first build is long

Building from the sources compiles the CUDA extensions of TRELLIS.2. How long it takes depends on
the memory of the machine, which sets how many files compile at once; see
[Installing](installing.md). On a machine of 8 GB and four processors, count about half an hour;
less with more of either. The demo build takes a few minutes. Later builds reuse Docker's cache. The
first jobs also download models, up to about 44 GB. The released images avoid the build.

## The build runs out of memory

**What you see:** `task up:gpu` stops with `Killed`, `signal: killed`, `exit code 137` or `out of
memory`, or the machine stops answering while it builds.

**Why:** a compiler process takes up to about 4 GB, and something else holds part of the memory:
other programs, or a limit set in Docker Desktop.

**What to do:** build as if the machine had less memory, which compiles fewer files at once:
`GLAISE_BUILD_MEMORY=8 task up:gpu`. On Docker Desktop, give Docker more memory in its settings.
Under 8 GB, start the released images instead: `task up:release:gpu`.

## The library of the prototype is not offered for import

**What you see:** the interface shows no **Import a prototype library**.

**Why:** the control plane found no library. It looks in the folder named by
`GLAISE_PROTOTYPE_LIBRARY` for one that holds a folder per item, each with a `meta.json`: the
folder itself, or its `items`, `outputs/items` or `data/outputs/items` folders. It shows the
import only when it finds one. Symbolic links inside the library are never followed: an item
folder, a `meta.json` or a file that is a link is left out, so that a library cannot bring a
file from elsewhere on the machine into your creations.

**What to do:** set `GLAISE_PROTOTYPE_LIBRARY` in `.env` to the checkout, the data directory or
the `items` folder of the prototype, and start again. If the items or their files are links,
replace each one with the file it points to, once you have checked that the file belongs to the
library. On a system with SELinux in enforcing
mode, the container cannot read a folder of your home as it is: label the folder
(`chcon -Rt container_file_t`) or turn labels off for the control plane, as described in
[Installing](installing.md).

## The application refuses to start

**A library written by a newer version.** The control plane stops with "this library was written
by a newer version of Glaise3D (it is at step …, this version knows …): install that version or
restore a copy". The library is not touched. Install the newer version again, or restore a copy
of the database: see [Upgrading](upgrading.md).

**Reachable without a token.** If you opened the application to the network without a token, the
control plane refuses to start and says why. Set `GLAISE_ACCESS_TOKEN` or go back to the
loopback address: see [Remote access](remote-access.md).

**Another Glaise3D already uses the library.** The control plane stops with "another Glaise3D is
already running on the library …". Two of them on one library would each run their own queue
over the same jobs, so the second one refuses to start. It happens when the demo of the Linux
archive is started twice, which keeps one library (`~/.local/share/glaise3d-demo`). Stop the
first one, or give the second a library of its own with `GLAISE_DATA_DIR`. A control plane that
was killed holds nothing: the next start works.

## Still stuck

Open an issue on the [repository](https://github.com/Acrend/Glaise3D) with the version (shown in
the header of the interface), what you did, and the lines of `docker compose logs` around the
failure.
