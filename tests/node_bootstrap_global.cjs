'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const threads = require('node:worker_threads');

function checkGlobal() {
  assert.equal(Object.hasOwn(globalThis, 'nodeBootstrap'), false,
    'Node bootstrap plumbing must not become an own global');
  assert.equal('nodeBootstrap' in globalThis, false);
  assert.equal(path.join('left', 'right'), `left${path.sep}right`);
  // Negative control: ordinary user-defined globals remain observable.
  globalThis.bootstrapFixtureControl = 42;
  assert.equal(Object.hasOwn(globalThis, 'bootstrapFixtureControl'), true);
  assert.equal(globalThis.bootstrapFixtureControl, 42);
  delete globalThis.bootstrapFixtureControl;
}

checkGlobal();
if (!threads.isMainThread) {
  assert.equal(threads.workerData.token, 'worker');
  threads.parentPort.postMessage({ token: 'worker', path: path.join('a', 'b') });
} else if (process.argv[2] === 'ipc-child') {
  assert.equal(typeof process.send, 'function');
  process.once('message', (message) => {
    assert.deepEqual(message, { token: 'ping' });
    checkGlobal();
    process.send({ token: 'pong' }, () => process.disconnect());
  });
} else {
  const cp = require('node:child_process');
  const timeout = setTimeout(() => {
    console.error('bootstrap fixture timed out'); process.exit(1);
  }, 15000);
  Promise.all([
    new Promise((resolve, reject) => {
      const worker = new threads.Worker(__filename, { workerData: { token: 'worker' } });
      let received = false;
      worker.on('message', message => {
        try {
          assert.deepEqual(message, { token: 'worker', path: path.join('a', 'b') });
          received = true;
        } catch (error) { reject(error); }
      });
      worker.on('error', reject);
      worker.on('exit', code => {
        try { assert.equal(code, 0); assert.equal(received, true); resolve(); }
        catch (error) { reject(error); }
      });
    }),
    new Promise((resolve, reject) => {
      const child = cp.fork(__filename, ['ipc-child'], { stdio: ['ignore', 'inherit', 'inherit', 'ipc'] });
      let received = false;
      child.on('message', message => {
        try { assert.deepEqual(message, { token: 'pong' }); received = true; }
        catch (error) { reject(error); }
      });
      child.on('error', reject);
      child.on('exit', (code, signal) => {
        try { assert.equal(code, 0); assert.equal(signal, null); assert.equal(received, true); resolve(); }
        catch (error) { reject(error); }
      });
      child.send({ token: 'ping' });
    }),
  ]).then(() => {
    clearTimeout(timeout); checkGlobal(); console.log('NODE_BOOTSTRAP_GLOBAL_PASS');
  }, error => {
    clearTimeout(timeout); console.error(error); process.exit(1);
  });
}
