// P0 exit criteria for the browse page (Requirements F1.1, F1.2, F1.3).
// Black box: the page at baseURL, located only through data-testid (listed in docs/Tasks.md section 1.3).
import { expect, test, type Page } from '@playwright/test';

const cards = (page: Page) => page.getByTestId('vehicle-card');

async function ready(page: Page) {
  await page.goto('/');
  await expect(cards(page).first()).toBeVisible();
}

test('lists the whole fleet with every field a customer needs', async ({ page }) => {
  await ready(page);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Sequoia Drive/);
  expect(await cards(page).count()).toBeGreaterThanOrEqual(16);
  const first = cards(page).first();
  await expect(first.getByTestId('vehicle-name')).toHaveText(/^\d{4} \S+ \S+/); // "2024 Toyota Camry"
  await expect(first.getByTestId('vehicle-class')).toHaveText(/^(Economy|Compact|Midsize|Fullsize|SUV|Luxury|Minivan|Truck)$/);
  await expect(first.getByTestId('vehicle-seats')).toHaveText(/^\d seats$/);
  await expect(first.getByTestId('vehicle-rate')).toHaveText(/^\$\d+(\.\d{2})?\/day$/);
  await expect(first.getByTestId('vehicle-location')).not.toBeEmpty();
  await expect(page.getByTestId('result-count')).toHaveText(`${await cards(page).count()} vehicles`);
});

test('location filter shows only that location', async ({ page }) => {
  await ready(page);
  const total = await cards(page).count();
  const select = page.getByTestId('location-select');
  const options = await select.locator('option').allTextContents();
  expect(options.length).toBeGreaterThanOrEqual(5); // "All locations" + 4
  const plano = options.find((o) => /Plano/.test(o))!;
  await select.selectOption({ label: plano });
  await expect(cards(page)).not.toHaveCount(total);
  const shown = await cards(page).getByTestId('vehicle-location').allTextContents();
  expect(shown.length).toBeGreaterThan(0);
  for (const s of shown) expect(s).toContain('Plano');
});

test('class filter shows only that class, and combines with location', async ({ page }) => {
  await ready(page);
  await page.getByTestId('class-select').selectOption({ label: 'SUV' });
  await expect(cards(page).getByTestId('vehicle-class').filter({ hasNotText: 'SUV' })).toHaveCount(0);
  const suvs = await cards(page).count();
  expect(suvs).toBeGreaterThan(1);

  const dfw = (await page.getByTestId('location-select').locator('option').allTextContents()).find((o) => /DFW/.test(o))!;
  await page.getByTestId('location-select').selectOption({ label: dfw });
  await expect(cards(page).getByTestId('vehicle-location').filter({ hasNotText: 'DFW' })).toHaveCount(0);
  await expect(cards(page).getByTestId('vehicle-class').filter({ hasNotText: 'SUV' })).toHaveCount(0);
  expect(await cards(page).count()).toBeLessThan(suvs);
  expect(await cards(page).count()).toBeGreaterThan(0);
});

test('clearing the filters brings the whole fleet back', async ({ page }) => {
  await ready(page);
  const total = await cards(page).count();
  await page.getByTestId('class-select').selectOption({ label: 'Truck' });
  await expect(cards(page)).not.toHaveCount(total);
  await page.getByTestId('class-select').selectOption({ label: 'All classes' });
  await expect(cards(page)).toHaveCount(total);
});

test('an empty result says so instead of showing a blank page', async ({ page }) => {
  await ready(page);
  const plano = (await page.getByTestId('location-select').locator('option').allTextContents()).find((o) => /Plano/.test(o))!;
  await page.getByTestId('location-select').selectOption({ label: plano });
  await page.getByTestId('class-select').selectOption({ label: 'Luxury' });
  await expect(page.getByTestId('empty-state')).toBeVisible();
  await expect(cards(page)).toHaveCount(0);
  await expect(page.getByTestId('result-count')).toHaveText('0 vehicles');
});

test('a backend failure shows an error message, not an empty fleet', async ({ page }) => {
  await page.route('**/graphql', (route) => route.abort());
  await page.goto('/');
  await expect(page.getByTestId('error-state')).toBeVisible();
  await expect(page.getByTestId('empty-state')).toHaveCount(0);
});
