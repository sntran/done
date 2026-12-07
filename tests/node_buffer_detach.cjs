'use strict';
const assert = require('node:assert/strict');
const { markAsUntransferable, isMarkedAsUntransferable, MessageChannel } = require('node:worker_threads');
for (const method of ['transfer', 'transferToFixedLength']) {
  const bytes = Buffer.from('pooled bytes');
  const buffer = bytes.buffer;
  assert.equal(isMarkedAsUntransferable(buffer), true);
  assert.throws(() => buffer[method](), TypeError);
  assert.equal(bytes.toString(), 'pooled bytes');
  const marked = new ArrayBuffer(8);
  const view = new Uint8Array(marked); view[0] = 42;
  markAsUntransferable(marked);
  assert.equal(isMarkedAsUntransferable(marked), true);
  assert.deepEqual(Reflect.ownKeys(marked), []);
  // Old facade property names cannot alter native detach state.
  marked.__v8x_detach_key_set = false;
  marked.__v8x_detach_key = undefined;
  assert.throws(() => marked[method](), TypeError);
  assert.equal(view[0], 42);
  assert.equal(marked.byteLength, 8);
  const { port1, port2 } = new MessageChannel();
  try { assert.throws(() => port1.postMessage(marked, [marked]), { name: 'DataCloneError' }); }
  finally { port1.close(); port2.close(); }
  const clone = structuredClone(marked);
  assert.equal(isMarkedAsUntransferable(clone), false);
  assert.equal(new Uint8Array(clone[method]())[0], 42);
  const memory = new WebAssembly.Memory({ initial: 1 });
  assert.throws(() => memory.buffer[method](), TypeError);
  assert.equal(memory.buffer.byteLength, 65536);
}
for (const value of [Object.freeze({}), Object.freeze(new ArrayBuffer(4)), () => {}]) {
  const keys = Reflect.ownKeys(value);
  markAsUntransferable(value);
  markAsUntransferable(value);
  assert.equal(isMarkedAsUntransferable(value), true);
  assert.deepEqual(Reflect.ownKeys(value), keys);
  assert.equal(isMarkedAsUntransferable(Object.create(value)), false);
}
for (const value of [null, undefined, false, 1, 1n, 'x', Symbol('x')]) {
  markAsUntransferable(value);
  assert.equal(isMarkedAsUntransferable(value), false);
}
const spoof = { [Symbol.for('nodejs.worker_threads.untransferable')]: true };
assert.equal(isMarkedAsUntransferable(spoof), false);
let traps = 0;
const proxy = new Proxy({}, {
  get() { traps++; throw new Error('unexpected get'); },
  defineProperty() { traps++; throw new Error('unexpected define'); },
  getOwnPropertyDescriptor() { traps++; throw new Error('unexpected descriptor'); },
});
assert.throws(() => markAsUntransferable(proxy), { name: 'TypeError', message: 'Cannot pass private property name to proxy trap' });
assert.equal(isMarkedAsUntransferable(proxy), false);
assert.equal(traps, 0);
for (const generator of [false, true]) {
  const { port1, port2 } = new MessageChannel();
  try {
    markAsUntransferable(port2);
    const list = generator ? (function* () { yield port2; })() : [port2];
    assert.throws(() => port1.postMessage({ port2 }, list), { name: 'DataCloneError' });
    assert.equal(isMarkedAsUntransferable(port2), true);
  } finally { port1.close(); port2.close(); }
}
console.log('NODE_BUFFER_DETACH_PASS');
