// Composes contracts/graphql/*.graphqls into supergraph.graphql (git-ignored).
// Subgraph addresses come from FLEET_URL, BOOKING_URL and USER_URL (no trailing path).
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { composeServices } from '@apollo/composition';
import { parse } from 'graphql';

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const FLEET_URL = process.env.FLEET_URL ?? 'http://localhost:9083';
const BOOKING_URL = process.env.BOOKING_URL ?? 'http://localhost:9084';
const USER_URL = process.env.USER_URL ?? 'http://localhost:9082';
const sdl = (name) => readFileSync(here(`../contracts/graphql/${name}.graphqls`), 'utf8');

const result = composeServices([
  { name: 'fleet', url: `${FLEET_URL}/graphql`, typeDefs: parse(sdl('fleet')) },
  { name: 'booking', url: `${BOOKING_URL}/graphql`, typeDefs: parse(sdl('booking')) },
  { name: 'user', url: `${USER_URL}/graphql`, typeDefs: parse(sdl('user')) },
]);

if (result.errors) {
  for (const e of result.errors) console.error(e.message);
  process.exit(1);
}
writeFileSync(here('./supergraph.graphql'), result.supergraphSdl);
console.log('composed supergraph.graphql');
