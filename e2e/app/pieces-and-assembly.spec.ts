import { expect, test, type Page } from "@playwright/test";
import {
  expectNoHorizontalScroll,
  openGenerate,
  screenshot,
  showEdit,
  showHistory,
  watchForErrors,
} from "./helpers";

async function generateMaster(page: Page, prompt: string) {
  await page.goto("/");
  await openGenerate(page);
  await page.getByLabel("Prompt").fill(prompt);
  await page.getByRole("radio", { name: "Character", exact: true }).check();
  await page.getByRole("button", { name: "Generate image" }).click();
  const result = page.getByRole("region", { name: "Result" });
  await expect(
    result.getByRole("img", { name: `Generated image for: ${prompt}` }),
  ).toBeVisible();
  return result;
}

test("character framing is reported and an edit opens its own creation", async ({
  page,
}, testInfo) => {
  const errors = watchForErrors(page);
  const prompt = `A knight with a shield, ${testInfo.project.name} ${Date.now()}`;
  await page.goto("/");
  await openGenerate(page);
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Prompt").fill(prompt);
  await dialog.getByRole("radio", { name: "Character", exact: true }).check();
  await expect(
    dialog.getByText("a held object fuses to the hand", { exact: false }),
  ).toBeVisible();
  await dialog.getByRole("radio", { name: "Portrait 2:3" }).check();
  // A chosen radio draws its dot.
  const dotWidth = await dialog
    .getByRole("radio", { name: "Portrait 2:3" })
    .evaluate((radio) => parseFloat(getComputedStyle(radio, "::before").width));
  expect(dotWidth).toBeGreaterThan(0);
  await dialog.getByLabel("Resolution", { exact: true }).selectOption("high");
  await screenshot(page, testInfo, "34-framing");
  await dialog.getByRole("button", { name: "Generate image" }).click();

  const result = page.getByRole("region", { name: "Result" });
  await expect(
    result.getByRole("img", { name: `Generated image for: ${prompt}` }),
  ).toBeVisible();
  const framing = result
    .locator("dt")
    .filter({ hasText: "Framing suited to 3D" });
  await expect(framing.locator("+ dd")).toHaveText("Character");

  const edit = await showEdit(page);
  await edit
    .getByRole("textbox", { name: "Instruction" })
    .fill("Remove the shield");
  await edit
    .getByRole("button", { name: "Edit the image", exact: true })
    .click();
  await expect(result.locator(".stage-title")).toHaveText("Remove the shield");
  await expect(
    result.getByRole("link", { name: "Download image" }),
  ).toBeVisible();
  const source = result.getByTestId("picture-source");
  await expect(source).toContainText("Drawn from");
  await expect(source.getByRole("button", { name: prompt })).toBeVisible();
  await source.scrollIntoViewIfNeeded();
  await screenshot(page, testInfo, "35-edit-source");
  await source.getByRole("button", { name: prompt }).click();
  const derived = result.getByRole("region", {
    name: "Drawn from this picture",
  });
  await expect(
    derived.getByRole("button", { name: "Remove the shield" }),
  ).toBeVisible();
  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});

test("the front and back of a new character can both be opened", async ({
  page,
}, testInfo) => {
  const errors = watchForErrors(page);
  const result = await generateMaster(
    page,
    `Two adventurers ${testInfo.project.name} ${Date.now()}`,
  );
  const edit = await showEdit(page);
  await edit
    .getByRole("button", { name: "Extract a character from it", exact: true })
    .click();
  const dialog = page.getByRole("dialog", {
    name: "Extract a character from it",
  });
  await dialog.getByLabel("Who is it?").fill("The adventurer on the left");
  await dialog.getByLabel("Additional detail").fill("Keep the green jacket");
  await dialog.getByRole("checkbox", { name: "Left profile" }).uncheck();
  await dialog.getByRole("checkbox", { name: "Right profile" }).uncheck();
  await expect(dialog.getByRole("checkbox", { name: "Back" })).toBeChecked();
  // A checked box draws its tick, also the always-on Front view, which is disabled.
  for (const name of ["Back", "Front"]) {
    const markWidth = await dialog
      .getByRole("checkbox", { name, exact: true })
      .evaluate((box) => parseFloat(getComputedStyle(box, "::before").width));
    expect(markWidth, `tick of ${name}`).toBeGreaterThan(0);
  }
  await screenshot(page, testInfo, "36-character-1-dialog");
  await dialog.getByRole("button", { name: "Build the image set" }).click();

  await expect(
    result.getByRole("img", { name: "Front", exact: true }),
  ).toBeVisible();
  const views = result.getByRole("group", { name: "Images to produce" });
  const back = views.getByRole("button", { name: /^Back/ });
  await expect(back.locator("img")).toBeVisible();
  await expect(
    views.getByRole("button", { name: "Front" }).locator("img"),
  ).toBeVisible();
  await screenshot(page, testInfo, "36-character-2-views");
  await back.click();
  await expect(
    result.getByRole("img", { name: "Back", exact: true }),
  ).toBeVisible();
  await screenshot(page, testInfo, "36-character-3-back");
  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});

test("two pieces can be modeled, placed, moved, and merged into an assembled version", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(120_000);
  const errors = watchForErrors(page);
  const prompt = `A clay adventurer ${testInfo.project.name} ${Date.now()}`;
  const result = await generateMaster(page, prompt);
  const edit = await showEdit(page);
  const pieces = edit.getByRole("region", { name: "Parts", exact: true });
  await pieces.getByRole("button", { name: "Split into parts" }).click();
  const split = page.getByRole("dialog", { name: "Split into parts" });
  await expect(
    split.getByRole("button", { name: /Body and head/ }),
  ).toHaveAttribute("aria-pressed", "true");
  await expect(
    split.getByRole("checkbox", { name: "Also make the 3D models" }),
  ).toBeChecked();
  await screenshot(page, testInfo, "37-pieces-1-dialog");
  await split.getByRole("button", { name: "Split", exact: true }).click();

  await expect(pieces.getByTestId("piece-tile")).toHaveCount(2);
  await expect(
    pieces.getByTestId("piece-model").filter({ hasText: "3D model · Done" }),
  ).toHaveCount(2, { timeout: 60_000 });
  await pieces.scrollIntoViewIfNeeded();
  await screenshot(page, testInfo, "37-pieces-2-ready");

  // The placement survives leaving the card while it runs: its request is held while the user
  // opens a piece, then the user comes back to the character and finds the editor open.
  let release: () => void = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  let placementsSent = 0;
  const isPlacement = (sent: { method(): string; url(): string; postDataJSON(): unknown }) =>
    sent.method() === "POST" &&
    sent.url().endsWith("/api/v1/jobs") &&
    (sent.postDataJSON() as { task?: string } | null)?.task === "assembly.place";
  await page.route("**/api/v1/jobs", async (route) => {
    if (isPlacement(route.request())) {
      placementsSent += 1;
      await held;
    }
    await route.continue();
  });
  await pieces.getByRole("button", { name: "Assemble", exact: true }).click();
  await pieces.getByTestId("piece-tile").first().locator(".piece-open").click();
  const created = page.waitForResponse((answer) => isPlacement(answer.request()));
  release();
  const placeId = ((await (await created).json()) as { id: string }).id;
  await expect
    .poll(async () => (await (await request.get(`/api/v1/jobs/${placeId}`)).json()).state)
    .toBe("succeeded");
  await page.unroute("**/api/v1/jobs");
  await showHistory(page);
  await page
    .getByRole("region", { name: "History" })
    .getByRole("button", { name: new RegExp(`Image ${prompt}`) })
    .click();
  const assembly = page.getByRole("dialog", { name: "Assemble", exact: true });
  if (!(await assembly.isVisible())) await showEdit(page);
  await expect(assembly).toBeVisible();
  expect(placementsSent).toBe(1);
  const merge = assembly.getByRole("button", { name: "Merge into one model" });
  await expect(merge).toBeEnabled({ timeout: 30_000 });
  await assembly
    .getByRole("button", { name: "Headless body", exact: true })
    .click();
  const position = assembly.getByRole("spinbutton", { name: "Position X" });
  await position.fill("0.4");
  await position.press("Tab");
  await expect(position).toHaveValue("0.4");
  await screenshot(page, testInfo, "37-pieces-3-placement");

  const submission = page.waitForRequest(
    (request) =>
      request.method() === "POST" &&
      request.url().endsWith("/api/v1/jobs") &&
      request.postDataJSON().task === "assembly.merge",
  );
  await merge.click();
  const { params } = (await submission).postDataJSON();
  expect(params.pieces).toHaveLength(2);
  expect(params.pieces[0].matrix).toHaveLength(16);
  expect(
    params.pieces.map(({ matrix }: { matrix: number[] }) => matrix[3]),
  ).toContain(0.4);

  await expect(
    result.getByRole("button", { name: "3D model", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await expect(
    result.locator("#export-bar").getByText("Assembled", { exact: true }),
  ).toBeVisible({ timeout: 30_000 });
  await expect(
    result.getByRole("button", { name: "Download formats" }),
  ).toBeVisible();
  await screenshot(page, testInfo, "37-pieces-4-merged");
  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});

test("the demo with no prototype library exposes no import action or dialog", async ({
  page,
  request,
}, testInfo) => {
  const availability = await request.get("/api/v1/imports/prototype");
  expect(availability.ok()).toBe(true);
  expect(await availability.json()).toMatchObject({ available: false });
  await page.goto("/#library");
  await expect(
    page.getByRole("region", { name: "Library", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Import a prototype library" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("dialog", { name: "Import a prototype library" }),
  ).toHaveCount(0);
  await screenshot(page, testInfo, "38-library");
});
