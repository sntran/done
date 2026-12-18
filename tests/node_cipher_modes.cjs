'use strict';
const assert = require('node:assert/strict');
const { createCipheriv, createDecipheriv } = require('node:crypto');
const key = Buffer.alloc(16);
const iv = Buffer.alloc(16);
for (const create of [createCipheriv, createDecipheriv]) {
  const init = (options, algorithm = 'aes-128-cbc') => create(algorithm, key, iv, options);
  assert.throws(() => create('aes-128-gcm', key, Buffer.alloc(0), { ctsMode: 'CS1' }),
    { code: 'ERR_CRYPTO_INVALID_IV' });
  assert.throws(() => create('aes-128-cbc', 'abcd', iv, { encoding: 'bogus', ctsMode: 'bad' }),
    { code: 'ERR_UNKNOWN_ENCODING' });
  const hex = create('aes-128-cbc', key.toString('hex'), iv, { encoding: 'hex' });
  const bytes = create('aes-128-cbc', key, iv);
  assert.deepEqual(hex.update(Buffer.alloc(32)), bytes.update(Buffer.alloc(32)));
  const badMode = { ctsMode: 'invalid' };
  for (const args of [
    [1, key, iv, badMode], ['aes-128-cbc', false, iv, badMode],
    ['aes-128-cbc', key, 42, badMode], ['aes-128-cbc', key, iv, { ...badMode, encoding: 7 }],
  ]) {
    assert.throws(() => create(...args), { code: 'ERR_INVALID_ARG_TYPE' });
  }
  assert.throws(() => create('aes-128-cbc', key, Buffer.alloc(8), { ctsMode: 'CS1' }),
    { code: 'ERR_CRYPTO_INVALID_IV' });
  for (const [name, valid, invalid] of [
    ['ctsMode', 'CS1', 'cs1'],
    ['xtsStandard', 'GB', 'gb'],
  ]) {
    assert.throws(() => init({ [name]: 42 }), { code: 'ERR_INVALID_ARG_TYPE' });
    assert.throws(() => init({ [name]: invalid }), { code: 'ERR_INVALID_ARG_VALUE' });
    assert.throws(() => init({ [name]: valid }), {
      code: 'ERR_CRYPTO_UNSUPPORTED_OPERATION',
      message: new RegExp(name),
    });
    assert.throws(() => init({ [name]: valid }, 'not-a-cipher'), {
      code: 'ERR_CRYPTO_UNKNOWN_CIPHER',
    });
    assert.ok(init({ [name]: null }));
  }
}
console.log('NODE_CIPHER_MODES_PASS');
