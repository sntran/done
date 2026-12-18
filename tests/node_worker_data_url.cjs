'use strict';

const assert = require('node:assert/strict');
const { Worker } = require('node:worker_threads');

function runWorker(specifier, options) {
  const worker = new Worker(specifier, options);
  const errors = [];
  const messages = [];
  worker.on('error', (error) => errors.push(error));
  worker.on('message', (message) => messages.push(message));
  return new Promise((resolve) => {
    worker.once('exit', (code) => resolve({ code, errors, messages }));
  });
}

(async () => {
  for (const [mime, url] of [
    ['text/plain', 'data:text/plain,throw%20new%20Error("not JavaScript")'],
    ['null', 'data:,'],
    ['text/plain?foo', 'data:text/plain?foo,abc'],
    ['application/ecmascript', 'data:application/ecmascript,export{}'],
  ]) {
    const specifier = new URL(url);
    const result = await runWorker(specifier);
    assert.equal(result.code, 1);
    assert.equal(result.errors.length, 1);
    assert.ok(result.errors[0] instanceof RangeError);
    assert.equal(result.errors[0].code, 'ERR_UNKNOWN_MODULE_FORMAT');
    assert.equal(
      result.errors[0].message,
      `Unknown module format: ${mime} for URL ${specifier.href}`,
    );
  }

  for (const [url, expectedCode] of [
    ['data:text/javascript', 'ERR_INVALID_URL'],
    ['data:text/plain;base64,+', 'ERR_INVALID_URL'],
    ['data:application/json,{}', 'ERR_IMPORT_ATTRIBUTE_MISSING'],
  ]) {
    const result = await runWorker(new URL(url));
    assert.equal(result.code, 1);
    assert.equal(result.errors.length, 1);
    assert.ok(result.errors[0] instanceof TypeError);
    assert.equal(result.errors[0].code, expectedCode);
    if (expectedCode === 'ERR_INVALID_URL') {
      assert.equal(result.errors[0].input, url);
      assert.ok(Object.keys(result.errors[0]).includes('input'));
    }
  }

  const source = 'import { parentPort } from "node:worker_threads";' +
    'parentPort.postMessage(await Promise.resolve(42));';
  const validUrl = new URL(
    'data:APPLICATION/JAVASCRIPT;charset=utf-8;base64,' +
      Buffer.from(source).toString('base64'),
  );
  assert.deepEqual(await runWorker(validUrl), {
    code: 0, errors: [], messages: [42],
  });

  assert.deepEqual(await runWorker(
    'require("node:worker_threads").parentPort.postMessage(7)',
    { eval: true },
  ), { code: 0, errors: [], messages: [7] });

  const stalled = await runWorker(
    new URL('data:text/javascript,await new Promise(() => {})'),
  );
  assert.deepEqual(stalled, { code: 13, errors: [], messages: [] });

  console.log('NODE_WORKER_DATA_URL_PASS');
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
