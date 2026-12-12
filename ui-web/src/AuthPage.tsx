import { useState, type FormEvent } from 'react';
import { clearSession, getToken, loginErrorText, loginHash, registerErrorText, safeNext, setSession } from './auth';
import { ApiError, failureText, gql } from './graphql';

const LOGIN = `mutation Login($e: String!, $p: String!) { login(email: $e, password: $p) { token user { email } } }`;
const REGISTER = `mutation Register($e: String!, $p: String!) { register(email: $e, password: $p) { token user { email } } }`;
interface Payload {
  token: string;
  user: { email: string };
}

export default function AuthPage({ mode, next }: { mode: 'login' | 'register'; next: string | null }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const login = mode === 'login';
  const id = login ? 'login' : 'register';
  const target = safeNext(next);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      clearSession(); // never send a stale token with a sign-in request
      const before = getToken(); // null; if the session changes while we wait, another sign-in won
      const d = await gql<{ login?: Payload; register?: Payload }>(login ? LOGIN : REGISTER, { e: email, p: password });
      if (getToken() !== before) {
        setBusy(false); // another tab signed in meanwhile: drop this answer
        return;
      }
      const p = (login ? d.login : d.register)!;
      setSession(p.token, p.user.email);
      // Read the route now, not at submit: a link clicked while the request was in flight (My trips sends a
      // signed-out customer back here with a new `next`, Browse leaves this page) is where the customer wants to be.
      const [path, query = ''] = window.location.hash.replace(/^#/, '').split('?');
      if (path === '/login' || path === '/register') window.location.replace(safeNext(new URLSearchParams(query).get('next')) ?? '#/'); // replace: the login page leaves the history
    } catch (err) {
      const code = (err as ApiError).code;
      setError(failureText(err, login ? loginErrorText(code) : registerErrorText(code)));
      setBusy(false);
    }
  }

  return (
    <form className="auth" noValidate onSubmit={submit}>
      <h2>{login ? 'Log in' : 'Create an account'}</h2>
      <label>
        Email
        <input type="email" autoComplete="email" data-testid={`${id}-email`} value={email} onChange={(e) => setEmail(e.target.value)} />
      </label>
      <label>
        Password
        <input
          type="password"
          autoComplete={login ? 'current-password' : 'new-password'}
          data-testid={`${id}-password`}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </label>
      {error && (
        <p className="notice error" data-testid={`${id}-error`} role="alert">{error}</p>
      )}
      <button type="submit" className="primary" data-testid={`${id}-submit`} disabled={busy}>
        {login ? 'Log in' : 'Create account'}
      </button>
      {login ? (
        <a href={loginHash(target, 'register')} data-testid="link-register">Create an account</a>
      ) : (
        <a href={loginHash(target, 'login')} data-testid="link-login">Log in</a>
      )}
    </form>
  );
}
