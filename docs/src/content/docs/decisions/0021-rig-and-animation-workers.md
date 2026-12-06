---
title: "ADR 0021: Rig and animation are two workers, and a model may ask before it is downloaded"
description: A rig is the result of a task of a rig worker, a clip the result of a task of an animation worker; each runs its upstream tool as a child process, and the animation model, which forbids commercial use, is only downloaded when the user agrees.
sidebar:
  label: "0021 Rig and animation"
---

**Status:** Accepted · amended by [0031](0031-unirig-in-the-rig-worker.md) and
[0038](0038-an-export-drops-the-walls-nobody-sees.md) · **Date:** 2026-12-05

## Context

The prototype rigged and animated a character in one worker
([origins report](../history/origins.md)). What it taught:

- **SkinTokens** gives the skeleton and the skin weights. It scored better than UniRig on nine
  models of nine, and its result varies from one draw to the next: several tries with the best
  kept halved the defects measured.
- **UniMate** turns a sentence into a clip for that skeleton. Its weights are under CC BY-NC
  4.0: no animation made with it may be used commercially, and no free replacement is known.
- The two tools need Python environments that cannot be merged (two versions of Python, two
  versions of Blender as a Python module). Both are command lines, run once per task: about
  half a minute of loading each time, and nothing left in memory afterwards.
- Around them, small programs in numpy measure a rig and a clip (weights that tear the mesh,
  feet that slide) and retouch them (smoothed weights, a loop, the ground). The measures ranked
  the tries well; a vision model asked to rank clips did not.

The maintainers decided that UniMate is offered, and that downloading it is the user's choice.

## Decision

1. **Two workers, `rig` and `animation`**, one tool and one image each: a worker serves one
   model ([ADR 0005](0005-rust-control-plane-python-model-plane.md)), and the two environments
   stay apart. Each runs its tool as a child process for the time of a job, as the judge runs
   llama.cpp ([ADR 0019](0019-the-judge-is-a-worker-around-llama-cpp.md)): unloading is
   certain, and there is no parked state.
2. **`rig.generate`** takes `model`, the path of a GLB model, with `tries` (1 to 3) and an
   optional `seed`. It writes `rig.glb`, the same model with a skeleton and skin weights (role
   `rig`), and `rig.fbx` (role `fbx`). Its facts: the number of bones, the tries made and the
   defects measured on the one kept.
3. **`animation.generate`** takes `rig`, the path of a rigged GLB, and `prompt`, one sentence or
   several to chain, with `tries` (1 to 4), an optional `seed` and `loop`. It writes
   `animation.glb`, the rigged model with one clip (role `animation`), and `animation.fbx`
   (role `fbx`). Its facts: the length of the clip, the tries made and the defects measured.
4. **A job joins its creation by the files it names**, as every job does
   ([ADR 0018](0018-a-creation-is-a-line-of-jobs.md)): a rig hangs under the model it was made
   from, a clip under its rig. Nothing changes in the control plane.
5. **The measures choose between tries and advise, they never refuse.** The best of several
   tries is the one with the fewest measured defects; a result is handed back whatever its
   measures say, with them.
6. **FBX is written by the job that makes the file**, with Blender as a Python module, which
   both images hold already. There is no conversion task and no Blender worker for it.
7. **No export preset for the rig.** The prototype had one because its exports could be open
   sheets; here every export is one closed skin, and the game preset (60,000 triangles) is what
   a rig wants. The interface says so where it offers to rig a heavier model.
8. **A model may ask before it is downloaded.** A task whose model forbids commercial use takes
   a `download` parameter, false by default. When the files are not on the machine and
   `download` is false, the task fails at once with the new error code `model_missing`. The
   interface then shows the licence of the model and offers to start again with `download`
   true. Nothing else is stored: the files on disk are the answer. The other models keep being
   downloaded at first use.
9. **The licence of a result is that of its line.** The interface shows, on each result, the
   most restrictive licence among the models that made it and what it was made from: a clip
   and its FBX are marked non-commercial, the rig under them is not.

## Consequences

- Two more images to build and two more model downloads, each on first use only.
- Each rig and each clip pays the loading of its tool again. Keeping the tools in memory would
  mean importing their code in the worker, with their dependencies: not now.
- The memory figures in the two manifests are measured from outside and declared, as for the
  judge: the model lives in a child process.
- UniMate accepts skeletons of 70 joints at most; a rig with more is reduced before it is
  handed over, as in the prototype.
- The prototype had a large vision model name the bones before animating, which made
  four-legged subjects walk (fox: 0 of 49 bones named without it). That model does not fit
  beside the others here: bones are named by UniMate's own rules, corrected from the geometry.
  Bipeds are the supported case; animals may not move well yet.
- Protocol 1.1: the error code `model_missing` is added. A control plane that only knows 1.0
  would not understand it.
- Cloth, hair, accessories and keyframes are not part of this decision.
