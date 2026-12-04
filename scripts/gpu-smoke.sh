#!/bin/sh
# Smoke test of the real image worker, through the public API of the running GPU stack only:
#
#   task up:gpu && task test:gpu          (or: scripts/gpu-smoke.sh)
#
# `curl` and `python3` are not guaranteed on a contributor's machine, so the checks run in the
# `e2e-app` tool container (Node.js), on the network of the application, as `task test:app` does.
# It prints one line per check, then the measures of the image job, and exits non-zero on the
# first failure. It needs a GPU and downloads the model on first use, so it is not part of CI.
set -eu
cd "$(dirname "$0")/.."

HOST_UID=$(id -u) HOST_GID=$(id -g) exec docker compose -f compose.dev.yaml run --rm -T e2e-app \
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

// 1. Both workers announced their tasks.
await waitFor("the workers", 120000, async () => {
  const { body } = await api("/api/v1/system");
  const reachable = body.workers.filter((w) => w.reachable && w.manifest);
  return { done: reachable.length >= 2, value: body, note: `${reachable.length} of ${body.workers.length} workers reachable` };
});
const { body: system } = await api("/api/v1/system");
const image = system.workers.find((w) => w.name === "image");
check(image.manifest.simulated === false, "the image worker is the real one (not simulated)");
const shape = system.workers.find((w) => w.name === "shape");
check(shape.manifest.simulated === true, "the shape worker is still simulated");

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

// 4. A 3D job chained on the image (simulated worker).
const chained = await post("/api/v1/jobs", { task: "shape.generate", params: { image: artefact.path, resolution: 512 } });
check(chained.response.ok, `shape job created on that image (HTTP ${chained.response.status})`);
const second = await finish(chained.body.id, 5 * 60000);
check(second.job.state === "succeeded", `shape job succeeded in ${seconds(second.seconds)}${second.job.error ? ": " + second.job.error.message : ""}`);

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

console.log("\nmeasures of the image job:");
for (const [key, value] of Object.entries(first.job.result.measure ?? {})) console.log(`  ${key}: ${value}`);
console.log(`  wall clock including queue: ${seconds(first.seconds)}`);
console.log("\nall checks passed");
'
