'use strict';
const assert = require('node:assert/strict');
const { Worker, MessagePort, parentPort, isMainThread, workerData } = require('node:worker_threads');
const { isBuiltin } = require('node:module');
const mode = isMainThread ? process.argv[2] : workerData.mode;
if (mode === 'hidden') {
  assert.equal(isBuiltin('internal/worker/io'), false);
  assert.throws(() => require('internal/worker/io'), { code: 'MODULE_NOT_FOUND' });
} else {
  const { internalBinding } = require('internal/test/binding');
  const { messageTypes } = require('internal/worker/io');
  const { getEnvMessagePort } = internalBinding('worker');
  const control = getEnvMessagePort();
  const type = messageTypes.COULD_NOT_SERIALIZE_ERROR;
  assert.equal(type, 'couldNotSerializeError');
  if (isMainThread) {
    assert.equal(control, undefined);
    const buffer = new ArrayBuffer(4);
    const worker = new Worker(__filename, {
      workerData: { mode, buffer }, transferList: [buffer],
    });
    assert.equal(buffer.byteLength, 0);
    let online = false;
    worker.on('online', () => { online = true; });
    const messages = [];
    const errors = [];
    worker.on('message', value => messages.push(value));
    worker.on('error', error => {
      assert.equal(online, true);
      errors.push(error);
    });
    worker.on('exit', code => {
      assert.equal(code, 0);
      assert.deepEqual(messages, [{ type }]);
      assert.equal(errors.length, 2);
      assert.equal(errors[0].code, 'ERR_WORKER_UNSERIALIZABLE_ERROR');
      assert.equal(errors[0].message, 'Serializing an uncaught exception failed');
      console.log('NODE_WORKER_CONTROL_PASS');
    });
  } else {
    assert.equal(workerData.buffer.byteLength, 4);
    assert.ok(control instanceof MessagePort);
    assert.notEqual(control, parentPort);
    assert.equal(getEnvMessagePort(), control);
    parentPort.postMessage({ type });
    control.postMessage({ type });
    control.postMessage({ type });
  }
}
if (mode === 'hidden') console.log('NODE_WORKER_CONTROL_PASS');
