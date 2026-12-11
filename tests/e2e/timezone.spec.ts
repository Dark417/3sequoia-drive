import { expect, test } from '@playwright/test';

// Regression for playtest 261210-1812 F1/F2: times must show in the browser time zone, not UTC.
test.use({ timezoneId: 'America/Chicago' });

test('dates show as typed (browser time zone) on detail, confirmation and trips', async ({ page }) => {
  // A random far-future day, so reruns against a used database do not collide.
  const day = new Date(Date.UTC(2040 + Math.floor(Math.random() * 20), Math.floor(Math.random() * 12), 1 + Math.floor(Math.random() * 25)));
  const later = new Date(day.getTime() + 3 * 86_400_000);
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
