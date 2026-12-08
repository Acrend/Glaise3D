#!/bin/sh
# Measures what the image and shape models need when the card is smaller than the reference
# machine, through the public API of the running GPU stack only.
#
#   task up:gpu && task test:gpu:tiers           (or: task test:gpu:tiers -- 10800 6700,
#                                                 or: scripts/gpu-memory-tiers.sh 10800 6700)
#
# For each VRAM budget in the list (in MiB) it saves that budget, unloads every model so that the
# next one loads under it, then asks for two pictures and for 3D models at 512, 1024 and 1536,
# with the light export and, from 1024, with the heaviest one too. The workers that run on PyTorch refuse to reserve
# more than the budget, so a larger card behaves like a smaller one for them; the driver's
# context and libraries outside PyTorch are not capped, so a real card has a few hundred MiB
# less. One line per run: what happened, how
# long it took and the peak the worker reported. The budget is put back at the end: the one the person
# chose if there was one, the automatic one otherwise.
#
# IMAGE_MODEL, SHAPE_MODEL and RAM_MB choose the models and the RAM budget of the runs, for
# example the 8 GB card workflow on a machine of 32 GB:
#
#   IMAGE_MODEL=flux-3-klein-int8 SHAPE_MODEL=trellis-2-4b-int8 RAM_MB=27000 \
#     scripts/gpu-memory-tiers.sh 6900
#
# It is a measuring tool, not a test: a run that fails for lack of memory is a result. The
# figures in the hardware page of the documentation come from it. It needs a GPU, so it is not
# part of CI.
set -eu
cd "$(dirname "$0")/.."

# The budgets are every argument, so that a list may be given quoted or not. Without a number
# among them (no argument, or the empty one `task test:gpu:tiers` passes), two tiers by default.
tiers="$*"
case "$tiers" in
  *[0-9]*) ;;
  *) tiers="10800 6700" ;;
esac

HOST_UID=$(id -u) HOST_GID=$(id -g) exec docker compose -f compose.dev.yaml run --rm -T \
  -e TIERS="$tiers" -e IMAGE_MODEL="${IMAGE_MODEL:-}" -e SHAPE_MODEL="${SHAPE_MODEL:-}" \
  -e RAM_MB="${RAM_MB:-}" e2e-app node --input-type=module -e '
const base = process.env.APP_URL;
const tiers = process.env.TIERS.split(/\s+/).filter(Boolean).map(Number);
const choose = (model) => (model ? { model } : {});
const imageModel = choose(process.env.IMAGE_MODEL);
const shapeModel = choose(process.env.SHAPE_MODEL);
const ramBudget = Number(process.env.RAM_MB) || null;
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function api(path, init) {
  const response = await fetch(new URL(path, base), init);
  return { response, body: response.headers.get("content-type")?.includes("json") ? await response.json() : null };
}
const send = (method, path, body) =>
  api(path, { method, headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}) });

// Creates a job, follows it to its end and says what happened in one line.
async function measure(what, request) {
  const created = await send("POST", "/api/v1/jobs", request);
  if (!created.response.ok) {
    console.log(`  ${what.padEnd(22)} refused: ${created.body?.code} (${created.body?.message})`);
    return null;
  }
  const started = Date.now();
  for (;;) {
    const { body: job } = await api(`/api/v1/jobs/${created.body.id}`);
    if (!["queued", "running"].includes(job.state)) {
      const wall = ((Date.now() - started) / 1000).toFixed(0);
      const m = job.result?.measure ?? {};
      const outcome = job.state === "succeeded" ? "ok" : `${job.state}: ${job.error?.code} (${(job.error?.message ?? "").slice(0, 110)})`;
      console.log(`  ${what.padEnd(22)} ${outcome.padEnd(8)} wall ${wall} s, run ${((m.duration_ms ?? 0) / 1000).toFixed(1)} s, VRAM peak ${m.vram_peak_mb ?? "?"} MiB, RAM peak ${m.ram_peak_mb ?? "?"} MiB`);
      return job.state === "succeeded" ? job : null;
    }
    if (Date.now() - started > 30 * 60000) {
      console.log(`  ${what.padEnd(22)} gave up after 30 minutes`);
      await send("POST", `/api/v1/jobs/${created.body.id}/cancel`);
      return null;
    }
    await pause(500);
  }
}

async function unloadAll() {
  const { body: system } = await api("/api/v1/system");
  for (const worker of system.workers) {
    if (worker.status && worker.status.model?.placement !== "none") await send("POST", `/api/v1/workers/${worker.name}/unload`);
  }
}

const { body: before } = await api("/api/v1/system");
if (before.mode !== "live") { console.log(`the application says it is ${before.mode}, expected live`); process.exit(1); }
console.log(`${before.hardware?.gpu}: ${before.hardware?.vram_total_mb} MiB of VRAM, ${before.hardware?.ram_total_mb} MiB of RAM; budget ${before.budget.vram_mb} / ${before.budget.ram_mb} MiB (${before.budget_origin})`);

try {
  for (const vram of tiers) {
    console.log(`\nVRAM budget ${vram} MiB`);
    const saved = await send("PUT", "/api/v1/system/budget", { budget: { vram_mb: vram, ram_mb: ramBudget ?? before.budget.ram_mb } });
    if (!saved.response.ok) { console.log(`  the budget was refused: ${JSON.stringify(saved.body)}`); continue; }
    await unloadAll();
    const picture = await measure("picture 1024", {
      task: "image.generate",
      params: { prompt: "a small wooden toy robot, studio light", width: 1024, height: 1024, seed: 5, ...imageModel },
    });
    await measure("picture 1024 again", {
      task: "image.generate",
      params: { prompt: "a blue ceramic teapot with a bamboo handle", width: 1024, height: 1024, seed: 6, ...imageModel },
    });
    if (!picture) continue;
    const image = picture.result.artefacts.find((a) => a.role === "image").path;
    // The game preset, then the heaviest export: 500,000 triangles and 4K textures.
    for (const [resolution, preset] of [[512, "game"], [1024, "game"], [1024, "all_round"], [1536, "game"], [1536, "all_round"]]) {
      await measure(`3D ${resolution} ${preset}`, { task: "shape.generate", params: { image, resolution, preset, seed: 5, ...shapeModel } });
    }
  }
} finally {
  // A budget the person chose is given back as it was; `null` would forget it and detect again,
  // which is right only when nothing was chosen.
  const chosen = before.budget_origin === "chosen" ? { vram_mb: before.budget.vram_mb, ram_mb: before.budget.ram_mb } : null;
  const restored = await send("PUT", "/api/v1/system/budget", { budget: chosen });
  const { body: after } = await api("/api/v1/system");
  const now = `${after.budget?.vram_mb} / ${after.budget?.ram_mb} MiB (${after.budget_origin})`;
  if (restored.response.ok) console.log(`\nbudget restored: ${now}`);
  else {
    console.log(`\nthe budget could not be put back (HTTP ${restored.response.status}): it is still ${now}`);
    process.exitCode = 1;
  }
}
'
