import { expect, test } from '@playwright/test';

test('home page shows at least one vehicle card', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByTestId('vehicle-card').first()).toBeVisible();
});
