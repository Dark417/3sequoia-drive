// P5 exit criteria for the profile form and the counter page (Requirements F3.4, F3.5, F5.1 to F5.3).
// Black box: the page at baseURL, located only through data-testid (listed in docs/Tasks.md section 7.2).
// The STAFF account is SEED_STAFF_EMAIL (`verify.py phase P5` creates it).
import { expect, test, type Page } from '@playwright/test';

test.use({ timezoneId: 'UTC' });

const PASSWORD = 'correct horse battery';
const pad = (n: number) => String(n).padStart(2, '0');
const money = (cents: number) => `$${(cents / 100).toFixed(2)}`;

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
  const iso = (d: Date) => d.toISOString().replace('.000Z', 'Z');
  return { p: iso(start), r: iso(new Date(start.getTime() + 3 * 86_400_000)), day: `${start.getUTCFullYear()}-${pad(start.getUTCMonth() + 1)}-${pad(start.getUTCDate())}` };
}

async function api(page: Page, query: string, variables: Record<string, unknown>, token?: string) {
  const res = await page.request.post('/graphql', { data: { query, variables }, headers: token ? { Authorization: `Bearer ${token}` } : {} });
  const body = (await res.json()) as { data?: any; errors?: any[] };
  expect(body.errors).toBeUndefined();
  return body.data;
}

async function newCustomer(page: Page) {
  const email = `t-${Date.now()}-${Math.floor(Math.random() * 1e9)}@example.com`;
  const d = await api(page, 'mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token } }', { e: email, p: PASSWORD });
  return { email, token: d.register.token as string };
}

async function staffToken(page: Page) {
  const email = process.env.SEED_STAFF_EMAIL;
  expect(email, 'SEED_STAFF_EMAIL is not set: run `python scripts/verify.py phase P5`').toBeTruthy();
  const d = await api(page, 'mutation($e: String!, $p: String!) { login(email: $e, password: $p) { token } }', { e: email, p: PASSWORD });
  return d.login.token as string;
}

async function open(page: Page, hash: string, token: string | null) {
  await page.goto('/');
  await page.evaluate((t) => (t ? localStorage.setItem('sequoia.token', t) : localStorage.removeItem('sequoia.token')), token);
  await page.goto('/' + hash);
  await page.reload();
}

async function book(page: Page, token: string, vehicle = '3') {
  const w = await randomWindow(page);
  const d = await api(page, 'mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode totalCents } }', { v: vehicle, p: w.p, r: w.r }, token);
  return d.createReservation as { confirmationCode: string; totalCents: number };
}

test('profile: save it, see it again after a reload, see why it was refused', async ({ page }) => {
  const c = await newCustomer(page);
  await open(page, '#/', c.token);
  await page.getByTestId('nav-account').click();
  await page.getByTestId('profile-name').fill('Jane Roe');
  await page.getByTestId('profile-phone').fill('214 555 0100');
  await page.getByTestId('profile-license-number').fill('TX-1');
  await page.getByTestId('profile-license-expires').fill('2090-06-30');
  await page.getByTestId('profile-save').click();
  await expect(page.getByTestId('profile-saved')).toBeVisible();
  await expect(page.getByTestId('profile-error')).toHaveCount(0);

  await page.reload();
  await expect(page.getByTestId('profile-name')).toHaveValue('Jane Roe');
  await expect(page.getByTestId('profile-phone')).toHaveValue('214 555 0100');
  await expect(page.getByTestId('profile-license-number')).toHaveValue('TX-1');
  await expect(page.getByTestId('profile-license-expires')).toHaveValue('2090-06-30');

  await page.getByTestId('profile-name').fill('   ');
  await page.getByTestId('profile-save').click();
  await expect(page.getByTestId('profile-error')).toBeVisible();
  await expect(page.getByTestId('profile-saved')).toHaveCount(0);
});

test('an expired licence: the booking page says so and links to the profile', async ({ page }) => {
  const c = await newCustomer(page);
  await api(page, 'mutation($i: ProfileInput!) { updateProfile(input: $i) { id } }', { i: { fullName: 'Jane', phone: '1', licenseExpiresOn: '2030-01-01' } }, c.token);
  const w = await randomWindow(page);
  await open(page, `#/vehicles/4?pickupAt=${encodeURIComponent(w.p)}&returnAt=${encodeURIComponent(w.r)}`, c.token);
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('reserve-error')).toContainText(/licen[cs]e/i);
  await page.getByTestId('reserve-license-link').click();
  await expect(page.getByTestId('profile-license-expires')).toHaveValue('2030-01-01');
});

test('the counter: find by code, pick up, return; the customer sees the result', async ({ page }) => {
  const c = await newCustomer(page);
  const r = await book(page, c.token);
  await open(page, '#/', await staffToken(page));
  await page.getByTestId('nav-staff').click();
  await page.getByTestId('staff-search-code').fill(` ${r.confirmationCode.toLowerCase()} `); // typed at a counter
  await page.getByTestId('staff-search').click();
  const row = page.getByTestId('staff-result');
  await expect(row).toHaveCount(1);
  await expect(row).toContainText(r.confirmationCode);
  await expect(row).toContainText(c.email);
  await expect(row.getByTestId('staff-status')).toHaveText('Confirmed');

  await row.getByTestId('staff-odometer').fill('12000');
  await row.getByTestId('staff-fuel').selectOption('8');
  await row.getByTestId('staff-pickup').click();
  await expect(row.getByTestId('staff-status')).toHaveText('Active');
  await expect(row.getByTestId('staff-pickup')).toHaveCount(0);

  await row.getByTestId('staff-odometer').fill('11999'); // lower than at pick-up
  await row.getByTestId('staff-fuel').selectOption('6');
  await row.getByTestId('staff-return').click();
  await expect(page.getByTestId('staff-error')).toBeVisible();
  await expect(row.getByTestId('staff-status')).toHaveText('Active');

  await row.getByTestId('staff-odometer').fill('12345');
  await row.getByTestId('staff-return').click();
  await expect(row.getByTestId('staff-status')).toHaveText('Completed');
  await expect(page.getByTestId('staff-error')).toHaveCount(0);
  await expect(row.getByTestId('staff-late-fee')).toHaveText('$0.00');
  await expect(row.getByTestId('staff-final-total')).toHaveText(money(r.totalCents));
  await expect(row.getByTestId('staff-return')).toHaveCount(0);

  await open(page, '#/trips', c.token);
  const trip = page.getByTestId('trip-row');
  await expect(trip.getByTestId('trip-status')).toHaveText('Completed');
  await expect(trip.getByTestId('cancel-button')).toHaveCount(0);
});

test('the counter: find by email, nothing found, mark no-shows', async ({ page }) => {
  const c = await newCustomer(page);
  await book(page, c.token);
  await book(page, c.token, '5');
  await open(page, '#/staff', await staffToken(page));
  await page.getByTestId('staff-search-email').fill(c.email.toUpperCase());
  await page.getByTestId('staff-search').click();
  await expect(page.getByTestId('staff-result')).toHaveCount(2);

  await page.getByTestId('staff-search-email').fill('nobody-at-all@example.com');
  await page.getByTestId('staff-search').click();
  await expect(page.getByTestId('staff-empty')).toBeVisible();
  await expect(page.getByTestId('staff-result')).toHaveCount(0);

  await page.getByTestId('staff-no-show').click();
  await expect(page.getByTestId('staff-no-show-result')).toHaveText(/^\d+ /);
});

test('the counter fits a phone', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  const c = await newCustomer(page);
  const r = await book(page, c.token);
  await open(page, '#/staff', await staffToken(page));
  await page.getByTestId('staff-search-code').fill(r.confirmationCode);
  await page.getByTestId('staff-search').click();
  await expect(page.getByTestId('staff-pickup')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
});

test('a customer or a stranger sees only "no access", and no staff request is sent', async ({ page }) => {
  const asked: string[] = [];
  page.on('request', (q) => {
    if (/staffReservations|pickUp|returnVehicle|markNoShows/.test(q.postData() ?? '')) asked.push(q.postData()!);
  });
  const c = await newCustomer(page);
  for (const token of [c.token, null]) {
    await open(page, '#/staff', token);
    await expect(page.getByTestId('staff-forbidden')).toBeVisible();
    await expect(page.getByTestId('staff-search')).toHaveCount(0);
    await expect(page.getByTestId('nav-staff')).toHaveCount(0);
  }
  expect(asked).toEqual([]);
});
