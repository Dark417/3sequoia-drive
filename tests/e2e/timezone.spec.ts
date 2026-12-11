import { expect, test } from '@playwright/test';

// Regression for playtest 261210-1812 F1/F2: times must show in the browser time zone, not UTC.
test.use({ timezoneId: 'America/Chicago' });

test('dates show as typed (browser time zone) on detail, confirmation and trips', async ({ page }) => {
  // A fixed day (the trial report's), so the test does not depend on the date it runs. 2042-06-10 to 06-13 has no
  // clock change in America/Chicago, so 3 days are 72 hours. Earlier runs leave bookings behind: cancel the ones in
  // this window first, so reruns do not collide.
  const gql = async (query: string, variables?: object) =>
    (await (await page.request.post('/graphql', { data: { query, variables } })).json()).data;
  const old = (await gql('{ reservations { confirmationCode status pickupAt } }')).reservations as {
    confirmationCode: string;
    status: string;
    pickupAt: string;
  }[];
  for (const r of old.filter((r) => r.status === 'CONFIRMED' && r.pickupAt.startsWith('2042-06-1'))) {
    await gql('mutation($c: String!) { cancelReservation(confirmationCode: $c) { status } }', { c: r.confirmationCode });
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
  expect(code).not.toBe('');
  notUtc((await page.getByTestId('confirmation-dates').textContent()) ?? '');

  await page.getByTestId('nav-trips').click();
  const row = page.getByTestId('trip-row').filter({ hasText: code });
  await expect(row).toHaveCount(1);
  notUtc((await row.getByTestId('trip-dates').textContent()) ?? '');
});
