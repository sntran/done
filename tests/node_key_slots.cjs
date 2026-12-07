'use strict';
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { isKeyObject } = require('node:util').types;
const { MessageChannel, Worker } = require('node:worker_threads');
const { once } = require('node:events');
async function main() {
  const secret = crypto.createSecretKey(Buffer.alloc(16, 7));
  const { publicKey, privateKey } = crypto.generateKeyPairSync('rsa', { modulusLength: 1024 });
  const type = Object.getOwnPropertyDescriptor(crypto.KeyObject.prototype, 'type').get;
  const size = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(secret), 'symmetricKeySize').get;
  const asym = Object.getPrototypeOf(Object.getPrototypeOf(publicKey));
  for (const invalid of [undefined, null, 1, {}, Object.create(Object.getPrototypeOf(secret)), new Proxy(secret, {})]) {
    assert.equal(isKeyObject(invalid), false);
    for (const getter of [type, size, Object.getOwnPropertyDescriptor(asym, 'asymmetricKeyType').get, Object.getOwnPropertyDescriptor(asym, 'asymmetricKeyDetails').get]) {
      assert.throws(() => getter.call(invalid), { code: 'ERR_INVALID_THIS' });
    }
  }
  assert.throws(() => size.call(publicKey), { code: 'ERR_INVALID_THIS' });
  assert.throws(() => new crypto.KeyObject('secret', {}), { code: 'ERR_INVALID_ARG_TYPE' });
  for (const key of [secret, publicKey, privateKey]) {
    assert.deepEqual(Reflect.ownKeys(key), []);
    const copies = [structuredClone(key)];
    const { port1, port2 } = new MessageChannel();
    try { port1.postMessage(key); copies.push((await once(port2, 'message'))[0]); }
    finally { port1.close(); port2.close(); }
    const worker = new Worker("require('node:worker_threads').parentPort.on('message',key=>require('node:worker_threads').parentPort.postMessage(key));", { eval: true });
    try { worker.postMessage(key); copies.push((await once(worker, 'message'))[0]); }
    finally { await worker.terminate(); }
    for (const copy of copies) {
      assert.equal(isKeyObject(copy), true);
      assert.deepEqual(Reflect.ownKeys(copy), []);
      assert.equal(copy.type, key.type);
      assert.equal(copy.equals(key), true);
      assert.deepEqual(copy, key);
      if (key.type === 'secret') assert.equal(crypto.createHmac('sha256', copy).update('payload').digest('hex'), crypto.createHmac('sha256', key).update('payload').digest('hex'));
      if (key.type === 'private') assert.equal(crypto.verify('sha256', Buffer.from('payload'), publicKey, crypto.sign('sha256', Buffer.from('payload'), copy)), true);
    }
  }
  console.log('NODE_KEY_SLOTS_PASS');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
