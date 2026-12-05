#!/bin/sh
# Smoke test of what version 0.6.0 and 0.7.0 added, through the public API of the running GPU
# stack only: a detected memory budget, a framed character, an edited picture, three pieces with
# their 3D models (a chosen number of faces, a normal map), their placement against a model of
# the whole character, their merge, and the review of the assembled model on its board.
#
#   task up:gpu && task test:gpu:pieces          (or: scripts/gpu-smoke-pieces.sh)
#
# It runs in the `e2e-app` tool container as scripts/gpu-smoke.sh does, prints one line per
# check and exits non-zero on the first failure. It needs a GPU, so it is not part of CI. It
# checks that the path works; whether the pictures and the assembled model are good is for a
# person to judge in the interface.
set -eu
cd "$(dirname "$0")/.."

HOST_UID=$(id -u) HOST_GID=$(id -g) exec docker compose -f compose.dev.yaml run --rm -T e2e-app \
  node --input-type=module -e '
const base = process.env.APP_URL;
const seconds = (ms) => `${(ms / 1000).toFixed(1)} s`;
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function fail(message) {
  console.log(`FAIL ${message}`);
  process.exit(1);
}
function check(condition, message) {
  if (condition) console.log(`ok   ${message}`);
  else fail(message);
}

async function api(path, init) {
  const response = await fetch(new URL(path, base), init);
  return { response, body: response.headers.get("content-type")?.includes("json") ? await response.json() : null };
}
const post = (path, body) =>
  api(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}) });

// Creates a job and follows it until it leaves queued/running.
async function run(what, request, minutes = 40) {
  const created = await post("/api/v1/jobs", request);
  if (!created.response.ok) fail(`${what}: not created (HTTP ${created.response.status} ${JSON.stringify(created.body)})`);
  const started = Date.now();
  for (;;) {
    const { body: job } = await api(`/api/v1/jobs/${created.body.id}`);
    if (!["queued", "running"].includes(job.state)) {
      check(job.state === "succeeded", `${what} succeeded in ${seconds(Date.now() - started)}${job.error ? ": " + job.error.message : ""}`);
      return job;
    }
    if (Date.now() - started > minutes * 60000) fail(`${what}: gave up after ${minutes} minutes (${job.progress?.label ?? job.state})`);
    await pause(500);
  }
}
const artefact = (job, role) => job.result.artefacts.find((a) => a.role === role);

// Waits for the job a step of `first` became, and for its end.
async function follower(what, first, task, minutes = 40) {
  const started = Date.now();
  for (;;) {
    const { body: creation } = await api(`/api/v1/creations/${first.creation}`);
    const job = (creation.jobs ?? []).find((j) => j.task === task && j.parent === first.id);
    if (job && !["queued", "running"].includes(job.state)) {
      check(job.state === "succeeded", `${what} succeeded${job.error ? ": " + job.error.message : ""}`);
      return job;
    }
    if (Date.now() - started > minutes * 60000) fail(`${what}: gave up after ${minutes} minutes`);
    await pause(500);
  }
}

async function glb(path) {
  const file = await fetch(new URL(`/api/v1/files/${path}`, base));
  const bytes = Buffer.from(await file.arrayBuffer());
  const whole = file.status === 200 && bytes.readUInt32LE(0) === 0x46546c67 && bytes.readUInt32LE(8) === bytes.length;
  return { whole, gltf: whole ? JSON.parse(bytes.subarray(20, 20 + bytes.readUInt32LE(12)).toString("utf8")) : null };
}

// 1. The machine was read and a budget follows from it; the assembly worker is the real one.
const { body: system } = await api("/api/v1/system");
check(system.mode === "live", `the application says it is ${system.mode}, expected live`);
check(system.hardware?.vram_total_mb > 0 && system.hardware?.ram_total_mb > 0, `the machine was read: ${system.hardware?.gpu}, ${system.hardware?.vram_total_mb} MiB of VRAM, ${system.hardware?.ram_total_mb} MiB of RAM`);
check(system.budget && system.budget_origin, `a budget is in force: ${system.budget?.vram_mb} MiB of VRAM and ${system.budget?.ram_mb} MiB of RAM, ${system.budget_origin}`);
const assembly = system.workers.find((w) => w.name === "assembly");
check(assembly?.reachable && assembly.manifest?.simulated === false, "the assembly worker is reachable and is the real one");
for (const worker of system.workers) {
  for (const files of worker.status?.files ?? []) console.log(`     files of ${files.model}: ${files.state}, ${files.disk_mb} MiB`);
}

// 2. A character, framed as one: a portrait picture.
const master = await run("the picture of a character", {
  task: "image.generate",
  params: { prompt: "a young knight in plate armour with short red hair, unarmed, empty hands", framing: "character", seed: 11 },
});
const picture = artefact(master, "image");
check(master.result.metadata.framing === "character", `the framing applied is ${master.result.metadata.framing}`);
check(master.result.metadata.width === 832 && master.result.metadata.height === 1248, `the picture is ${master.result.metadata.width}x${master.result.metadata.height}, expected 832x1248`);

// 3. The same picture edited: a creation of its own that knows its source.
const edit = await run("the edit of the picture", {
  task: "image.edit",
  params: { image: picture.path, instruction: "make the armour gold", seed: 11 },
});
check(edit.source === master.id && edit.creation === edit.id && !edit.parent, "the edit starts a creation and names the picture as its source");

// 4. Three pieces, each followed by its 3D model at 20,000 faces. The hair is drawn on a
// mannequin of a plain colour, whose name travels from the image worker to the assembly.
const pieces = [];
for (const role of ["body", "head", "hair"]) {
  const piece = await run(`the picture of the piece ${role}`, {
    task: "image.piece",
    params: { image: picture.path, role, seed: 11 },
    then: [{ task: "shape.generate", params: { resolution: 512, preset: "game", faces: 20000, seed: 11 }, param: "image", role: "image" }],
  });
  check(piece.source === master.id && piece.result.metadata.role === role, `the piece ${role} names the character as its source`);
  const model = await follower(`the 3D model of the piece ${role}`, piece, "shape.generate");
  const facts = model.result.metadata;
  check(facts.face_count > 0 && facts.face_count <= 80000, `it has ${facts.face_count} faces for 20000 asked (${facts.requested_face_count} recorded)`);
  const file = await glb(artefact(model, "model").path);
  check(file.whole, "its GLB is served whole");
  check(file.gltf.materials?.[0]?.normalTexture !== undefined, "its material has a normal map");
  check(typeof facts.reprojection?.accepted === "boolean", `the projection of the picture says what it did: ${JSON.stringify(facts.reprojection)}`);
  console.log(`     yaw ${facts.yaw_degrees}`);
  pieces.push({ role, piece, model });
}

// 5. Where the pieces go: measured against a light model of the whole character and its cut-out.
const block = await run("the one-block model of the whole character", {
  task: "shape.generate",
  params: { image: picture.path, resolution: 512, preset: "game", seed: 11 },
});
check(block.creation === master.id, "the block belongs to the creation of the character");
check(artefact(block, "cut_out") !== undefined, "the block comes with the cut-out of the character");
const place = await run("the placement", {
  task: "assembly.place",
  params: {
    master: picture.path,
    block: artefact(block, "model").path,
    master_cutout: artefact(block, "cut_out").path,
    pieces: pieces.map(({ role, piece, model }) => ({
      id: piece.id,
      model: artefact(model, "model").path,
      role,
      ...(artefact(model, "cut_out") ? { cutout: artefact(model, "cut_out").path } : {}),
      ...(piece.result.metadata.key ? { key: piece.result.metadata.key } : {}),
    })),
  },
}, 10);
check(place.creation === master.id, "the placement belongs to the creation of the character");
const placementFile = await fetch(new URL(`/api/v1/files/${artefact(place, "placement").path}`, base));
const placement = await placementFile.json();
check(pieces[2].piece.result.metadata.key, `the hair names the colour of its mannequin (${pieces[2].piece.result.metadata.key})`);
check(placement.pieces.length === 3 && placement.pieces.every((p) => p.matrix.length === 16), `three pieces are placed (${placement.fit?.method ?? place.result.metadata.method})`);
const method = placement.fit?.method ?? place.result.metadata.method;
check(method === "block" || method === "image", `the head was placed by measuring (${method}), not by usual proportions`);
for (const placed of placement.pieces) console.log(`     ${placed.role}: position ${placed.position.map((v) => v.toFixed(2))}, scale ${placed.scale.toFixed(2)}, ${placed.note}`);

// 6. One model of them all, in the creation of the character.
const merge = await run("the merge", {
  task: "assembly.merge",
  params: {
    master: picture.path,
    atlas: 2048,
    pieces: placement.pieces.map((placed) => {
      const { role, piece, model } = pieces.find((p) => p.piece.id === placed.id);
      return {
        model: artefact(model, "model").path,
        matrix: placed.matrix,
        role,
        ...(artefact(model, "cut_out") ? { cutout: artefact(model, "cut_out").path } : {}),
        ...(piece.result.metadata.key ? { key: piece.result.metadata.key } : {}),
      };
    }),
  },
}, 20);
check(merge.creation === master.id, "the merged model belongs to the creation of the character");
const merged = await glb(artefact(merge, "model").path);
check(merged.whole && (merged.gltf.meshes ?? []).length >= 1, `the merged GLB is served whole (${merge.result.metadata.faces} faces, atlas ${merge.result.metadata.atlas})`);

// 7. The assembled model has a board of its views, and the judge reviews it on that board.
const board = artefact(merge, "views");
check(board?.media_type === "image/png" && board.bytes > 10000, `the merged model comes with a board of its views (${board?.bytes} bytes)`);
const reviewed = await run("the review of the assembled model", {
  task: "model.review",
  params: { board: board.path, reference: picture.path, request: "a young knight in plate armour with short red hair" },
});
const mark = reviewed.result.metadata.review?.score;
check(Number.isInteger(mark) && reviewed.parent === merge.id, `the assembled model is reviewed from its board (${mark} out of 100)`);
console.log(`     ${reviewed.result.metadata.review?.summary}`);

for (const [name, job] of [["character", master], ["edit", edit], ["piece picture", pieces[0].piece], ["piece model", pieces[0].model], ["placement", place], ["merge", merge]]) {
  console.log(`\nmeasures of the ${name} job:`);
  for (const [key, value] of Object.entries(job.result.measure ?? {})) console.log(`  ${key}: ${value}`);
}
console.log(`\nall checks passed. To look at: creations ${master.id} (character, its assembled model), ${edit.id} (edit)`);
'
