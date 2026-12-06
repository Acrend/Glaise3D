---
title: "Origins: what the prototype built, measured and learned"
description: A report on the prototype's history - its features, the experiments it ran with their verdicts, its measured performance and the rules it converged on.
sidebar:
  label: Origins of the project
---

This repository starts from a clean history
([ADR 0002](../decisions/0002-start-from-a-clean-history.md)). This page is what replaces the
prototype's git log: a digest of its 54 commits, its lab journal and its benchmark results, written
for the people and agents who will rebuild it.

> [!NOTE]
> The prototype's repository is private. Commit identifiers and section titles of its journal are
> quoted, in French, so that maintainers can find the source of each line in the archive. The
> report was compiled on 4 December 2026 with the help of an AI assistant and spot-checked against
> the journal: treat a surprising number as something to verify.

It describes the prototype as committed at `7da7303` (4 December 2026, the 52nd commit). Two
commits followed that evening; the timeline summarises them. Sources are the git history, the
README (a user manual followed by a dated lab journal), the roadmap, an archived roadmap journal
("journal" below) and a survey of published work.

## What the prototype is

"Glaise" is a local 3D studio: it generates textured models from a text or an image, then rigs and
animates them, entirely in Docker on one RTX 5090. A FastAPI gateway (queue, library, VRAM
arbitration) drives four GPU workers (image, 3D, judge, rig); the interface is build-less
HTML/CSS/JS with three.js (README, "Structure"). Image and 3D models do not fit together in 32 GB of
VRAM: one waits in RAM.

| Stage | Model or tool | Licence class (README, "Licences"; journal) |
| --- | --- | --- |
| Image | FLUX 3 Klein (default); Qwen-Image 2.1 Turbo; FLUX.2 klein 4B | under conditions; non-commercial; free |
| Cut-out | RMBG-2.0 (default); BiRefNet; ISNet | non-commercial; free; free |
| 3D | TRELLIS.2-4B (default) or Pixal3D, both through DINOv3 | free; DINOv3 under conditions |
| Export, texture | in-house export and image reprojection on nvdiffrast (default) or an in-house OpenGL rasteriser (« rasteriseur libre »); unseen sides repainted by the image model | non-commercial; free |
| Judge | llama.cpp with Qwen3.8 27B, Gemma 4 12B, Qwen3.5 9B | not reviewed |
| Low-poly, quads, relief | Open3D decimation; Blender QuadriFlow; LATO.2; Hi3D v1.0 | free; Hi3D under conditions |
| Rig | SkinTokens (default), UniRig | free |
| Animation | UniMate | non-commercial weights |
| Pieces (« pièces »), assembly | image model redraws the pieces, one 3D job each, in-house placement and atlas merge | as the tools above |
| Cloth; hair | in-house spring bones; HairDeck (not wired) | none; SAM 3 under conditions |

## Timeline

One author, four commit days; every commit has an AI-assistant co-author trailer. Work from 29 Nov
to 3 Dec landed in one commit (`66dcf8f`).

- **First commit** (`13a43df`, 28 Nov): the chain already ran end to end (image, TRELLIS.2, export,
  judge, rig, animation, Hi3D, head graft); web survey (`05920ce`).
- **28 Nov**: reprojection reworked and made the default (`3d2da42`, `8dce9a1`, `c8a3d65`,
  `0195290`); Hi3D button added, withdrawn, then restored as experimental (`3b6ede5`, `75e9e95`,
  `0195290`); held-object warning (`3d2da42`, test `6d0008c`); LATO.2 export and a repainted second
  view at the bench (`cc29b86`).
- **29 Nov**: after three reports of "improvements" damaging models: reference twin (`ce2b348`), the
  no-regression rule (`1027c5e`), a 16-subject ensemble bench (`930b1be`); repainted views with a
  judged duel, decimation, memory leaks (`4c2ab00`, `56e8a3c`, `aa271f5`, `d056451`); head refined
  in place (`ae8b9e3`); library sorting (`3dce464`).
- **30 Nov–2 Dec** (`66dcf8f`): quad retopology; model panel with variants and versions; VRAM/RAM
  budgets and memory bench; remote gate and phone layout; spring-bone cloth; Generate window and
  Edit pane; free alternatives (FLUX.2 klein 4B, BiRefNet, in-house rasteriser); Step1X-3D and
  Direct3D-S2 benches; roadmap rewritten around an external character pipeline (pieces, assembly,
  Blender boards).
- **3 Dec**: piece placement redone (`23638ab`); reprojection aligned on features (`0901e46`,
  `d48009f`); atlas fix (`6605466`); neck fixes (`43ec58c`, `a7632e2`, `ce6b451`); "redo this piece"
  (`9a0a95e`); OmniPart, Hunyuan3D-Part and merge attempts, none kept (`675ebb1`); night plan and
  leads (`fd7cd3a`, `f546c13`, `523e687`, `9478f4f`); ISNet option, head-registration and
  neck-junction benches (`4823b1d`, `02cc3fc`).
- **4 Dec**: head depth from the block (`d3ea106`); ISNet in the menu (`913c14d`); resume an
  assembly (`5b8027c`); model chips, memory panel, "Models" mock-up (`337f68f`); Pixal3D and "En
  tirer un personnage" (`35000f9`); reprojection on the in-house rasteriser, pieces placed on the
  block (`6574bc5`, `e9da250`); version identity card (`4018281`); skins (`7da7303`).
- Documentation or bench-only commits: `6ea93b6`, `37ebb34`, `4955fa0`, `65813c6`, `324b873`,
  `0fbd984`, `e28c48d`, `4925c07`.
- **After the snapshot** (`b44379a`, `e2ca1f9`): VRAM measured per workflow; an "8 GB card" workflow
  (4-bit FLUX.2 klein 4B, TRELLIS.2 at 512) run under a 6 GB PyTorch ceiling on the 32 GB card
  (peaks 3.0 and 2.8 GB), not on a real 8 GB card; a ten-subject default bench; an English interface
  layer.

## Feature inventory (parity checklist)

`[x]` exists at the snapshot; `[ ]` does not.

### Generation

- [x] Text or imported image → 3D from one "Generate" window (« Générer »); N image variants; seed,
  steps, guidance.
- [x] Framing presets (« Cadrage »): auto, object, character (front, A-pose, 2:3), free; warning on
  held objects.
- [x] Image edit by instruction; restart from an image or its settings.
- [x] Choice of image model, cut-out, rasteriser and 3D engine; fineness 512, 1024 or 1536
  (preselected).
- [x] "En tirer un personnage": a photo plus a phrase designating one person gives front, back and
  profile images; only the front enters the 3D model.
- [x] One switch chains image, closed mesh, rig and a full animation set; queue with progress,
  cancel, clear.

### Library and versions

- [x] One entry per image: search, cumulative filters, sorts, grid or list, keyboard navigation,
  "new" badge.
- [x] 3D generations kept as variants with their latent; exports kept as versions with duel verdict
  and reference twin; re-export without regenerating.
- [x] Version identity card and "use these parameters" (`4018281`; documented only after the
  snapshot).

### Export

- [x] Presets: all-round (« Polyvalent », 500k faces, 4K), game (« Jeu », 60k, 2K, normal map),
  rig/animation (50k, openings capped).
- [x] Version composer: mesh (preset, decimated to N faces, quads, LATO.2 experimental); texture
  (size; reprojection, default on; repainted back and sides, default off); head (original, refined,
  grafted); relief (Hi3D, experimental).
- [x] Advanced: Taubin smoothing, sharpness, normal map, crisp metal map, auto-straighten, WebP.
- [x] Formats: GLB; OBJ and STL conversions; quad FBX (textured) and quad OBJ (bare); rig GLB;
  animation GLB and FBX; all clips in one GLB.

### Quality judging

- [x] One or several local vision models mark criteria 0–10; the app computes a mark out of 100
  (capped at 65 with a major defect, 35 with a blocking one).
- [x] Duel against the starting export after head and repainted-view steps; if the step loses, the
  starting export reopens.
- [x] Six-view boards, textured and clay, by Blender or a fast renderer.

### Rig & animation

- [x] SkinTokens or UniRig, 1–3 tries with the best kept; smoothed weights; optional remesh first.
- [x] Clips from a sentence: 1, 3 or 5 tries ranked by measured defects, boards, loop, chained
  sentences, full set (idle, walk, run, jump, attack).
- [x] Cloth (« Tissu »): spring bones with advisory checks, tagged "running-in" (« en rodage »);
  garment-based cloth is a bench prototype (ROADMAP).
- [ ] Hair (HairDeck image built only); accessory on a bone; keyframes for UniMate.

### Pieces & assembly

- [x] "Split into pieces" (« Séparer en pièces »): body + head (default), three pieces, or seven;
  garment or object piece; redo one piece; a Pixal3D block queued as placement template when
  missing.
- [x] Assembly: automatic placement, move / rotate / scale / mirror, four views, merge into one mesh
  and one atlas (4096 default), resume a merged model.

### Memory, models, look, access

- [x] Memory panel opened from the VRAM and RAM gauges: contents of VRAM, RAM and disk; app limits;
  park or unload the idle model; "Balanced" or "All in VRAM".
- [x] Model chip per stage; "Models" window with workflows and a catalogue (licence, size, disk
  state).
- [ ] **Model download is a mock-up** (simulated, nothing written; no deletion or file check);
  weights really download on first use.
- [x] 12 palettes and three skins (`7da7303`).
- [x] Phone layout under 980 px, checked in emulation only.
- [x] Remote-access gate: nginx container, one token, attempt limits, cross-site writes refused;
  meant for one day, no accounts.
- [x] Licence roll-up on every model, rig and animation, and in the Generate window.
- [x] Viewer: textured, raw colour, clay, wireframe (quads as quads), comparison.

## Experiment ledger

"≤28 Nov" means measured before the first commit. Duel scores are wins-losses-ties for the idea
tried (local judge, both orders), then mean marks out of 10.

### Generation, export, geometry

| Date | Tried | Verdict | Key numbers | Where |
| --- | --- | --- | --- | --- |
| ≤28 Nov | 25 geometry steps instead of 12 | kept conditionally (option) | sharper armour; darker texture, faces no better | "Ce que les bancs d'essai ont montré" |
| ≤28 Nov | Texture guidance above 1; conditioning image at 1536 px | rejected | burnt colours on 3 images of 4; smeared patterns | same |
| ≤28 Nov | 500k faces + 4K vs 60k + 2K | both kept | indistinguishable on screen; 72 MB vs 18 MB | same |
| ≤28 Nov | xatlas directly; UV cut on a smoothed copy | rejected; kept | same islands within 3 %, 9–144 s vs 1–6 s; copy: 25 % fewer islands | same |
| 29 Nov, 2 Dec | Fineness 1536 vs 1024 | kept (default 1536) | faces better in close-up, 16–54 s; fingers fused at 1024, separate at 1536 | "Autres mesures de la nuit"; journal |
| ≤28 Nov | Poisson reconstruction (watertight) | rejected | knight: genus 3,694, 12,860 UV islands; hollow eyes | "Remailler avant le rig" |
| ≤28 Nov | Capping openings at 50k faces | kept (rig preset) | boundary edges elf 1,503 → 14; rig score better 4 times of 8, worse 4 | same |
| ≤28 Nov | Auto-straighten by symmetry, four versions | kept (v4, bounded to ±50°) | v1: dragon 37.6°, about 20° too much; v3: elf turned 90° on 2 exports of 5; v4: 81° → −0.8° | "Vers le rig et la retopo" |
| 28 Nov | Hi3D relief refinement | kept conditionally (experimental) | elf, 60k faces: 547 free edges vs 1,503; capes shredded; TRELLIS alone best of three on elf and paladin | "Géométrie affinée par Hi3D" |
| 28 Nov | Prompts against held objects | kept (UI warning) | object held in 4 images of 4 despite "empty open hands" | "Objets tenus" |
| 30 Nov | "No reflections" image | rejected | matte suffix changes the character; no 3D gain | "Image « sans reflets »" |
| 2 Dec | Denser hands in the rig export | inconclusive | 50,000 faces as sharp as 200,000; one character | journal |

### Image reprojection

| Date | Tried | Verdict | Key numbers | Where |
| --- | --- | --- | --- | --- |
| 28 Nov | On-screen orientation test; occlusion threshold 0.07 of model size | kept | coverage elf 25 → 30 %, paladin 23 → 37 % | "Reprojection : ce que le banc du 28/11" |
| 28 Nov | Small optical-flow nudge; local tone matching | rejected | eyes deformed over 3 repetitions; green band in hair | same |
| 28 Nov | Default on; abandon threshold IoU 0.90 → 0.84 | kept | 3 models of 15 dropped at 0.899, 0.896, 0.853 | "Régénération du 28/11" |
| 28–29 Nov | Camera fitted on a lightened copy | kept | dense exports 0.0 → 0.91; duel vs no reprojection 11-0-5 (5.0 → 7.7) | "Recalage de caméra" |
| 28 Nov | Flipped image for three-quarter views; geometric mirror | kept (self-refusing); rejected | accepted on dragon (0.86), refused on four animals (0.50–0.79); mirror: 0.7 % of surface | "Bancs du 28/11 au soir" |
| 29 Nov | Stronger tone matching | rejected | washed-out hair | "Autres mesures de la nuit" |
| 30 Nov | Material agreement (image dropped where its hue contradicts the volume) | kept (default) | 17 subjects: 1-0-16, 7.62 → 7.94 | "Accord de matière" |
| 3 Dec | Wide optical flow moving image features onto the model's | kept (default) | 17 subjects: 2-1-14; doubled faces (2 heads of 6) gone | "Journée du 3/12" |
| 3 Dec | Cut on feature mismatch; earlier oblique refusal; front/flank gain | rejected | too noisy; 1-1-15; 0-1-3 | same; "Suite du 3/12" |
| 4 Dec | Reprojection on the in-house rasteriser | kept | overlap 0.974 on both; export 93 s vs 47 s | "4/12 (15 h)" |

### Repainted views, head

| Date | Tried | Verdict | Key numbers | Where |
| --- | --- | --- | --- | --- |
| 28–30 Nov | Unseen sides repainted by FLUX and projected | kept (default off) | fit 0.89–0.98; back adds 24–36 % of surface; showcase 7-2-7; wins or costs nothing in 17 cases of 19 | "Vues repeintes : dos et profils"; "… la sorcière du jour" |
| 29 Nov | Four views for three-quarter subjects; top view from the front | kept; rejected | +7–15 % and +5–9 %; top view 2–4 % | "Fin de nuit" |
| 29 Nov | Head generated apart and grafted | kept conditionally (on demand) | judge frames the head 16 times of 16; duel 0-4-4 | "Tête détaillée : cadrage et greffe refaits" |
| 29–30 Nov | Head refined in place | kept conditionally (not default) | 11 of 11 run, 30–105 s; duel 1-2-8; no gain on 1536 bodies | "Tête affinée sur place"; "Tête affinée sur un corps en 1536" |
| 29 Nov | Head texture without reprojection; guidance 3 and 5; front-only graft | rejected | flat colours; no gain; back of skull detached | "Tête affinée sur place"; "Fin de nuit" |

### Low-poly, quads

| Date | Tried | Verdict | Key numbers | Where |
| --- | --- | --- | --- | --- |
| 28–30 Nov | LATO.2 neural remesh | kept conditionally (experimental) | wolf, 8,007 faces: IoU 0.959 vs 0.853 for decimation; elf face broken; ceiling 8,192 vertices | "Remaillage basse définition"; "Retopologie en quads" |
| 29 Nov | Decimation guarded by silhouette (IoU 0.93) | kept (first in menu) | elf 9,997 faces; wolf raised itself to 19,918 | "Autres mesures de la nuit"; "Fin de nuit" |
| 30 Nov | Quads: solid volume, QuadriFlow, shrinkwrap | kept | 10,000 asked: 8,100–9,100 quads, 0 triangles, 6–25 s | "Retopologie en quads" |
| 30 Nov | Denser zones on head and hands (found by the judge); zones from shape alone | kept; rejected | head deviation elf 0.84 → 0.68 ‰ of height, paladin 1.76 → 1.14 | "Quads : plus de mailles" |
| 30 Nov | Solid-volume fix for hollow subjects | kept | double-layer quads 53 → 0.2 % (elf) | "Quads en double couche" |
| 30 Nov–1 Dec | Second pass at double budget (deviation > 2.5 ‰ or > 4 % of visible surface lost) | kept | fox: 16,846 quads, 2.75 ‰; skeleton lost surface 4.3 → 3.1 % | "Quads : budget doublé"; "Budget doublé : aussi" |
| 30 Nov | Orientation imposed on QuadriFlow | rejected | poles 184/108/216/290 → 256/160/464/476 with rig bones | "Flow des quads" |
| 1 Dec | Wide pockets left open under capes | kept (default) | paladin 3.2 ‰ filled, 2.1 ‰ reopened | "Sujets à cape" |
| 1 Dec | Thin parts thickened before QuadriFlow | kept conditionally (per-subject duel) | dragon lost surface 9.8–12.0 → 6.3–7.0 %; wolves +45 % poles for nothing | "Tiges et pointes"; "Contrôle sur neuf sujets" |
| 1 Dec | QuadWild-BiMDF | inconclusive (not wired) | poles 290 → 218 (samurai), worse elf head; 65–150 s vs 13–16 s; GPL-3 | "QuadWild contre QuadriFlow" |
| 1 Dec | UV seams on quad edges; small holes filled | kept | cut quads 6–13 % → 0–8 per model | "Coutures d'UV"; "Petits trous rebouchés" |

### Rig, animation, cloth

| Date | Tried | Verdict | Key numbers | Where |
| --- | --- | --- | --- | --- |
| ≤28 Nov | SkinTokens vs UniRig | SkinTokens kept as default | better score on 9 models of 9 (robot 69 vs 139) | "Ce que l'application fait autour des modèles" |
| ≤28 Nov | Several tries per rig and per clip, best kept | kept | rig, same mesh: 73 vs 122; one clip prompt: 43, 46, 143, 300 | same |
| ≤28 Nov | Skin weights smoothed | kept | torn edges −30 to −70 % on 27 rigs | same |
| ≤28 Nov | Bones named by the 27B model; by the 9B | kept; rejected | fox: 0 → 49 of 49 named, walk 0.10 → 1.19 heights; 9B: 10 right of 50 | same |
| ≤28 Nov | Clip fixes: smoothing, foot contacts, foot locking | kept (if the score drops) | jerk −28 %; slide 0.74 → 0.40 heights/s, score 75 → 54 on 60 clips | same |
| ≤28 Nov | Guidance 5; UniMate IK mode; vision model ranking clips | rejected | 87 vs 83; 89 vs 83; same board 9/10 for two prompts | same |
| ≤28 Nov | Guidance 9 when motion stalls | kept conditionally (fallback) | cat 0.05 → 0.21 height; no gain elsewhere | same |
| 1–2 Dec | Spring-bone cloth | kept conditionally (advisory) | 118 clips: stretch better on two characters only (77 → 22 ‰, 36 → 22 ‰); capes 56 → 97 ‰ | journal |
| 2 Dec | An external Blender cloth setup on the one-shell mesh; separate garment | rejected; inconclusive | original preferred 4-0; garment walk 15.5 → 2.8 ‰, runs lost | journal |

### Alternatives, pieces, assembly

| Date | Tried | Verdict | Key numbers | Where |
| --- | --- | --- | --- | --- |
| 2–3 Dec | An external texture chain | rejected | 16 subjects: 0-14-2 against our reprojection (3.7 vs 7.9) | "Sa chaîne de texture contre la nôtre" |
| 2 Dec | In-house rasteriser for baking | kept (option) | 0.17–0.39 % of texels differ | journal |
| 2 Dec | Step1X-3D; Direct3D-S2; UniTEX | inconclusive (bench only) | shape duels vs TRELLIS.2: Step1X-3D 1-0-2, Direct3D-S2 0-0-3; Direct3D-S2 free texture 0-3-0; Step1X-3D texture and UniTEX not free; UniTEX never completed | journal |
| 3 Dec | Blender boards for the judge | kept | same verdict as fast boards (0-11-6 vs 0-11-5) | ROADMAP |
| 3 Dec | Three pieces vs body + head, against one block | body + head kept (default) | three pieces 0-8-0 (3.2 vs 7.9); body + head 10-1-13 over three draws | "Personnage en pièces"; "Suite du 3/12" |
| 3 Dec | 512 retry; atlas without alpha premultiplication | kept | pieces vs block 3-3-2 → 3-2-3 → 5-0-3 (7.6 vs 5.0) | "Suite du 3/12" |
| 3 Dec | OmniPart; Hunyuan3D-Part; merge attempts (ICP cut, neck seam, hue matching, voxel melt) | rejected | OmniPart 0-5-3 (4.1 vs 6.9); Hunyuan3D-Part 4 failures of 8, licence excludes the EU | "Soir du 3/12" |
| 3 Dec | Body prompt: neck cut flush and closed | kept | judge 3-3-2; neck step gone on 8 of 8 in the viewer | same |
| 4 Dec | Head depth from the block model | kept | error was −2.4 to +7.1 % of height; 8 of 8 handled | "Nuit du 3 au 4/12 : la tête décalée" |
| 4 Dec | ISNet vs RMBG-2.0 | kept (in menu) | 0-1-7 (6.50 vs 6.56) | "Nuit du 3 au 4/12 : bancs de la file" |
| 4 Dec | Pixal3D (ComfyUI, 1536) vs TRELLIS.2 | kept (second engine; no in-app duel) | 1-3-4 (6.12 vs 6.69); 42–80 s, 3–12 GB | same |
| 4 Dec | Free chain without reprojection; PartCrafter; Manifold union | rejected; rejected; inconclusive | 0-4-4 (5.50 vs 7.62); 0 draws of 24 split head and body; pieces not manifold | same; ROADMAP |
| 4 Dec | Pieces placed on the block; head size from two measures | kept (old placement on disagreement) | three pieces: new wins 4 of 4 (6.0–8.5 vs 2.0–4.0); two pieces: 2 ties; measures agree on 3 and 2 bench subjects of 8 | "4/12 (16 h)" |

## Measured performance

One machine: RTX 5090 (32 GB of VRAM), 125 GB of RAM.

### Warm timings in normal use

| Stage | Time | Conditions | Where |
| --- | --- | --- | --- |
| Image | 14–22 s | models already in RAM | "Mémoire : comment c'est géré" |
| 3D model | 60–100 s | fineness 1024, 500k faces, 4K texture, models in RAM | same |
| Re-export from the latent | 20–60 s | depends on face count | same |
| Pixal3D | 56 s hot with export; load 42 s | 1024, 300k faces; torch VRAM peak 14.2 GB, worker RAM 19 GB | "Pixal3D, second modèle 3D" |
| Rig | about 35 s (SkinTokens), 50 s (UniRig) | plus 20–30 s of loading per task | "Rig et animation" |
| Animation | 4 tries in about 45 s; text to animated character about 7 min | 2 s clips; 12 queued tasks | "Ce que l'application fait autour des modèles" |
| Repainted views | 4–5 min | per model | "Vues repeintes : la sorcière du jour" |
| Head refined in place | 44 s | 100–120 s when generated apart | "Tête affinée sur place : branchée" |
| Hi3D 512 / 1024 / 1536 | 25 / 40–57 / 80 s | VRAM peak 6.6 / 12 / 15.5 GB | "Géométrie affinée par Hi3D" |

**Cold peaks per stage** (README, "Mémoire : pics réels par étape"; budgets 28 + 80 GB, "Balanced"
placement, cold start; VRAM and RAM in GB, summed over workers at the same instant). The times come
from a throttled night and include about 155 s of cold TRELLIS loading in each 3D step: read them as
upper bounds. Not measured: high-definition image, head graft, Hi3D 1536, image in "All in VRAM".

| Stage | Time | VRAM | RAM | Largest VRAM holder |
| --- | --- | --- | --- | --- |
| Image, FLUX | 69 s | 19.6 | 41.6 | prompt rewriting 18.5 (denoising 11.8) |
| Image, Qwen-Image | 35 s | 18.3 | 36.9 | encoder 17.1 |
| 3D 512 / 1024 / 1536 | 206 / 229 / 242 s | 5.3 / 6.7 / 11.4 | 23.8 | 3D worker |
| 3D 1024 / 1536, "All in VRAM" | 212 / 231 s | 21.9 / 24.8 | 23.3 | 3D worker |
| Export game / all-round / decimated | 188 / 324 / 198 s | 6.7 | 22.4–23.9 | 3D worker 5.5 |
| Head refined | 349 s | 22.5 | 41.5 | judge 27B 20.6; 3D 12.8–14.9 |
| Repainted views | 752 s | 22.5 | 44.5 | judge 20.6; image 18.7 |
| Quads 10,000 | 259 s | 22.5 | 26.2 | judge 20.6 (zones); 3D 5.5 |
| LATO.2 | 244 s | 8.6 | 23.3 | rig worker 7.2 |
| Hi3D 1024 | 288 s | 16.0 | 23.3 | rig worker 14.6 |
| Rig SkinTokens / UniRig | 323 / 310 s | 17.9 / 13.9 | 27.0 / 25.1 | closed export 16.7 / 12.8 |
| Animation | 42 s | 3.0 | 9.9 | rig worker 1.6 |
| Judge 27B / 12B / 9B | 13 / 12 / 9 s | 22.5 / 15.5 / 12.2 | 25.6 / 18.9 / 14.6 | judge 20.6 / 13.6 / 10.3 |

**What fits in three memory tiers** (VRAM + RAM in GB; same README section)

| Stage | 8 + 16 | 12 + 32 | 24 + 64 |
| --- | --- | --- | --- |
| Image (FLUX or Qwen) | no | no | yes |
| 3D 512 and 1024, exports, decimation | VRAM yes, RAM no (≈ 23) | yes | yes |
| 3D 1536 | no | just (11.4) | yes in "Balanced"; no in "All in VRAM" (24.8) |
| Head refined | no | no | just (22.5) |
| Repainted views | no | no | just (22.5) |
| Quads | no with zones; without zones, like an export | yes without zones; just with the 9B judge; no with 27B | just |
| LATO.2 | no (8.6) | yes | yes |
| Hi3D 1024 | no | no (16.0) | yes |
| Rig | VRAM yes without refined head, RAM no | yes without refined head | yes |
| Animation | yes | yes | yes |
| Judge 27B / 12B / 9B | no | no / no / just | just / yes / yes |

What the README concludes:

- In 8 + 16 only animation fits: 3D up to 1024 passes on VRAM, but TRELLIS weights hold 21 GB of
  RAM, and FLUX and the judges are out. In 24 + 64 everything fits, with under 2 GB of margin once
  the 27B judge is loaded.
- The VRAM ceiling bounds PyTorch only. Under a 12 GB budget the 3D worker really took 14.9 GB
  (torch 9.3–9.8) and the 27B judge its 20.6 GB.
- The RAM budget acts between tasks only: TRELLIS occupies 21–22 GB under a 16 GB budget as under
  80.
- Declared load needs (image 80, 3D 50, judge 30, rig 24 GB) are overestimates; measured resident
  memory is 38.7–40.0, 21.0–23.6, 19.0 / 12.3 / 8.0 and 3.9–10.6. Proposed, not done: 45, 26, 22 and
  12. An earlier passage ("Mémoire allouée à l'application") says FLUX climbs to 73 GB while
  loading; the README does not reconcile the two.
- The tiers were tried with the app's budget sliders on this machine: at 12 + 32, FLUX failed in 17
  s, but refined head, rig, quads and the 27B judge "succeeded" over budget (16.1–22.5 GB real). No
  real 8 or 12 GB card was tried.
- Leaks fixed on 29 Nov: image worker about 46 GB per reload cycle, 3D worker 70 GB after eight
  tasks ("Autres mesures de la nuit"; "Fin de nuit").

## Working rules the project converged on

- **A refinement never replaces the model it starts from unless it wins against it**, judged on the
  textured model (ROADMAP).
- **Duels in both orders**: a verdict counts only if it holds both ways, because the judge favours
  the model shown second (README, "Nuit du 29/11"). Boards and viewer captures have the last word.
- **The judge and the measures advise**; they never discard a requested result (ROADMAP).
- **Repeat before concluding**: exports and QuadriFlow are not deterministic; a new draw moves a
  piece subject by ±3 points (README, "Suite du 3/12").
- **Target: a 100 % open-source chain**, every non-free dependency flagged in the app (ROADMAP).
- **Rejected ideas are written down.**

## Licensing picture

The app keeps a registry with three levels and gives each file the most restrictive level among the
tools that produced it; checked against the licence texts on 30 Nov 2026, not legal advice (README,
"Licences").

| Level | Tools |
| --- | --- |
| Non-commercial | Qwen-Image 2.1 Turbo (Qwen Research License); RMBG-2.0 (CC BY-NC 4.0); nvdiffrast 0.4.0 (Nvidia Source Code License); UniMate weights (CC BY-NC 4.0) |
| Commercial under conditions | FLUX 3 Klein (images usable under USD 5 M of annual revenue); DINOv3; Hi3D v1.0; SAM 3 |
| Free | TRELLIS.2, Pixal3D, MoGe-2, NAF, LATO.2, SkinTokens, UniRig, Blender and QuadriFlow, FLUX.2 klein 4B, BiRefNet, ISNet, the in-house rasteriser |

- The default chain passes through RMBG-2.0 and nvdiffrast: **no default export is commercially
  usable as is**. Every animation carries UniMate's non-commercial weights, with no known free
  replacement. Rigs are free.
- The freest chain (FLUX.2 klein 4B, ISNet, in-house rasteriser) still rolls up to "commercial under
  conditions": both 3D engines read the image through DINOv3 (journal, 2 Dec).
- Licences excluding the EU ruled out Hunyuan3D-Part and PartCrafter; ComfyUI and QuadWild are
  GPL-3.
- Pixal3D's original weights card shows an "EU not authorised" flag with no matching licence clause:
  to clarify before selling (README, "Pixal3D, second modèle 3D").

## Known problems and open questions at the snapshot

- **Assembled characters**: neck junction and skin tone between head and body; head tilt not read
  from the block; heads with a helmet, hat or hood keep the old placement (README, "4/12 (16 h)").
- **Reprojection** (as of 30 Nov; journal): residual marks on some heads (fringe band, cheek streak,
  temple spot).
- **Geometry and cloth**: hair-heavy heads overflow GPU memory in the TRELLIS.2 shape decoder; quads
  lack anatomical edge loops; cloth zone detection is unreliable.
- **Memory**: after a bake on the in-house rasteriser the 3D worker keeps about 6 GB of VRAM and the
  judge cannot load until that worker restarts (README, "Nuit du 3 au 4/12 : bancs de la file").
- **Build**: some fixes exist only in running containers, not in the images.

Next in the ROADMAP ("Ensuite, dans l'ordre"): neck weld; garment and object pieces; animating the
assembled character; cloth and hair on separate pieces; per-stage validation; removing the remaining
non-free parts.

From the web survey (survey, not tested here): Pixal3D multi-view, SUPRA-Tex for textures,
accessories attached to a hand bone, retargeted motion libraries.

## What the rewrite should carry over or leave behind

The report writer's interpretation, not the sources'.

Carry over: the duel-against-reference guardrail and its both-orders protocol; the ledger habit;
image reprojection, which decides texture sharpness in every comparison above; the licence roll-up.

Leave behind or rethink: budgets that only bound PyTorch; the mock download manager; fixes living
only in containers; piece-placement heuristics tuned on one to eight subjects; cloth zone detection.
