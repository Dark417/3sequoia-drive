import { expect, test } from '@playwright/test';

// Found in P2-5: a link clicked while the login request is still in flight was overridden by the redirect that
// follows a successful login (the P2 isolation test clicks My trips right after Log in; a slow first login after
// start-up made it fail). The last place the customer asked for must win.
test('My trips clicked while logging in is where the customer lands', async ({ page }) => {
  const email = `race-${Date.now()}-${Math.floor(Math.random() * 1e9)}@example.com`;
  await page.request.post('/graphql', {
    data: { query: 'mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token } }', variables: { e: email, p: 'correct horse battery' } },
  });
  await page.route('**/graphql', async (route) => {
    if ((route.request().postData() ?? '').includes('login(')) await new Promise((r) => setTimeout(r, 1000));
    await route.continue();
  });
  await page.goto('/#/login');
  await page.getByTestId('login-email').fill(email);
  await page.getByTestId('login-password').fill('correct horse battery');
  await page.getByTestId('login-submit').click();
  await page.getByTestId('nav-trips').click(); // before the login answer arrives
  await expect(page.getByTestId('trips-empty')).toBeVisible();
});
