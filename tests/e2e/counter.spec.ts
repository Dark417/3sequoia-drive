import { expect, test } from '@playwright/test';

// Review PR #12 (2026-12-15), finding 3. The gateway is played here: while user-service and fleet-service are down,
// any operation that asks for `customer` or `vehicle` fails, after booking-service has committed its part.
test('a pick-up and a return show as done while the services behind the display fields are down', async ({ page }) => {
  const row = {
    id: 'r1', confirmationCode: 'SQ-ABC234', status: 'CONFIRMED', pickupAt: '2042-07-10T14:00:00Z', returnAt: '2042-07-12T14:00:00Z',
    totalCents: 10000, odometerOut: null as number | null, lateFeeCents: null as number | null, finalTotalCents: null as number | null,
  };
  const customer = { email: 'jane@example.com', profile: { fullName: 'Jane Roe', phone: '1' } };
  const vehicle = { make: 'Kia', model: 'Soul', year: 2030, location: { code: 'DFW', name: 'DFW Airport' } };
  let displayDown = false;
  const payload = Buffer.from(JSON.stringify({ sub: '1', role: 'STAFF', exp: 4102444800 })).toString('base64url');
  await page.addInitScript((t) => window.localStorage.setItem('sequoia.token', t), `e30.${payload}.x`);
  await page.route('**/graphql', async (route) => {
    const q: string = route.request().postDataJSON().query;
    if (q.includes('pickUp(')) Object.assign(row, { status: 'ACTIVE', odometerOut: 100 });
    if (q.includes('returnVehicle(')) Object.assign(row, { status: 'COMPLETED', lateFeeCents: 500, finalTotalCents: 10500 });
    if (displayDown && /\b(customer|vehicle) \{/.test(q)) {
      await route.fulfill({ json: { data: null, errors: [{ message: 'user-service is not reachable' }] } });
    } else if (q.includes('staffReservations')) {
      await route.fulfill({ json: { data: { staffReservations: [{ ...row, customer, vehicle }] } } });
    } else if (q.includes('pickUp(') || q.includes('returnVehicle(')) {
      await route.fulfill({ json: { data: { [q.includes('pickUp(') ? 'pickUp' : 'returnVehicle']: row } } });
    } else await route.fulfill({ json: { data: { me: { id: '1', email: 'staff@example.com' } } } });
  });
  await page.goto('/#/staff');
  await page.getByTestId('staff-search-code').fill('SQ-ABC234');
  await page.getByTestId('staff-search').click();
  await expect(page.getByTestId('staff-status')).toHaveText('Confirmed');
  displayDown = true;
  for (const [button, status] of [['staff-pickup', 'Active'], ['staff-return', 'Completed']]) {
    await page.getByTestId('staff-odometer').fill('100');
    await page.getByTestId('staff-fuel').selectOption('8');
    await page.getByTestId(button).click();
    await expect(page.getByTestId('staff-status')).toHaveText(status);
    await expect(page.getByTestId('staff-error')).toHaveCount(0);
  }
  await expect(page.getByTestId('staff-final-total')).toHaveText('$105.00');
  await expect(page.getByTestId('staff-result')).toContainText('Jane Roe'); // kept from the search
  await expect(page.getByTestId('staff-result')).toContainText('2030 Kia Soul');
});

// Review PR #12 round 3, finding 3.
test('a search that fails takes the previous reservation and its buttons off the page', async ({ page }) => {
  let searchDown = false;
  const payload = Buffer.from(JSON.stringify({ sub: '1', role: 'STAFF', exp: 4102444800 })).toString('base64url');
  await page.addInitScript((t) => window.localStorage.setItem('sequoia.token', t), `e30.${payload}.x`);
  await page.route('**/graphql', async (route) => {
    const { query, variables } = route.request().postDataJSON();
    if (query.includes('markNoShows')) await route.fulfill({ json: { data: { markNoShows: 0 } } });
    else if (!query.includes('staffReservations')) await route.fulfill({ json: { data: { me: { id: '1', email: 'staff@example.com' } } } });
    else if (searchDown || variables.c !== 'SQ-AAAAAA') await route.fulfill({ json: { data: null, errors: [{ message: 'x' }] } });
    else {
      await route.fulfill({ json: { data: { staffReservations: [{
        id: 'a', confirmationCode: 'SQ-AAAAAA', status: 'CONFIRMED', pickupAt: '2042-07-10T14:00:00Z', returnAt: '2042-07-12T14:00:00Z',
        totalCents: 10000, odometerOut: null, lateFeeCents: null, finalTotalCents: null, customer: { email: 'a@example.com', profile: null },
        vehicle: { make: 'Kia', model: 'Soul', year: 2030, location: { code: 'DFW', name: 'DFW Airport' } },
      }] } } });
    }
  });
  await page.goto('/#/staff');
  await page.getByTestId('staff-search-code').fill('SQ-AAAAAA');
  await page.getByTestId('staff-search').click();
  await expect(page.getByTestId('staff-pickup')).toBeVisible();
  searchDown = true; // round 4, finding 3: the mutation is done, the refresh after it fails
  await page.getByTestId('staff-no-show').click();
  await expect(page.getByTestId('staff-error')).toBeVisible();
  await expect(page.getByTestId('staff-no-show-result')).toBeVisible();
  await expect(page.getByTestId('staff-result')).toHaveCount(0);
  searchDown = false;
  await page.getByTestId('staff-search').click();
  await expect(page.getByTestId('staff-pickup')).toBeVisible();

  await page.getByTestId('staff-search-code').fill('SQ-BBBBBB');
  await page.getByTestId('staff-search').click();
  await expect(page.getByTestId('staff-error')).toBeVisible();
  await expect(page.getByTestId('staff-result')).toHaveCount(0);
  await page.getByTestId('staff-no-show').click(); // it repeats the last search that succeeded: there is none now
  await expect(page.getByTestId('staff-no-show-result')).toBeVisible();
  await expect(page.getByTestId('staff-result')).toHaveCount(0);
});
