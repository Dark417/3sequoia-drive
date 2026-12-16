// P1 exit criteria for the booking pages (Requirements F1.4, F1.5, F2.1 to F2.3, F4.1, F4.2).
// Black box: the page at baseURL, located only through data-testid (listed in docs/Tasks.md section 3.2).
import { expect, test, type Page } from '@playwright/test';

test.use({ timezoneId: 'UTC' }); // datetime-local inputs are in the browser's zone; pin it

const cards = (page: Page) => page.getByTestId('vehicle-card');
const pad = (n: number) => String(n).padStart(2, '0');

// A random 3-day window between 2035 and 2085 at 10:00, so runs do not collide with each other.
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

const money = (cents: number) => `$${(cents / 100).toFixed(2)}`;

async function search(page: Page, w: { pickup: string; ret: string }) {
  await page.goto('/');
  await expect(cards(page).first()).toBeVisible();
  await page.getByTestId('pickup-input').fill(w.pickup);
  await page.getByTestId('return-input').fill(w.ret);
  await expect(page.getByTestId('search-dates')).toHaveText(/3 days/);
}

async function openVehicle(page: Page, name: RegExp) {
  await cards(page).filter({ has: page.getByTestId('vehicle-name').filter({ hasText: name }) }).first().click();
  await expect(page.getByTestId('detail-name')).toHaveText(name);
}

// P2 on: booking needs a signed-in customer. Every test runs as a fresh account; ui-web reads the token
// from localStorage key `sequoia.token` (docs/Tasks.md section 4.2).
let token = '';

test.beforeEach(async ({ page }) => {
  const email = `t-${Date.now()}-${Math.floor(Math.random() * 1e9)}@example.com`;
  const res = await page.request.post('/graphql', {
    data: { query: 'mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token } }', variables: { e: email, p: 'correct horse battery' } },
  });
  token = (await res.json()).data.register.token;
  await page.addInitScript((t) => window.localStorage.setItem('sequoia.token', t), token);
});

async function gql(page: Page, query: string, variables: Record<string, unknown>) {
  const res = await page.request.post('/graphql', { data: { query, variables }, headers: { Authorization: `Bearer ${token}` } });
  return (await res.json()) as { data?: any; errors?: any[] };
}

const CREATE = `mutation($v: ID!, $p: DateTime!, $r: DateTime!) {
  createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode } }`;

test('quote, reserve, see it in my trips, cancel', async ({ page }) => {
  const w = await randomWindow(page);
  await search(page, w);
  await openVehicle(page, /Chevrolet Tahoe/);

  // 3 days at $115.00: subtotal 345.00, tax 8.25% = 28.46, total 373.46
  await expect(page.getByTestId('detail-location')).toHaveText(/DFW/);
  await expect(page.getByTestId('detail-address')).toHaveText('Dallas, TX'); // F1.5: where the branch is
  await expect(page.getByTestId('detail-specs')).toHaveText(/SUV/);
  await expect(page.getByTestId('detail-specs')).toHaveText(/8 seats/);
  await expect(page.getByTestId('detail-specs')).toHaveText(/Automatic/);
  await expect(page.getByTestId('quote-days')).toHaveText('3 days');
  await expect(page.getByTestId('quote-subtotal')).toHaveText(money(34500));
  await expect(page.getByTestId('quote-tax')).toHaveText(money(2846));
  await expect(page.getByTestId('quote-total')).toHaveText(money(37346));

  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('confirmation-code')).toHaveText(/^SQ-[A-Z2-9]{6}$/);
  await expect(page.getByTestId('confirmation-status')).toHaveText('Confirmed');
  await expect(page.getByTestId('confirmation-total')).toHaveText(money(37346));
  const code = (await page.getByTestId('confirmation-code').textContent())!;

  await page.getByTestId('nav-trips').click();
  const row = page.getByTestId('trip-row').filter({ has: page.getByTestId('trip-code').filter({ hasText: code }) });
  await expect(row).toHaveCount(1);
  await expect(row.getByTestId('trip-vehicle')).toHaveText(/Chevrolet Tahoe/);
  await expect(row.getByTestId('trip-status')).toHaveText('Confirmed');
  await expect(row.getByTestId('trip-total')).toHaveText(money(37346));
  await expect(row.getByTestId('trip-location')).toHaveText('DFW Airport (DFW)'); // F4.1: vehicle and location

  await row.getByTestId('cancel-button').click();
  await expect(row.getByTestId('trip-status')).toHaveText('Cancelled');
  await expect(row.getByTestId('cancel-button')).toHaveCount(0);

  await page.reload(); // the cancel was saved, not just shown
  await expect(row.getByTestId('trip-status')).toHaveText('Cancelled');
});

test('a booked vehicle is not offered for overlapping dates, and is offered again after cancel', async ({ page }) => {
  const w = await randomWindow(page);
  await search(page, w);
  const camry = cards(page).filter({ has: page.getByTestId('vehicle-name').filter({ hasText: /Toyota Camry/ }) });
  await expect(camry).toHaveCount(1);
  const total = await cards(page).count();

  const booked = await gql(page, CREATE, { v: '2', p: w.pickupIso, r: w.returnIso }); // vehicle 2 is the Camry in the seed
  expect(booked.errors).toBeUndefined();

  await search(page, w);
  await expect(cards(page)).toHaveCount(total - 1);
  await expect(camry).toHaveCount(0);
  await expect(page.getByTestId('result-count')).toHaveText(`${total - 1} vehicles`);

  await gql(page, `mutation($c: String!) { cancelReservation(confirmationCode: $c) { status } }`, {
    c: booked.data.createReservation.confirmationCode,
  });
  await search(page, w);
  await expect(camry).toHaveCount(1);
});

test('losing the race for a vehicle says so and keeps the customer on the page', async ({ page }) => {
  const w = await randomWindow(page);
  await search(page, w);
  await openVehicle(page, /Honda Civic/);
  await expect(page.getByTestId('quote-total')).toBeVisible();

  const other = await gql(page, CREATE, { v: '12', p: w.pickupIso, r: w.returnIso }); // someone else books the Civic first
  expect(other.errors).toBeUndefined();

  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('reserve-error')).toHaveText('This vehicle was just booked for these dates.');
  await expect(page.getByTestId('confirmation-code')).toHaveCount(0);
  await expect(page.getByTestId('detail-name')).toBeVisible();
});

test('return before pickup shows a message and offers no vehicles to book', async ({ page }) => {
  const w = await randomWindow(page);
  await page.goto('/');
  await expect(cards(page).first()).toBeVisible();
  await page.getByTestId('pickup-input').fill(w.ret);
  await page.getByTestId('return-input').fill(w.pickup);
  await expect(page.getByTestId('date-error')).toHaveText('Return must be after pickup.');
  await expect(cards(page)).toHaveCount(0);
  await expect(page.getByTestId('error-state')).toHaveCount(0);
});

test('a vehicle opened without dates shows its details and asks for dates instead of a price', async ({ page }) => {
  await page.goto('/');
  await expect(cards(page).first()).toBeVisible();
  await openVehicle(page, /Ford F-150/);
  await expect(page.getByTestId('quote-hint')).toHaveText('Choose pickup and return times to see the price.');
  await expect(page.getByTestId('reserve-button')).toHaveCount(0);
  await page.getByTestId('nav-browse').click();
  await expect(cards(page).first()).toBeVisible();
});

// A damaged or hand-edited link must never blank the page (evaluator, 2026-12-10).
for (const query of [
  'pickupAt=garbage&returnAt=2043-01-03T10:00:00Z',
  'pickupAt=2043-01-01T10:00:00Z&returnAt=nope',
  'pickupAt=2043-01-01T10:00:00&returnAt=2043-01-03T10:00:00', // no offset
  'pickupAt=2043-01-03T10:00:00Z&returnAt=2043-01-01T10:00:00Z', // return before pickup
]) {
  test(`a detail link with bad dates shows a message, not a blank page: ${query}`, async ({ page }) => {
    await page.goto(`/#/vehicles/4?${query}`);
    await expect(page.getByTestId('detail-error')).toBeVisible();
    await expect(page.getByTestId('detail-error')).not.toBeEmpty();
    await expect(page.getByTestId('reserve-button')).toHaveCount(0);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Sequoia Drive/);
    await page.getByTestId('nav-browse').click();
    await expect(cards(page).first()).toBeVisible();
  });
}

test('a link to a vehicle that does not exist says so', async ({ page }) => {
  for (const id of ['999999', '99999999999999999999', 'abc']) {
    await page.goto(`/#/vehicles/${id}`);
    await expect(page.getByTestId('detail-error')).toHaveText('Vehicle not found.');
    await expect(page.getByTestId('nav-browse')).toBeVisible();
  }
});

test('the browse page of P0 still works through the gateway', async ({ page }) => {
  await page.goto('/');
  await expect(cards(page).first()).toBeVisible();
  await page.getByTestId('class-select').selectOption({ label: 'Truck' });
  await expect(cards(page)).toHaveCount(2);
  for (const c of await cards(page).getByTestId('vehicle-class').allTextContents()) expect(c).toBe('Truck');
});
