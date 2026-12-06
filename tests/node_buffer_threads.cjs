'use strict';
const assert = require('node:assert/strict');
const crypto = require('node:crypto');

async function main() {
  for (let round = 0; round < 4; round++) {
    const inputs = [new Uint8Array(32), new Uint16Array(12),
      new ArrayBuffer(16), new SharedArrayBuffer(32),
      new Uint8Array(0), new SharedArrayBuffer(0), Buffer.from('password')];
    const expected = inputs.map(input => crypto.pbkdf2Sync(input, 'salt', 8, 32, 'sha256'));
    const pending = [];
    for (let repeat = 0; repeat < 8; repeat++) {
      inputs.forEach((input, index) => {
        pending.push(new Promise((resolve, reject) => {
          crypto.pbkdf2(input, 'salt', 8, 32, 'sha256', (error, value) => {
            if (error) reject(error);
            else {
              try { assert.deepEqual(value, expected[index]); resolve(); }
              catch (failure) { reject(failure); }
            }
          });
        }));
      });
    }
    // Exercise shape/atom operations while crypto threads release their inputs.
    // Releasing QuickJS references on those threads races this ordinary code.
    for (let index = 0; index < 2000; index++) {
      const object = { index, bytes: Buffer.alloc(16) };
      assert.deepEqual(Object.getOwnPropertyNames(object), ['index', 'bytes']);
    }
    await Promise.all(pending);
  }
  console.log('NODE_BUFFER_THREAD_PASS');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
