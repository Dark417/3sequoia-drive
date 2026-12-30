import { expect, test } from '@playwright/test';

// Review PR #13 round 2, finding 5: the class offers ignored the filters, so a customer who wants 8 seats could book a class without them.
test('only classes that fit the filters are offered', async ({ page }) => {
  await page.goto('/#/?location=1&pickupAt=2044-03-02T16:00:00Z&returnAt=2044-03-04T16:00:00Z');
  const names = page.getByTestId('class-offer-name');
  await expect(names.filter({ hasText: 'SUV' })).toHaveCount(1);
  expect(await names.count()).toBeGreaterThan(1);

  await page.getByTestId('class-select').selectOption('SUV');
  await expect(names).toHaveText(['SUV']);

  // Only a class is booked, not its seats or its gearbox: Staff may hand over any vehicle of the class.
  for (const [filter, value] of [['seats-select', '5'], ['transmission-select', 'AUTOMATIC']]) {
    await page.getByTestId(filter).selectOption(value);
    await expect(names).toHaveCount(0);
    await page.getByTestId(filter).selectOption('');
    await expect(names).toHaveText(['SUV']);
  }
});
