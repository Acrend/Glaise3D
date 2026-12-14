"""The head topology study (ADR 0067): an editable all-quad mesh of a character's head whose
edges follow drawings made by the image model.

Opt-in and experimental. The model of the library is never changed; the study ends at the neck.
Three jobs make it, passing a bundle (`bundle.py`) from one to the next:

1. `shape.topology_prepare` (`stages.prepare`): the head is cut (`head.cut`) and the neck
   corrected from the face, the cameras are derived from the model (`derive.py`), the depth
   buffers, grey renders and textured front picture are drawn (`views.py`), and a common disk
   is carved and flattened (`atlas.py`);
2. `image.topology`, in the image worker: the image model draws over the renders, a sparse cage
   on nine views round the head, contours on the front and the profiles, one detailed front;
3. `shape.topology_build` (`stages.build`), without the GPU: ring windows are proposed round the
   eyes, nostrils, mouth and ears (`landmarks.py`) unless they are given, the drawings are read
   as cells (`cells.py`, `read.py`), assembled with closed rings of quads round the features
   (`assemble.py`, `rings.py`), made all quads and fitted to the model (`quads.py`), and the
   saved file is audited (`audit.py`, `checks.py`).

The method and its numbers come from the retopology lab of the project (14 December 2026). Its
arithmetic is kept as it was: the order of an operation changes the mesh.
"""
