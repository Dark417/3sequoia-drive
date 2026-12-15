import { afterEach, describe, expect, it, vi } from 'vitest';
import { loginErrorText } from './auth';
import { ApiError, failureText, gql, TOO_MANY_REQUESTS } from './graphql';

function answer(status: number, body: unknown) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })));
}

async function failure(): Promise<ApiError> {
  try {
    await gql('{ x }');
  } catch (e) {
    return e as ApiError;
  }
  throw new Error('gql did not fail');
}

afterEach(() => vi.unstubAllGlobals());

describe('gql and rate limits', () => {
  it('turns HTTP 429 into the too-many-requests text', async () => {
    answer(429, { errors: [{ message: 'Rate limit exceeded', extensions: { code: 'RATE_LIMITED' } }] });
    const err = await failure();
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(429);
    expect(err.code).toBe('RATE_LIMITED');
    expect(failureText(err, 'fallback')).toBe('Too many requests. Please wait a moment and try again.');
    expect(TOO_MANY_REQUESTS).toBe('Too many requests. Please wait a moment and try again.');
  });
  it('keeps the RATE_LIMITED code of a GraphQL error (login) without the 429 text', async () => {
    answer(200, { errors: [{ message: 'x', extensions: { code: 'RATE_LIMITED' } }] });
    const err = await failure();
    expect(err.code).toBe('RATE_LIMITED');
    expect(failureText(err, 'fallback')).toBe('fallback');
    expect(loginErrorText(err.code)).toBe('Too many attempts. Please wait a minute and try again.');
  });
  it('leaves other failures to the page text', async () => {
    answer(500, {});
    expect(failureText(await failure(), 'fallback')).toBe('fallback');
    expect(failureText(new Error('network'), 'fallback')).toBe('fallback');
  });
});
