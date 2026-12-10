import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import BrowsePage from './BrowsePage';
import './styles.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowsePage />
  </StrictMode>,
);
