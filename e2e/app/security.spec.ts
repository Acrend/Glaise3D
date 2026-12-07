// What a browser is told to refuse: another site may not show the studio in a frame, and the
// studio's own pages load nothing their Content-Security-Policy does not allow.
import { expect, test } from '@playwright/test';
import { openGenerate, watchForPolicyViolations } from './helpers';

test('the studio sends a policy that forbids frames and keeps scripts to its own', async ({ page }) => {
  const response = await page.goto('/');
  const headers = response!.headers();
  expect(headers['content-security-policy']).toContain("frame-ancestors 'none'");
  expect(headers['x-frame-options']).toBe('DENY');
  expect(headers['x-content-type-options']).toBe('nosniff');
  // The interface narrows scripts to its own start-up script, by hash.
  const meta = page.locator('meta[http-equiv="content-security-policy"]');
  await expect(meta).toHaveAttribute('content', /script-src 'self' 'sha256-/);
  // A policy in a <meta> tag only covers what comes after it: every script must.
  const scriptsBeforeThePolicy = await page.evaluate(() => {
    const policy = document.querySelector('meta[http-equiv="content-security-policy"]')!;
    return [...document.scripts].filter(
      (script) => policy.compareDocumentPosition(script) & Node.DOCUMENT_POSITION_PRECEDING,
    ).length;
  });
  expect(scriptsBeforeThePolicy).toBe(0);
});

test('another site cannot show the studio in a frame', async ({ page, baseURL }) => {
  // A page of no origin at all stands for any other site.
  await page.setContent(`<iframe src="${baseURL}/" title="framed"></iframe>`);
  const frame = page.frameLocator('iframe');
  // Chromium replaces a refused frame with its own error page, which has no studio in it.
  await expect
    .poll(async () => page.frames().find((candidate) => candidate !== page.mainFrame())?.url(), {
      timeout: 10_000,
    })
    .toMatch(/^chrome-error:/);
  await expect(frame.getByRole('button', { name: 'Generate' })).toHaveCount(0);
});

test('the studio and its viewer work under the policy', async ({ page }) => {
  const violations = await watchForPolicyViolations(page);
  await page.goto('/');
  await openGenerate(page);
  await expect(page.getByLabel('Prompt')).toBeVisible();

  // The viewer reads the textures of a model through blob: and data: addresses, and shows
  // pictures the user brings through blob: addresses. Do the same here, in the studio's page.
  const loaded = await page.evaluate(async () => {
    const png =
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
    const bytes = Uint8Array.from(atob(png), (char) => char.charCodeAt(0));
    const blobUrl = URL.createObjectURL(new Blob([bytes], { type: 'image/png' }));
    const dataUrl = `data:image/png;base64,${png}`;
    const image = (src: string) =>
      new Promise<boolean>((resolve) => {
        const element = new Image();
        element.onload = () => resolve(true);
        element.onerror = () => resolve(false);
        element.src = src;
      });
    const fetched = async (url: string) => (await fetch(url).then((r) => r.ok).catch(() => false));
    return {
      blobImage: await image(blobUrl),
      dataImage: await image(dataUrl),
      blobFetch: await fetched(blobUrl),
      dataFetch: await fetched(dataUrl),
    };
  });
  expect(loaded).toEqual({ blobImage: true, dataImage: true, blobFetch: true, dataFetch: true });

  // And nothing that comes from elsewhere.
  const foreign = await page.evaluate(async () =>
    fetch('https://example.com/').then(
      () => 'loaded',
      () => 'refused',
    ),
  );
  expect(foreign).toBe('refused');
  // The browser reports a refusal apart from the failed fetch: wait for it.
  await expect
    .poll(() => violations.filter((text) => text.startsWith('connect-src refused https://example.com')))
    .toHaveLength(1);
  expect(violations.filter((text) => !text.includes('example.com'))).toEqual([]);
});
