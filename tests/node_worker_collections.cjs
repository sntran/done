'use strict';
const assert = require('node:assert/strict');
const { Worker, isMainThread, parentPort, workerData } = require('node:worker_threads');

if (isMainThread) {
  const key = { name: 'object key' };
  const map = new Map([[key, key]]);
  const set = new Set([key, map]);
  map.set('self', map);
  set.add(set);
  const data = { key, map, set };
  const cloned = structuredClone(data);
  assert.notEqual(cloned.key, key);
  assert.equal(cloned.map.get(cloned.key), cloned.key);
  assert.equal(cloned.map.get('self'), cloned.map);
  assert.ok(cloned.set.has(cloned.set));
  assert.ok(cloned.set.has(cloned.map));
  const timeout = setTimeout(() => { throw new Error('Worker did not finish'); }, 10000);
  const worker = new Worker(__filename, { workerData: data });
  let messages = 0;
  worker.on('error', error => { throw error; });
  worker.on('message', result => {
    messages++;
    assert.equal(result.map.get(result.key), result.key);
    assert.equal(result.map.get('self'), result.map);
    assert.ok(result.set.has(result.set));
    assert.ok(result.set.has(result.map));
  });
  worker.on('exit', code => {
    clearTimeout(timeout);
    assert.equal(code, 0);
    assert.equal(messages, 1);
    console.log('WORKER_COLLECTIONS_PASS');
  });
} else {
  assert.equal(workerData.map.get(workerData.key), workerData.key);
  assert.equal(workerData.map.get('self'), workerData.map);
  assert.ok(workerData.set.has(workerData.set));
  parentPort.postMessage(workerData);
}
