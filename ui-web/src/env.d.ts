/// <reference types="vite/client" />

// vite.config.ts reads GRAPHQL_TARGET; avoids adding @types/node (not a pre-approved dependency).
declare const process: { env: Record<string, string | undefined> };
