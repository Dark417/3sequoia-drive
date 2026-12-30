// P7 exit criteria for the pages (Requirements F2.5, F2.6, F7.1 to F7.3).
// Black box: the page at baseURL, located only through data-testid (listed in docs/Tasks.md section 10.1).
// The STAFF and ADMIN accounts are SEED_STAFF_EMAIL and SEED_ADMIN_EMAIL (`verify.py phase P7` creates them).
import { expect, test, type Locator, type Page } from '@playwright/test';

test.use({ timezoneId: 'UTC' }); // datetime-local inputs are in the browser's zone; pin it

const PASSWORD = 'correct horse battery';
const money = (cents: number) => (cents < 0 ? `-$${(-cents / 100).toFixed(2)}` : `$${(cents / 100).toFixed(2)}`);
const tax = (cents: number) => Math.floor((cents * 825 + 5000) / 10000);

const START = Date.UTC(2040, 2, 4, 10); // every test has vehicles of its own, so the same days never collide
const iso = (day: number) => new Date(START + day * 86_400_000).toISOString().replace('.000Z', 'Z');
const local = (day: number) => iso(day).slice(0, 16);

async function api(page: Page, query: string, variables: Record<string, unknown>, token?: string) {
  const res = await page.request.post('/graphql', { data: { query, variables }, headers: token ? { Authorization: `Bearer ${token}` } : {} });
  const body = (await res.json()) as { data?: any; errors?: any[] };
  expect(body.errors).toBeUndefined();
  return body.data;
}

async function newCustomer(page: Page) {
  const email = `t-${Date.now()}-${Math.floor(Math.random() * 1e9)}@example.com`;
  const d = await api(page, 'mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token } }', { e: email, p: PASSWORD });
  return d.register.token as string;
}

const signedIn = new Map<string, string>(); // one login per account: more than 10 a minute are refused (RATE_LIMITED)

async function signIn(page: Page, variable: 'SEED_STAFF_EMAIL' | 'SEED_ADMIN_EMAIL') {
  if (signedIn.has(variable)) return signedIn.get(variable)!;
  const email = process.env[variable];
  expect(email, `${variable} is not set: run \`python scripts/verify.py phase P7\``).toBeTruthy();
  const d = await api(page, 'mutation($e: String!, $p: String!) { login(email: $e, password: $p) { token } }', { e: email, p: PASSWORD });
  signedIn.set(variable, d.login.token);
  return d.login.token as string;
}

async function open(page: Page, hash: string, token: string | null) {
  await page.goto('/');
  await page.evaluate((t) => (t ? localStorage.setItem('sequoia.token', t) : localStorage.removeItem('sequoia.token')), token);
  await page.goto('/' + hash);
  await page.reload();
}

const newCode = () => Array.from({ length: 8 }, () => 'ABCDEFGHJKLMNPQRSTUVWXYZ'[Math.floor(Math.random() * 24)]).join('');

async function newBranch(page: Page, city: string, airportFeeCents = 0) {
  const code = newCode();
  const d = await api(page, 'mutation($i: LocationInput!) { addLocation(input: $i) { id } }',
    { i: { code, name: city, city, state: 'TX', airportFeeCents } }, await signIn(page, 'SEED_ADMIN_EMAIL'));
  return { id: d.addLocation.id as string, code, city };
}

async function newVehicle(page: Page, locationId: string) {
  const input = { make: 'Toyota', model: 'Camry', year: 2025, vehicleClass: 'MIDSIZE', seats: 5, transmission: 'AUTOMATIC', dailyRateCents: 5000, locationId };
  const d = await api(page, 'mutation($i: VehicleInput!) { addVehicle(input: $i) { id } }', { i: input }, await signIn(page, 'SEED_ADMIN_EMAIL'));
  return d.addVehicle.id as string;
}

const vehiclePage = (id: string, first: number, last: number) =>
  `#/vehicles/${id}?pickupAt=${encodeURIComponent(iso(first))}&returnAt=${encodeURIComponent(iso(last))}`;

/** Rows as [name, amount]. */
const rows = (scope: Page | Locator, item: string) => async () => {
  const names = await scope.getByTestId(`${item}-name`).allTextContents();
  const amounts = await scope.getByTestId(`${item}-amount`).allTextContents();
  return names.map((n, i) => [n, amounts[i]]);
};

const isFree = (page: Page, vehicle: string) =>
  api(page, 'query($p: DateTime, $r: DateTime) { vehicles(pickupAt: $p, returnAt: $r) { id } }', { p: iso(0), r: iso(1) })
    .then((d) => d.vehicles.some((v: { id: string }) => v.id === vehicle));

test('a week: the discount is a line of its own', async ({ page }) => {
  const b = await newBranch(page, 'Waco');
  await open(page, vehiclePage(await newVehicle(page, b.id), 0, 7), null);
  await expect.poll(rows(page, 'quote-item')).toEqual([['Rental', money(35000)], ['Weekly discount', money(-3500)], ['Tax', money(tax(31500))]]);
  await expect(page.getByTestId('quote-total')).toHaveText(money(31500 + tax(31500)));
});

test('choose options, see every line, pay, cancel, see the money given back', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  const b = await newBranch(page, 'Waco', 1250);
  const v = await newVehicle(page, b.id);
  const customer = await newCustomer(page);
  await open(page, vehiclePage(v, 0, 4), customer);
  const quote = rows(page, 'quote-item');
  const base = 20000 + 1250;
  await expect.poll(quote).toEqual([['Rental', money(20000)], ['Airport fee', money(1250)], ['Tax', money(tax(base))]]);
  await expect(page.getByTestId('quote-total')).toHaveText(money(base + tax(base)));

  await page.getByTestId('option-INSURANCE').selectOption('1');
  await page.getByTestId('option-CHILD_SEAT').selectOption('2');
  const all = base + 4 * 1500 + 4 * 900 * 2;
  const lines = [['Rental', money(20000)], ['Insurance', money(6000)], ['Child seat × 2', money(7200)],
    ['Airport fee', money(1250)], ['Tax', money(tax(all))]];
  await expect.poll(quote).toEqual(lines);
  const total = money(all + tax(all));
  await expect(page.getByTestId('quote-total')).toHaveText(total);
  await expect(page.getByTestId('option-INSURANCE').locator('option')).toHaveCount(2); // 0 and 1
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('confirmation-total')).toHaveText(total);

  await open(page, '#/trips', customer);
  const trip = page.getByTestId('trip-row');
  await trip.getByTestId('trip-details').click();
  await expect.poll(rows(trip, 'trip-item')).toEqual(lines);
  await expect.poll(rows(trip, 'trip-payment')).toEqual([['Authorized', total]]);
  await expect(trip.getByTestId('trip-payment-time')).toHaveText(/\d/);
  await expect(trip.getByTestId('trip-dropoff')).toHaveCount(0);
  await trip.getByTestId('cancel-button').click();
  await expect(trip.getByTestId('trip-status')).toHaveText('Cancelled');
  await page.reload();
  await trip.getByTestId('trip-details').click();
  await expect.poll(rows(trip, 'trip-payment')).toEqual([['Authorized', total], ['Released', total]]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
});

test('another drop-off location costs a one-way fee; after the return the vehicle is there', async ({ page }) => {
  const here = await newBranch(page, 'Waco');
  const there = await newBranch(page, 'Tyler');
  const v = await newVehicle(page, here.id);
  const customer = await newCustomer(page);
  await open(page, vehiclePage(v, 0, 2), customer);
  await expect(page.getByTestId('dropoff-select')).toHaveValue(''); // where it was picked up
  await page.getByTestId('dropoff-select').selectOption({ label: `Tyler (${there.code})` });
  const total = money(17500 + tax(17500));
  await expect.poll(rows(page, 'quote-item')).toEqual([['Rental', money(10000)], ['One-way fee', money(7500)], ['Tax', money(tax(17500))]]);
  await expect(page.getByTestId('quote-total')).toHaveText(total);
  await page.getByTestId('reserve-button').click();
  const code = (await page.getByTestId('confirmation-code').textContent())!;

  const staff = await signIn(page, 'SEED_STAFF_EMAIL');
  await api(page, 'mutation($c: String!) { pickUp(confirmationCode: $c, odometer: 1, fuel: 8) { id } }', { c: code }, staff);
  await api(page, 'mutation($c: String!) { returnVehicle(confirmationCode: $c, odometer: 2, fuel: 8) { id } }', { c: code }, staff);
  await open(page, '#/trips', customer);
  const trip = page.getByTestId('trip-row');
  await expect(trip.getByTestId('trip-location')).toContainText(here.code); // not where the vehicle is now
  await expect(trip.getByTestId('trip-dropoff')).toContainText(there.code);
  await trip.getByTestId('trip-details').click();
  await expect.poll(rows(trip, 'trip-payment')).toEqual([['Authorized', total], ['Captured', total]]);

  await open(page, '#/', null);
  await page.getByTestId('location-select').selectOption({ label: `Tyler (${there.code})` });
  await expect(page.getByTestId('vehicle-card')).toHaveCount(1);
});

test('a class: options, another drop-off location and the card work there too', async ({ page }) => {
  const here = await newBranch(page, 'Waco');
  const there = await newBranch(page, 'Tyler');
  await newVehicle(page, here.id);
  const customer = await newCustomer(page);
  await open(page, `#/classes/${here.id}/MIDSIZE?pickupAt=${encodeURIComponent(iso(0))}&returnAt=${encodeURIComponent(iso(1))}`, customer);
  await page.getByTestId('option-EXTRA_DRIVER').selectOption('1');
  await page.getByTestId('dropoff-select').selectOption({ label: `Tyler (${there.code})` });
  const sum = 5000 + 1200 + 7500;
  await expect.poll(rows(page, 'quote-item')).toEqual([['Rental', money(5000)], ['Extra driver', money(1200)], ['One-way fee', money(7500)], ['Tax', money(tax(sum))]]);
  await page.getByTestId('payment-method').selectOption('TEST_DECLINED');
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('reserve-error')).toContainText(/declined/i);
  await page.getByTestId('payment-method').selectOption('TEST_APPROVED');
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('confirmation-total')).toHaveText(money(sum + tax(sum)));
});

test('a card that is declined or gets no answer says so, and the vehicle stays free', async ({ page }) => {
  const b = await newBranch(page, 'Waco');
  const v = await newVehicle(page, b.id);
  await open(page, vehiclePage(v, 0, 1), await newCustomer(page));
  await expect(page.getByTestId('payment-method')).toHaveValue('TEST_APPROVED');
  for (const [card, text] of [['TEST_DECLINED', /declined/i], ['TEST_TIMEOUT', /not answer|no answer|time/i]] as const) {
    await page.getByTestId('payment-method').selectOption(card);
    await page.getByTestId('reserve-button').click();
    await expect(page.getByTestId('reserve-error')).toContainText(text, { timeout: 12_000 });
    await expect(page.getByTestId('reserve-button')).toBeEnabled();
    expect(await isFree(page, v)).toBe(true);
  }
  await page.getByTestId('payment-method').selectOption('TEST_APPROVED');
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('confirmation-code')).toBeVisible();
  expect(await page.locator('input[autocomplete^="cc-"]').count()).toBe(0); // card D7: never a card number
});

test('a drop-off location that is not possible keeps the choice and says why', async ({ page }) => {
  const here = await newBranch(page, 'Waco');
  const there = await newBranch(page, 'Tyler');
  const v = await newVehicle(page, here.id);
  await api(page, 'mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { id } }',
    { v, p: iso(5), r: iso(6) }, await newCustomer(page));
  await open(page, vehiclePage(v, 0, 1), await newCustomer(page));
  await page.getByTestId('dropoff-select').selectOption({ label: `Tyler (${there.code})` });
  await expect(page.getByTestId('quote-total')).toHaveText(money(12500 + tax(12500)));
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('reserve-error')).toContainText(/another location|one-way/i);
  await page.getByTestId('dropoff-select').selectOption('');
  await expect(page.getByTestId('quote-total')).toHaveText(money(5000 + tax(5000)));
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('confirmation-code')).toBeVisible();
});

test('the price went up since the page was opened: nothing is booked, the new price is shown', async ({ page }) => {
  const b = await newBranch(page, 'Waco');
  const v = await newVehicle(page, b.id);
  await open(page, vehiclePage(v, 0, 1), await newCustomer(page));
  await expect(page.getByTestId('quote-total')).toHaveText(money(5000 + tax(5000)));
  const input = { make: 'Toyota', model: 'Camry', year: 2025, vehicleClass: 'MIDSIZE', seats: 5, transmission: 'AUTOMATIC', dailyRateCents: 6000, locationId: b.id };
  await api(page, 'mutation($id: ID!, $i: VehicleInput!) { updateVehicle(id: $id, input: $i) { id } }', { id: v, i: input }, await signIn(page, 'SEED_ADMIN_EMAIL'));
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('reserve-error')).toContainText(/price/i);
  await expect(page.getByTestId('quote-total')).toHaveText(money(6000 + tax(6000)));
  expect(await isFree(page, v)).toBe(true);
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('confirmation-total')).toHaveText(money(6000 + tax(6000)));
});

test('the Admin page: an airport fee in dollars, and off again', async ({ page }) => {
  const b = await newBranch(page, 'Waco');
  const v = await newVehicle(page, b.id);
  await open(page, '#/admin', await signIn(page, 'SEED_ADMIN_EMAIL'));
  const row = page.getByTestId('admin-location-row').filter({ hasText: b.code });
  await row.getByTestId('admin-location-edit').click();
  await expect(page.getByTestId('admin-location-fee')).toHaveValue('0.00');
  await page.getByTestId('admin-location-fee').fill('12.50');
  await page.getByTestId('admin-location-save').click();
  await expect(row).toContainText('$12.50');
  const fee = async () => (await api(page, 'query($v: ID!, $p: DateTime!, $r: DateTime!) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r) { totalCents } }',
    { v, p: iso(0), r: iso(1) })).quote.totalCents;
  expect(await fee()).toBe(6250 + tax(6250));
  await row.getByTestId('admin-location-edit').click();
  await expect(page.getByTestId('admin-location-fee')).toHaveValue('12.50');
  await page.getByTestId('admin-location-fee').fill('0');
  await page.getByTestId('admin-location-save').click();
  await expect(row).not.toContainText('$12.50');
  expect(await fee()).toBe(5000 + tax(5000));
});
