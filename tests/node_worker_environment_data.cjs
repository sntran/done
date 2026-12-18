'use strict';
const assert = require('node:assert/strict');
const { isBuiltin, builtinModules } = require('node:module');
const workerThreads = require('node:worker_threads');
const {
  getEnvironmentData, isMainThread, parentPort, setEnvironmentData, Worker, workerData,
} = workerThreads;

assert.equal(Object.hasOwn(workerThreads, 'assignEnvironmentData'), false);
const mode = isMainThread ? process.argv[2] : workerData.mode;
const level = isMainThread ? 0 : workerData.level;
let assignEnvironmentData;
if (mode === 'hidden') {
  assert.equal(isBuiltin('internal/worker'), false);
  assert.equal(builtinModules.includes('internal/worker'), false);
  assert.equal(process.getBuiltinModule('internal/worker'), undefined);
  assert.throws(() => require('internal/worker'), { code: 'MODULE_NOT_FOUND' });
  assert.throws(() => require('node:internal/worker'), { code: 'ERR_UNKNOWN_BUILTIN_MODULE' });
} else if (mode === 'exposed') {
  ({ assignEnvironmentData } = require('internal/worker'));
  assert.equal(typeof assignEnvironmentData, 'function');
  assert.equal(require('node:internal/worker').assignEnvironmentData, assignEnvironmentData);
  assert.equal(process.getBuiltinModule('internal/worker').assignEnvironmentData, assignEnvironmentData);
  assert.ok(isBuiltin('internal/worker'));
  assert.ok(builtinModules.includes('internal/worker'));
  assignEnvironmentData(undefined);
}

if (isMainThread) {
  const { registerHooks } = require('node:module');
  const loaded = [];
  for (const hooks of [
    { resolve(specifier, context, next) { return next(specifier, context); } },
    { load(url, context, next) { loaded.push(url); return next(url, context); } },
    {
      resolve(specifier, context, next) { return next(specifier, context); },
      load(url, context, next) { loaded.push(url); return next(url, context); },
    },
  ]) {
    const hook = registerHooks(hooks);
    try {
      assert.equal(typeof require('node:fs').readFile, 'function');
      assert.equal(require.resolve('node:fs'), 'node:fs');
      assert.equal(require.resolve('fs'), 'fs');
      assert.throws(() => require.resolve('node:unknown-for-test'), { code: 'MODULE_NOT_FOUND' });
      assert.throws(() => require('node:unknown-for-test'), { code: 'ERR_UNKNOWN_BUILTIN_MODULE' });
      assert.ok(!loaded.includes('node:unknown-for-test'));
      if (mode === 'hidden') {
        assert.throws(() => require('node:internal/worker'), { code: 'ERR_UNKNOWN_BUILTIN_MODULE' });
        assert.ok(!loaded.includes('node:internal/worker'));
        assert.throws(() => require.resolve('node:internal/worker'), { code: 'MODULE_NOT_FOUND' });
      } else {
        assert.equal(require('node:internal/worker').assignEnvironmentData, assignEnvironmentData);
        assert.equal(require.resolve('node:internal/worker'), 'node:internal/worker');
      }
    } finally { hook.deregister(); }
  }

  setEnvironmentData('preserved', 42);
  setEnvironmentData('deleted', true);
  setEnvironmentData('deleted');
  setEnvironmentData('object', { level: 0 });
  if (assignEnvironmentData) {
    const key = { kind: 'object' };
    assignEnvironmentData(new Map([[key, 'value'], ['key', key], ['merge', 0], [undefined, 42]]));
    assert.equal(getEnvironmentData(key), 'value');
  }
} else {
  assert.equal(getEnvironmentData('preserved'), 42);
  assert.equal(getEnvironmentData('deleted'), undefined);
  assert.deepEqual(getEnvironmentData('object'), { level: level - 1 });
  getEnvironmentData('object').level = level;
  if (assignEnvironmentData) {
    assert.equal(getEnvironmentData(getEnvironmentData('key')), 'value');
    assert.equal(getEnvironmentData('merge'), level - 1);
    assert.equal(getEnvironmentData(undefined), 42);
    assignEnvironmentData(new Map([['merge', level]]));
    assert.equal(getEnvironmentData('merge'), level);
    assert.equal(getEnvironmentData('preserved'), 42);
  }
}

if (level === 2) {
  parentPort.postMessage(2);
} else {
  const child = new Worker(__filename, { workerData: { level: level + 1, mode } });
  child.once('message', (depth) => {
    assert.equal(depth, 2);
    assert.equal(getEnvironmentData('object').level, 99);
    if (isMainThread) console.log('NODE_WORKER_ENVIRONMENT_DATA_PASS');
    else parentPort.postMessage(depth);
  });
  getEnvironmentData('object').level = 99;
}
