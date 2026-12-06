// The access gate, as a visitor from another machine meets it (ADR 0027). The demo stack is
// started without a token, so its gate is open: here the answers of /api/v1/access are played by
// the test, and every other request reaches the real demo once the token has been given.
// Named screenshots go to data/shots/app/<project>/.
import { expect, test, type Page } from '@playwright/test';
import { expectNoHorizontalScroll, screenshot } from './helpers';

const TOKEN = 'correct-horse-battery-staple';

/** Plays a control plane started with `TOKEN`: one wrong token, then a wait, then the right one. */
async function playLockedGate(page: Page) {
  const gate = { granted: false, wrongTokens: 0 };
  await page.route('**/api/v1/access', async (route) => {
    const request = route.request();
    if (request.method() === 'GET') {
      return route.fulfill({ json: { required: true, granted: gate.granted } });
    }
    if (request.method() === 'DELETE') {
      gate.granted = false;
      return route.fulfill({ status: 204 });
    }
    const { token } = request.postDataJSON() as { token: string };
    if (token === TOKEN) {
      gate.granted = true;
      return route.fulfill({ status: 204 });
    }
    gate.wrongTokens += 1;
    if (gate.wrongTokens === 1) {
      return route.fulfill({
        status: 401,
        json: { error: { code: 'unauthorized', message: 'wrong access token' } },
      });
    }
    return route.fulfill({
      status: 429,
      headers: { 'Retry-After': '540' },
      json: { error: { code: 'too_many_attempts', message: 'try again in 540 seconds' } },
    });
  });
}

test('a locked studio asks for the token, loads nothing before it, and can be locked again', async ({
  page,
}, testInfo) => {
  // Only errors thrown by the page count: the browser logs the refused tokens (401, 429) itself.
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  const loaded: string[] = [];
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith('/api/') && path !== '/api/v1/access') loaded.push(path);
  });
  await playLockedGate(page);

  await page.goto('/');
  const token = page.getByLabel('Access token');
  const enter = page.getByRole('button', { name: 'Enter', exact: true });
  const generate = page.getByRole('banner').getByRole('button', { name: 'Generate', exact: true });
  await expect(token).toBeVisible();
  await expect(token).toBeFocused();
  await expect(token).toHaveAttribute('type', 'password');
  await expect(page.getByRole('banner')).toHaveCount(0);
  await expectNoHorizontalScroll(page);
  await screenshot(page, testInfo, '39-access-gate');

  await token.fill('not-the-token');
  await enter.click();
  await expect(page.getByRole('alert')).toHaveText('Wrong token');
  await screenshot(page, testInfo, '39-access-gate-wrong');

  await token.fill('still-not-the-token');
  await enter.click();
  await expect(page.getByRole('alert')).toHaveText('Too many attempts: try again in 9 min');
  expect(loaded, 'nothing is asked of the API while the browser is locked').toEqual([]);

  // The wait is over: the right token opens the studio, which loads as usual.
  await token.fill(` ${TOKEN} `);
  await enter.click();
  await expect(generate).toBeVisible();
  await expect.poll(() => loaded).toContain('/api/v1/system');
  await expect.poll(() => loaded).toContain('/api/v1/events');

  // The user menu can end the session of this browser: the gate comes back.
  await page.getByRole('button', { name: 'Colour palette' }).click();
  await page.getByRole('button', { name: 'Lock this browser' }).click();
  await expect(token).toBeVisible();
  await expect(generate).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('a studio opened under a name the control plane does not serve says what to do', async ({
  page,
}, testInfo) => {
  // Played by the test: the demo stack allows the name the tests use (ADR 0041).
  await page.route('**/api/v1/access', (route) =>
    route.fulfill({
      status: 403,
      json: { error: { code: 'forbidden', message: 'this request names another host' } },
    }),
  );
  await page.goto('/');
  await expect(page.getByRole('alert')).toContainText('GLAISE_ALLOWED_HOSTS');
  await expect(page.getByText('Connection to the server lost')).toHaveCount(0);
  await expect(page.getByLabel('Access token')).toHaveCount(0);
  await screenshot(page, testInfo, '39-access-foreign-name');
});

test('an open studio shows no gate and no lock', async ({ page }) => {
  await page.goto('/');
  await expect(
    page.getByRole('banner').getByRole('button', { name: 'Generate', exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel('Access token')).toHaveCount(0);
  await page.getByRole('button', { name: 'Language: English', exact: true }).click();
  await expect(page.getByRole('menuitemradio', { name: 'English', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Colour palette' }).click();
  await expect(page.getByRole('button', { name: 'Lock this browser' })).toHaveCount(0);
});
