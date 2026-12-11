import BrowsePage from './BrowsePage';
import DetailPage from './DetailPage';
import { useHashRoute } from './useHashRoute';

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
        {detail ? (
          <DetailPage key={detail[1] + params.toString()} id={detail[1]} pickupAt={params.get('pickupAt')} returnAt={params.get('returnAt')} />
        ) : path === '/trips' ? (
          <p className="notice">Your trips will show here.</p>
        ) : (
          <BrowsePage />
        )}
      </main>
    </>
  );
}
