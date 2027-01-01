// P10 exit criteria for the pages (Requirements F8.5, F8.6; docs/proposals/P10 Plan.md, F5).
// Black box: the page at baseURL, located only through data-testid (listed in docs/Tasks.md section 12.1).
// A lists a vehicle, B rents it (set up through the API, as P9's pages do it), then: B reviews (not shown yet), A reviews,
// both appear, the vehicle shows its rating, and A's earnings page has the numbers of the ledger.
import { expect, test, type Page } from '@playwright/test';

test.use({ timezoneId: 'UTC' });

const PASSWORD = 'correct horse battery';

async function api(page: Page, query: string, variables: Record<string, unknown>, token?: string) {
  const res = await page.request.post('/graphql', { data: { query, variables }, headers: token ? { Authorization: `Bearer ${token}` } : {} });
  const body = (await res.json()) as { data?: any; errors?: any[] };
  expect(body.errors).toBeUndefined();
  return body.data;
}

async function person(page: Page, fullName: string) {
  const email = `t-${Date.now()}-${Math.floor(Math.random() * 1e9)}@example.com`;
  const d = await api(page, 'mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token } }', { e: email, p: PASSWORD });
  const token = d.register.token as string;
  await api(page, 'mutation($i: ProfileInput!) { updateProfile(input: $i) { id } }', { i: { fullName, phone: '555 0100' } }, token);
  return token;
}

async function open(page: Page, hash: string, token: string) {
  await page.goto('/');
  await page.evaluate((t) => localStorage.setItem('sequoia.token', t), token);
  await page.goto('/' + hash);
  await page.reload();
}

const z = (ms: number) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z');

test('rent, review blind, both appear, rating and earnings', async ({ page }) => {
  const a = await person(page, 'Avery Quinn');
  const b = await person(page, 'Riley Stone');
  const car = { make: `Honda${Math.floor(Math.random() * 1e6)}`, model: 'Civic', year: 2022, vehicleClass: 'COMPACT', seats: 5,
    transmission: 'AUTOMATIC', dailyRateCents: 4003, city: 'Plano', state: 'TX', address: '1200 Main St, Apt 4' };
  const id = (await api(page, 'mutation($i: HostVehicleInput!) { listMyVehicle(input: $i) { id } }', { i: car }, a)).listMyVehicle.id;
  try {
    await open(page, `#/vehicles/${id}`, b);
    await expect(page.getByTestId('vehicle-rating')).toHaveText('New');

    const soon = Math.ceil(Date.now() / 1000) * 1000 + 3 * 3_600_000;
    const n = (await api(page, 'mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode } }',
      { v: id, p: z(soon), r: z(soon + 2 * 86_400_000) }, b)).createReservation.confirmationCode as string;
    await api(page, 'mutation($n: String!) { pickUp(confirmationCode: $n, odometer: 100, fuel: 8) { status } }', { n }, a);
    await api(page, 'mutation($n: String!) { returnVehicle(confirmationCode: $n, odometer: 250, fuel: 8) { status } }', { n }, a);

    await open(page, '#/trips', b);
    const trip = page.getByTestId('trip-row').filter({ hasText: n });
    await trip.getByTestId('review-stars').selectOption('4');
    await trip.getByTestId('review-text').fill('Clean car.');
    await trip.getByTestId('review-submit').click();
    await expect(trip.getByTestId('review-waiting')).toHaveText('Your review is shown once the other side writes theirs.');
    await expect(trip.getByTestId('review-submit')).toHaveCount(0);
    await expect(trip.getByTestId('review')).toHaveCount(0);

    await open(page, '#/host', a);
    const request = page.getByTestId('host-request').filter({ hasText: n });
    await expect(request.getByTestId('guest-rating')).toHaveText('New');
    await request.getByTestId('review-stars').selectOption('5');
    await request.getByTestId('review-submit').click();
    await expect(request.getByTestId('review')).toHaveCount(2);

    await open(page, '#/trips', b);
    const shown = page.getByTestId('trip-row').filter({ hasText: n }).getByTestId('review');
    await expect(shown).toHaveCount(2);
    await expect(shown.filter({ hasText: 'Clean car.' }).getByTestId('review-author')).toHaveText('Riley');
    await expect(shown.filter({ hasText: 'Clean car.' }).getByTestId('review-stars-shown')).toHaveText('★ 4');

    await open(page, `#/vehicles/${id}`, b);
    await expect(page.getByTestId('vehicle-rating')).toHaveText('4.0 (1)');

    await open(page, '#/', a);
    await page.getByTestId('nav-earnings').click();
    const row = page.getByTestId('earning-row').filter({ hasText: n });
    await expect(row.getByTestId('earning-base')).toHaveText('$80.06'); // 2 days x $40.03, before tax (card D3)
    await expect(row.getByTestId('earning-fee')).toHaveText('$16.01'); // 20 %, rounded half up (card D2)
    await expect(row.getByTestId('earning-net')).toHaveText('$64.05');
    await expect(page.getByTestId('earning-total')).toHaveText('$64.05');
  } finally {
    await api(page, 'mutation($v: ID!) { retireMyVehicle(id: $v) { id } }', { v: id }, a);
  }
});
