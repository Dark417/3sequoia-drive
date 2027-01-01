# The graphql-gateway image, shared by both stacks (P8-F2-T3). Build from the repo root:
#   docker build -f graphql-gateway/Dockerfile -t sequoia-graphql-gateway .
# When the container starts it composes the supergraph from contracts/graphql, with the subgraph addresses of the
# environment (FLEET_URL, BOOKING_URL, USER_URL, as compose.mjs reads them), and then listens on 0.0.0.0:$PORT.
FROM node:22-slim

ENV NODE_ENV=production \
    HOME=/tmp \
    PORT=8080

# The layout of the repo is kept: compose.mjs reads ../contracts/graphql.
WORKDIR /app/graphql-gateway
COPY graphql-gateway/package.json graphql-gateway/package-lock.json ./
RUN npm ci --omit=dev && npm cache clean --force
COPY graphql-gateway/compose.mjs graphql-gateway/gateway.config.ts ./
COPY contracts/graphql /app/contracts/graphql
# compose.mjs writes this one file at start; nothing else in the image belongs to the user.
RUN touch supergraph.graphql && chown 10001 supergraph.graphql

USER 10001
EXPOSE 8080

CMD ["sh", "-c", "node compose.mjs && exec node_modules/.bin/hive-gateway supergraph --host 0.0.0.0 --port ${PORT}"]
