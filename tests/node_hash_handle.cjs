'use strict';
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { once } = require('node:events');
const { kHandle } = require('internal/crypto/util');

async function main() {
  const digest = 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad';
  const real = createHash('sha256').update('a');
  const copy = real.copy();
  assert.equal(real[kHandle].update(Buffer.from('bc')), true);
  assert.equal(real.digest('hex'), digest);
  assert.equal(copy.update(new DataView(Uint8Array.of(98, 99).buffer)).digest('hex'), digest);
  assert.throws(() => copy.copy(), { code: 'ERR_CRYPTO_HASH_FINALIZED' });
  assert.throws(() => real.update('x'), { code: 'ERR_CRYPTO_HASH_FINALIZED' });

  const stream = createHash('sha256');
  stream.update = () => assert.fail('stream must use its internal handle');
  const output = once(stream, 'data');
  stream.end('abc');
  assert.equal((await output)[0].toString('hex'), digest);

  const before = createHash('sha256').update('abc');
  assert.equal(before.digest('HEX'), digest);
  const flushed = once(before, 'data');
  before.end();
  assert.equal((await flushed)[0].toString('hex'), digest);

  const after = createHash('sha256');
  const emitted = once(after, 'data');
  after.end('abc');
  (await emitted)[0].fill(0);
  assert.equal(after.digest('hex'), digest);
  const cached = createHash('sha256').update('abc')[kHandle];
  cached.digest().fill(0);
  assert.equal(cached.digest('HEX'), digest);
  assert.equal(cached.digest('base64'), Buffer.from(digest, 'hex').toString('base64'));
  assert.deepEqual(cached.digest('not-an-encoding'), Buffer.from(digest, 'hex'));

  const forwarded = createHash('sha256');
  forwarded[kHandle] = {
    update(data, encoding) {
      assert.equal(encoding, undefined);
      return true;
    },
    digest(encoding) { return encoding; },
  };
  assert.equal(forwarded.update('a').digest('base64'), 'base64');

  const failing = createHash('sha256');
  let updates = 0;
  failing[kHandle] = {
    update() { updates++; return false; },
    digest() { assert.fail('failed update must not flush'); },
  };
  assert.throws(() => failing.update('abc'), { code: 'ERR_CRYPTO_HASH_UPDATE_FAILED' });
  const failure = once(failing, 'error');
  failing.end('abc');
  assert.equal((await failure)[0].code, 'ERR_CRYPTO_HASH_UPDATE_FAILED');
  assert.equal(updates, 2);
  console.log('NODE_HASH_HANDLE_PASS');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
