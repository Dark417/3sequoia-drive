import { Component, type ReactNode } from 'react';
import BrowsePage from './BrowsePage';
import DetailPage from './DetailPage';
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

export default function App() {
  const { path, params } = useHashRoute();
  const detail = path.match(/^\/vehicles\/([^/]+)$/);
  return (
    <>
      <header className="site-header">
        <div className="container">
          <h1>Sequoia Drive</h1>
          <p>Rent the right car, right where you land.</p>
          <nav className="nav">
            <a href="#/" data-testid="nav-browse">Browse</a>
            <a href="#/trips" data-testid="nav-trips">My trips</a>
          </nav>
        </div>
      </header>
      <main className="container">
        <ErrorBoundary key={path + params.toString()}>
          {detail ? (
            <DetailPage key={detail[1] + params.toString()} id={detail[1]} pickupAt={params.get('pickupAt')} returnAt={params.get('returnAt')} />
          ) : path === '/trips' ? (
            <TripsPage />
          ) : (
            <BrowsePage />
          )}
        </ErrorBoundary>
      </main>
    </>
  );
}
