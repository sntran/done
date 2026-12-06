'use strict';
// Run unchanged with Node and dOne to qualify public assertion diagnostics.
const assert = require('node:assert');
const strict = require('node:assert/strict');

function capture(fn) {
  try {
    fn();
  } catch (error) {
    return error;
  }
  throw new Error('Expected an assertion failure');
}

const source = capture(() => { strict.ok(false); });
assert.strictEqual(source.name, 'AssertionError');
assert.strictEqual(source.code, 'ERR_ASSERTION');
assert.strictEqual(source.actual, false);
assert.strictEqual(source.expected, true);
assert.strictEqual(source.generatedMessage, true);
assert.strictEqual(source.message,
  'The expression evaluated to a falsy value:\n\n  strict.ok(false)\n');

const multiline = capture(() => {
  assert.ok(
    null,
  );
});
assert.strictEqual(multiline.message,
  'The expression evaluated to a falsy value:\n\n  assert.ok(\n');

const named = capture(() => { assert.ok(null); });
assert.strictEqual(named.message,
  'The expression evaluated to a falsy value:\n\n  assert.ok(null)\n');

const custom = capture(() => assert.ok(false, 'caller message'));
assert.strictEqual(custom.message, 'caller message');
assert.strictEqual(custom.generatedMessage, false);
const sentinel = new Error('caller error');
assert.strictEqual(capture(() => assert.ok(false, sentinel)), sentinel);
assert.strictEqual(capture(() => assert.ok()).message,
  'No value argument passed to `assert.ok()`');

console.log('PASS assertion source expressions, metadata, and explicit messages');
