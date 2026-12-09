#!/bin/sh
# Smoke test of the real workers, through the public API of the running GPU stack only:
#
#   task up:gpu && task test:gpu          (or: scripts/gpu-smoke.sh)
#
# `curl` and `python3` are not guaranteed on a contributor's machine, so the checks run in the
# `e2e-app` tool container (Node.js), on the network of the application, as `task test:app` does.
# It prints one line per check, then the measures of the jobs, and exits non-zero on the
# first failure. It needs a GPU and downloads the models on first use, so it is not part of CI.
#
# The animation model forbids commercial use and is only downloaded when a person agrees to it.
# This test never agrees by itself: when the model is not on the machine it checks that the job
# says so, and goes no further unless it is run with SMOKE_UNIMATE_DOWNLOAD=1.
set -eu
cd "$(dirname "$0")/.."

HOST_UID=$(id -u) HOST_GID=$(id -g) exec docker compose -f compose.dev.yaml run --rm -T \
  -e SMOKE_UNIMATE_DOWNLOAD="${SMOKE_UNIMATE_DOWNLOAD:-}" e2e-app \
  node --input-type=module -e '
const base = process.env.APP_URL;
const seconds = (ms) => `${(ms / 1000).toFixed(1)} s`;
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function ok(message) {
  console.log(`ok   ${message}`);
}
function fail(message) {
  console.log(`FAIL ${message}`);
  process.exit(1);
}
function check(condition, message) {
  if (condition) ok(message);
  else fail(message);
}

async function api(path, init) {
  const response = await fetch(new URL(path, base), init);
  return { response, body: response.headers.get("content-type")?.includes("json") ? await response.json() : null };
}
const post = (path, body) =>
  api(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}) });

async function waitFor(what, timeoutMs, probe) {
  const deadline = Date.now() + timeoutMs;
  let last;
  while (Date.now() < deadline) {
    try {
      last = await probe();
      if (last.done) return last.value;
    } catch (error) {
      last = { note: String(error) };
    }
    await pause(500);
  }
  return fail(`${what}: gave up after ${seconds(timeoutMs)} (${last?.note ?? "no answer"})`);
}

// Follows a job until it leaves queued/running. The first download of the model takes minutes.
async function finish(id, timeoutMs, onRunning) {
  const started = Date.now();
  let seenRunning = false;
  return waitFor(`job ${id}`, timeoutMs, async () => {
    const { body: job } = await api(`/api/v1/jobs/${id}`);
    if (job.state === "running" && !seenRunning) {
      seenRunning = true;
      if (onRunning) await onRunning(job);
    }
    const label = job.progress ? `${job.progress.stage} ${job.progress.label}` : job.state;
    return { done: !["queued", "running"].includes(job.state), value: { job, seconds: Date.now() - started }, note: label };
  });
}

// 1. Every worker announced its tasks.
await waitFor("the workers", 120000, async () => {
  const { body } = await api("/api/v1/system");
  const reachable = body.workers.filter((w) => w.reachable && w.manifest);
  return { done: body.workers.length > 0 && reachable.length === body.workers.length, value: body, note: `${reachable.length} of ${body.workers.length} workers reachable` };
});
const { body: system } = await api("/api/v1/system");
const image = system.workers.find((w) => w.name === "image");
check(image.manifest.simulated === false, "the image worker is the real one (not simulated)");
const shape = system.workers.find((w) => w.name === "shape");
check(shape.manifest.simulated === false, "the shape worker is the real one (not simulated)");
const judge = system.workers.find((w) => w.name === "judge");
check(judge.manifest.simulated === false, "the judge worker is the real one (not simulated)");
check(system.mode === "live", `the application says it is ${system.mode}, expected live`);

// 2. An image, seed 7, 1024x1024.
const created = await post("/api/v1/jobs", {
  task: "image.generate",
  params: { prompt: "a red enamel teapot on a wooden table, studio light", seed: 7, width: 1024, height: 1024 },
});
check(created.response.status === 201 || created.response.status === 200, `image job created (HTTP ${created.response.status})`);
const first = await finish(created.body.id, 40 * 60000);
check(first.job.state === "succeeded", `image job succeeded in ${seconds(first.seconds)}${first.job.error ? ": " + first.job.error.message : ""}`);
const artefact = first.job.result.artefacts.find((a) => a.role === "image");
check(artefact && artefact.media_type === "image/png", `artefact has role image and type image/png (${artefact?.bytes} bytes)`);
check(first.job.result.metadata.seed === 7, "the seed 7 is reported back");

// 3. The PNG is served as image/png and decodes to 1024x1024 RGB (signature and header read).
const file = await fetch(new URL(`/api/v1/files/${artefact.path}`, base));
check(file.status === 200 && file.headers.get("content-type") === "image/png", "the file is served with content type image/png");
const png = Buffer.from(await file.arrayBuffer());
const signature = png.subarray(0, 8).toString("hex") === "89504e470d0a1a0a";
const width = png.readUInt32BE(16);
const height = png.readUInt32BE(20);
const colourType = png[25];
check(signature && width === 1024 && height === 1024 && colourType === 2, `the PNG is ${width}x${height}, colour type ${colourType} (2 is RGB)`);
check(png.length === artefact.bytes, "the served size equals the size the worker reported");

// 4. A 3D model of that image, at the smallest resolution and file size: it checks the path, not
// the quality.
const chained = await post("/api/v1/jobs", {
  task: "shape.generate",
  params: { image: artefact.path, resolution: 512, seed: 7, preset: "game" },
});
check(chained.response.ok, `shape job created on that image (HTTP ${chained.response.status})`);
const second = await finish(chained.body.id, 40 * 60000);
check(second.job.state === "succeeded", `shape job succeeded in ${seconds(second.seconds)}${second.job.error ? ": " + second.job.error.message : ""}`);
const model = second.job.result.artefacts.find((a) => a.role === "model");
check(model && model.media_type === "model/gltf-binary", `artefact has role model and type model/gltf-binary (${model?.bytes} bytes)`);
const latent = second.job.result.artefacts.find((a) => a.role === "latent");
check(Boolean(latent), "the latent is kept, so that the model can be exported again");

// The board of views that comes with the model: a PNG of three views across and four down.
const views = second.job.result.artefacts.find((a) => a.role === "views");
check(views && views.media_type === "image/png", `artefact has role views and type image/png (${views?.bytes} bytes)`);
const boardFile = await fetch(new URL(`/api/v1/files/${views.path}`, base));
const board = Buffer.from(await boardFile.arrayBuffer());
const boardWidth = board.readUInt32BE(16);
const boardHeight = board.readUInt32BE(20);
check(boardFile.status === 200 && boardWidth === 1536 && boardHeight === 2048, `the board of views is ${boardWidth}x${boardHeight}`);
// A board that drew nothing would be one flat colour, which a PNG packs into a few kilobytes.
check(board.length > 50000, "the board is not an empty picture");

// The GLB opens: header, a JSON chunk that describes one textured mesh, and the size announced.
const glbFile = await fetch(new URL(`/api/v1/files/${model.path}`, base));
check(glbFile.status === 200, "the model file is served");
const glb = Buffer.from(await glbFile.arrayBuffer());
check(glb.readUInt32LE(0) === 0x46546c67 && glb.readUInt32LE(4) === 2, "the file is a binary glTF, version 2");
check(glb.readUInt32LE(8) === glb.length && glb.length === model.bytes, "its length is the one it announces and the one the worker reported");
const gltf = JSON.parse(glb.subarray(20, 20 + glb.readUInt32LE(12)).toString("utf8"));
const primitive = gltf.meshes[0].primitives[0];
const faces = gltf.accessors[primitive.indices].count / 3;
check(faces > 1000 && faces <= 60000 * 1.05, `the mesh has ${faces} triangles (the game preset asks for 60,000 at most)`);
check(second.job.result.metadata.face_count === faces, "the worker reported that number of triangles");
check(gltf.images.length === 3 && gltf.materials[0].pbrMetallicRoughness.baseColorTexture.index === 0 && gltf.materials[0].normalTexture !== undefined, `it carries a base colour, a metallic-roughness and a normal texture (${gltf.images.length} images)`);

// The same model exported again from its latent, without generating anything.
const again = await post("/api/v1/jobs", { task: "shape.export", params: { latent: latent.path, preset: "game" } });
check(again.response.ok, `export job created on the latent (HTTP ${again.response.status})`);
const third = await finish(again.body.id, 20 * 60000);
check(third.job.state === "succeeded", `export job succeeded in ${seconds(third.seconds)}${third.job.error ? ": " + third.job.error.message : ""}`);

// The export again without its own projection, and the projection as a step after it: the
// control plane gives the step the model and the cut-out picture the export handed on.
const projectStep = { task: "shape.project", params: {}, param: "source_model", role: "model", files: [{ param: "source_picture", role: "cut_out" }] };
const bare = await post("/api/v1/jobs", {
  task: "shape.export",
  params: { latent: latent.path, preset: "game", reproject: false },
  then: [projectStep],
});
check(bare.response.ok, `export job created without its projection, with the projection to follow (HTTP ${bare.response.status})`);
const unprojected = await finish(bare.body.id, 20 * 60000);
check(unprojected.job.state === "succeeded", `unprojected export job succeeded in ${seconds(unprojected.seconds)}${unprojected.job.error ? ": " + unprojected.job.error.message : ""}`);
const handedOn = unprojected.job.result.artefacts.find((a) => a.role === "cut_out");
check(Boolean(handedOn), "the export hands the cut-out picture on");
const projectionJob = await waitFor("the projection that follows the export", 60000, async () => {
  const { body } = await api("/api/v1/jobs");
  const job = body.jobs.find((candidate) => candidate.parent === unprojected.job.id);
  return { done: Boolean(job), value: job, note: "not created yet" };
});
check(projectionJob.task === "shape.project" && projectionJob.params.source_picture === handedOn.path, "the control plane created the projection job and gave it the model and the cut-out");
const projection = await finish(projectionJob.id, 20 * 60000);
check(projection.job.state === "succeeded", `projection job succeeded in ${seconds(projection.seconds)}${projection.job.error ? ": " + projection.job.error.message : ""}`);
// A picture that does not fit the model is left out by the projection, in an export as in this
// job: both decide on the same picture and the same mesh, so both must decide the same.
const projected = projection.job.result.metadata;
const inExport = third.job.result.metadata.reprojection;
const outcome = projected.reprojection?.accepted ? `${Math.round(100 * projected.reprojection.coverage)}% of the texture taken from the picture` : `left out: ${projected.reprojection?.skipped}`;
check(projected.face_count === unprojected.job.result.metadata.face_count && projected.reprojection?.accepted === inExport.accepted && projected.reprojection?.skipped === inExport.skipped, `it treats the picture on the same mesh as the export did (fit ${projected.picture_iou}, ${outcome})`);
check(projection.job.result.artefacts.map((a) => a.role).join(" ") === "model views cut_out", "it writes the model and its views, and hands the cut-out on in its turn");

// Once more above the all-round preset, with every fine setting away from its neutral value.
const fineAsked = await post("/api/v1/jobs", {
  task: "shape.export",
  params: { latent: latent.path, faces: 1000000, texture_size: 2048, smoothing: 6, sharpness: 0.4, crisp_metal: true },
});
check(fineAsked.response.ok, `fine export job created (HTTP ${fineAsked.response.status})`);
const fine = await finish(fineAsked.body.id, 20 * 60000);
check(fine.job.state === "succeeded", `fine export job succeeded in ${seconds(fine.seconds)}${fine.job.error ? ": " + fine.job.error.message : ""}`);
const fineFacts = fine.job.result.metadata;
// Once the walls nobody can see are removed, the model of this picture has fewer triangles left
// than the million asked: about 750,000, all kept. A preset would have reduced them to 500,000
// at most, so more than that shows that the setting was followed (5% over the million is
// allowed, as for the game preset above: the last cleaning may add a few).
check(fineFacts.requested_face_count === 1000000 && fineFacts.face_count > 500000 && fineFacts.face_count <= 1000000 * 1.05, `it keeps more triangles than a preset would, of the million asked (${fineFacts.face_count})`);
check(fineFacts.texture_size === 2048 && fineFacts.smoothing === 6 && fineFacts.sharpness === 0.4 && fineFacts.crisp_metal === true, "it reports the fine settings it used");

// The picture reviewed by the vision model: marks and words, no file.
const asked = await post("/api/v1/jobs", {
  task: "image.review",
  params: { image: artefact.path, request: "a red enamel teapot on a wooden table, studio light" },
});
check(asked.response.ok, `review job created on the image (HTTP ${asked.response.status})`);
const fourth = await finish(asked.body.id, 40 * 60000);
check(fourth.job.state === "succeeded", `review job succeeded in ${seconds(fourth.seconds)}${fourth.job.error ? ": " + fourth.job.error.message : ""}`);
const review = fourth.job.result.metadata.review;
check(Number.isInteger(review?.score) && review.score >= 0 && review.score <= 100, `the review gives a mark out of 100 (${review?.score})`);
const marks = review.criteria.map((c) => c.mark);
check(marks.length === 5 && marks.every((m) => m === null || (Number.isInteger(m) && m >= 0 && m <= 10)), `each of the five criteria has a mark from 0 to 10, or none (${marks.join(", ")})`);
check(review.summary.length > 0 && fourth.job.result.artefacts.length === 0, "it carries a summary and no file");

// The model reviewed on the board of its views, beside the picture it was made from.
const askedModel = await post("/api/v1/jobs", {
  task: "model.review",
  params: { board: views.path, reference: artefact.path, request: "a red enamel teapot on a wooden table, studio light" },
});
check(askedModel.response.ok, `review job created on the model (HTTP ${askedModel.response.status})`);
const fifth = await finish(askedModel.body.id, 40 * 60000);
check(fifth.job.state === "succeeded", `model review job succeeded in ${seconds(fifth.seconds)}${fifth.job.error ? ": " + fifth.job.error.message : ""}`);
const modelReview = fifth.job.result.metadata.review;
check(Number.isInteger(modelReview?.score) && modelReview.score >= 0 && modelReview.score <= 100, `the review of the model gives a mark out of 100 (${modelReview?.score})`);
const modelKeys = modelReview.criteria.map((c) => c.key).join(" ");
check(modelKeys === "geometry all_sides anatomy fidelity textures", `it marks the criteria of a model (${modelReview.criteria.map((c) => c.mark).join(", ")})`);
check(fifth.job.parent === second.job.id, "the review of the model says it was made from the model");

// A skeleton and skin weights for the model: a GLB that carries them, and the same thing as FBX.
// The rig carries a step: when it succeeds, the control plane itself asks for a clip of it.
const movement = { prompt: "sways from side to side", tries: 1, seed: 5 };
const clipStep = { task: "animation.generate", params: movement, param: "rig", role: "rig" };
const askedRig = await post("/api/v1/jobs", {
  task: "rig.generate",
  params: { model: model.path, tries: 1, seed: 3 },
  then: [clipStep],
});
check(askedRig.response.ok, `rig job created on the model, with a clip to follow (HTTP ${askedRig.response.status})`);
const sixth = await finish(askedRig.body.id, 40 * 60000);
check(sixth.job.state === "succeeded", `rig job succeeded in ${seconds(sixth.seconds)}${sixth.job.error ? ": " + sixth.job.error.message : ""}`);
const rig = sixth.job.result.artefacts.find((a) => a.role === "rig");
check(rig && rig.media_type === "model/gltf-binary", `artefact has role rig and type model/gltf-binary (${rig?.bytes} bytes)`);
const rigFile = await fetch(new URL(`/api/v1/files/${rig.path}`, base));
const rigGlb = Buffer.from(await rigFile.arrayBuffer());
check(rigFile.status === 200 && rigGlb.readUInt32LE(0) === 0x46546c67 && rigGlb.readUInt32LE(8) === rigGlb.length, "the rig is served and is a whole binary glTF");
const rigGltf = JSON.parse(rigGlb.subarray(20, 20 + rigGlb.readUInt32LE(12)).toString("utf8"));
const bones = rigGltf.skins?.[0]?.joints.length ?? 0;
check(bones > 1 && sixth.job.result.metadata.bone_count === bones, `it has a skeleton of ${bones} bones, the number the worker reported`);
const skinned = rigGltf.meshes.some((mesh) => mesh.primitives.some((p) => "JOINTS_0" in p.attributes && "WEIGHTS_0" in p.attributes));
check(skinned, "its mesh carries skin weights");
check((rigGltf.images ?? []).length > 0, "the textures of the model came through");
const fbx = sixth.job.result.artefacts.find((a) => a.role === "fbx");
const fbxFile = await fetch(new URL(`/api/v1/files/${fbx?.path}`, base));
const fbxBytes = Buffer.from(await fbxFile.arrayBuffer());
check(fbxFile.status === 200 && fbxBytes.subarray(0, 18).toString("latin1") === "Kaydara FBX Binary" && fbxBytes.length === fbx.bytes, `the FBX is served and is a binary FBX (${fbx?.bytes} bytes)`);
check(sixth.job.parent === second.job.id, "the rig says it was made from the model");

// A clip for the rig, from a sentence: the job the step became. Its model is fetched only when
// a person agreed: asked without that agreement, the job either finds the files or says they
// are missing.
const line = [first.job.id, second.job.id, third.job.id, unprojected.job.id, projection.job.id, fine.job.id, fourth.job.id, fifth.job.id, sixth.job.id];
const followed = await waitFor("the clip that follows the rig", 60000, async () => {
  const { body } = await api("/api/v1/jobs");
  const job = body.jobs.find((candidate) => candidate.parent === sixth.job.id);
  return { done: Boolean(job), value: job, note: "not created yet" };
});
check(followed.task === "animation.generate" && followed.params.rig === rig.path, "the control plane created the clip job and gave it the rig");
let seventh = await finish(followed.id, 40 * 60000);
line.push(seventh.job.id);
if (seventh.job.state !== "succeeded") {
  check(seventh.job.error?.code === "model_missing", `without an agreement the job does not download the model (${seventh.job.error?.code}: ${seventh.job.error?.message})`);
  if (process.env.SMOKE_UNIMATE_DOWNLOAD === "1") {
    const agreed = await post("/api/v1/jobs", { task: "animation.generate", params: { ...movement, rig: rig.path, download: true } });
    check(agreed.response.ok, `clip job created with the agreement to download the model (HTTP ${agreed.response.status})`);
    seventh = await finish(agreed.body.id, 40 * 60000);
    line.push(seventh.job.id);
  } else {
    console.log("note the animation model is not on this machine, so no clip was made: SMOKE_UNIMATE_DOWNLOAD=1 agrees to its licence (CC BY-NC 4.0, no commercial use) and tests it");
    seventh = null;
  }
}
if (seventh) {
  check(seventh.job.state === "succeeded", `animation job succeeded in ${seconds(seventh.seconds)}${seventh.job.error ? ": " + seventh.job.error.message : ""}`);
  const clip = seventh.job.result.artefacts.find((a) => a.role === "animation");
  check(clip && clip.media_type === "model/gltf-binary", `artefact has role animation and type model/gltf-binary (${clip?.bytes} bytes)`);
  const clipFile = await fetch(new URL(`/api/v1/files/${clip.path}`, base));
  const clipGlb = Buffer.from(await clipFile.arrayBuffer());
  check(clipFile.status === 200 && clipGlb.readUInt32LE(0) === 0x46546c67 && clipGlb.readUInt32LE(8) === clipGlb.length, "the clip is served and is a whole binary glTF");
  const clipGltf = JSON.parse(clipGlb.subarray(20, 20 + clipGlb.readUInt32LE(12)).toString("utf8"));
  const facts = seventh.job.result.metadata;
  check((clipGltf.animations ?? []).length === 1 && clipGltf.animations[0].channels.length > 0, `it holds one animation (${clipGltf.animations?.[0]?.channels.length} channels)`);
  check(facts.duration_s > 0 && facts.bone_count === (clipGltf.skins?.[0]?.joints.length ?? 0), `the worker reported its length (${facts.duration_s} s) and its ${facts.bone_count} bones`);
  check((clipGltf.images ?? []).length > 0, "the textures of the model came through");
  const clipFbx = seventh.job.result.artefacts.find((a) => a.role === "fbx");
  const clipFbxFile = await fetch(new URL(`/api/v1/files/${clipFbx?.path}`, base));
  const clipFbxBytes = Buffer.from(await clipFbxFile.arrayBuffer());
  check(clipFbxFile.status === 200 && clipFbxBytes.subarray(0, 18).toString("latin1") === "Kaydara FBX Binary" && clipFbxBytes.length === clipFbx.bytes, `the FBX of the clip is served and is a binary FBX (${clipFbx?.bytes} bytes)`);
  check(seventh.job.parent === sixth.job.id, "the clip says it was made from the rig");
}

// All these jobs form one creation, read back from the library.
const { body: creation } = await api(`/api/v1/creations/${first.job.id}`);
const held = (creation.jobs ?? []).map((job) => job.id).join(" ");
check(held === line.join(" "), `the library holds the image, its model, the three exports, the projection, the two reviews, the rig and what was asked of it as one creation (${line.length} jobs)`);
check(third.job.parent === second.job.id, "the export says it was made from the model");

// 5. A second image job, cancelled while it runs. 2048x2048 lasts long enough to be caught.
const doomed = await post("/api/v1/jobs", {
  task: "image.generate",
  params: { prompt: "a long walk in a forest", seed: 8, width: 2048, height: 2048 },
});
check(doomed.response.ok, "second image job created");
let cancelAnswer = 0;
const last = await finish(doomed.body.id, 10 * 60000, async () => {
  cancelAnswer = (await post(`/api/v1/jobs/${doomed.body.id}/cancel`)).response.status;
});
check(cancelAnswer === 200, `cancel accepted while the job ran (HTTP ${cancelAnswer})`);
check(last.job.state === "cancelled", `the second image job ended ${last.job.state}, expected cancelled`);

for (const [name, run] of [["image", first], ["shape", second], ["export", third], ["projection", projection], ["review", fourth], ["model review", fifth], ["rig", sixth], ["animation", seventh]]) {
  if (!run) continue;
  console.log(`\nmeasures of the ${name} job:`);
  for (const [key, value] of Object.entries(run.job.result.measure ?? {})) console.log(`  ${key}: ${value}`);
  console.log(`  wall clock including queue: ${seconds(run.seconds)}`);
}

// 6. The cancelled job is deleted: nothing of it stays in the library.
const removed = await api(`/api/v1/jobs/${doomed.body.id}`, { method: "DELETE" });
check(removed.response.status === 200 && removed.body.jobs.length === 1, `the cancelled job is deleted (HTTP ${removed.response.status})`);
const gone = await api(`/api/v1/creations/${doomed.body.id}`);
check(gone.response.status === 404, "its creation is gone from the library");
console.log("\nall checks passed");
'
