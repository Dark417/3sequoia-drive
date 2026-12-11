import { expect, test } from '@playwright/test';
import { signedIn } from './auth-helper';

// S3 fixes N1, N2, N3 (playtest 261210-1852, eval P1 round 2). Backend answers are intercepted where a real
// booking would be needed, so these tests leave nothing behind.
const P = '2042-07-10T14:00:00Z';
const R = '2042-07-12T14:00:00Z';

test('N1: a URL date the backend refuses says the dates are not valid', async ({ page }) => {
  await page.goto(`/#/vehicles/1?pickupAt=2071-02-30T10:00:00Z&returnAt=2071-03-05T10:00:00Z`);
  await expect(page.getByTestId('detail-error')).toHaveText('These dates are not valid. Go back and choose them again.');
});

test('N2: Cancel on a trip that already started explains why and goes away', async ({ page }) => {
  await signedIn(page);
  await page.route('**/graphql', async (route) => {
    const q: string = route.request().postDataJSON().query;
    if (q.includes('cancelReservation')) {
      await route.fulfill({ json: { data: null, errors: [{ message: 'x', extensions: { code: 'CANNOT_CANCEL' } }] } });
    } else if (q.includes('reservations')) {
      await route.fulfill({
        json: {
          data: {
            reservations: [
              {
                id: '1', confirmationCode: 'SQ-ABC123', status: 'CONFIRMED', pickupAt: P, returnAt: R, totalCents: 1000,
                vehicle: { make: 'Kia', model: 'Soul', year: 2030, location: { code: 'DFW', name: 'DFW Airport' } },
              },
            ],
          },
        },
      });
    } else await route.continue();
  });
  await page.goto('/#/trips');
  await page.getByTestId('cancel-button').click();
  await expect(page.getByRole('alert')).toHaveText('This trip has already started and can no longer be cancelled.');
  await expect(page.getByTestId('cancel-button')).toHaveCount(0);
});

test('N3: Reserve after pickup passed shows the fixed pickup text, not "try again"', async ({ page }) => {
  await signedIn(page);
  await page.route('**/graphql', async (route) => {
    const q: string = route.request().postDataJSON().query;
    if (q.includes('createReservation')) {
      await route.fulfill({ json: { data: null, errors: [{ message: 'x', extensions: { code: 'PICKUP_IN_PAST' } }] } });
    } else await route.continue();
  });
  await page.goto(`/#/vehicles/1?pickupAt=${P}&returnAt=${R}`);
  await page.getByTestId('reserve-button').click();
  await expect(page.getByTestId('reserve-error')).toHaveText('Pickup must be in the future.');
});

// P3-8 (playtest 261211-0133 F6): a 502 or 504 on Reserve may mean the booking was made.
async function reserveAnswering(page: import('@playwright/test').Page, status: number, code: string) {
  await signedIn(page);
  await page.route('**/graphql', async (route) => {
    const q: string = route.request().postDataJSON().query;
    if (q.includes('createReservation')) {
      await route.fulfill({ status, json: { errors: [{ message: 'x', extensions: { code } }] } });
    } else await route.continue();
  });
  await page.goto(`/#/vehicles/1?pickupAt=${P}&returnAt=${R}`);
  await page.getByTestId('reserve-button').click();
}

test('F6: Reserve answered 504 says to check My trips, with a link', async ({ page }) => {
  await reserveAnswering(page, 504, 'UPSTREAM_TIMEOUT');
  const error = page.getByTestId('reserve-error');
  await expect(error).toHaveText('We could not confirm your reservation. Check My trips before trying again.');
  await expect(error.getByRole('link', { name: 'My trips' })).toHaveAttribute('href', '#/trips');
});

test('F6: Reserve answered 502 says the same', async ({ page }) => {
  await reserveAnswering(page, 502, 'UPSTREAM_ERROR');
  await expect(page.getByTestId('reserve-error')).toHaveText('We could not confirm your reservation. Check My trips before trying again.');
});

test('F6: Reserve answered 503 keeps the try-again text', async ({ page }) => {
  await reserveAnswering(page, 503, 'UPSTREAM_UNAVAILABLE');
  await expect(page.getByTestId('reserve-error')).toHaveText('Could not complete the reservation. Please try again.');
});
