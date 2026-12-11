import { defineConfig } from '@graphql-hive/gateway';

export const gatewayConfig = defineConfig({
  supergraph: './supergraph.graphql',
  healthCheckEndpoint: '/healthz',
  landingPage: false,
  graphiql: false,
  // The UI and the gateway share one origin (Vite proxy), so no CORS headers are sent at all.
  cors: false,
  // At most 1000 tokens per document: 2500 aliases of `vehicles` kept a replica busy for 20 s (P3-7, playtest F2).
  maxTokens: 1000,
  // Pass the client's Authorization header on to every subgraph; a null value sends no header at all.
  propagateHeaders: {
    fromClientToSubgraphs: ({ request }) => ({
      authorization: request.headers.get('authorization') || null,
    }),
  },
});
