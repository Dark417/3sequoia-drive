import { expect, test } from '@playwright/test';
import { signedIn } from './auth-helper';

// P7 self-check 2026-12-16, finding 2: other dates at the same price get a new authorization, and the list that was open kept the old steps.
test('the payment steps follow a change of dates at the same price', async ({ page }) => {
  const token = await signedIn(page);
  const gql = async (query: string, variables: object) =>
    (await (await page.request.post('/graphql', { data: { query, variables }, headers: { Authorization: `Bearer ${token}` } })).json()).data;
  const free = await gql('query($p: DateTime, $r: DateTime) { vehicles(pickupAt: $p, returnAt: $r) { id } }', { p: '2043-03-02T16:00:00Z', r: '2043-03-06T16:00:00Z' });
  const made = await gql('mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode } }',
    { v: free.vehicles[0].id, p: '2043-03-02T16:00:00Z', r: '2043-03-04T16:00:00Z' });
  const code = made.createReservation.confirmationCode as string;
  try {
    await page.goto('/#/trips');
    const trip = page.getByTestId('trip-row').filter({ hasText: code });
    await trip.getByTestId('trip-details').click();
    await expect(trip.getByTestId('trip-payment-name')).toHaveText(['Authorized']);
    await trip.getByTestId('change-button').click();
    const day = async (field: string, from: string, to: string) =>
      trip.getByTestId(field).fill((await trip.getByTestId(field).inputValue()).replace(from, to));
    await day('change-pickup', '2043-03-02', '2043-03-04');
    await day('change-return', '2043-03-04', '2043-03-06');
    await trip.getByTestId('change-check').click();
    await trip.getByTestId('change-confirm').click();
    await expect(trip.getByTestId('change-pickup')).toHaveCount(0);
    await expect(trip.getByTestId('trip-payment-name')).toHaveText(['Authorized', 'Authorized', 'Released']);
  } finally {
    await gql('mutation($c: String!) { cancelReservation(confirmationCode: $c) { status } }', { c: code });
  }
});
