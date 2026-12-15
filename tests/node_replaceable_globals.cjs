'use strict';

const assert = require('node:assert/strict');

for (const [name, builtin] of [
  ['process', require('node:process')],
  ['Buffer', require('node:buffer').Buffer],
]) {
  const descriptor = Object.getOwnPropertyDescriptor(globalThis, name);
  assert.deepEqual(
    [descriptor.enumerable, descriptor.configurable, typeof descriptor.get, typeof descriptor.set],
    [false, true, 'function', 'function'],
    name,
  );
  assert.equal(globalThis[name], builtin);

  const receiver = Object.create(globalThis);
  const replacement = {};
  try {
    receiver[name] = replacement;
    assert.equal(Object.hasOwn(receiver, name), false);
    assert.equal(globalThis[name], replacement);
    assert.equal(receiver[name], replacement);
    globalThis[name] = undefined;
    assert.equal(globalThis[name], undefined);
    assert.deepEqual(Object.getOwnPropertyDescriptor(globalThis, name), descriptor);
  } finally {
    globalThis[name] = builtin;
  }
}

console.log('NODE_REPLACEABLE_GLOBALS_PASS');
