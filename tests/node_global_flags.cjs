'use strict';
const assert = require('node:assert/strict');
const { Worker } = require('node:worker_threads');
const exposed = process.argv[2] === 'exposed';
const expected = process.argv.slice(3);
assert.deepEqual(process.execArgv, expected);
const gcDescriptor = Object.getOwnPropertyDescriptor(globalThis, 'gc');
if (exposed) {
  assert.equal(gcDescriptor.enumerable, true);
  assert.equal(gcDescriptor.configurable, false);
  assert.equal(gcDescriptor.writable, true);
  assert.equal(typeof gcDescriptor.value, 'function');
  gcDescriptor.value();
} else {
  assert.equal(gcDescriptor, undefined);
}
const worker = new Worker(`
  const { parentPort } = require('node:worker_threads');
  parentPort.postMessage({
    enumerable: Object.prototype.propertyIsEnumerable.call(globalThis, 'require'),
    args: process.execArgv,
    gc: typeof globalThis.gc,
  });
`, { eval: true });
let message;
worker.on('message', value => { message = value; });
worker.on('exit', code => {
  assert.equal(code, 0);
  assert.deepEqual(message, { enumerable: true, args: expected, gc: exposed ? 'function' : 'undefined' });
  console.log('NODE_GLOBAL_FLAGS_PASS');
});
