import assert from 'node:assert/strict';
import { test } from 'node:test';
import { buildSchema, parse, validate } from 'graphql';
import { maxMutationFields } from './max-mutations.mjs';

const schema = buildSchema(`
  type Query { ping: Int }
  type Mutation { touch(n: Int): Int other: Int }
`);

const touches = (n, prefix = 'a') => Array.from({ length: n }, (_, i) => `${prefix}${i}: touch(n: ${i})`).join(' ');
const errors = (source) => validate(schema, parse(source), [maxMutationFields]);
const codes = (source) => errors(source).map((e) => e.extensions.code);

test('five root fields pass, six are refused', () => {
  assert.deepEqual(codes(`mutation { ${touches(5)} }`), []);
  const refused = errors(`mutation { ${touches(6)} }`);
  assert.deepEqual(refused.map((e) => e.extensions.code), ['TOO_MANY_MUTATIONS']);
  assert.equal(refused[0].message, 'A request may contain at most 5 mutations.');
});

test('every field counts, whatever its name', () => {
  assert.deepEqual(codes(`mutation { ${touches(3)} other x: other __typename }`), ['TOO_MANY_MUTATIONS']);
});

test('fields inside fragment spreads count, and a fragment spread twice counts twice', () => {
  assert.deepEqual(codes(`mutation { ...A ...B } fragment A on Mutation { ${touches(3)} } fragment B on Mutation { ${touches(3, 'b')} }`),
    ['TOO_MANY_MUTATIONS']);
  assert.deepEqual(codes(`mutation { ...A ...A } fragment A on Mutation { ${touches(3)} }`), ['TOO_MANY_MUTATIONS']);
  assert.deepEqual(codes(`mutation { ...A x: other } fragment A on Mutation { ${touches(4)} }`), []);
});

test('fields inside inline fragments count', () => {
  assert.deepEqual(codes(`mutation { ... { ${touches(3)} } ... on Mutation { ${touches(3, 'b')} } }`), ['TOO_MANY_MUTATIONS']);
  assert.deepEqual(codes(`mutation { ... { ${touches(2)} } ${touches(3, 'b')} }`), []);
});

test('queries are not limited', () => {
  const pings = Array.from({ length: 12 }, (_, i) => `q${i}: ping`).join(' ');
  assert.deepEqual(codes(`{ ${pings} }`), []);
  assert.deepEqual(codes(`query Q { ...P } fragment P on Query { ${pings} }`), []);
});

test('each operation counts on its own', () => {
  assert.deepEqual(codes(`mutation One { ${touches(5)} } mutation Two { ${touches(5)} }`), []);
  const refused = errors(`mutation One { ${touches(5)} } mutation Two { ${touches(6)} }`);
  assert.equal(refused.length, 1);
  assert.equal(refused[0].nodes[0].name.value, 'Two');
});

test('a fragment cycle does not hang the rule', () => {
  assert.deepEqual(codes(`mutation { ...A } fragment A on Mutation { ${touches(2)} ...A }`), []);
});
