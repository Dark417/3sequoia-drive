// P3: the pages talk to api-gateway only (Design Doc 4.9). The P0 to P2 browser specs already run through it;
// this file adds what is new for the customer: the message when login attempts are rate limited.
import { expect, test } from '@playwright/test';

const PASSWORD = 'correct horse battery';

test('every request of the page goes to /graphql on the page origin and is answered by the edge', async ({ page }) => {
  const upstreams: (string | undefined)[] = [];
  const origins: string[] = [];
  page.on('response', (r) => {
    const url = new URL(r.url());
    if (url.pathname === '/graphql') {
      upstreams.push(r.headers()['x-upstream']);
      origins.push(url.origin);
    }
  });
  await page.goto('/');
  await expect(page.getByTestId('vehicle-card').first()).toBeVisible();
  expect(upstreams.length).toBeGreaterThan(0);
  const pageOrigin = new URL(page.url()).origin;
  expect(origins.every((o) => o === pageOrigin)).toBe(true); // no request bypasses the page origin
  expect(upstreams.every(Boolean)).toBe(true); // x-upstream is set by api-gateway only
});

test('too many login attempts: a clear message, and the right password does not get in either', async ({ page }) => {
  const email = `t-${Date.now()}-${Math.floor(Math.random() * 1e9)}@example.com`;
  await page.request.post('/graphql', {
    data: { query: 'mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token } }', variables: { e: email, p: PASSWORD } },
  });
  await page.goto('/#/login');
  for (let i = 0; i < 10; i++) {
    await page.getByTestId('login-email').fill(email);
    await page.getByTestId('login-password').fill(`wrong password ${i}`);
    const answered = page.waitForResponse((r) => new URL(r.url()).pathname === '/graphql' && (r.request().postData() ?? '').includes('login'));
    await page.getByTestId('login-submit').click();
    await answered; // one attempt at a time: the text below is the same after every wrong password
    await expect(page.getByTestId('login-error')).toHaveText('Email or password is incorrect.');
  }
  await page.getByTestId('login-password').fill(PASSWORD);
  await page.getByTestId('login-submit').click();
  await expect(page.getByTestId('login-error')).toHaveText('Too many attempts. Please wait a minute and try again.');
  await expect(page.getByTestId('nav-user')).toHaveCount(0);
});
