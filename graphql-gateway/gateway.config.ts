import { defineConfig } from '@graphql-hive/gateway';

export const gatewayConfig = defineConfig({
  supergraph: './supergraph.graphql',
  healthCheckEndpoint: '/healthz',
  landingPage: false,
  graphiql: false,
  // The UI and the gateway share one origin (Vite proxy), so no CORS headers are sent at all.
  cors: false,
  // Pass the client's Authorization header on to every subgraph; a null value sends no header at all.
  propagateHeaders: {
    fromClientToSubgraphs: ({ request }) => ({
      authorization: request.headers.get('authorization') || null,
    }),
  },
});
