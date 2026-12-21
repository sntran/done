'use strict';
const assert = require('node:assert/strict');
const { inspect } = require('node:util');

const typed = new Float32Array([1.25, -0]);
Object.defineProperty(typed, 'length', { value: -1, configurable: true });
assert.equal(inspect(typed), 'Float32Array(2) [ 1.25n, 0n ]');
Object.defineProperty(typed, 'length', { value: 3, configurable: true });
assert.equal(inspect(typed), 'Float32Array(2) [ 1.25, -0, ... 1 more item ]');
delete typed.length;
assert.equal(inspect(typed), 'Float32Array(2) [ 1.25, -0 ]');
assert.equal(inspect(new Set([1, 2, 3]), { maxArrayLength: 1 }),
  'Set(3) { 1, ... 2 more items }');
assert.equal(inspect(new Map([[1, 'a'], [2, 'b']]), { maxArrayLength: 1 }),
  "Map(2) { 1 => 'a', ... 1 more item }");
assert.equal(inspect(Symbol('a b')), 'Symbol(a b)');
assert.equal(inspect('\ud800'), "'\\ud800'");
assert.equal(inspect('a\udc00\n'), "'a\\udc00\\n'");
assert.equal(inspect('😺'), "'😺'");
assert.equal(inspect('😺', { maxStringLength: 1 }), "'\\ud83d'... 1 more character");
const previous = Error.stackTraceLimit;
try {
  Error.stackTraceLimit = 0;
  const inner = new Error('inner');
  const outer = new AggregateError([inner], 'outer', { cause: inner });
  assert.match(inspect(outer), /\[cause\]/);
  assert.match(inspect(outer), /\[errors\]/);
  const inherited = Object.setPrototypeOf(new Error('child'), outer);
  assert.doesNotMatch(inspect(inherited), /\[cause\]|\[errors\]/);
} finally {
  Error.stackTraceLimit = previous;
}
console.log('NODE_INSPECT_VALUES_PASS');
