import { defineConfig } from '@graphql-hive/gateway';

export const gatewayConfig = defineConfig({
  supergraph: './supergraph.graphql',
  healthCheckEndpoint: '/healthz',
  landingPage: false,
  graphiql: false,
  // Pass the client's Authorization header on to every subgraph; a null value sends no header at all.
  propagateHeaders: {
    fromClientToSubgraphs: ({ request }) => ({
      authorization: request.headers.get('authorization') || null,
    }),
  },
});
