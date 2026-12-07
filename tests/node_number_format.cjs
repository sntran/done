'use strict';
const assert = require('node:assert/strict');
const { formatWithOptions, inspect, format } = require('node:util');
const values = [
  [123456789, '123_456_789'], [-123456789, '-123_456_789'],
  [12345.1234567, '12_345.123_456_7'], [-12345.1234567, '-12_345.123_456_7'],
  [1234567890123456789012345n, '1_234_567_890_123_456_789_012_345n'],
  [1e21, '1e+21'], [1e-7, '1e-7'], [-0, '-0'],
  [NaN, 'NaN'], [Infinity, 'Infinity'], [-Infinity, '-Infinity'],
];
for (const [value, expected] of values) {
  assert.equal(formatWithOptions({ numericSeparator: true }, '%s', value), expected);
  assert.equal(inspect(value, { numericSeparator: true }), expected);
  assert.equal(inspect({ value }, { numericSeparator: true }), '{ value: ' + expected + ' }');
}
const previous = inspect.defaultOptions.numericSeparator;
try { inspect.defaultOptions.numericSeparator = true; assert.equal(format('%d %i', 123456789, 123456789), '123_456_789 123_456_789'); }
finally { inspect.defaultOptions.numericSeparator = previous; }
assert.equal(inspect('\x0b\x1d\x7f\x9f'), "'\\x0B\\x1D\\x7F\\x9F'");
assert.equal(inspect(/a/, { colors: true }), '\x1b[32m/\x1b[39m\x1b[33ma\x1b[39m\x1b[32m/\x1b[39m');
const priorStyle = inspect.styles.regexp;
try { inspect.styles.regexp = value => '[' + value + ']'; assert.equal(inspect(/a/g, { colors: true }), '[/a/g]'); }
finally { inspect.styles.regexp = priorStyle; }
console.log('NODE_NUMBER_FORMAT_PASS');
