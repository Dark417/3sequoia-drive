import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Browser code only ever calls the relative /graphql; the dev server forwards it to the chosen backend.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/graphql': process.env.GRAPHQL_TARGET ?? 'http://localhost:9081' },
  },
});
