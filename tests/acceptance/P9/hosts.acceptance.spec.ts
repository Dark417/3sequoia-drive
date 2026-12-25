// P9 exit criteria for the pages (Requirements F8.1 to F8.4; docs/proposals/P9 Plan.md, F6).
// Black box: the page at baseURL, located only through data-testid (listed in docs/Tasks.md section 11.1).
// Two accounts: A lists a vehicle, B finds it and asks for it, A accepts, hands it over and takes it back.
import { expect, test, type Page } from '@playwright/test';

test.use({ timezoneId: 'UTC' }); // datetime-local inputs are in the browser's zone; pin it

const PASSWORD = 'correct horse battery';
const START = Date.UTC(2042, 6, 7, 10); // a vehicle of its own, so no other test is in the way
const iso = (day: number) => new Date(START + day * 86_400_000).toISOString().replace('.000Z', 'Z');
const local = (day: number) => iso(day).slice(0, 16);
const ADDRESS = '1200 Main St, Apt 4';

async function api(page: Page, query: string, variables: Record<string, unknown>, token?: string) {
  const res = await page.request.post('/graphql', { data: { query, variables }, headers: token ? { Authorization: `Bearer ${token}` } : {} });
  const body = (await res.json()) as { data?: any; errors?: any[] };
  expect(body.errors).toBeUndefined();
  return body.data;
}

async function person(page: Page, fullName: string | null) {
  const email = `t-${Date.now()}-${Math.floor(Math.random() * 1e9)}@example.com`;
  const d = await api(page, 'mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token } }', { e: email, p: PASSWORD });
  const token = d.register.token as string;
  if (fullName) {
    await api(page, 'mutation($i: ProfileInput!) { updateProfile(input: $i) { id } }', { i: { fullName, phone: '555 0100' } }, token);
  }
  return token;
}

async function open(page: Page, hash: string, token: string | null) {
  await page.goto('/');
  await page.evaluate((t) => (t ? localStorage.setItem('sequoia.token', t) : localStorage.removeItem('sequoia.token')), token);
  await page.goto('/' + hash);
  await page.reload();
}

async function fillCar(page: Page, make: string, instantBook: boolean) {
  await page.getByTestId('host-make').fill(make);
  await page.getByTestId('host-model').fill('Civic');
  await page.getByTestId('host-year').fill('2022');
  await page.getByTestId('host-class').selectOption('COMPACT');
  await page.getByTestId('host-seats').fill('5');
  await page.getByTestId('host-transmission').selectOption('AUTOMATIC');
  await page.getByTestId('host-rate').fill('40.00'); // dollars a day
  await page.getByTestId('host-city').fill('Plano');
  await page.getByTestId('host-state').fill('TX');
  await page.getByTestId('host-address').fill(ADDRESS);
  await page.getByTestId('host-instant').setChecked(instantBook);
}

test('list, find, ask, accept, hand over, take back', async ({ page }) => {
  const make = `Honda${Math.floor(Math.random() * 1e6)}`;
  const a = await person(page, 'Avery Quinn');
  const b = await person(page, 'Riley Stone');

  await open(page, '#/host', a);
  await fillCar(page, make, false);
  await page.getByTestId('host-submit').click();
  const mine = page.getByTestId('host-vehicle').filter({ hasText: make });
  await expect(mine.getByTestId('host-vehicle-name')).toHaveText(`2022 ${make} Civic`);

  await open(page, '#/', b);
  await page.getByTestId('pickup-input').fill(local(0));
  await page.getByTestId('return-input').fill(local(2));
  await page.getByTestId('owner-filter').selectOption('HOST');
  const card = page.getByTestId('vehicle-card').filter({ hasText: make });
  await expect(card.getByTestId('vehicle-owner')).toHaveText('Hosted by Avery');
  await expect(page.getByTestId('vehicle-owner').filter({ hasText: 'Sequoia Drive' })).toHaveCount(0);
  await page.getByTestId('owner-filter').selectOption('');
  await expect(page.getByTestId('vehicle-owner').filter({ hasText: 'Sequoia Drive' }).first()).toBeVisible();
  await card.click();
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('confirmation-status')).toHaveText('Waiting for the host');
  await expect(page.getByTestId('confirmation-expires')).toHaveText(/\d/);
  const code = (await page.getByTestId('confirmation-code').textContent())!;

  await open(page, '#/host', a);
  const request = page.getByTestId('host-request').filter({ hasText: code });
  await expect(request.getByTestId('host-request-status')).toHaveText('Pending');
  await expect(request.getByTestId('host-request-guest')).toHaveText('Riley');
  await request.getByTestId('host-accept').click();
  await expect(request.getByTestId('host-request-status')).toHaveText('Confirmed');

  await open(page, '#/trips', b);
  const trip = page.getByTestId('trip-row').filter({ hasText: code });
  await expect(trip.getByTestId('trip-status')).toHaveText('Confirmed');
  await expect(trip.getByTestId('trip-address')).toHaveText(ADDRESS);

  await open(page, '#/host', a);
  await request.getByTestId('host-odometer').fill('100');
  await request.getByTestId('host-fuel').selectOption('8');
  await request.getByTestId('host-pickup').click();
  await expect(request.getByTestId('host-request-status')).toHaveText('Active');
  await request.getByTestId('host-odometer').fill('250');
  await request.getByTestId('host-fuel').selectOption('7');
  await request.getByTestId('host-return').click();
  await expect(request.getByTestId('host-request-status')).toHaveText('Completed');

  await mine.getByTestId('host-vehicle-retire').click();
  await expect(mine.getByTestId('host-vehicle-retired')).toBeVisible();
});

test('a declined request shows as declined to the guest', async ({ page }) => {
  const make = `Mazda${Math.floor(Math.random() * 1e6)}`;
  const a = await person(page, 'Avery Quinn');
  const b = await person(page, 'Riley Stone');
  await open(page, '#/host', a);
  await fillCar(page, make, false);
  await page.getByTestId('host-submit').click();
  const mine = page.getByTestId('host-vehicle').filter({ hasText: make });
  await expect(mine).toBeVisible();

  const vehicles = await api(page, '{ myVehicles { id make } }', {}, a);
  const id = vehicles.myVehicles.find((v: { make: string }) => v.make === make).id;
  await open(page, `#/vehicles/${id}?pickupAt=${encodeURIComponent(iso(4))}&returnAt=${encodeURIComponent(iso(5))}`, b);
  await page.getByTestId('reserve-button').click();
  const code = (await page.getByTestId('confirmation-code').textContent())!;

  await open(page, '#/host', a);
  await page.getByTestId('host-request').filter({ hasText: code }).getByTestId('host-decline').click();
  await expect(page.getByTestId('host-request').filter({ hasText: code }).getByTestId('host-request-status')).toHaveText('Declined');
  await open(page, '#/trips', b);
  const trip = page.getByTestId('trip-row').filter({ hasText: code });
  await expect(trip.getByTestId('trip-status')).toHaveText('Declined');
  await expect(trip.getByTestId('trip-address')).toHaveCount(0);
  await open(page, '#/host', a);
  await mine.getByTestId('host-vehicle-retire').click();
});

test('without a profile the form says what is missing', async ({ page }) => {
  await open(page, '#/host', await person(page, null));
  await fillCar(page, 'Kia', true);
  await page.getByTestId('host-submit').click();
  await expect(page.getByTestId('host-error')).toHaveText('Add your name and phone number in your account first.');
  await expect(page.getByTestId('host-vehicle')).toHaveCount(0);
});

test('the Host link is there only when signed in', async ({ page }) => {
  await open(page, '#/', null);
  await expect(page.getByTestId('nav-host')).toHaveCount(0);
  await open(page, '#/', await person(page, 'Avery Quinn'));
  await expect(page.getByTestId('nav-host')).toHaveText('Host');
});
