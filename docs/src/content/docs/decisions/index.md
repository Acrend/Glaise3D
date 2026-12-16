---
title: Decision records
description: The technical choices of the rewrite, each with its context, alternatives and status.
sidebar:
  label: Overview
  order: 0
---

This is the report on the technical choices of the rewrite. Each line is a record that states the
context, the decision, its consequences and the alternatives that lost. How records are written and
accepted is described in [ADR 0001](0001-record-architecture-decisions.md).

**Accepted** records reflect decisions the maintainers have taken. **Proposed** records are
recommendations waiting for their review. **Rejected** records keep a way that was studied and
given up, with the reasons.

| # | Decision | Status |
| --- | --- | --- |
| [0001](0001-record-architecture-decisions.md) | Decisions with lasting consequences are written down as records | Accepted |
| [0002](0002-start-from-a-clean-history.md) | The repository starts from a clean history; the prototype is preserved as a report | Accepted |
| [0003](0003-english-repository-bilingual-interface.md) | English repository, interface in English and French | Accepted · amended by 0048 |
| [0004](0004-apache-2-0-and-model-licences-as-data.md) | Apache-2.0 for the code; model licences tracked as data and shown to the user | Accepted · amended on 2026-12-06 |
| [0005](0005-rust-control-plane-python-model-plane.md) | Control plane in Rust, models in Python workers | Accepted |
| [0006](0006-typed-worker-protocol.md) | One typed, versioned worker protocol, with generated code on each side | Accepted |
| [0007](0007-web-interface-stack.md) | Interface in Svelte 5, SvelteKit (static) and TypeScript | Accepted |
| [0008](0008-sqlite-metadata-files-artefacts.md) | SQLite for metadata, plain files for artefacts | Accepted |
| [0009](0009-two-run-modes-one-set-of-images.md) | Developer workflow and plain `docker compose up`, on the same images | Accepted · amended on 2026-12-06 |
| [0010](0010-gpu-images-built-once.md) | GPU extensions built once as wheels for RTX 30, 40 and 50; images published | Accepted · partly done |
| [0011](0011-conventional-commits-and-release-please.md) | Conventional Commits and release-please for versions and releases | Titles accepted · release-please superseded by 0034 |
| [0012](0012-ci-runs-the-taskfile.md) | CI runs the Taskfile behind one required check, with explicit extension points | Accepted · amended on 2026-12-06 |
| [0013](0013-documentation-with-astro-starlight.md) | Documentation with Astro Starlight on GitHub Pages | Accepted |
| [0014](0014-desktop-packaging-stays-open.md) | Desktop packaging is deferred; three shapes stay reachable | Superseded by 0037 |
| [0015](0015-hardware-targets-and-memory-tiers.md) | RTX 30, 40 and 50; 8 GB + 16 GB as a bare minimum; hardware profiles | Accepted · partly done |
| [0016](0016-worker-sdk-without-dependencies.md) | The Python worker SDK uses the standard library only | Accepted |
| [0017](0017-shape-worker-of-free-software.md) | The shape worker runs TRELLIS.2 without nvdiffrast, xformers or RMBG-2.0 | Accepted · amended by 0030 |
| [0018](0018-a-creation-is-a-line-of-jobs.md) | A creation is a first job with everything made from it; the library is read from the jobs | Accepted |
| [0019](0019-the-judge-is-a-worker-around-llama-cpp.md) | Quality review is a task; a worker runs a vision model in llama.cpp, and its marks never discard anything | Accepted · amended by 0020 and 0029 |
| [0020](0020-the-maker-of-a-model-draws-its-views.md) | Every export writes a board of six views; the judge reviews a 3D model by reading it | Accepted |
| [0021](0021-rig-and-animation-workers.md) | Rig and animation are two workers around upstream tools; a non-commercial model is downloaded only when the user agrees | Accepted · amended by 0031 |
| [0022](0022-a-chain-is-steps-carried-by-a-job.md) | One request asks for a picture, its model, its rig and its clips: each job carries the steps that follow its success | Accepted |
| [0023](0023-derived-files-are-built-in-the-interface.md) | OBJ, STL and the one GLB with every clip are built in the browser from the files a worker already wrote | Accepted |
| [0024](0024-the-memory-budget-is-detected-and-models-are-managed-from-the-interface.md) | Without a setting the memory budget is detected from the machine; memory and model files are steered through the public API | Accepted · amended by 0040 and 0042 |
| [0025](0025-a-creation-drawn-from-another-keeps-a-source.md) | A picture drawn from another is a creation of its own that keeps its source; pieces are placed and merged by a CPU worker without a model | Accepted |
| [0026](0026-a-prototype-library-is-imported-as-finished-jobs.md) | The items of a prototype library become finished jobs with the names of the real tasks, their files copied | Accepted |
| [0027](0027-one-token-opens-the-application-to-another-machine.md) | The control plane asks for one token when reached from another machine, limits wrong tries and refuses to start reachable without one | Accepted · amended by 0041 |
| [0028](0028-a-library-is-upgraded-in-place-after-a-copy.md) | A library is migrated forward in place after a copy of the database; a library from a newer version is refused | Accepted |
| [0029](0029-a-task-runs-with-one-of-several-models.md) | A task lists the models it can run with and the job chooses one in its parameters | Accepted |
| [0030](0030-shape-cutout-choice.md) | Choose background removal independently of the shape engine, and offer Pixal3D beside TRELLIS.2 | Accepted |
| [0031](0031-unirig-in-the-rig-worker.md) | The rig worker offers UniRig and SkinTokens through one task | Accepted |
| [0032](0032-a-hugging-face-token-entered-in-the-interface.md) | A Hugging Face token can be entered in the interface and is kept in a private file | Accepted |
| [0033](0033-repository-rules-that-carry-to-several-repositories.md) | The rules of `main`, the checks and the security reports are files that a second repository can adopt | Accepted |
| [0034](0034-a-release-is-a-tag-pushed-by-the-owner.md) | GitHub flow; a release is a tag pushed by the owner, which publishes the images and the release | Accepted · amended by 0047 |
| [0035](0035-int8-convrot-weights-without-comfyui.md) | INT8 ConvRot weights of FLUX 3 Klein and TRELLIS.2 are read by the workers, without ComfyUI, for the 8 GB card workflow | Accepted · measured on an 8 GB card |
| [0037](0037-linux-packages-come-first-and-stay-small.md) | Native packages start with Linux: static binaries in a small package; engines and models are fetched, never bundled | Accepted · amended by 0058 |
| [0038](0038-an-export-drops-the-walls-nobody-sees.md) | An export drops the walls nobody sees, and closes its openings on request | Accepted |
| [0039](0039-nvdiffrast-may-be-added-by-who-builds-the-worker.md) | nvdiffrast may be added by whoever builds the shape worker, and a request chooses it | Accepted |
| [0040](0040-a-model-declares-its-memory-per-job-parameter.md) | A model declares the memory of its heavier jobs per parameter value; each job is planned with the figures of its own parameters | Accepted |
| [0041](0041-without-a-token-only-the-names-of-this-machine-are-served.md) | Without a token, the API answers only requests sent to a name of this machine (DNS rebinding) | Accepted · amends 0027 |
| [0042](0042-the-budget-is-detected-while-no-worker-is-busy.md) | The memory budget is read from the machine only once no worker has been busy for a few seconds | Accepted |
| [0043](0043-a-worker-answers-only-the-control-plane.md) | A worker refuses requests with an `Origin` header or a body that is not JSON, and listens on this machine only unless told otherwise | Accepted |
| [0044](0044-the-interface-is-served-with-a-content-security-policy.md) | Every answer forbids framing and sniffing; the interface loads only what the control plane serves, its one inline script allowed by hash | Accepted |
| [0045](0045-ultratex-may-repaint-a-model-and-direct3d-v3-waits.md) | TRELLIS.2 stays; UltraTex may repaint a finished model's base colour after 1.0 (non-commercial, opt-in, 16 GB cards); Direct3D-V3 is not added for now | Accepted |
| [0046](0046-an-export-gives-the-same-file-twice.md) | An export gives the same file twice: CuMesh patched to sort its adjacency lists, PyTorch's deterministic kernels during the export | Accepted |
| [0047](0047-a-release-tag-has-no-v.md) | A release tag is `X.Y.Z` without a `v`; the tag rules cover every tag; a release can be published again by hand | Accepted |
| [0048](0048-more-interface-languages-english-and-french-kept-complete.md) | The interface ships in nine languages; English and French are written with every change, the others in passes, a lagging one marked partial | Accepted |
| [0049](0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md) | UltraTex repaints a finished model in 1.0, as a task of the shape worker in its own process, from Comfy-Org's files (12.1 GB, no gate, no text encoder) | Proposed · amends 0045 |
| [0050](0050-networks-visit-the-gpu-one-way.md) | A network that takes turns on the GPU keeps one copy of its weights in RAM and is not copied back when it leaves | Proposed · amends 0035 |
| [0051](0051-int8-convrot-layers-multiply-in-int8.md) | INT8 ConvRot layers multiply in INT8, as comfy-kitchen does, with the element-wise steps fused by `torch.compile` | Proposed · amends 0035 |
| [0052](0052-trellis-2-int8-also-works-at-512.md) | TRELLIS.2 INT8 paints a 512 grid with its texture flow of 1024, as ComfyUI does | Proposed · amends 0035 and 0040 |
| [0053](0053-the-judge-runs-the-llama-cpp-build-its-authors-publish.md) | The judge runs the Linux build of llama.cpp its authors publish for CUDA 12.8, at the pinned release, instead of compiling it | Proposed · amends 0019 |
| [0054](0054-mv-adapter-repaints-a-model-beside-ultratex.md) | MV-Adapter on SDXL repaints a model beside UltraTex: colours only, commercial use allowed within SDXL's licence, views drawn and baked by the worker | Proposed · amends 0049 |
| [0055](0055-the-picture-is-laid-onto-the-head-only-after-the-head-is-drawn-again.md) | The picture is laid onto the head only: the head is cut by script, drawn alone, drawn again sharp by the image worker and laid back, three jobs passing a JSON bundle | Proposed · amended by 0060, 0062 |
| [0056](0056-a-chain-step-may-be-given-several-files-of-the-job-before.md) | A chain step may be given several files of the job before; an export hands on the cut-out picture, so a repaint follows a generation or an export | Proposed · amends 0022 · amended by 0060 |
| [0057](0057-nvdiffrast-is-downloaded-like-a-model.md) | nvdiffrast's wheel is published as a GitHub release asset pinned by its SHA-256, and the shape worker downloads it from the Models window when the user accepts its licence | Proposed · amends 0039 |
| [0058](0058-the-desktop-application-is-a-window-around-the-interface.md) | The desktop application is a thin Electron window around the interface; the control plane stays a separate process, started and stopped by the shell; what the measure against Tauri 2 could not see is checked on the package | Accepted · amends 0037 |
| [0059](0059-on-windows-the-real-workers-run-in-a-wsl-2-distribution-of-their-own.md) | On Windows the window and the demo are native; the real workers run unchanged, as the Linux application, in a WSL 2 distribution that Glaise3D imports and owns; not tried on Windows yet | Proposed · depends on 0058 |
| [0060](0060-the-textures-of-a-model-are-post-processed-by-steps-run-in-the-order-chosen.md) | The 2D projection, the head drawn again and the 3D repaint are steps turned on one by one and run in the order chosen, each a job on the model of the step before and a kept version; every job that writes a model hands the cut-out on, and `shape.project` projects the picture onto a model that exists | Proposed · amends 0055, 0056 |
| [0061](0061-ultratex-is-not-trained-again-on-flux-2-klein-4b.md) | UltraTex is not trained again on FLUX.2 klein base 4B: a repaint that may be used commercially stays MV-Adapter's | Rejected |
| [0062](0062-the-eyelids-of-a-redrawn-head-are-smoothed-before-it-is-laid.md) | Before a redrawn head is laid, YuNet finds the eyes on its picture and the relief of the eyelids is smoothed around them, nothing in front of the nose and nothing on the seam moving; the normal map is flattened under the same weights; on by default, with a switch | Proposed · amends 0055 |
| [0063](0063-an-engine-is-a-folder-installed-by-uv-from-the-locks-of-the-package.md) | Without Docker each worker runs from an engine, a folder that a standard-library installer shipped with the workers fills from the package's `uv.lock` files, files their authors publish and parts each release publishes; `--launch local` starts the workers whose engine is installed | Accepted |
| [0064](0064-flux-2-klein-reads-its-text-encoder-in-fp8.md) | A version of FLUX.2 klein 4B pairs the Q8_0 transformer with unsloth's FP8 text encoder, kept in FP8 in memory and cut to the 28 layers the pipeline reads: 5.0 GB taking turns, for 8 GB cards | Proposed |
| [0065](0065-flux-3-klein-int8-also-rewrites-the-prompt.md) | A second INT8 version of FLUX 3 Klein reads the INT8 ConvRot prompt upsampler too and rewrites the prompt like the original, in 10.3 GB of VRAM instead of 18.3; the W4A8 file is assessed and left for later | Proposed · extends 0035 |
| [0066](0066-clothes-are-cut-to-the-collider-of-a-rig-and-simulated-by-blender.md) | A garment is drawn from a sentence but cut from the measures of a low-poly collider of the rig; the animation worker simulates it on a clip with Blender's cloth and writes morph targets; `attach_to` keeps its chain in the character's creation | Proposed |
| [0067](0067-nedo-cloth-simulation.md) | Simulate the same garments with Blender on the CPU or NeDO on an NVIDIA GPU | Proposed |
| [0068](0068-the-quads-of-a-head-follow-drawings-of-the-image-model.md) | An opt-in study makes an all-quad mesh of a character's head beside the model: the image model draws a cage and the contours of the features over grey renders, the shape worker reads them back, closes rings of quads round the features, fits and audits; a mesh that fails the audit is never returned | Accepted |

## The three choices that shape everything else

1. **Rust control plane, Python workers** ([0005](0005-rust-control-plane-python-model-plane.md)).
   It decides the repository layout, the skills needed and the packaging options.
2. **A typed protocol between them** ([0006](0006-typed-worker-protocol.md)). It is what makes two
   languages affordable, and what lets a mock worker stand in for a GPU in tests.
3. **The interface stack** ([0007](0007-web-interface-stack.md)). The most debatable of the
   records, settled first because the interface shell opens version 0.1.0.

All three were accepted on 4 December 2026, together with the storage record
([0008](0008-sqlite-metadata-files-artefacts.md)), so that work on version 0.1.0 could start.
