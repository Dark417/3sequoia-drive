import { Component, useEffect, useState, type ReactNode } from 'react';
import AccountPage from './AccountPage';
import AdminPage from './AdminPage';
import AuthPage from './AuthPage';
import { clearSession, getToken, isAdmin, isStaff, loginHash, safeNext, setEmail, setIdentityFailed, useSession } from './auth';
import { gql } from './graphql';
import BrowsePage from './BrowsePage';
import ClassPage from './ClassPage';
import DetailPage from './DetailPage';
import EarningsPage from './EarningsPage';
import HostPage from './HostPage';
import StaffPage from './StaffPage';
import TripsPage from './TripsPage';
import { useHashRoute } from './useHashRoute';

/** Any page that throws while rendering shows a message; the header and nav stay. */
class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? (
      <p className="notice error" data-testid="app-error" role="alert">Something went wrong. Please go back and try again.</p>
    ) : (
      this.props.children
    );
  }
}

function logout() {
  window.location.hash = '#/'; // leave My trips first, then forget the token
  clearSession();
}

export default function App() {
  const { path, params } = useHashRoute();
  const { token, email, failed } = useSession();
  const [retry, setRetry] = useState(0);

  // When a token arrives without an email (page load, or another tab signed in), ask the server whether it works; a token it rejects is dropped.
  useEffect(() => {
    const asked = token;
    if (!asked || email) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    gql<{ me: { email: string } | null }>('query Me { me { email } }')
      .then((d) => {
        if (getToken() !== asked) return; // signed in or out meanwhile
        if (d.me) setEmail(d.me.email);
        else clearSession();
      })
      .catch(() => {
        if (getToken() !== asked) return;
        setIdentityFailed(); // network error: stay signed in, identity unknown, ask again in 5 seconds
        timer = setTimeout(() => setRetry((n) => n + 1), 5000);
      });
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, retry]);

  // Someone who is signed in has no use for the login and register pages.
  useEffect(() => {
    if (token && (path === '/login' || path === '/register')) window.location.replace(safeNext(params.get('next')) ?? '#/');
  }, [token, path, params]);

  // My trips, My account, (P9) Host and (P10) Earnings need an account: send a signed-out customer to log in and come back.
  const needsLogin = (path === '/trips' || path === '/account' || path === '/host' || path === '/earnings') && !token;
  useEffect(() => {
    // getToken(): a login that finished after this render but before this effect must not be sent back to Log in.
    if (needsLogin && !getToken() && window.location.hash.startsWith(`#${path}`)) window.location.replace(loginHash(`#${path}`));
  }, [needsLogin, path]);

  const detail = path.match(/^\/vehicles\/([^/]+)$/);
  const byClass = path.match(/^\/classes\/([^/]+)\/([^/]+)$/);
  return (
    <>
      <header className="site-header">
        <div className="container">
          <h1>Sequoia Drive</h1>
          <p>Rent the right car, right where you land.</p>
          <nav className="nav">
            <a href="#/" data-testid="nav-browse">Browse</a>
            <a href="#/trips" data-testid="nav-trips">My trips</a>
            {token && <a href="#/account" data-testid="nav-account">My account</a>}
            {token && <a href="#/host" data-testid="nav-host">Host</a>}
            {token && <a href="#/earnings" data-testid="nav-earnings">Earnings</a>}
            {isStaff(token) && <a href="#/staff" data-testid="nav-staff">Counter</a>}
            {isAdmin(token) && <a href="#/admin" data-testid="nav-admin">Fleet</a>}
            <span className="nav-session">
              {token ? (
                <>
                  {(email || failed) && (
                    <span className="nav-user" data-testid="nav-user" title={email ?? undefined}>{email ?? 'Signed in'}</span>
                  )}
                  <button type="button" className="linkish" data-testid="nav-logout" onClick={logout}>Log out</button>
                </>
              ) : (
                <a href="#/login" data-testid="nav-login">Log in</a>
              )}
            </span>
          </nav>
        </div>
      </header>
      <main className="container">
        <ErrorBoundary key={path + params.toString()}>
          {detail ? (
            <DetailPage key={detail[1] + params.toString()} id={detail[1]} pickupAt={params.get('pickupAt')} returnAt={params.get('returnAt')} />
          ) : byClass ? (
            <ClassPage locationId={byClass[1]} vehicleClass={byClass[2]} pickupAt={params.get('pickupAt')} returnAt={params.get('returnAt')} />
          ) : path === '/login' || path === '/register' ? (
            <AuthPage key={path} mode={path === '/login' ? 'login' : 'register'} next={params.get('next')} />
          ) : path === '/trips' ? (
            needsLogin ? null : <TripsPage key={token} />
          ) : path === '/account' ? (
            needsLogin ? null : <AccountPage key={token} />
          ) : path === '/host' ? (
            needsLogin ? null : <HostPage key={token} />
          ) : path === '/earnings' ? (
            needsLogin ? null : <EarningsPage key={token} />
          ) : path === '/staff' ? (
            isStaff(token) ? <StaffPage key={token} /> : <p className="notice error" data-testid="staff-forbidden" role="alert">Only staff can open this page.</p>
          ) : path === '/admin' ? (
            isAdmin(token) ? <AdminPage key={token} /> : <p className="notice error" data-testid="admin-forbidden" role="alert">Only an admin can open this page.</p>
          ) : (
            <BrowsePage params={params} />
          )}
        </ErrorBoundary>
      </main>
    </>
  );
}
