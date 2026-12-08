// Rigging a 3D model and animating it from a sentence, in the browser. The rig is offered, then
// applied; the animation may need a consent step or run at once. Screenshots go to data/shots/.
import {
  expect,
  test,
  type Locator,
  type Page,
  type TestInfo,
} from "@playwright/test";
import {
  expectNoHorizontalScroll,
  screenshot,
  screenshotCanvas,
  watchForErrors,
  openGenerate,
  showEdit,
  showSceneOnPhone,
} from "./helpers";

async function distinctColours(page: Page, png: Buffer): Promise<number> {
  return page.evaluate(async (base64) => {
    const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
    const bitmap = await createImageBitmap(
      new Blob([bytes], { type: "image/png" }),
    );
    const ctx = new OffscreenCanvas(bitmap.width, bitmap.height).getContext(
      "2d",
    )!;
    ctx.drawImage(bitmap, 0, 0);
    const { data } = ctx.getImageData(0, 0, bitmap.width, bitmap.height);
    const colours = new Set<number>();
    for (let i = 0; i < data.length; i += 4)
      colours.add((data[i]! << 16) | (data[i + 1]! << 8) | data[i + 2]!);
    return colours.size;
  }, png.toString("base64"));
}

async function expectDrawn(page: Page, canvas: Locator) {
  await expect
    .poll(async () => distinctColours(page, await screenshotCanvas(canvas)), {
      timeout: 15_000,
    })
    .toBeGreaterThanOrEqual(2);
}

test("a 3D model is rigged, then animated from a sentence", async ({
  page,
}, testInfo) => {
  const errors = watchForErrors(page);
  const stage = page.getByRole("region", { name: "Result" });
  const viewer = stage.getByRole("region", { name: "Model viewer" });
  const canvas = viewer.locator("canvas");

  await page.goto("/");
  await openGenerate(page);
  await page
    .getByLabel("Prompt")
    .fill(`A rig test teapot ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole("button", { name: "Generate image" }).click();
  await expect(
    stage.getByRole("button", { name: "Make 3D model" }),
  ).toBeVisible({ timeout: 15_000 });
  await stage.getByRole("button", { name: "Make 3D model" }).click();
  await expect(stage.getByText("3D model ready")).toBeVisible({
    timeout: 15_000,
  });

  // A model is rigged from the Rig and animation tab, not from the edits of the model.
  let edit = await showEdit(page);
  await expect(
    edit.getByRole("button", { name: "Rig this model" }),
  ).toHaveCount(0);
  await showSceneOnPhone(page);
  await stage.getByRole("button", { name: "Rig & animation" }).click();
  await expect(
    stage.getByText("No skeleton for this version yet."),
  ).toBeVisible();
  edit = await showEdit(page);
  await expect(
    edit.getByRole("button", { name: "Rig this model" }),
  ).toBeVisible();
  // Tries are counted with a − n + stepper over the allowed values.
  const tries = edit.getByLabel("Tries");
  await expect(tries).toHaveText("1");
  await expect(
    edit.getByRole("button", { name: "One try fewer" }),
  ).toBeDisabled();
  await edit.getByRole("button", { name: "One try more" }).click();
  await expect(tries).toHaveText("2");
  await edit.getByRole("button", { name: "One try fewer" }).click();
  await expect(tries).toHaveText("1");
  await screenshot(page, testInfo, "10-rig-1-offer");

  await edit.getByRole("button", { name: "Rig this model" }).click();
  await expect(stage.getByText("Rig ready")).toBeVisible({ timeout: 15_000 });

  await expect(canvas).toBeVisible();
  const grid = viewer.getByRole("button", { name: "Floor grid" });
  await expect(grid).toHaveAttribute("aria-pressed", "true");
  await grid.click();
  await expectDrawn(page, canvas);
  await grid.click();
  await expect(
    viewer.getByRole("button", { name: "Skeleton" }),
  ).toHaveAttribute("aria-pressed", "true");
  await expect(
    stage.getByRole("link", { name: "Download GLB" }),
  ).toHaveAttribute("href", /rig\.glb$/);
  await expect(
    stage.getByRole("link", { name: "Download FBX" }),
  ).toHaveAttribute("href", /rig\.fbx$/);
  await screenshot(page, testInfo, "10-rig-2-ready");

  // A deliberate skeleton toggle follows the viewer into the clip.
  await viewer.getByRole("button", { name: "Skeleton" }).click();
  await showEdit(page);
  await edit.getByLabel("Movement").fill("walks forward, then waves");
  await edit.getByRole("switch", { name: "Loop" }).check();
  await edit.getByRole("button", { name: "Animate", exact: true }).click();

  const consentHeading = stage.getByRole("heading", {
    name: "The animation model must be downloaded first",
  });
  const either = consentHeading.or(stage.getByText("Animation ready"));
  await expect(either.first()).toBeVisible({ timeout: 15_000 });

  if (await consentHeading.isVisible()) {
    const group = stage.getByRole("group", {
      name: "The animation model must be downloaded first",
    });
    await expect(
      group.getByText("Downloading it is your choice."),
    ).toBeVisible();
    await expect(group.getByText("Commercial use: forbidden")).toBeVisible();
    await screenshot(page, testInfo, "10-rig-3-consent");
    await stage.getByRole("button", { name: "Download and animate" }).click();
  }

  await expect(stage.getByText("Animation ready")).toBeVisible({
    timeout: 15_000,
  });
  await grid.click();
  await expectDrawn(page, canvas);
  await grid.click();
  await expect
    .poll(() =>
      viewer
        .locator(".toolbar")
        .evaluate((toolbar) => toolbar.scrollWidth - toolbar.clientWidth),
    )
    .toBeLessThanOrEqual(1);
  await expect
    .poll(() =>
      viewer
        .getByRole("slider")
        .evaluate((slider) => slider.getBoundingClientRect().width),
    )
    .toBeGreaterThanOrEqual(140);
  await expect(viewer.getByRole("button", { name: "Pause" })).toBeVisible();
  await viewer.getByRole("button", { name: "Pause" }).click();
  await expect(viewer.getByRole("button", { name: "Play" })).toBeVisible();
  await viewer.getByRole("button", { name: "Play" }).click();
  await expect(viewer.getByRole("button", { name: "Pause" })).toBeVisible();
  await expect(
    viewer.getByRole("button", { name: "Skeleton" }),
  ).toHaveAttribute("aria-pressed", "false");
  await expect(
    stage.getByRole("link", { name: "Download GLB" }),
  ).toHaveAttribute("href", /animation\.glb$/);
  await expect(
    stage.getByRole("link", { name: "Download FBX" }),
  ).toHaveAttribute("href", /animation\.fbx$/);
  await showEdit(page);
  await expect(edit.getByLabel("Movement")).toHaveValue(
    "walks forward, then waves",
  );
  await expect(edit.getByRole("switch", { name: "Loop" })).toBeChecked();
  await showSceneOnPhone(page);
  await screenshot(page, testInfo, "10-rig-4-animated");

  // More clips for this rig, written as a list under its clips in the Rig & animation tab.
  const animations = stage.getByRole("region", {
    name: "Animations",
    exact: true,
  });
  const rows = animations.locator(".rig-row");
  const before = await rows.count();
  await animations
    .getByRole("button", { name: "Ask for custom animations" })
    .click();
  await animations
    .getByRole("textbox", { name: "Custom animation 1" })
    .fill("jumps twice");
  await animations.getByRole("button", { name: "Add an animation" }).click();
  await animations
    .getByRole("textbox", { name: "Custom animation 2" })
    .fill("waves");
  await animations
    .getByRole("button", { name: "Remove custom animation 2" })
    .click();
  await animations.getByRole("button", { name: "Add an animation" }).click();
  await animations
    .getByRole("textbox", { name: "Custom animation 2" })
    .fill("bows");
  await screenshot(page, testInfo, "10-rig-5-more-clips");
  await animations.getByRole("button", { name: "Animate (2)" }).click();
  await expect(rows).toHaveCount(before + 2, { timeout: 15_000 });
  await expect(
    animations.getByRole("button", { name: "Ask for custom animations" }),
  ).toBeVisible();

  const card = page.getByRole("region", { name: "Identity card" });
  await expect(card.getByText("Use of this result")).toBeVisible();
  await expect(
    card.getByText("Commercial use: forbidden").first(),
  ).toBeVisible();

  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});
