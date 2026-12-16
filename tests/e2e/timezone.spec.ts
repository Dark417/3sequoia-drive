import { expect, test } from '@playwright/test';
import { signedIn } from './auth-helper';

// Regression for playtest 261210-1812 F1/F2: times must show in the browser time zone, not UTC.
test.use({ timezoneId: 'America/Chicago' });

test('dates show as typed (browser time zone) on detail, confirmation and trips', async ({ page }) => {
  // A fixed day (the trial report's), so the test does not depend on the date it runs. 2042-06-10 to 06-13 has no
  // clock change in America/Chicago, so 3 days are 72 hours. The list shows the lowest free id, so freeing vehicle 1
  // makes it the card clicked. Only bookings on vehicle 1 that overlap this window are cancelled (a crashed earlier
  // run may have left one); the booking this test makes is cancelled at the end.
  const token = await signedIn(page);
  const gql = async (query: string, variables?: object) =>
    (await (await page.request.post('/graphql', { data: { query, variables }, headers: { Authorization: `Bearer ${token}` } })).json()).data;
  const cancel = (c: string) =>
    gql('mutation($c: String!) { cancelReservation(confirmationCode: $c) { status } }', { c });
  const winStart = '2042-06-10T14:00:00Z';
  const winEnd = '2042-06-13T14:00:00Z';
  const old = (await gql('{ reservations { confirmationCode status pickupAt returnAt vehicle { id } } }')).reservations as {
    confirmationCode: string;
    status: string;
    pickupAt: string;
    returnAt: string;
    vehicle: { id: string };
  }[];
  for (const r of old.filter((r) => r.status === 'CONFIRMED' && r.vehicle.id === '1' && r.pickupAt < winEnd && r.returnAt > winStart)) {
    await cancel(r.confirmationCode);
  }
  const day = new Date(Date.UTC(2042, 5, 10));
  const later = new Date(Date.UTC(2042, 5, 13));
  const local = (d: Date) => `${d.toISOString().slice(0, 10)}T09:00`;

  await page.goto('/');
  await page.getByTestId('pickup-input').fill(local(day));
  await page.getByTestId('return-input').fill(local(later));
  await expect(page.getByTestId('search-dates')).toHaveText('3 days');
  await page.getByTestId('vehicle-card').first().click();

  const notUtc = (text: string) => {
    expect(text).toContain('9:00 AM');
    expect(text).not.toMatch(/UTC|Z/);
  };

  await expect(page.getByTestId('detail-dates')).toContainText('9:00 AM');
  notUtc((await page.getByTestId('detail-dates').textContent()) ?? '');

  await page.getByTestId('reserve-button').click();
  const code = (await page.getByTestId('confirmation-code').textContent()) ?? '';
  try {
    expect(code).not.toBe('');
    notUtc((await page.getByTestId('confirmation-dates').textContent()) ?? '');

    await page.getByTestId('nav-trips').click();
    const row = page.getByTestId('trip-row').filter({ hasText: code });
    await expect(row).toHaveCount(1);
    notUtc((await row.getByTestId('trip-dates').textContent()) ?? '');
  } finally {
    if (code) await cancel(code);
  }
});

// Review PR #13, finding 4: on 2040-11-04 the clock in Chicago shows 01:30 twice; the trip starts at the second one, and 15 s later.
test('a time the customer did not edit stays the same instant', async ({ page }) => {
  const token = await signedIn(page);
  const gql = async (query: string, variables: object) =>
    (await (await page.request.post('/graphql', { data: { query, variables }, headers: { Authorization: `Bearer ${token}` } })).json()).data;
  const pickupAt = '2040-11-04T07:30:15Z';
  const free = await gql('query($p: DateTime, $r: DateTime) { vehicles(pickupAt: $p, returnAt: $r) { id } }', { p: pickupAt, r: '2040-11-07T18:00:00Z' });
  const made = await gql('mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode } }',
    { v: free.vehicles[0].id, p: pickupAt, r: '2040-11-06T18:00:00Z' });
  const code = made.createReservation.confirmationCode as string;
  try {
    await page.goto('/#/trips');
    const trip = page.getByTestId('trip-row').filter({ hasText: code });
    await trip.getByTestId('change-button').click();
    await expect(trip.getByTestId('change-pickup')).toHaveValue('2040-11-04T01:30');
    await trip.getByTestId('change-return').fill('2040-11-07T12:00');
    const asked = page.waitForRequest((q) => (q.postData() ?? '').includes('quoteChange'));
    await trip.getByTestId('change-check').click();
    expect((await asked).postDataJSON().variables).toMatchObject({ p: pickupAt, r: '2040-11-07T18:00:00Z' });
    await trip.getByTestId('change-confirm').click();
    await expect(trip.getByTestId('change-pickup')).toHaveCount(0);
    const now = await gql('query($c: String!) { reservation(confirmationCode: $c) { pickupAt returnAt } }', { c: code });
    expect(now.reservation).toEqual({ pickupAt, returnAt: '2040-11-07T18:00:00Z' });
  } finally {
    await gql('mutation($c: String!) { cancelReservation(confirmationCode: $c) { status } }', { c: code });
  }
});
