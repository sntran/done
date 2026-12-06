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

const applied = capture(() => { assert['ok']["apply"](null, [0]); });
assert.match(applied.message, /assert\['ok'\]\["apply"\]\(null, \[0\]\)/);
const called = capture(() => { assert.ok.call(null, 0); });
assert.match(called.message, /assert\.ok\.call\(null, 0\)/);
const reflected = capture(() => { Reflect.apply(assert.ok, null, [false]); });
assert.match(reflected.message, /Reflect\.apply\(assert\.ok, null, \[false\]\)/);
const constructed = capture(() => new Function('assert', 'assert(1 === 2)')(assert));
assert.match(constructed.message, /assert\(1 === 2\)/);
const evaluated = capture(() => eval('void 0;\nassert.ok(2 === 3)'));
assert.match(evaluated.message, /assert\.ok\(2 === 3\)/);
const retained = eval('(function retainedAssertion() { assert.ok(3 === 4); })');
eval('void "a later native eval must not replace retained source"');
assert.match(capture(retained).message, /assert\.ok\(3 === 4\)/);
console.log('PASS assertion source expressions, metadata, and explicit messages');
