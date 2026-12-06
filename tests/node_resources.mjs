import assert from 'node:assert/strict';
const events = [];
const make = (name) => ({ [Symbol.dispose]() { events.push(name); } });
function sync() { using a = make('a'); { using b = make('b'); } return 42; }
assert.equal(sync(), 42);
assert.deepEqual(events, ['b', 'a']);
await (async () => {
  await using a = { async [Symbol.asyncDispose]() { await Promise.resolve(); events.push('async'); } };
  events.push('body');
})();
assert.deepEqual(events, ['b','a','body','async']);
const bodyError = new Error('body');
const disposalError = new Error('dispose');
try {
  using a = { [Symbol.dispose]() { throw disposalError; } };
  throw bodyError;
} catch (error) {
  assert.equal(error.name, 'SuppressedError');
  assert.ok(error instanceof SuppressedError);
  assert.equal(error.error, disposalError);
  assert.equal(error.suppressed, bodyError);
}
let count = 0;
for (using r of [make('loop-a'), make('loop-b')]) { if (++count === 2) break; }
assert.equal(count, 2);
assert.deepEqual(events.slice(-2), ['loop-a', 'loop-b']);
await (async () => { await using x = null; })();
assert.throws(() => { using bad = {}; }, TypeError);

const suppressed = SuppressedError(1, 2, 'message');
assert.ok(suppressed instanceof Error);
assert.ok(suppressed instanceof SuppressedError);
assert.equal(suppressed.message, 'message');
assert.equal(suppressed.error, 1);
assert.equal(suppressed.suppressed, 2);
assert.deepEqual(Object.keys(suppressed), []);
assert.equal(SuppressedError.length, 3);
assert.equal(Object.getPrototypeOf(SuppressedError), Error);
assert.equal(Object.getOwnPropertyDescriptor(SuppressedError, 'prototype').writable, false);
class Child extends SuppressedError {}
assert.ok(new Child(1, 2) instanceof Child);
assert.equal(Object.hasOwn(SuppressedError(1, 2), 'message'), false);
assert.throws(() => SuppressedError(1, 2, Symbol()), TypeError);
console.log('RESOURCE_MANAGEMENT_PASS');
