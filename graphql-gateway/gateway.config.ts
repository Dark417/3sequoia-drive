import { defineConfig } from '@graphql-hive/gateway';

export const gatewayConfig = defineConfig({
  supergraph: './supergraph.graphql',
  healthCheckEndpoint: '/healthz',
  landingPage: false,
  graphiql: false,
});
