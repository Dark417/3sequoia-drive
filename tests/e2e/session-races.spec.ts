import { expect, test, type BrowserContext, type Page } from '@playwright/test';

// P2-9: session races found by the P2 evaluation (N1, N2, N3 and the stale UNAUTHENTICATED).
// Responses are held with a promise the test releases, so nothing depends on timing.
const PASSWORD = 'correct horse battery';
const P = '2042-07-10T14:00:00Z';
const R = '2042-07-12T14:00:00Z';
const DETAIL = `/#/vehicles/1?pickupAt=${P}&returnAt=${R}`;

interface Account {
  email: string;
  token: string;
}
async function account(page: Page): Promise<Account> {
  const email = `race-${Date.now()}-${Math.floor(Math.random() * 1e9)}@example.com`;
  const res = await page.request.post('/graphql', {
    data: { query: 'mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token } }', variables: { e: email, p: PASSWORD } },
  });
  return { email, token: (await res.json()).data.register.token as string };
}
/** Another tab of the same browser changes the token: this page gets a `storage` event. */
async function otherTabSetsToken(context: BrowserContext, token: string) {
  const other = await context.newPage();
  await other.goto('/#/');
  await other.evaluate((t) => window.localStorage.setItem('sequoia.token', t), token);
  await other.close();
}
const settle = (page: Page) => page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
const isMe = (route: { request(): { postData(): string | null } }) => (route.request().postData() ?? '').includes('query Me');

test('N2: a login still in flight does not override the user another tab signed in', async ({ page, context }) => {
  const a = await account(page);
  const b = await account(page);
  let release!: () => void;
  const held = new Promise<void>((r) => (release = r));
  await page.route('**/graphql', async (route) => {
    if ((route.request().postData() ?? '').includes('login(')) await held;
    await route.continue();
  });
  await page.goto('/#/login');
  await page.getByTestId('login-email').fill(a.email);
  await page.getByTestId('login-password').fill(PASSWORD);
  const answered = page.waitForResponse((r) => (r.request().postData() ?? '').includes('login('));
  await page.getByTestId('login-submit').click();
  await otherTabSetsToken(context, b.token);
  await expect(page.getByTestId('nav-user')).toHaveText(b.email);
  release();
  await (await answered).finished();
  await settle(page);
  await expect(page.getByTestId('nav-user')).toHaveText(b.email);
  expect(await page.evaluate(() => window.localStorage.getItem('sequoia.token'))).toBe(b.token);
});

test('N1: while the identity is unknown Reserve is disabled; a failed me shows "Signed in"', async ({ page, context }) => {
  const a = await account(page);
  const b = await account(page);
  await page.addInitScript((t) => window.localStorage.setItem('sequoia.token', t), a.token);
  await page.goto(DETAIL);
  await expect(page.getByTestId('nav-user')).toHaveText(a.email);
  await expect(page.getByTestId('reserve-button')).toBeEnabled();
  await page.route('**/graphql', (route) => (isMe(route) ? route.abort() : route.continue()));
  await otherTabSetsToken(context, b.token);
  await expect(page.getByTestId('nav-user')).toHaveText('Signed in');
  await expect(page.getByTestId('reserve-button')).toBeDisabled();
});

test('N1: me is asked again after 5 seconds and Reserve comes back', async ({ page }) => {
  const a = await account(page);
  await page.addInitScript((t) => window.localStorage.setItem('sequoia.token', t), a.token);
  await page.clock.install();
  await page.route('**/graphql', (route) => (isMe(route) ? route.abort() : route.continue()));
  await page.goto(DETAIL);
  await expect(page.getByTestId('nav-user')).toHaveText('Signed in');
  await expect(page.getByTestId('reserve-button')).toBeDisabled();
  await page.unroute('**/graphql');
  await page.clock.fastForward(5000);
  await expect(page.getByTestId('nav-user')).toHaveText(a.email);
  await expect(page.getByTestId('reserve-button')).toBeEnabled();
});

test('N3: after logging in from the detail page one Back leaves the detail page', async ({ page }) => {
  const a = await account(page);
  await page.goto('/#/');
  await page.evaluate((h) => (window.location.hash = h), DETAIL.slice(1));
  await page.getByTestId('reserve-button').click();
  await page.getByTestId('login-email').fill(a.email);
  await page.getByTestId('login-password').fill(PASSWORD);
  await page.getByTestId('login-submit').click();
  await expect(page.getByTestId('nav-user')).toHaveText(a.email);
  await expect(page).toHaveURL(new RegExp('#/vehicles/1\\?'));
  await page.goBack();
  await expect(page).toHaveURL(/#\/$/);
});

test('a late UNAUTHENTICATED for an old token does not clear a newer login', async ({ page, context }) => {
  const a = await account(page);
  const b = await account(page);
  await page.addInitScript((t) => window.localStorage.setItem('sequoia.token', t), a.token);
  let release!: () => void;
  const held = new Promise<void>((r) => (release = r));
  let arrived!: () => void;
  const inFlight = new Promise<void>((r) => (arrived = r));
  await page.route('**/graphql', async (route) => {
    const req = route.request();
    if ((req.postData() ?? '').includes('reservations') && req.headers()['authorization'] === `Bearer ${a.token}`) {
      arrived();
      await held;
      await route.fulfill({ json: { data: null, errors: [{ message: 'x', extensions: { code: 'UNAUTHENTICATED' } }] } });
    } else await route.continue();
  });
  await page.goto('/#/trips');
  await inFlight;
  await otherTabSetsToken(context, b.token);
  await expect(page.getByTestId('nav-user')).toHaveText(b.email);
  release();
  await settle(page);
  await expect(page.getByTestId('nav-user')).toHaveText(b.email);
  expect(await page.evaluate(() => window.localStorage.getItem('sequoia.token'))).toBe(b.token);
  await expect(page).toHaveURL(/#\/trips$/);
});
