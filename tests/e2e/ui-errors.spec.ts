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

test('PR #14 round 2, finding 2: after a failed re-quote Reserve waits for a price of the current choices', async ({ page }) => {
  await signedIn(page);
  let failing = false;
  await page.route('**/graphql', async (route) => {
    const q: string = route.request().postDataJSON().query;
    if (failing && /\bquote\(/.test(q)) {
      await route.fulfill({ json: { data: null, errors: [{ message: 'x', extensions: { code: 'INTERNAL' } }] } });
    } else await route.continue();
  });
  await page.goto(`/#/vehicles/1?pickupAt=${P}&returnAt=${R}`);
  await expect(page.getByTestId('reserve-button')).toBeEnabled();
  failing = true;
  await page.getByTestId('option-INSURANCE').selectOption('1');
  await expect(page.getByTestId('reserve-error')).toBeVisible();
  await expect(page.getByTestId('reserve-button')).toBeDisabled();
  failing = false;
  await page.getByTestId('option-INSURANCE').selectOption('0');
  await expect(page.getByTestId('reserve-button')).toBeEnabled();
});

function hostTrip(status: string) {
  return {
    id: '1', confirmationCode: 'SQ-HOST01', status, pickupAt: P, returnAt: R, totalCents: 1000, lateFeeCents: null, finalTotalCents: null,
    bookedClass: null, lineItems: [], pickupLocation: null, dropoffLocation: null, pickupAddress: status === 'CONFIRMED' ? '1 Elm St' : null,
    vehicle: { make: 'Kia', model: 'Soul', year: 2030, location: { code: 'H-1', name: 'Host place' } },
  };
}

async function tripsWith(page: import('@playwright/test').Page, status: string) {
  await signedIn(page);
  await page.route('**/graphql', async (route) => {
    const q: string = route.request().postDataJSON().query;
    if (q.includes('cancelReservation')) {
      await route.fulfill({ json: { data: { cancelReservation: { id: '1', status: 'CANCELLED' } } } });
    } else if (q.includes('reservations')) {
      await route.fulfill({ json: { data: { reservations: [hostTrip(status)], rentalOptions: [] } } });
    } else await route.continue();
  });
  await page.goto('/#/trips');
}

test('PR #15 round 3, finding 1: a cancelled host trip no longer shows the private pick-up address', async ({ page }) => {
  await tripsWith(page, 'CONFIRMED');
  await expect(page.getByTestId('trip-address')).toHaveText('1 Elm St');
  await page.getByTestId('cancel-button').click();
  await expect(page.getByTestId('trip-status')).toHaveText('Cancelled');
  await expect(page.getByTestId('trip-address')).toHaveCount(0);
});

test('PR #15 round 3, finding 2: a PENDING request can be cancelled, but its dates cannot be changed', async ({ page }) => {
  await tripsWith(page, 'PENDING');
  await expect(page.getByTestId('change-button')).toHaveCount(0);
  await page.getByTestId('cancel-button').click();
  await expect(page.getByTestId('trip-status')).toHaveText('Cancelled');
  await expect(page.getByTestId('cancel-button')).toHaveCount(0);
});

// What the gateway answers while booking-service is down (seen 2027-01-01): the data of fleet, `null` in the
// fields of booking, and one error for each of them with a path that ends in the field.
async function bookingDown(page: import('@playwright/test').Page, operation: string, root: string, fields: string[]) {
  await page.route('**/graphql', async (route) => {
    if (!route.request().postDataJSON().query.includes(operation)) return route.continue();
    const body = await (await route.fetch()).json();
    for (const item of [body.data[root]].flat()) for (const f of fields) item[f] = null;
    const errors = fields.map((f) => ({ message: 'Unexpected error.', path: [root, f], extensions: { code: 'INTERNAL_SERVER_ERROR' } }));
    await route.fulfill({ json: { data: body.data, errors } });
  });
}

test('PR #16 round 3, finding 1: the search shows its vehicles, all "New", when booking cannot answer the ratings', async ({ page }) => {
  await bookingDown(page, 'query Vehicles', 'vehicles', ['rating', 'reviewCount']);
  await page.goto('/#/');
  await expect(page.getByTestId('vehicle-card').first()).toBeVisible();
  await expect(page.getByTestId('error-state')).toHaveCount(0);
  await expect(page.getByTestId('vehicle-rating').first()).toHaveText('New');
});

test('PR #16 round 3, finding 1: a search that fails in fleet still shows the error', async ({ page }) => {
  await page.route('**/graphql', async (route) => {
    if (!route.request().postDataJSON().query.includes('query Vehicles')) return route.continue();
    await route.fulfill({ json: { data: null, errors: [{ message: 'Unexpected error.', path: ['vehicles'], extensions: { code: 'INTERNAL_SERVER_ERROR' } }] } });
  });
  await page.goto('/#/');
  await expect(page.getByTestId('error-state')).toHaveText('Could not load vehicles. Please try again.');
});

test('PR #16 round 3, finding 2: the vehicle page opens, with no reviews, when booking cannot answer them', async ({ page }) => {
  await bookingDown(page, 'query Detail(', 'vehicle', ['rating', 'reviewCount', 'reviews']);
  await page.goto('/#/vehicles/1');
  await expect(page.getByTestId('detail-name')).toBeVisible();
  await expect(page.getByTestId('detail-error')).toHaveCount(0);
  await expect(page.getByTestId('vehicle-rating')).toHaveText('New');
});
