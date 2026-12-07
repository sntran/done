'use strict';
const assert = require('node:assert/strict');
const { promisify } = require('node:util');
const { Worker } = require('node:worker_threads');
const url = require('node:url');

async function main() {
  const warnings = [];
  const listener = warning => warnings.push(warning);
  process.on('warning', listener);
  try {
    const receiver = {};
    function original(value, cb) {
      assert.equal(this, receiver);
      cb(null, value);
      return Promise.resolve('ignored result');
    }
    const wrapped = promisify(original);
    assert.equal(warnings.length, 0);
    assert.equal(await wrapped.call(receiver, 42), 42);
    assert.equal(await wrapped.call(receiver, 43), 43);
    assert.equal(await promisify(cb => { cb(null, 44); return { then() {} }; })(), 44);
    await new Promise(resolve => setImmediate(resolve));
    const promisifyWarnings = warnings.filter(w => w.code === 'DEP0174');
    assert.equal(promisifyWarnings.length, 2);
    for (const warning of promisifyWarnings) {
      assert.equal(warning.name, 'DeprecationWarning');
      assert.equal(warning.message, 'Calling promisify on a function that returns a Promise is likely a mistake.');
    }
    assert.equal(url.parse('https://example.com:8080/a').port, '8080');
    for (const input of ['https://evil.com:.example.com', 'git+ssh://git@github.com:npm/npm', 'http://host:abc']) {
      assert.throws(() => url.parse(input), { code: 'ERR_INVALID_ARG_VALUE' });
    }
    assert.equal(url.parse('http://[::1]:8080/a').hostname, '::1');
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(warnings.filter(w => w.code === 'DEP0169').length, 1);
    for (const filename of [undefined, null, false, 0, Symbol('x'), {}, [], () => {}]) {
      assert.throws(() => new Worker(filename), { code: 'ERR_INVALID_ARG_TYPE', name: 'TypeError' });
      assert.throws(() => new Worker(filename, { eval: true }), { code: 'ERR_INVALID_ARG_VALUE' });
    }
  } finally { process.removeListener('warning', listener); }
  console.log('NODE_UTIL_EDGES_PASS');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
