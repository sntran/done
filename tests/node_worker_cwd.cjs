'use strict';

const assert = require('node:assert/strict');
const { once } = require('node:events');
const { mkdtempSync, mkdirSync, realpathSync, renameSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { Worker } = require('node:worker_threads');

const source = `
  const assert = require('node:assert/strict');
  const { once } = require('node:events');
  const { Worker, parentPort, workerData } = require('node:worker_threads');
  assert.throws(() => process.chdir('.'), { code: 'ERR_WORKER_UNSUPPORTED_OPERATION' });

  // Deliberately tamper with the public binding to exercise captured intrinsics.
  Atomics.load = () => { throw new Error('public Atomics.load must not be called'); };

  const namedProcess = import('node:process');
  const nested = workerData.source && new Worker(workerData.source, {
    eval: true, workerData: {},
  });
  parentPort.on('message', async function receive(command) {
    if (command === 'done') {
      if (nested) {
        const exited = once(nested, 'exit');
        nested.postMessage('done');
        assert.deepEqual(await exited, [0]);
      }
      parentPort.off('message', receive);
      parentPort.unref();
      return;
    }
    assert.equal((await namedProcess).cwd, process.cwd);
    let result;
    try {
      result = { path: process.cwd() };
    } catch (error) {
      result = { error: error.name };
    }
    if (nested) {
      const message = once(nested, 'message');
      nested.postMessage(command);
      result.nested = (await message)[0];
    }
    parentPort.postMessage(result);
  });
`;

async function main() {
  const original = process.cwd();
  const directory = realpathSync(mkdtempSync(join(tmpdir(), 'done-worker-cwd-')));
  const initial = join(directory, 'initial');
  const denoTarget = join(directory, 'deno');
  const webTarget = join(directory, 'web');
  const renamed = join(directory, 'renamed');
  mkdirSync(initial);
  mkdirSync(denoTarget);
  mkdirSync(webTarget);
  process.chdir(initial);
  const worker = new Worker(source, { eval: true, workerData: { source } });
  try {
    async function read(expected) {
      const message = once(worker, 'message');
      worker.postMessage('read');
      assert.deepEqual((await message)[0], { ...expected, nested: expected });
    }
    await read({ path: initial });
    assert.throws(() => process.chdir(join(directory, 'missing')), { code: 'ENOENT' });
    await read({ path: initial });
    process.chdir(directory);
    await read({ path: directory });
    const deno = globalThis.Deno;
    if (deno) {
      deno.chdir(new URL('file://' + denoTarget));
      await read({ path: denoTarget });
      const webWorkerSource = `
        self.onmessage = ({ data }) => {
          Deno.chdir(data);
          self.postMessage(Deno.cwd());
          self.close();
        };
      `;
      const webWorker = new globalThis.Worker(
        'data:text/javascript,' + encodeURIComponent(webWorkerSource),
        { type: 'module' },
      );
      const webResult = new Promise((resolve, reject) => {
        webWorker.addEventListener('message', (event) => resolve(event.data), { once: true });
        webWorker.addEventListener('error', (event) => { event.preventDefault(); reject(event.error); });
      });
      webWorker.postMessage(webTarget);
      assert.equal(await webResult, webTarget);
      await read({ path: webTarget });
      if (process.platform !== 'win32') {
        renameSync(webTarget, renamed);
        await read({ path: renamed });
        rmSync(renamed, { recursive: true });
        const message = once(worker, 'message');
        worker.postMessage('read');
        const result = (await message)[0];
        assert.equal(typeof result.error, 'string');
        assert.deepEqual(result.nested, { error: result.error });
        deno.chdir(initial);
        await read({ path: initial });
      }
    }
    const exited = once(worker, 'exit');
    worker.postMessage('done');
    assert.deepEqual(await exited, [0]);
    console.log('NODE_WORKER_CWD_PASS');
  } finally {
    process.chdir(original);
    await worker.terminate();
    rmSync(directory, { recursive: true });
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
