// P6 exit criteria for the pages (Requirements F1.6, F1.7, F4.3, F6.1 to F6.4).
// Black box: the page at baseURL, located only through data-testid (listed in docs/Tasks.md section 8.3).
// The STAFF and ADMIN accounts are SEED_STAFF_EMAIL and SEED_ADMIN_EMAIL (`verify.py phase P6` creates them).
import { expect, test, type Page } from '@playwright/test';

test.use({ timezoneId: 'UTC' }); // datetime-local inputs are in the browser's zone; pin it

const PASSWORD = 'correct horse battery';
const money = (cents: number) => `$${(cents / 100).toFixed(2)}`;
const total = (rate: number, days: number) => rate * days + Math.floor((rate * days * 825 + 5000) / 10000);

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
  expect(email, `${variable} is not set: run \`python scripts/verify.py phase P6\``).toBeTruthy();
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

async function newBranch(page: Page, admin: string) {
  const code = newCode();
  const d = await api(page, 'mutation($i: LocationInput!) { addLocation(input: $i) { id } }',
    { i: { code, name: 'Waco', city: 'Waco', state: 'TX', openingHours: 'Mon-Fri 08:00-18:00' } }, admin);
  return { id: d.addLocation.id as string, code };
}

async function newVehicle(page: Page, admin: string, locationId: string, change: Record<string, unknown> = {}) {
  const input = { make: 'Toyota', model: 'Camry', year: 2025, vehicleClass: 'MIDSIZE', seats: 5, transmission: 'AUTOMATIC', dailyRateCents: 5000, locationId, ...change };
  const d = await api(page, 'mutation($i: VehicleInput!) { addVehicle(input: $i) { id } }', { i: input }, admin);
  return d.addVehicle.id as string;
}

const cards = (page: Page) => page.getByTestId('vehicle-card');
const names = (page: Page) => cards(page).getByTestId('vehicle-name').allTextContents();
const atBranch = (page: Page, code: string) => page.getByTestId('location-select').selectOption({ label: `Waco (${code})` });

async function book(page: Page, token: string, vehicle: string, first: number, last: number) {
  const d = await api(page, 'mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode totalCents } }',
    { v: vehicle, p: iso(first), r: iso(last) }, token);
  return d.createReservation as { confirmationCode: string; totalCents: number };
}

async function bookClass(page: Page, token: string, locationId: string, first: number, last: number) {
  const d = await api(page, 'mutation($l: ID!, $p: DateTime!, $r: DateTime!) { createClassReservation(locationId: $l, vehicleClass: MIDSIZE, pickupAt: $p, returnAt: $r) { confirmationCode totalCents } }',
    { l: locationId, p: iso(first), r: iso(last) }, token);
  return d.createClassReservation as { confirmationCode: string; totalCents: number };
}

async function findAtCounter(page: Page, code: string) {
  await page.getByTestId('staff-search-code').fill(code);
  await page.getByTestId('staff-search').click();
  await expect(page.getByTestId('staff-result')).toHaveCount(1);
  return page.getByTestId('staff-result');
}

// --- F1.6 ---

test('search: sort, seats and transmission, kept in the URL over a reload', async ({ page }) => {
  const admin = await signIn(page, 'SEED_ADMIN_EMAIL');
  const b = await newBranch(page, admin);
  await newVehicle(page, admin, b.id, { model: 'Middle', dailyRateCents: 5000 });
  await newVehicle(page, admin, b.id, { model: 'Cheap', dailyRateCents: 3000, seats: 4, transmission: 'MANUAL' });
  await newVehicle(page, admin, b.id, { model: 'Dear', dailyRateCents: 9000, seats: 7 });
  await open(page, '#/', null);
  await atBranch(page, b.code);
  await expect(cards(page)).toHaveCount(3);
  await page.getByTestId('sort-select').selectOption('PRICE_ASC');
  await expect.poll(() => names(page)).toEqual(['2025 Toyota Cheap', '2025 Toyota Middle', '2025 Toyota Dear']);
  await page.getByTestId('sort-select').selectOption('PRICE_DESC');
  await expect.poll(() => names(page)).toEqual(['2025 Toyota Dear', '2025 Toyota Middle', '2025 Toyota Cheap']);
  await page.getByTestId('seats-select').selectOption('5');
  await expect.poll(() => names(page)).toEqual(['2025 Toyota Dear', '2025 Toyota Middle']);
  await page.getByTestId('pickup-input').fill(local(0));
  await page.getByTestId('return-input').fill(local(2));
  await expect(page.getByTestId('search-dates')).toHaveText('2 days');

  await page.reload();
  await expect.poll(() => names(page)).toEqual(['2025 Toyota Dear', '2025 Toyota Middle']);
  await expect(page.getByTestId('sort-select')).toHaveValue('PRICE_DESC');
  await expect(page.getByTestId('seats-select')).toHaveValue('5');
  await expect(page.getByTestId('location-select')).toHaveValue(b.id);
  await expect(page.getByTestId('pickup-input')).toHaveValue(local(0));
  await expect(page.getByTestId('search-dates')).toHaveText('2 days');

  await page.getByTestId('seats-select').selectOption('');
  await page.getByTestId('transmission-select').selectOption({ label: 'Manual' });
  await expect.poll(() => names(page)).toEqual(['2025 Toyota Cheap']);
});

test('the vehicle page shows the opening hours when they are known', async ({ page }) => {
  const admin = await signIn(page, 'SEED_ADMIN_EMAIL');
  const b = await newBranch(page, admin);
  const v = await newVehicle(page, admin, b.id);
  await open(page, `#/vehicles/${v}`, null);
  await expect(page.getByTestId('detail-hours')).toContainText('Mon-Fri 08:00-18:00');
  await open(page, '#/vehicles/1', null);
  await expect(page.getByTestId('detail-name')).toBeVisible();
  await expect(page.getByTestId('detail-hours')).toHaveCount(0);
});

// --- F1.7 ---

test('book a class: "or similar" until Staff hand over another vehicle', async ({ page }) => {
  const admin = await signIn(page, 'SEED_ADMIN_EMAIL');
  const b = await newBranch(page, admin);
  await newVehicle(page, admin, b.id);
  const other = await newVehicle(page, admin, b.id, { make: 'Honda', model: 'Accord' });
  const customer = await newCustomer(page);
  await open(page, '#/', customer);
  await expect(cards(page).first()).toBeVisible();
  await expect(page.getByTestId('class-offer')).toHaveCount(0); // needs a location and dates
  await atBranch(page, b.code);
  await page.getByTestId('pickup-input').fill(local(0));
  await page.getByTestId('return-input').fill(local(3));
  const offer = page.getByTestId('class-offer');
  await expect(offer).toHaveCount(1);
  await expect(offer.getByTestId('class-offer-name')).toHaveText('Midsize');
  await expect(offer.getByTestId('class-offer-example')).toHaveText('Toyota Camry or similar');
  await expect(offer.getByTestId('class-offer-rate')).toHaveText('$50/day');
  await offer.click();

  await expect(page.getByTestId('class-name')).toHaveText('Midsize');
  await expect(page.getByTestId('class-example')).toHaveText('Toyota Camry or similar');
  await expect(page.getByTestId('detail-location')).toContainText(b.code);
  await expect(page.getByTestId('quote-days')).toHaveText('3 days');
  await expect(page.getByTestId('quote-total')).toHaveText(money(total(5000, 3)));
  await page.getByTestId('reserve-button').click();
  const code = (await page.getByTestId('confirmation-code').textContent())!;
  await expect(page.getByTestId('confirmation-total')).toHaveText(money(total(5000, 3)));

  await open(page, '#/trips', customer);
  await expect(page.getByTestId('trip-vehicle')).toHaveText('Midsize or similar');

  await open(page, '#/staff', await signIn(page, 'SEED_STAFF_EMAIL'));
  const row = await findAtCounter(page, code);
  await row.getByTestId('staff-swap').selectOption(other);
  await row.getByTestId('staff-odometer').fill('100');
  await row.getByTestId('staff-fuel').selectOption('8');
  await row.getByTestId('staff-pickup').click();
  await expect(row.getByTestId('staff-status')).toHaveText('Active');
  await expect(row.getByTestId('staff-vehicle')).toHaveText('2025 Honda Accord');
  await expect(row.getByTestId('staff-swap')).toHaveCount(0);

  await open(page, '#/trips', customer);
  await expect(page.getByTestId('trip-vehicle')).toHaveText('2025 Honda Accord');
});

test('a class that sold out meanwhile says so', async ({ page }) => {
  const admin = await signIn(page, 'SEED_ADMIN_EMAIL');
  const b = await newBranch(page, admin);
  await newVehicle(page, admin, b.id);
  const customer = await newCustomer(page);
  await open(page, `#/classes/${b.id}/MIDSIZE?pickupAt=${encodeURIComponent(iso(0))}&returnAt=${encodeURIComponent(iso(2))}`, customer);
  await expect(page.getByTestId('quote-total')).toBeVisible();
  await bookClass(page, await newCustomer(page), b.id, 1, 3);
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('reserve-error')).toBeVisible();
  await page.reload();
  await expect(page.getByTestId('detail-error')).toBeVisible();
  await expect(page.getByTestId('reserve-button')).toHaveCount(0);
});

test('a vehicle the customer chose cannot be swapped at the counter', async ({ page }) => {
  const admin = await signIn(page, 'SEED_ADMIN_EMAIL');
  const b = await newBranch(page, admin);
  const v = await newVehicle(page, admin, b.id);
  await newVehicle(page, admin, b.id, { make: 'Honda' });
  const r = await book(page, await newCustomer(page), v, 0, 1);
  await open(page, '#/staff', await signIn(page, 'SEED_STAFF_EMAIL'));
  const row = await findAtCounter(page, r.confirmationCode);
  await expect(row.getByTestId('staff-pickup')).toBeVisible();
  await expect(row.getByTestId('staff-swap')).toHaveCount(0);
});

// --- F4.3 ---

test('change the dates in My trips: see both prices, confirm; taken dates change nothing', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  const admin = await signIn(page, 'SEED_ADMIN_EMAIL');
  const b = await newBranch(page, admin);
  const v = await newVehicle(page, admin, b.id);
  const customer = await newCustomer(page);
  const r = await book(page, customer, v, 0, 2);
  await book(page, await newCustomer(page), v, 6, 8);
  await open(page, '#/trips', customer);
  const trip = page.getByTestId('trip-row');
  const dates = (await trip.getByTestId('trip-dates').textContent())!;

  await trip.getByTestId('change-button').click();
  await trip.getByTestId('change-pickup').fill(local(5));
  await trip.getByTestId('change-return').fill(local(7));
  await trip.getByTestId('change-check').click();
  await trip.getByTestId('change-confirm').click();
  await expect(trip.getByTestId('change-error')).toBeVisible();
  await expect(trip.getByTestId('trip-dates')).toHaveText(dates);
  await expect(trip.getByTestId('trip-total')).toHaveText(money(r.totalCents));

  await trip.getByTestId('change-pickup').fill(local(1));
  await trip.getByTestId('change-return').fill(local(4));
  await expect(trip.getByTestId('change-confirm')).toHaveCount(0); // other dates need a new price first
  await trip.getByTestId('change-check').click();
  await expect(trip.getByTestId('change-old-total')).toHaveText(money(total(5000, 2)));
  await expect(trip.getByTestId('change-new-total')).toHaveText(money(total(5000, 3)));
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await trip.getByTestId('change-confirm').click();
  await expect(trip.getByTestId('trip-total')).toHaveText(money(total(5000, 3)));
  await expect(trip.getByTestId('trip-dates')).toContainText('Mar 5, 2040');
  await expect(trip.getByTestId('trip-dates')).toContainText('Mar 8, 2040');
  await expect(trip.getByTestId('change-confirm')).toHaveCount(0);
  await page.reload();
  await expect(trip.getByTestId('trip-total')).toHaveText(money(total(5000, 3)));
  await expect(trip.getByTestId('trip-code')).toHaveText(r.confirmationCode);
});

test('My trips shows the final total after the return, and no change button then', async ({ page }) => {
  const admin = await signIn(page, 'SEED_ADMIN_EMAIL');
  const b = await newBranch(page, admin);
  const customer = await newCustomer(page);
  const r = await book(page, customer, await newVehicle(page, admin, b.id), 0, 2);
  await open(page, '#/trips', customer);
  await expect(page.getByTestId('trip-total')).toBeVisible();
  await expect(page.getByTestId('trip-final-total')).toHaveCount(0);
  const staff = await signIn(page, 'SEED_STAFF_EMAIL');
  await api(page, 'mutation($c: String!) { pickUp(confirmationCode: $c, odometer: 1, fuel: 8) { id } }', { c: r.confirmationCode }, staff);
  await api(page, 'mutation($c: String!) { returnVehicle(confirmationCode: $c, odometer: 2, fuel: 8) { id } }', { c: r.confirmationCode }, staff);
  await page.reload();
  await expect(page.getByTestId('trip-late-fee')).toHaveText('$0.00');
  await expect(page.getByTestId('trip-final-total')).toHaveText(money(r.totalCents));
  await expect(page.getByTestId('change-button')).toHaveCount(0);
});

// --- F6.1 to F6.4 ---

test('the Admin page: add a location and a vehicle, set a rate, the customer books, retire, gone', async ({ page }) => {
  const admin = await signIn(page, 'SEED_ADMIN_EMAIL');
  const code = newCode();
  await open(page, '#/', admin);
  await page.getByTestId('nav-admin').click();
  await page.getByTestId('admin-location-code').fill(code);
  await page.getByTestId('admin-location-name').fill('Waco');
  await page.getByTestId('admin-location-city').fill('Waco');
  await page.getByTestId('admin-location-state').fill('TX');
  await page.getByTestId('admin-location-hours').fill('Daily 07:00-22:00');
  await page.getByTestId('admin-location-save').click();
  const location = page.getByTestId('admin-location-row').filter({ hasText: code });
  await expect(location).toContainText('Daily 07:00-22:00');

  const model = `M${code}`;
  await page.getByTestId('admin-vehicle-make').fill('Toyota');
  await page.getByTestId('admin-vehicle-model').fill(model);
  await page.getByTestId('admin-vehicle-year').fill('2025');
  await page.getByTestId('admin-vehicle-class').selectOption('SUV');
  await page.getByTestId('admin-vehicle-seats').fill('5');
  await page.getByTestId('admin-vehicle-transmission').selectOption('AUTOMATIC');
  await page.getByTestId('admin-vehicle-rate').fill('62.50');
  await page.getByTestId('admin-vehicle-location').selectOption({ label: `Waco (${code})` });
  await page.getByTestId('admin-vehicle-save').click();
  const vehicle = page.getByTestId('admin-vehicle-row').filter({ hasText: model });
  await expect(vehicle.getByTestId('admin-vehicle-state')).toHaveText('In use');
  await expect(vehicle).toContainText('$62.50/day');

  await page.getByTestId('admin-rate-location').selectOption({ label: `Waco (${code})` });
  await page.getByTestId('admin-rate-class').selectOption('SUV');
  await page.getByTestId('admin-rate-amount').fill('70');
  await page.getByTestId('admin-rate-save').click();
  await expect(page.getByTestId('admin-rate-row').filter({ hasText: code })).toContainText('$70/day');

  const customer = await newCustomer(page);
  await open(page, '#/', customer);
  await atBranch(page, code);
  await expect(cards(page)).toHaveCount(1);
  await expect(cards(page).getByTestId('vehicle-rate')).toHaveText('$70/day');
  await page.getByTestId('pickup-input').fill(local(0));
  await page.getByTestId('return-input').fill(local(1));
  await expect(page.getByTestId('search-dates')).toHaveText('1 day');
  await cards(page).first().click();
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('confirmation-total')).toHaveText(money(total(7000, 1)));

  await open(page, '#/admin', admin);
  await vehicle.getByTestId('admin-vehicle-retire').click();
  await expect(vehicle.getByTestId('admin-vehicle-state')).toHaveText('Retired');
  await open(page, '#/', null);
  await atBranch(page, code);
  await expect(page.getByTestId('empty-state')).toBeVisible();
  await open(page, '#/trips', customer);
  await expect(page.getByTestId('trip-vehicle')).toContainText(model);

  await open(page, '#/admin', admin);
  await vehicle.getByTestId('admin-vehicle-restore').click();
  await expect(vehicle.getByTestId('admin-vehicle-state')).toHaveText('In use');
  await page.getByTestId('admin-rate-row').filter({ hasText: code }).getByTestId('admin-rate-clear').click();
  await expect(page.getByTestId('admin-rate-row').filter({ hasText: code })).toHaveCount(0);
});

test('the Admin page: edit a vehicle and a location, see why a change was refused', async ({ page }) => {
  const admin = await signIn(page, 'SEED_ADMIN_EMAIL');
  const b = await newBranch(page, admin);
  const model = `M${b.code}`;
  const v = await newVehicle(page, admin, b.id, { model });
  await book(page, await newCustomer(page), v, 0, 2);
  await open(page, '#/admin', admin);
  const vehicle = page.getByTestId('admin-vehicle-row').filter({ hasText: model });
  await vehicle.getByTestId('admin-vehicle-edit').click();
  await expect(page.getByTestId('admin-vehicle-model')).toHaveValue(model);
  await expect(page.getByTestId('admin-vehicle-rate')).toHaveValue('50.00');
  await page.getByTestId('admin-vehicle-class').selectOption('SUV');
  await page.getByTestId('admin-vehicle-save').click();
  await expect(page.getByTestId('admin-error')).toContainText(/reserv|book/i);
  await page.getByTestId('admin-vehicle-class').selectOption('MIDSIZE');
  await page.getByTestId('admin-vehicle-rate').fill('55');
  await page.getByTestId('admin-vehicle-save').click();
  await expect(vehicle).toContainText('$55/day');
  await expect(page.getByTestId('admin-error')).toHaveCount(0);

  const location = page.getByTestId('admin-location-row').filter({ hasText: b.code });
  await location.getByTestId('admin-location-edit').click();
  await expect(page.getByTestId('admin-location-code')).toHaveValue(b.code);
  await page.getByTestId('admin-location-hours').fill('Closed on Sundays');
  await page.getByTestId('admin-location-save').click();
  await expect(location).toContainText('Closed on Sundays');
});

test('the Admin page: maintenance names the reservations in its way; ending it frees the vehicle', async ({ page }) => {
  const admin = await signIn(page, 'SEED_ADMIN_EMAIL');
  const b = await newBranch(page, admin);
  const model = `M${b.code}`;
  const v = await newVehicle(page, admin, b.id, { model });
  const r = await book(page, await newCustomer(page), v, 0, 2);
  await open(page, '#/admin', admin);
  await page.getByTestId('admin-maintenance-vehicle').selectOption(v);
  await page.getByTestId('admin-maintenance-start').fill(local(1));
  await page.getByTestId('admin-maintenance-end').fill(local(4));
  await page.getByTestId('admin-maintenance-save').click();
  await expect(page.getByTestId('admin-error')).toContainText(r.confirmationCode);
  await page.getByTestId('admin-maintenance-start').fill(local(2));
  await page.getByTestId('admin-maintenance-save').click();
  const row = page.getByTestId('admin-maintenance-row').filter({ hasText: model });
  await expect(row).toHaveCount(1);
  await expect(page.getByTestId('admin-error')).toHaveCount(0);
  await row.getByTestId('admin-maintenance-end-now').click();
  await expect(row).toHaveCount(0);
});

test('the Admin page fits a phone', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await open(page, '#/admin', await signIn(page, 'SEED_ADMIN_EMAIL'));
  await expect(page.getByTestId('admin-vehicle-row').first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
});

test('everyone else sees only "no access", and no Admin request is sent', async ({ page }) => {
  const asked: string[] = [];
  page.on('request', (q) => {
    if (/adminVehicles|classRates|maintenance/i.test(q.postData() ?? '')) asked.push(q.postData()!);
  });
  for (const token of [await signIn(page, 'SEED_STAFF_EMAIL'), await newCustomer(page), null]) {
    await open(page, '#/admin', token);
    await expect(page.getByTestId('admin-forbidden')).toBeVisible();
    await expect(page.getByTestId('admin-vehicle-save')).toHaveCount(0);
    await expect(page.getByTestId('nav-admin')).toHaveCount(0);
  }
  expect(asked).toEqual([]);
});
