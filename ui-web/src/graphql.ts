import { clearSession, getToken, loginHash } from './auth';

export class ApiError extends Error {
  code?: string;
  constructor(message: string, code?: string) {
    super(message);
    this.code = code;
  }
}

export async function gql<T>(query: string, variables?: Record<string, unknown>): Promise<T> {
  const token = getToken();
  const res = await fetch('/graphql', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({ query, variables }),
  });
  if (!res.ok) throw new ApiError(`HTTP ${res.status}`);
  const body = await res.json();
  if (body.errors?.length) {
    const code: string | undefined = body.errors[0].extensions?.code;
    // Only when the session still holds the token this request used: a late answer must not sign out a newer login.
    if (code === 'UNAUTHENTICATED' && getToken() === (token ?? null)) {
      // The server does not accept this token (or there is none): forget it and ask to sign in again.
      clearSession();
      const here = window.location.hash;
      if (!/^#\/(login|register)/.test(here)) window.location.hash = loginHash(here);
    }
    throw new ApiError(body.errors[0].message ?? 'GraphQL error', code);
  }
  return body.data as T;
}
