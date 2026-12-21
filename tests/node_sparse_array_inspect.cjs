'use strict';

const assert = require('node:assert/strict');
const { inspect } = require('node:util');
const { internalBinding } = require('internal/test/binding');
const utilBinding = internalBinding('util');
const { getOwnNonIndexProperties } = utilBinding;
const { ONLY_ENUMERABLE, ALL_PROPERTIES } = utilBinding.constants ?? utilBinding;

const lastIndex = 2 ** 32 - 2;
const beyondIndex = lastIndex + 1;
const sparse = [0];
sparse[lastIndex] = 'max';
sparse[beyondIndex] = 'too far';
assert.equal(
  inspect(sparse),
  "[ 0, <4294967293 empty items>, 'max', '4294967295': 'too far' ]",
);

const symbol = Symbol('entry');
const keys = Object.create({ inherited: true });
keys[0] = true;
keys[2 ** 31 - 1] = true;
keys[2 ** 31] = true;
keys[lastIndex] = true;
keys[beyondIndex] = true;
keys['00'] = true;
keys['-0'] = true;
keys['1e0'] = true;
keys[2 ** 32] = true;
keys[symbol] = true;
Object.defineProperty(keys, 'hidden', { value: true });

assert.deepEqual(
  getOwnNonIndexProperties(keys, ONLY_ENUMERABLE),
  ['4294967295', '00', '-0', '1e0', '4294967296', symbol],
);
assert.deepEqual(
  getOwnNonIndexProperties(keys, ALL_PROPERTIES),
  ['4294967295', '00', '-0', '1e0', '4294967296', 'hidden', symbol],
);
console.log('NODE_SPARSE_ARRAY_INSPECT_PASS');
