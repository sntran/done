'use strict';
const assert = require('node:assert/strict');
const { callbackify } = require('node:util');

async function main() {
  const receiver = {};
  let synchronous = true;
  const value = await new Promise((resolve, reject) => {
    const fn = callbackify(function thenable(argument) {
      assert.equal(this, receiver);
      return { then(onResolve) { onResolve(argument); } };
    });
    assert.equal(fn.name, 'thenableCallbackified');
    assert.equal(fn.length, 2);
    assert.equal(fn.call(receiver, 42, (error, result) => {
      try { assert.equal(synchronous, false); assert.equal(error, null); resolve(result); }
      catch (failure) { reject(failure); }
    }), undefined);
    synchronous = false;
  });
  assert.equal(value, 42);
  for (const reason of [null, undefined, false, 0, '']) {
    const error = await new Promise(resolve => {
      callbackify(() => Promise.reject(reason))(resolve);
    });
    assert.equal(error.code, 'ERR_FALSY_VALUE_REJECTION');
    assert.equal(error.reason, reason);
    assert.equal(error.message, 'Promise was rejected with falsy value');
  }
  const sentinel = new Error('then getter');
  assert.throws(() => callbackify(() => ({ get then() { throw sentinel; } }))(() => {}), error => error === sentinel);
  console.log('NODE_CALLBACKS_PASS');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
