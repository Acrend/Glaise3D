---
title: Using the studio
description: A walk from a sentence to an animated character - pictures, 3D models, reviews, rigs, clips, pieces, the library and the memory panel.
sidebar:
  order: 3
---

This page follows the order in which you meet things in the interface. The names of buttons and
fields are the ones the interface shows in English. The demo shows all of them, with simulated
results; see [Installing](installing.md).

> [!NOTE]
> Everything here exists, but not everything is equally solid. The
> [roadmap](roadmap.md) and the [parity page](parity.md) say what is weak. In particular, the
> pieces of a character are drawn by FLUX.2 klein 4B and were tried on six characters only: a
> shoe may take the colour of the clothes, a bald head loses a beard, and a piece that comes out
> wrong can be done again alone.

## The screen

The 3D viewer fills the centre and stays for the whole session. A tab per stage (picture, 3D
model, rig and animation) sits above it, and the library, with thumbnails, is beside it. The
header holds the **Generate** button, the workers with their state (idle, working,
unreachable), the memory gauges, the Models window, the colour palette, the language menu and
the version. The chip of a worker names the model chosen for its main task: making a picture for
the image worker, a 3D model for the shape worker. A click on it lists the models of that task,
with their licence and whether they are downloaded, and chooses one. The other tasks of a worker,
such as editing a picture or drawing a piece, keep their own choice in the Models window, which is
also where a phone chooses. Until you open a creation, the viewer says "From idea to object".

The interface speaks English, French, German, Spanish, Italian, Russian, Arabic (right to left),
Chinese and Japanese. English and French are always complete; the others are translated in passes,
and a message they lack shows in English. When a language lacks more than a few messages, the menu
marks it **partial**. A flag stands beside each language name, in the menu and on its button, so
that the menu is easy to find again after switching to a language you cannot read.

## Generate a picture

Press **Generate**. The window offers two sources: **From text** and **From an image**.

With **From text**, write a **Prompt**. Optional settings:

- **Seed (optional)**: a whole number from 0 to 4294967295. Left empty, the seed is random.
- **Number of images**: several pictures of one prompt, to keep the best: any whole number from
  1 to 16, typed or stepped with **−** and **+**. With a seed, they take the seeds that follow it.
- **Format**: Auto (portrait if character), Square, Portrait 2:3 or Landscape.
- **Resolution**: Standard (~1 MP) or High (slower).

The **Framing suited to 3D** says how the subject is drawn: alone, whole, on a neutral
background, in a soft light. Choose **Auto** (based on the prompt), **Object** (3/4 view),
**Character** (front, A-pose), **Creature** (whole body) or **Free** (the prompt only). If the
prompt shows a held object, the window warns that it fuses to the hand in 3D and gets in the way
of the rig: better a character with empty hands and the object generated separately, with the
Object framing.

With **From an image** (the **Your picture** block), pick a PNG, JPEG or WebP file of 64 MB at
most, or drop it on the panel.

The result appears in the viewer, with its progress, and in the library. Only one GPU job runs
at a time: the others show as **Waiting**, and you can **Cancel** a job.

## Review a picture

**Review this picture** asks the vision model to read the picture. You get an **Overall mark**
out of 100, a verdict (Good, To look at, Poor), a list of **Defects** with their severity
(Blocking, Major, Minor) and a mark out of 10 for each of the **Criteria**: Anatomy, Structure
of the object, Sharpness and artefacts, Fidelity to the request, Ready for 3D.

A review is the advice of a vision model. It can be wrong, and nothing is hidden or discarded
because of it. The mark is shown with the picture and in the library. **Read the review** opens
it again, and **Review it again** asks for a new one.

## Edit a picture by an instruction

**Edit this image** takes an **Instruction**: say what to change. The suggestions are "Remove the
hair", "Remove the hat", "Remove what they're holding, empty hands", "Remove the cape" and "Arms
away from the body, A-pose". The edited image appears as a new creation in the library, and it
says which picture it was **Drawn from**.

## A character from a photograph

**Extract a character from it** turns any photo into the set of pictures that 3D needs. Say who
it is under **Who is it?** (optional when the image shows one character; some suggestions are
"the woman on the left" or "the character in the foreground"), and the character is redrawn
alone, full-length and from the front, then from the back and in profile.

- **Images to produce**: Front, Back, Left profile, Right profile. Back and profiles are drawn
  from the front.
- **Pose**: Arms apart (A-pose), Arms horizontal (T-pose) or Pose from the photo.
- **Keep what they are holding**: unchecked, the hands are empty, which is simpler to model and
  to animate.

**Build the image set** starts the work.

## The 3D model

**Make 3D model** turns a picture into a textured model. Under a picture on the stage, it opens
the **Generate** panel on that picture, with only the 3D model settings and the rig and clips
that can follow it; the edit panel offers the same form. The options:

- **Mesh and textures delivered**: three big buttons that set everything below at once. *All-round*
  is 500k faces with 4K textures; *Game / real-time* is 60k faces with 2K textures; *Rig /
  animation* is the game export at 50k faces. **Save as preset** keeps your own settings under a
  name, beside them.
- **Geometry detail**: Fast (512), Standard (1024) or Maximum (1536).
- **Export**: the export setting of the file, All-round or Game.
- **Model** and **Background removal**: which model makes the shape (TRELLIS.2 or Pixal3D) and which
  one cuts the subject out of the picture (BiRefNet or RMBG-2.0). A model whose files are missing is
  marked "Not downloaded". Each choice shows its licence.
- **Bake**: what draws the textures, the views of the model and the projection of the picture:
  the worker's own rasteriser or nvdiffrast, each shown with its licence. nvdiffrast is for
  research and evaluation only: it is downloaded from the Models window once you accept its
  licence ([Installing](installing.md)), and a model made with it is marked as not for commercial
  use.
- **Post-processing**: what is done to the textures once the model is made. Three steps, each
  with its switch. **2D · front**, on by default, projects the picture with the bake engine onto
  what it sees: a sharp front in a few seconds, the back as the 3D model guessed it.
  **Head · redrawn**, for a character: the head is cut off by a script, drawn alone from the
  picture's point of view, drawn again sharp by the image model chosen, then laid back onto the
  model, which does not move; **Head redrawing strength** sets how much is drawn again. The face
  is much sharper; the back of the head keeps its colours. It adds three jobs
  ([ADR 0055](../decisions/0055-the-picture-is-laid-onto-the-head-only-after-the-head-is-drawn-again.md)).
  **Smooth the eyelids**, on by default, first smooths the relief the 3D model gave the
  eyelashes, where a face detector finds the eyes on the redrawn picture, so that the painted
  lashes do not fall beside it; nothing in front of the nose (a hat brim, a visor) and nothing at
  the neck moves. The facts of the version say whether it was done
  ([ADR 0062](../decisions/0062-the-eyelids-of-a-redrawn-head-are-smoothed-before-it-is-laid.md)).
  **3D · every side** paints the model again from six views: a repaint (below), set here with its
  **Painter**, **Metal and roughness too** and its **Painting detail**. While the painter's files
  are missing, the form sends you to the **Models** window. With the three switches off, the model
  keeps the colours of the 3D model alone.

  The steps that are on run from top to bottom, and the arrows of a row move it up or down. Each
  step works on the model the step before it wrote and keeps a version of its own, so an order
  can be tried and compared afterwards. Where two steps reach the same surface, the later one
  covers the earlier: with 3D then 2D, the picture covers the painting where it faces the model
  and brings the colours of the other sides towards its own;
  with 2D then 3D, the painting covers the projection, and the projected model stays as the
  version before it. From the widest to the finest (3D, then 2D, then the head) is a good order
  to start with. A 2D projection that comes first is done with the model itself and adds no
  step; anywhere else it is a step of a few seconds
  ([ADR 0060](../decisions/0060-the-textures-of-a-model-are-post-processed-by-steps-run-in-the-order-chosen.md)).
  The pieces of a character offer the 2D projection only.
- **Number of faces**: one button per level (Rig, Game, All-round, High, Very high, Maximum), or
  **Exact number of faces**, up to 4,000,000. Above the 500,000 of the All-round setting the mesh
  keeps more of the real relief (useful for printing, sculpting or close views), the file grows
  (about 115 MB for 2 million faces, 190 MB for 4 million) and the export takes longer: about 40
  seconds for 1 million, 2 minutes for 2 million and 6 to 8 minutes for 4 million on an RTX 5090.
- **Geometry care**: Standard (12 steps) or Thorough (25 steps), which makes sharper shapes and
  takes longer.
- **Normal map**: keeps the fine relief on a lighter mesh.
- **Straighten and place on the ground**: the model is aligned to the axes, with its origin
  between the feet.
- **Advanced**, closed by default, holds the fine settings. Under **Cleaning**: **Remove hidden
  walls**, on by default, drops the triangles no camera can see (the inner skin of the model,
  what clothes cover), about half of the mesh, which the visible surface gets instead;
  **Loose pieces** removes the detached bits smaller than a share of the surface; **Close the
  openings** fills every opening left, for a rig or a print (the **Rig** preset turns it on).
  **Texture size** (1,024, 2,048 or
  4,096) replaces the size of the preset. **Smoothing** removes the grain of the voxels; too
  much melts small details. **Texture sharpness** sharpens the colours. **Crisp metal map** is
  for stylised subjects that shine like chrome. **Geometry steps** and **Geometry guidance**
  change how the shape is sampled (the model's own values are 12 and 7.5): more steps make
  sharper shapes and take longer in proportion. Emptying **Smoothing**, **Geometry steps** or
  **Geometry guidance** goes back to the model's own value. **Reset** puts them all back, and the
  identity card of a model shows the ones it was made with. Its **Facts** card gives the faces
  requested and made, the rotation applied to straighten it, and whether the picture was projected
  onto the texture.

Each new 3D model of a creation is a variant (V1, V2…). **New 3D variant** opens **Edit** at the
form that makes one, with the focus on its first choice, **Geometry detail**. **Export again**
builds the file again from the same generation with another export setting or another
post-processing. While the 3D worker
runs, the same settings give the same file, so two exports differ only by what the changed setting
changes; after the worker restarts, the file and its triangle count may change. The 3D step
paints the model again from its picture, on every side: a new version with the same shape and new
textures, listed after the model as **Repainted**. The back and the sides come out as sharp as the
front, where the 3D model guessed them. Two models do it, chosen as the **Painter**. UltraTex, the
default, paints the colours and,
unless **Metal and roughness too** is off, the metalness and roughness; it forbids commercial use,
so it is downloaded from the **Models** window only, where its licence is accepted first.
MV-Adapter paints the colours only, and what it makes may be used commercially within the use
restrictions of SDXL's licence. Each of the six views shows the whole model, so the side of a view
limits how sharp the texture can be: **Painting detail** paints them larger (UltraTex at 1024,
1536 or 2048 pixels, MV-Adapter at 768 or 1024), for a sharper texture and more VRAM, which each
choice shows; a choice that does not fit the memory budget turns the button into
**Model exceeds memory budget**. The result of the step is the painting alone; the 2D step placed
after it covers the painting with the picture where the picture faces the model, as a version of its
own named **2D projection**. A redrawn head is listed as **Head redrawn**. The repainted version's
**Facts** give how well the picture fitted the model and the share of the texture the six painted
views cover. A version with no generation behind it (a repaint, a projection, a redrawn head, an
assembled character) has a **Repaint the model** card instead, with its painter, its own bake
engine, its **Painting detail** and **Project the picture on top**.
The viewer turns
with the mouse (drag to rotate, scroll to zoom, right-click or Shift and drag to move) and shows the
model **Textured**, in **Colour**, in **Clay** or as a **Wireframe**; it can also show the floor
grid and the skeleton.

The identity card of the result lists the model that made it, its licence, the measured cost
(duration, GPU memory peak, RAM peak) and whether commercial use is allowed. That last answer
counts every model and tool of the line, the background remover and the rasteriser included, and
names the one that restricts it.

The licence button above the viewer gives the verdict for the whole line (the strictest model
among those that made the result). Click it for what you may and may not do with the result,
what the licences ask of you (a revenue threshold, a fee above it, a notice, uses that are
banned), the ways to lift the restriction, and, for every model that made it, what its licence
allows, whether the model itself may be passed on, and the day its text was read. A click
anywhere else, or Escape, closes it. It is a reminder, not legal advice: the text of each licence
decides.

### Head topology study (experimental)

A finished 3D model of a human character can be given a **Head topology study**, from its card in
the **Edit** panel (3D model tab), marked **Experimental**. The study makes an editable mesh of the
head alone, in quads only, whose edges follow drawings that the image model makes over renders of
the head, with loops round the eyes, the nostrils, the mouth and the ears; it ends at the neck.
Three jobs make it: the head is prepared (cut, rendered from nine views), drawn over by the image
model chosen on the card, then built in quads, fitted to the model and checked. The model itself
is never changed: the study is a result of its own, listed under the model as **Head topology
studies**, and a study that fails says why, in a sentence that names the stage and the view, while
the model stays as it was.

The study shows the quad mesh with the edges of its polygons (a quad never shows a diagonal) and
its verified loops in orange, which **Loops** hides or shows. Its facts give the number of quads
and vertices, the checks of the mesh (quads only, one open edge at the neck, in one piece,
manifold, no faces crossing, no folded quads), the irregular vertices, the distance to the model at
the 95th percentile in thousandths of its height, and, for each ring, how sure the study is of it
and how many loops it gave. The contour drawings show the window of each ring, in orange, grey for
a ring that is off. **Download the OBJ** saves the mesh.

A ring whose drawing is wrong can be switched off, and one the study left out can be switched on.
**Adjust** opens the window of a ring on its drawing: drag it to move it, drag its handles to
resize or turn it, or set exact values under the ring; the mouth can be read from the detailed
front or from the contours. **Build again** then builds the mesh again from the same drawings, on
the processor, with no new drawing, and the study lists each build.

When a window leaves the head, two windows overlap or the mesh fails its checks, the build is
marked **Refused**: no mesh is kept, the study says why and opens on the windows to correct.
**Draw again** makes other drawings of the same head, then a new build. The demo simulates the
study with a round head. [ADR
0068](../decisions/0068-the-quads-of-a-head-follow-drawings-of-the-image-model.md) records how the
study works and its limits.

## Review a 3D model

**Review this 3D model** works on a board: every export comes with six views of the model
("From six sides", with its colours and then in clay). The same vision model marks the
**Geometry**, the **Consistency from every side**, the **Textures** and the **Fidelity to the
picture**, and lists defects, exactly as for a picture. It advises; it never discards.

## Rig and clips

A rig gives the model a skeleton and the skin weights that tie it to the model, so that it can
be posed and animated. A model is rigged from the **Rig & animation** tab, which opens on the
model as soon as it exists: **Rig this model**, in the edit panel of that tab, asks for one. A
model without a rig also shows **Create the rig and animations** on its 3D model tab: it opens the
**Generate** panel with only the rig settings and the usual clips that can follow it. A rig
works best on a light, closed model:
when the model is heavier or has openings, through which the skin weights leak, the interface
asks you to export it again with the **Rig** preset first, which limits it to 50,000 faces and
closes its openings. A model that cannot be exported again (an assembled character, an imported
model) only gets the warning that it is heavy. **Tries** says how many rigs are drawn; more tries
take longer and the best is kept.

On a rig, **Animate** takes a **Movement** described in a sentence ("walks forward, then waves"),
a **Loop** option and a number of tries, and makes a clip for that skeleton. **Usual clips**
makes five at once: Idle, Walk, Run, Jump and Attack. The player has Play and Pause and a
position in the animation. Under the list of clips of the **Rig & animation** tab, **Ask for custom
animations** opens a list of movements: one sentence per field, **Add an animation** for another,
the cross to remove one, then **Animate** asks for one clip of the current rig per movement.

The animation model, UniMate, forbids commercial use. If it is not on the computer, the interface
shows "The animation model must be downloaded first" and the button "Download and animate".
Downloading it is your choice; see [Installing](installing.md).

## Textile animation

With a rig selected, open **Textile animation** to see its **Garment library**. The four
category icons switch between **Upper body**, **Lower body**, **Head** and **Back**. The mosaic
shows the selected category. Each tile shows a screenshot of the current cut worn on the rig.
When a recut succeeds, the tile gets a new screenshot.

Choose **New garment** in the appropriate category and describe a garment, such as a pleated
tartan skirt. The available cuts depend on the category. If the description belongs elsewhere,
the form offers to reopen it in the appropriate category. A dress or coat has one tile under
**Upper body** and can also cover the lower body.

Under **Cut**, choose a basic cut or one of 51 patterns grouped by family.
These include crew and V-neck T-shirts, a boat neck tee, a poet
shirt, a mermaid gown, bootcut jeans and a tennis skirt. A description can also suggest a
pattern. The bodice sits higher at the nape than at the front. Bell sleeves widen towards
the wrist, while bell bottoms and the mermaid gown flare below the knee. These are 3D cuts
for the rig, without sewing allowances. The spine sets the centre line for both
sleeves. The neckline follows the neck without cutting across high shoulders. Use **Cut again**
to apply these changes to older garments.

You can adjust the result without losing
custom panels or fabric settings. The worker spaces rows farther apart on hanging cloth
and keeps extra detail at shoulders and pleats. Cut existing garments again to update their mesh.

The cut appears on the resting rig while you adjust settings such as **Length**, **Fullness**,
**Pleats**, sleeves and **Ease**. The preview shows the outline of the cut. For a custom pattern,
you can see the outline of its panels on the rig. Seams, stiffness and weight take effect when
the garment is cut or simulated. Confirm the form to generate the appearance with FLUX 3 Klein
and TRELLIS.2, then cut and colour the garment to the rig. Use the pencil and **Cut again** to
adjust a finished garment and keep its existing appearance.

During simulation, shirts, coats and dresses hang from their supports. The sleeves
follow the arms while the fabric across the torso can swing away from the body.
Run the simulation again to see this on an existing garment.

When the cut is ready, the worker fits the garment under its own weight. The shoulders,
waistband, neckline or crown support it according to the cut. For custom panels, pins hold
the fabric in place. A connected piece without pins hangs from its upper edge. Rigid pieces keep their
shape. The finished preview shows the resting fit, which also starts the clip simulation.

Click a tile to put the garment on the rig or take it off. You can try several together,
including a draft you are editing. The viewer stays in the rest pose, with the camera free
to orbit. Use **Wireframe** to see the mesh of the character and the garments it is wearing.
Use **Save outfit** to keep a named selection for this rig in this browser.

Under **Fabric**, choose cotton, silk, denim or wool to set roughness, sheen, stiffness and
weight together. Use **Fine adjustments** to refine these starting values without changing
the cut.

With the NVIDIA animation worker, **Simulation method** offers **Blender · CPU** (default)
and **NeDO · NVIDIA GPU**. The choice applies to both the breeze test and selected clips.
The first NeDO run compiles GPU kernels and can take longer. The history identifies the
solver used for each result. Changing solvers does not require cutting the garments again.

**Breeze test** simulates up to 12 worn garments on the stationary character, even without
a clip. Open **History** to replay a test and **Return to fitting** to resume editing.

In **Apply to animations**, the selection follows the outfit until you check or uncheck a
garment. **Use current outfit** restores that link. Choose your clips and set **Settling frames**
between 4 and 60. The cloth takes that many frames to reach the first pose and as many again
to settle. **Simulate the cloth** runs the
simulation for each selected clip. Open a result to play or download it.

Fitted pieces such as shirts and trousers can wrinkle and swing between their anchors.
The worker gradually limits large departures from the moving body. To update an existing
clip, simulate it again with the saved garment. There is no need to cut it again.

If the fabric rides up during fitting, the worker uses the unloaded cut to release the fold
before layering. This also applies to previously saved fittings that include the cut.

Before simulation, each garment above layer 0
is fitted over all lower layers. The fit uses the surface normals of the underlying garments
to leave room over folds. Garments on the same layer do not reshape each other.
Blender uses inner garments as collision surfaces for outer layers.
NeDO computes contacts between all pieces together. See
[ADR 0066](../decisions/0066-clothes-are-cut-to-the-collider-of-a-rig-and-simulated-by-blender.md).

### Custom panels

Under **Custom panels**, draw the vertices of each outline in order. The horizontal midpoint
faces the front of the character. Adjust coordinates and anchors, or anchor a whole panel.
Join two edges by their panel number and starting vertex. Export the pattern JSON to use it
on another compatible rig.

## Downloads

| Button | What you get |
| --- | --- |
| **Download GLB** | The 3D model (or the rigged and animated model) as GLB |
| **Download FBX** | The same as FBX |
| **OBJ (zip)** and **STL** | The 3D model as OBJ in a zip, or as STL |
| **All clips in one GLB** | Every clip of a character in one file |
| **Download image** | The picture |

OBJ, STL and the combined GLB are built in the interface from the files the workers wrote.

## Split a character into pieces and assemble them

**Split into parts** redraws the body, the head and the hair from the picture and models them
separately; the face and the hands get the full detail. Choose a set of **Parts**:

- **Body and head**: two parts, the head keeps its hair and whatever it wears. The safest.
- **Mannequin in 3 parts**: body, bald head and hair done separately. Suited to a bare head
  without a beard: a hat, a helmet or a beard would be lost.
- **Seven parts**: head, hair, torso, legs, arm, hand, foot. More detail, more placement: the
  head, the hair, the torso and the legs are stacked by usual proportions, and the arms, hands
  and feet are set beside the character for you to place in the editor.

You can **Add a part…** (a clothing item or an accessory, which you name in **Designation**,
for example "the red hooded cape"), **Remove this part**, or **Redo** one. **Also make the 3D
models** makes a light 3D model of the whole character too, against which the parts are placed.
**Split** starts the work.

**Assemble** places the parts, then opens the editor. You can look elsewhere while the parts are
placed: the editor opens when you come back to the character, and **Resume assembly** opens it again
later. Select a part, then drag the handles or enter its **Position**, **Rotation** and **Size**
(the tools are **Move**, **Rotate** and **Size**, with a **Mirror**, **Place on the ground**,
**Reset**, **See all**, and the views **Profile** and **Top**). At least two parts in 3D are needed.
**Merge into one model** merges them into one model with one texture. The result is marked
**Assembled**.

## The library

The **Library** keeps every creation: a picture with the models, rigs and clips made from it.

- **Search**: a word of the prompt or of the file name.
- Two filters: **Pictures** (Any origin, Generated, Brought by you) and **3D models** (With or
  without, With a 3D model, Without a 3D model).
- **Order**: Latest activity first, Newest first, Oldest first, Best mark first.
- **Show as grid** or **Show as list**, and **Expand library** or **Collapse library**.
- **Review the pictures without a mark** reviews the pictures shown that have none yet (twelve
  at most).
- **Delete creation** deletes a result and its files; the question lists the results made from
  it that go with it. It is refused while a job made from it, or a job that reads its files (an
  edit of the picture, a piece being merged, a review planned in a chain), waits or runs:
  cancel that job or let it end first.

**Compare** shows two models of a creation side by side with linked cameras (**Left model** and
**Right model**); **Exit comparison** goes back.

### Import a library of the prototype

If you set `GLAISE_PROTOTYPE_LIBRARY` (see [Installing](installing.md)), the interface shows
**Import a prototype library** with the number of items and how many are already here. **Import**
copies items, **Stop** and **Resume** pause it, and **Skipped items** lists what could not be
read. Items come in as finished jobs, marked "Imported from the prototype". The files of the
prototype are only read. An imported 3D model cannot be exported again.

## Memory

At the top, the gauges show **VRAM** and **RAM**. The **Memory** panel (from the gauges) shows for
each what Glaise holds, what other programs hold and what is left to the system. **Limit for
Glaise** is the budget: a slider and an exact value, in GB, with its origin beside it (**Detected**,
**Configured**, **Chosen**). A value typed in the exact field is saved on Enter or when the field is
left; moving through the field without typing changes nothing. **Automatic** goes back to the
detected budget and reads the machine again; while a job runs, the reading waits until it has ended
and the previous budget stays in force meanwhile. The panel also lists what holds memory, with
**Park in RAM** (the model of an idle worker waits in RAM) and **Unload** for each.

The **Models** window lists every model with its licence, its size on disk, its files
(Missing, Partial, Complete, Downloading) and whether it fits ("Fits at full memory", "Fits in
reduced mode"). A model that exceeds the budget is marked "Model exceeds memory budget". It
offers **Download** and **Delete files**. A lighter version often reads files of its full model:
a quantized transformer of FLUX 3 Klein keeps its encoder and prompt upsampler. Those files count
in its size on disk, and only what is missing is shown as left to download, so a version whose
full model is installed asks for its own file alone. **Delete files** works file by file: a
file stays while another installed model reads it, so the full model's encoder stays while a
lighter version still uses it, and a version that reads only files of its full model can delete
them once the full model's files are deleted. A version that reads exactly the files of another,
such as FLUX.2 klein 4B NF4, which quantizes the weights of FLUX.2 klein 4B while it loads, shares
all of them: deleting the files of either removes them for both. What fits which card is on the [hardware
page](hardware.md).

At the top of the Models window, **Workflows** gathers the models of a whole chain: the default
chain, one aligned on the image with Pixal3D, an open chain of models that allow commercial use, one
for an 8 GB card (FLUX 3 Klein and TRELLIS.2 in INT8, for 8 GB of VRAM and 32 GB of RAM: the prompt
is not rewritten and 3D models are made at 512 or 1024), and others. Each card says what is
installed and what is left to download, and **Use this workflow** sets the model of every stage at
once. A stage can still be given another model where it is asked for: the **Model** list sits beside
the button of a picture, a 3D model, a review, a rig or a clip. The **Hugging Face account** section
takes the token that some models ask for ([installing](installing.md#the-hugging-face-token)).

When Glaise3D runs its workers without Docker, the Models window also lists their **Engines**:
what each worker runs on (Python, PyTorch, the CUDA libraries), installed once from the internet,
several gigabytes each. **Install** fetches one and starts its worker; **Update** appears when a
new version of Glaise3D changed what an engine holds; **Delete** stops the worker and gives the
disk space back, and keeps its models. A stage whose engine is missing says so under its button
and offers to install it there. The engines that use the graphics card need NVIDIA driver 570 or
newer; with an older one the window says so and does not offer them.

The **Colour palette** button opens the looks: three skins (Atelier, Planche, Galet) for the
shapes and the headings, twenty palettes for the colours, and **Custom**, a palette of your own
made from five colours, which can be shared as text.

## One request for everything

In the Generate window, the **Then** section chains the following stages to the picture: a 3D
model, its rig, and **Usual clips** right after (with **Rig tries** and **Clip tries**). The
**Custom animations** switch adds movements of your own to the chain, one field per movement, with
or without the usual clips; the Rig card offers the same switch. Because
a rig uses the Game export setting, the chain says so. The control plane carries the chain out,
even if you close the page.
