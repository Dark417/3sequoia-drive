import type { Page } from '@playwright/test';

/** Registers a fresh account through /graphql and makes the page start signed in (token in localStorage). */
export async function signedIn(page: Page): Promise<string> {
  const email = `e2e-${Date.now()}-${Math.floor(Math.random() * 1e9)}@example.com`;
  const res = await page.request.post('/graphql', {
    data: { query: 'mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token } }', variables: { e: email, p: 'correct horse battery' } },
  });
  const token = (await res.json()).data.register.token as string;
  await page.addInitScript((t) => window.localStorage.setItem('sequoia.token', t), token);
  return token;
}
