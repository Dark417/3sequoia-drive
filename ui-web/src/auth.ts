import { useSyncExternalStore } from 'react';

const KEY = 'sequoia.token';

/** `next` is only followed when it is a hash route of this app (no open redirect). */
export function safeNext(raw: string | null): string | null {
  if (raw === null || !raw.startsWith('#/')) return null;
  return raw.startsWith('#/login') || raw.startsWith('#/register') ? null : raw;
}

/** A token the browser can send: three base64url parts, at most 4096 characters. Anything else is no token. */
export function isTokenShape(t: string): boolean {
  return t.length <= 4096 && /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(t);
}

/**
 * The role the token carries; null without a token. It only decides what the page offers: every staff operation is
 * checked by the server, which also verifies the token (docs/Tasks.md 7.1, D2).
 */
export function tokenRole(token: string | null): string | null {
  if (!token) return null;
  try {
    const payload = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
    return typeof payload.role === 'string' ? payload.role : 'CUSTOMER'; // no role: a token from before P5
  } catch {
    return 'CUSTOMER';
  }
}

export const isStaff = (token: string | null) => ['STAFF', 'ADMIN'].includes(tokenRole(token) ?? '');

export const isAdmin = (token: string | null) => tokenRole(token) === 'ADMIN';

/** `#/login` or `#/register`, carrying `next` when it is safe. */
export function loginHash(next: string | null, page: 'login' | 'register' = 'login'): string {
  const n = safeNext(next);
  return n ? `#/${page}?next=${encodeURIComponent(n)}` : `#/${page}`;
}

export function loginErrorText(code?: string): string {
  if (code === 'RATE_LIMITED') return 'Too many attempts. Please wait a minute and try again.';
  return code === 'INVALID_CREDENTIALS' ? 'Email or password is incorrect.' : 'Could not log in. Please try again.';
}

const REGISTER_TEXT: Record<string, string> = {
  INVALID_EMAIL: 'Enter a valid email address.',
  WEAK_PASSWORD: 'Password must be 8 to 128 characters.',
  EMAIL_TAKEN: 'This email is already registered.',
};
export function registerErrorText(code?: string): string {
  return (code && REGISTER_TEXT[code]) || 'Could not create the account. Please try again.';
}

// The session: the token (also kept in localStorage) and the email once the server has confirmed it.
interface Session {
  token: string | null;
  email: string | null;
  /** The server could not tell who the token belongs to (network error); the identity is still unknown. */
  failed: boolean;
}
function stored(): string | null {
  try {
    const t = window.localStorage.getItem(KEY);
    if (t === null || isTokenShape(t)) return t;
    window.localStorage.removeItem(KEY);
  } catch {
    /* no storage */
  }
  return null;
}
let session: Session = { token: stored(), email: null, failed: false };
const listeners = new Set<() => void>();
function set(next: Session) {
  session = next;
  listeners.forEach((l) => l());
}

// Another tab signed out or in: follow it.
if (typeof window !== 'undefined') {
  window.addEventListener('storage', (e) => {
    if (e.key !== null && e.key !== KEY) return;
    const token = stored();
    if (token !== session.token) set({ token, email: null, failed: false });
  });
}

export const getToken = () => session.token;
export function setSession(token: string, email: string | null) {
  try {
    window.localStorage.setItem(KEY, token);
  } catch {
    /* private mode: the session lasts until reload */
  }
  set({ token, email, failed: false });
}
export function setEmail(email: string) {
  set({ ...session, email, failed: false });
}
export function setIdentityFailed() {
  set({ ...session, failed: true });
}
export function clearSession() {
  try {
    window.localStorage.removeItem(KEY);
  } catch {
    /* nothing to remove */
  }
  set({ token: null, email: null, failed: false });
}
export function useSession(): Session {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => session,
  );
}
