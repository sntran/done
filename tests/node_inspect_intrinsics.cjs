'use strict';
const assert = require('node:assert/strict');
const { inspect } = require('node:util');
const detach = value => Object.setPrototypeOf(value, null);
for (const [value, expected] of [
  [new Set([1, 2]), '[Set(2): null prototype] { 1, 2 }'],
  [new Map([[1, 'one']]), "[Map(1): null prototype] { 1 => 'one' }"],
  [new Uint16Array([1, 2]), '[Uint16Array(2): null prototype] [ 1, 2 ]'],
  [new Date(1234), '[Date: null prototype] 1970-01-01T00:00:01.234Z'],
]) {
  assert.equal(inspect(detach(value)), expected);
}
let accesses = 0;
const collection = new Set(['still present']);
Object.defineProperty(collection, 'forEach', {
  get() { accesses++; throw new Error('unexpected property access'); },
});
assert.equal(inspect(collection), "Set(1) { 'still present' }");
assert.equal(accesses, 0);
const date = new Date(1234);
Object.defineProperty(date, 'valueOf', { get() { accesses++; throw new Error('unexpected date access'); } });
assert.equal(inspect(date), '1970-01-01T00:00:01.234Z');
assert.equal(accesses, 0);
assert.ok(Object.isSealed(inspect.defaultOptions));
assert.equal(Object.hasOwn(inspect.defaultOptions, 'indentationLvl'), false);
let called = false;
assert.equal(inspect({
  [inspect.custom](depth, options, recurse) {
    called = true;
    assert.equal(recurse, inspect);
    assert.deepEqual(Object.keys(options).sort(), [...Object.keys(inspect.defaultOptions), 'stylize'].sort());
    options.showHidden = true;
    return 'custom';
  },
}), 'custom');
assert.equal(called, true);
assert.equal(inspect.defaultOptions.showHidden, false);
console.log('NODE_INSPECT_INTRINSICS_PASS');
