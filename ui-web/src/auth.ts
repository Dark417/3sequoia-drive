import { useSyncExternalStore } from 'react';

const KEY = 'sequoia.token';

/** `next` is only followed when it is a hash route of this app (no open redirect). */
export function safeNext(raw: string | null): string | null {
  return raw !== null && raw.startsWith('#/') ? raw : null;
}

/** `#/login` or `#/register`, carrying `next` when it is safe. */
export function loginHash(next: string | null, page: 'login' | 'register' = 'login'): string {
  const n = safeNext(next);
  return n ? `#/${page}?next=${encodeURIComponent(n)}` : `#/${page}`;
}

export function loginErrorText(code?: string): string {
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
}
function stored(): string | null {
  try {
    return window.localStorage.getItem(KEY);
  } catch {
    return null;
  }
}
let session: Session = { token: stored(), email: null };
const listeners = new Set<() => void>();
function set(next: Session) {
  session = next;
  listeners.forEach((l) => l());
}

export const getToken = () => session.token;
export function setSession(token: string, email: string | null) {
  try {
    window.localStorage.setItem(KEY, token);
  } catch {
    /* private mode: the session lasts until reload */
  }
  set({ token, email });
}
export function setEmail(email: string) {
  set({ ...session, email });
}
export function clearSession() {
  try {
    window.localStorage.removeItem(KEY);
  } catch {
    /* nothing to remove */
  }
  set({ token: null, email: null });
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
