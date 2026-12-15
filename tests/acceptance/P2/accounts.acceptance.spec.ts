// P2 exit criteria for the account pages (Requirements F3.1 to F3.3, F4.1).
// Black box: the page at baseURL, located only through data-testid (listed in docs/Tasks.md section 4.2).
// Tests whose title starts with "isolation:" also need booking-service to enforce ownership (task P2-5).
import { expect, test, type Page } from '@playwright/test';

test.use({ timezoneId: 'UTC' });

const PASSWORD = 'correct horse battery';
const newEmail = () => `t-${Date.now()}-${Math.floor(Math.random() * 1e9)}@example.com`;
const pad = (n: number) => String(n).padStart(2, '0');

async function randomWindow(page: Page) {
  let start: Date;
  let taken: number;
  let tries = 0;
  do { // drawn again when an earlier test booked a vehicle for these days (user, 2026-12-15: card "P5 locked test flaky" = A)
    expect(tries++, 'no free days found').toBeLessThan(50);
    start = new Date(Date.UTC(2035, 0, 1, 10) + Math.floor(Math.random() * 50 * 365) * 86_400_000);
    const at = (days: number) => new Date(start.getTime() + days * 86_400_000).toISOString().replace('.000Z', 'Z');
    const query = `{ all: vehicles { id } free: vehicles(pickupAt: "${at(-1)}", returnAt: "${at(4)}") { id } }`;
    const { data } = await (await page.request.post('/graphql', { data: { query } })).json();
    taken = data.all.length - data.free.length;
  } while (taken !== 0);
  const end = new Date(start.getTime() + 3 * 86_400_000);
  const local = (d: Date) => `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}T${pad(d.getUTCHours())}:00`;
  const iso = (d: Date) => d.toISOString().replace('.000Z', 'Z');
  return { pickup: local(start), ret: local(end), pickupIso: iso(start), returnIso: iso(end) };
}

async function api(page: Page, query: string, variables: Record<string, unknown>, token?: string) {
  const res = await page.request.post('/graphql', { data: { query, variables }, headers: token ? { Authorization: `Bearer ${token}` } : {} });
  return (await res.json()) as { data?: any; errors?: any[] };
}

async function registerByApi(page: Page) {
  const email = newEmail();
  const body = await api(page, 'mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token } }', { e: email, p: PASSWORD });
  return { email, token: body.data.register.token as string };
}

async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.getByTestId('login-email').fill(email);
  await page.getByTestId('login-password').fill(password);
  await page.getByTestId('login-submit').click();
}

test('nobody signed in: browsing works, the header offers Log in, My trips asks to sign in', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByTestId('vehicle-card').first()).toBeVisible();
  await expect(page.getByTestId('nav-login')).toHaveText('Log in');
  await expect(page.getByTestId('nav-user')).toHaveCount(0);
  await expect(page.getByTestId('nav-logout')).toHaveCount(0);

  await page.getByTestId('nav-trips').click();
  await expect(page.getByTestId('login-submit')).toBeVisible();
  await expect(page.getByTestId('trip-row')).toHaveCount(0);
});

test('register, stay signed in after a reload, log out', async ({ page }) => {
  const email = newEmail();
  await page.goto('/');
  await page.getByTestId('nav-login').click();
  await page.getByTestId('link-register').click();
  await page.getByTestId('register-email').fill(`  ${email.toUpperCase()} `);
  await page.getByTestId('register-password').fill(PASSWORD);
  await page.getByTestId('register-submit').click();

  await expect(page.getByTestId('nav-user')).toHaveText(email); // trimmed and lowercased by the server
  await expect(page.getByTestId('nav-login')).toHaveCount(0);
  await expect(page.getByTestId('vehicle-card').first()).toBeVisible(); // landed on the browse page

  await page.reload();
  await expect(page.getByTestId('nav-user')).toHaveText(email);

  await page.getByTestId('nav-logout').click();
  await expect(page.getByTestId('nav-login')).toBeVisible();
  await expect(page.getByTestId('nav-user')).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId('nav-login')).toBeVisible();

  // the account outlives the session
  await page.getByTestId('nav-login').click();
  await signIn(page, email);
  await expect(page.getByTestId('nav-user')).toHaveText(email);
});

test('register and log in explain what is wrong', async ({ page }) => {
  const taken = await registerByApi(page);
  await page.goto('/#/register');
  const submit = async (email: string, password: string) => {
    await page.getByTestId('register-email').fill(email);
    await page.getByTestId('register-password').fill(password);
    await page.getByTestId('register-submit').click();
  };
  await submit('not-an-email', PASSWORD);
  await expect(page.getByTestId('register-error')).toHaveText('Enter a valid email address.');
  await submit(newEmail(), 'short');
  await expect(page.getByTestId('register-error')).toHaveText('Password must be 8 to 128 characters.');
  await submit(taken.email, PASSWORD);
  await expect(page.getByTestId('register-error')).toHaveText('This email is already registered.');
  await expect(page.getByTestId('nav-user')).toHaveCount(0);

  await page.getByTestId('link-login').click();
  await signIn(page, taken.email, PASSWORD + 'x');
  await expect(page.getByTestId('login-error')).toHaveText('Email or password is incorrect.');
  await signIn(page, newEmail());
  await expect(page.getByTestId('login-error')).toHaveText('Email or password is incorrect.');
  await expect(page.getByTestId('nav-user')).toHaveCount(0);
});

test('Reserve while signed out goes to Log in and comes back to the same vehicle and dates', async ({ page }) => {
  const me = await registerByApi(page);
  const w = await randomWindow(page);
  await page.goto(`/#/vehicles/4?pickupAt=${w.pickupIso}&returnAt=${w.returnIso}`);
  await expect(page.getByTestId('quote-total')).toBeVisible(); // the price needs no account
  const name = await page.getByTestId('detail-name').textContent();
  const total = await page.getByTestId('quote-total').textContent();

  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('login-submit')).toBeVisible();
  await expect(page.getByTestId('confirmation-code')).toHaveCount(0);
  await signIn(page, me.email);

  await expect(page.getByTestId('detail-name')).toHaveText(name!);
  await expect(page.getByTestId('quote-total')).toHaveText(total!);
  await expect(page.getByTestId('confirmation-code')).toHaveCount(0); // signing in does not book by itself
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('confirmation-code')).toHaveText(/^SQ-[A-Z2-9]{6}$/);
  const code = (await page.getByTestId('confirmation-code').textContent())!;

  await page.getByTestId('nav-trips').click();
  await expect(page.getByTestId('trip-code').filter({ hasText: code })).toHaveCount(1);
});

test('isolation: My trips opened while signed out shows my (empty) trips after signing in', async ({ page }) => {
  const me = await registerByApi(page);
  await page.goto('/#/trips');
  await signIn(page, me.email);
  await expect(page.getByTestId('trips-empty')).toBeVisible();
});

test('a token the server no longer accepts signs the customer out instead of breaking the page', async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem('sequoia.token', 'not.a.token'));
  await page.goto('/');
  await expect(page.getByTestId('nav-login')).toBeVisible();
  await expect(page.getByTestId('vehicle-card').first()).toBeVisible();
  await page.getByTestId('nav-trips').click();
  await expect(page.getByTestId('login-submit')).toBeVisible();
});

test('isolation: one customer never sees another customer\'s trips', async ({ page }) => {
  const a = await registerByApi(page);
  const b = await registerByApi(page);
  const w = await randomWindow(page);
  const made = await api(page, 'mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode } }',
    { v: '7', p: w.pickupIso, r: w.returnIso }, a.token);
  const code = made.data.createReservation.confirmationCode as string;

  await page.goto('/#/trips');
  await signIn(page, b.email);
  await expect(page.getByTestId('trips-empty')).toBeVisible();
  await expect(page.getByText(code)).toHaveCount(0);

  await page.getByTestId('nav-logout').click();
  await page.getByTestId('nav-login').click();
  await signIn(page, a.email);
  await page.getByTestId('nav-trips').click();
  await expect(page.getByTestId('trip-code')).toHaveText(code);
  await expect(page.getByTestId('trip-row')).toHaveCount(1);
});

test('isolation: logging out on My trips leaves no trips on the screen', async ({ page }) => {
  const a = await registerByApi(page);
  const w = await randomWindow(page);
  await api(page, 'mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode } }',
    { v: '9', p: w.pickupIso, r: w.returnIso }, a.token);
  await page.goto('/#/trips');
  await signIn(page, a.email);
  await expect(page.getByTestId('trip-row')).toHaveCount(1);
  await page.getByTestId('nav-logout').click();
  await expect(page.getByTestId('trip-row')).toHaveCount(0);
  await expect(page.getByTestId('nav-login')).toBeVisible();
});

// Playtest 261210-2159 F1 (S2): on a phone the signed-in header must keep Log out reachable.
test('375 px wide, signed in with a long email: Log out is on screen and the page does not scroll sideways', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 700 });
  const email = `a-rather-long-mailbox-name-${Date.now()}@example.com`; // about 50 characters
  await api(page, 'mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token } }', { e: email, p: PASSWORD });
  await page.goto('/#/login');
  await signIn(page, email);
  await expect(page.getByTestId('nav-user')).toHaveText(email);
  for (const id of ['nav-browse', 'nav-trips', 'nav-logout']) {
    const box = (await page.getByTestId(id).boundingBox())!;
    expect(box.x, id).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width, id).toBeLessThanOrEqual(375);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await page.getByTestId('nav-logout').click();
  await expect(page.getByTestId('nav-login')).toBeVisible();
});

// Playtest 261210-2159 F2: a shared computer; signing out anywhere signs out everywhere.
test('logging out in one tab signs the other tab out', async ({ page, context }) => {
  const me = await registerByApi(page);
  await page.goto('/#/login');
  await signIn(page, me.email);
  await expect(page.getByTestId('nav-user')).toHaveText(me.email);
  await page.getByTestId('nav-trips').click();
  await expect(page.getByTestId('trips-empty')).toBeVisible();

  const other = await context.newPage();
  await other.goto('/');
  await expect(other.getByTestId('nav-user')).toHaveText(me.email);
  await other.getByTestId('nav-logout').click();
  await expect(other.getByTestId('nav-login')).toBeVisible();

  await expect(page.getByTestId('nav-login')).toBeVisible();
  await expect(page.getByTestId('nav-user')).toHaveCount(0);
  await expect(page.getByTestId('trips-empty')).toHaveCount(0);
});
