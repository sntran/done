'use strict';
const assert = require('node:assert/strict');
const { Worker, isMainThread, parentPort, workerData } = require('node:worker_threads');
const kind = isMainThread ? process.argv[2] : workerData;
const addon = require('./' + kind + '.node');
if (kind === 'addon') {
  assert.equal(addon.answer, 42);
} else if (kind === 'value') {
  assert.equal(addon, 42);
} else {
  const data = Buffer.from([0, 255, 128, 42]);
  let calls = 0;
  assert.equal(addon(data, copy => {
    calls++;
    assert.ok(Buffer.isBuffer(copy));
    assert.deepEqual(copy, data);
    copy[0] = 1;
    return copy[3];
  }), 42);
  assert.equal(calls, 1);
  assert.equal(data[0], 0);
}
if (isMainThread) {
  const worker = new Worker(__filename, { workerData: kind });
  let received = false;
  worker.once('message', value => {
    assert.equal(value, 42);
    received = true;
  });
  worker.once('exit', code => {
    assert.equal(code, 0);
    assert.ok(received);
    console.log('ADDON_PASS', kind);
  });
} else {
  parentPort.postMessage(42);
}
