'use strict';
const assert = require('node:assert/strict');
const { Worker } = require('node:worker_threads');
const exposed = process.argv[2] === 'exposed';
assert.equal(process.execArgv.includes('--expose-gc'), exposed);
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
  parentPort.postMessage(Object.prototype.propertyIsEnumerable.call(globalThis, 'require'));
`, { eval: true });
let message;
worker.on('message', value => { message = value; });
worker.on('exit', code => {
  assert.equal(code, 0);
  assert.equal(message, true);
  console.log('NODE_GLOBAL_FLAGS_PASS');
});
