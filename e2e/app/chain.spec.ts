import { readFile } from "node:fs/promises";
import {
  expect,
  test,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";
import type { Creation } from "../../ui/src/lib/api/types";
import { openGenerate, screenshot, watchForErrors } from "./helpers";

const clipNames = ["idle", "walk", "run", "jump", "attack"];

async function creation(
  request: APIRequestContext,
  id: string,
): Promise<Creation> {
  const response = await request.get(`/api/v1/creations/${id}`);
  expect(response.ok()).toBe(true);
  return response.json();
}

async function download(page: Page, control: Locator) {
  const [file] = await Promise.all([
    page.waitForEvent("download"),
    control.click(),
  ]);
  expect(await file.failure()).toBeNull();
  const path = await file.path();
  expect(path).not.toBeNull();
  return { name: file.suggestedFilename(), bytes: await readFile(path!) };
}

function animationNames(bytes: Buffer): string[] {
  expect(bytes.toString("ascii", 0, 4)).toBe("glTF");
  expect(bytes.readUInt32LE(4)).toBe(2);
  expect(bytes.readUInt32LE(8)).toBe(bytes.length);
  const jsonLength = bytes.readUInt32LE(12);
  expect(bytes.toString("ascii", 16, 20)).toBe("JSON");
  const { animations } = JSON.parse(
    bytes.toString("utf8", 20, 20 + jsonLength),
  );
  return animations.map(({ name }: { name: string }) => name);
}

function zipNames(bytes: Buffer): string[] {
  const end = bytes.length - 22;
  expect(bytes.readUInt32LE(end)).toBe(0x06054b50);
  const count = bytes.readUInt16LE(end + 10);
  let offset = bytes.readUInt32LE(end + 16);
  const names: string[] = [];
  for (let index = 0; index < count; index += 1) {
    expect(bytes.readUInt32LE(offset)).toBe(0x02014b50);
    expect(bytes.readUInt16LE(offset + 10)).toBe(0);
    const length = bytes.readUInt16LE(offset + 28);
    expect(bytes.readUInt32LE(bytes.readUInt32LE(offset + 42))).toBe(
      0x04034b50,
    );
    names.push(bytes.toString("utf8", offset + 46, offset + 46 + length));
    offset +=
      46 +
      length +
      bytes.readUInt16LE(offset + 30) +
      bytes.readUInt16LE(offset + 32);
  }
  expect(offset).toBe(end);
  return names;
}

test("one image request makes a character and its clips, with browser exports", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(100_000);
  const errors = watchForErrors(page);
  const prompt = `Teapot character ${testInfo.project.name} ${Date.now()}`;
  const stage = page.getByRole("region", { name: "Result" });
  const tabs = stage.getByRole("group", { name: "Creation stages" });

  await page.goto("/");
  await openGenerate(page);
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Prompt").fill(prompt);
  await dialog.getByRole("switch", { name: "3D model", exact: true }).check();
  await dialog.getByRole("switch", { name: "Rig", exact: true }).check();
  await dialog
    .getByRole("switch", { name: "Usual clips", exact: true })
    .check();
  await expect(dialog.getByLabel("Export", { exact: true })).toBeDisabled();
  await expect(dialog.getByLabel("Export", { exact: true })).toHaveValue(
    "game",
  );
  await expect(dialog.getByText("Then: 3D model, rig, 5 clips")).toBeVisible();
  await screenshot(page, testInfo, "30-chain-1-plan");
  // Custom animations join the usual clips; removing the last field leaves a blank one.
  const custom = dialog.getByRole("switch", {
    name: "Custom animations",
    exact: true,
  });
  await custom.check();
  await dialog
    .getByRole("textbox", { name: "Custom animation 1" })
    .fill("An object waves its hand.");
  await expect(dialog.getByText("Then: 3D model, rig, 6 clips")).toBeVisible();
  await screenshot(page, testInfo, "30-chain-1-custom");
  await dialog
    .getByRole("button", { name: "Remove custom animation 1" })
    .click();
  await expect(
    dialog.getByRole("textbox", { name: "Custom animation 1" }),
  ).toHaveValue("");
  await custom.uncheck();
  await expect(dialog.getByText("Then: 3D model, rig, 5 clips")).toBeVisible();

  const [response] = await Promise.all([
    page.waitForResponse(
      (res) =>
        new URL(res.url()).pathname === "/api/v1/jobs" &&
        res.request().method() === "POST",
    ),
    dialog.getByRole("button", { name: "Generate image" }).click(),
  ]);
  expect(response.ok()).toBe(true);
  const { id } = await response.json();

  // Every descendant is created by the control plane. No UI action advances a stage.
  await expect
    .poll(
      async () => {
        const { jobs } = await creation(request, id);
        return {
          models: jobs.filter(
            (job) => job.task === "shape.generate" && job.state === "succeeded",
          ).length,
          rigs: jobs.filter(
            (job) => job.task === "rig.generate" && job.state === "succeeded",
          ).length,
          clips: jobs.filter(
            (job) =>
              job.task === "animation.generate" &&
              (job.state === "succeeded" || job.state === "failed"),
          ).length,
        };
      },
      { timeout: 55_000 },
    )
    .toEqual({ models: 1, rigs: 1, clips: 5 });

  const first = await creation(request, id);
  const model = first.jobs.find((job) => job.task === "shape.generate");
  expect(model?.params).toMatchObject({ preset: "game" });
  const refused = first.jobs.filter(
    (job) =>
      job.task === "animation.generate" && job.error?.code === "model_missing",
  );

  await tabs
    .getByRole("button", { name: "Rig & animation", exact: true })
    .click();
  // Demo workspaces that already downloaded the model run straight through. A fresh one
  // refuses all five and must accept one consent for the whole rig.
  if (refused.length) {
    expect(refused).toHaveLength(5);
    await expect(
      stage.getByRole("group", {
        name: "The animation model must be downloaded first",
      }),
    ).toContainText("Retry all 5 clips");
    await screenshot(page, testInfo, "30-chain-2-consent");
    await stage
      .getByRole("button", { name: "Download and animate", exact: true })
      .click();
  }

  await expect
    .poll(
      async () => {
        const { jobs } = await creation(request, id);
        return jobs.filter(
          (job) =>
            job.task === "animation.generate" && job.state === "succeeded",
        ).length;
      },
      { timeout: 40_000 },
    )
    .toBe(5);

  const animations = stage.getByRole("region", {
    name: "Animations",
    exact: true,
  });
  for (const name of clipNames) {
    const label = name[0]!.toUpperCase() + name.slice(1);
    await expect(
      animations
        .getByRole("button", { name: new RegExp(`\\b${label}\\b`) })
        .and(animations.locator('[data-state="succeeded"]')),
    ).toHaveCount(1);
  }

  const allClips = animations.getByRole("button", {
    name: "All clips in one GLB",
  });
  const combined = await download(page, allClips);
  expect(combined.name).toMatch(/-clips\.glb$/);
  expect(animationNames(combined.bytes).sort()).toEqual([...clipNames].sort());
  await screenshot(page, testInfo, "30-chain-3-clips");
  // Scrolled, the side column fades its content under its top edge instead of slicing it.
  // (On a phone the column is not a scroller of its own.)
  const side = stage.locator(".rig-side");
  const scrolled = await side.evaluate((column) => {
    column.scrollTo({ top: 40 });
    return column.scrollTop > 0;
  });
  if (scrolled) {
    await expect
      .poll(() => side.evaluate((column) => getComputedStyle(column).maskImage))
      .toContain("linear-gradient");
    await screenshot(page, testInfo, "30-chain-4-side-scrolled");
    await side.evaluate((column) => column.scrollTo({ top: 0 }));
  }

  await tabs.getByRole("button", { name: "3D model", exact: true }).click();
  await stage.getByRole("button", { name: "Download formats" }).click();
  const stl = await download(
    page,
    stage.getByRole("button", { name: "STL", exact: true }),
  );
  expect(stl.name).toMatch(/-game\.stl$/);
  const faces = stl.bytes.readUInt32LE(80);
  expect(faces).toBeGreaterThan(0);
  expect(stl.bytes.length).toBe(84 + faces * 50);

  const obj = await download(
    page,
    stage.getByRole("button", { name: "OBJ (zip)", exact: true }),
  );
  expect(obj.name).toMatch(/-game\.zip$/);
  const base = obj.name.slice(0, -4);
  expect(zipNames(obj.bytes).sort()).toEqual([
    `${base}.mtl`,
    `${base}.obj`,
    `${base}.png`,
  ]);
  await screenshot(page, testInfo, "31-model-downloads");
  expect(errors).toEqual([]);
});
