'use strict';
const assert = require('node:assert/strict');
const { MessageChannel, receiveMessageOnPort } = require('node:worker_threads');
const { once } = require('node:events');
const turn = () => new Promise(resolve => setImmediate(resolve));
async function main() {
  for (const waitBeforeReattach of [false, true]) {
    const { port1, port2 } = new MessageChannel();
    let staleCalls = 0;
    const stale = () => { staleCalls++; };
    let timer;
    try {
      port2.on('message', stale);
      await turn();
      port2.removeListener('message', stale);
      port2.removeListener('message', stale);
      const buffer = new ArrayBuffer(8);new Uint8Array(buffer)[0] = 42;
      port1.postMessage({ buffer }, [buffer]);
      assert.equal(buffer.byteLength, 0);
      if (waitBeforeReattach) await turn();
      const waiting = once(port2, 'message');
      const [message] = await Promise.race([waiting, new Promise((_, reject) => { timer = setTimeout(() => reject(Error('paused port lost its message')), 5000); })]);
      assert.equal(new Uint8Array(message.buffer)[0], 42);
      assert.equal(staleCalls, 0);
      port2.removeAllListeners('message');
      await turn();
      port1.postMessage(43);
      await turn();
      assert.deepEqual(receiveMessageOnPort(port2), { message: 43 });
    } finally { clearTimeout(timer);port1.close();port2.close(); }
  }
  console.log('NODE_MESSAGE_PAUSE_PASS');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
