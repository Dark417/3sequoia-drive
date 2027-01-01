import { clearSession, getToken, loginHash } from './auth';

export const TOO_MANY_REQUESTS = 'Too many requests. Please wait a moment and try again.';

export class ApiError extends Error {
  code?: string;
  status?: number;
  extensions?: Record<string, unknown>; // what else the server says about this code, e.g. confirmationCodes
  constructor(message: string, code?: string, status?: number, extensions?: Record<string, unknown>) {
    super(message);
    this.code = code;
    this.status = status;
    this.extensions = extensions;
  }
}

/** The text for a request the edge refused with HTTP 429; `fallback` for every other error. */
export function failureText(e: unknown, fallback: string): string {
  return e instanceof ApiError && e.status === 429 ? TOO_MANY_REQUESTS : fallback;
}

/**
 * `optional`: fields the page can do without (another service answers them, e.g. `rating`). When the data is there,
 * an error whose path goes through one of them is not a failure: the field stays `null`.
 */
export async function gql<T>(query: string, variables?: Record<string, unknown>, optional?: readonly string[]): Promise<T> {
  const token = getToken();
  const res = await fetch('/graphql', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({ query, variables }),
  });
  if (res.status === 429) throw new ApiError(TOO_MANY_REQUESTS, 'RATE_LIMITED', 429);
  if (!res.ok) throw new ApiError(`HTTP ${res.status}`, undefined, res.status);
  const body = await res.json();
  const errors: { message?: string; path?: unknown[]; extensions?: Record<string, unknown> }[] = (body.errors ?? []).filter(
    (e: { path?: unknown[] }) => !(body.data && optional && e.path?.some((step) => optional.includes(step as string))),
  );
  if (errors.length) {
    const code = errors[0].extensions?.code as string | undefined;
    // Only when the session still holds the token this request used: a late answer must not sign out a newer login.
    if (code === 'UNAUTHENTICATED' && getToken() === (token ?? null)) {
      // The server does not accept this token (or there is none): forget it and ask to sign in again.
      clearSession();
      const here = window.location.hash;
      if (!/^#\/(login|register)/.test(here)) window.location.hash = loginHash(here);
    }
    throw new ApiError(errors[0].message ?? 'GraphQL error', code, undefined, errors[0].extensions);
  }
  return body.data as T;
}
