'use strict';
const assert = require('node:assert/strict');
const { BroadcastChannel, receiveMessageOnPort } = require('node:worker_threads');
const closed = new BroadcastChannel('getter-close');
assert.equal(closed.postMessage({ get data() { closed.close(); return 1; } }), undefined);
const sender = new BroadcastChannel('getter-reopen');
let receiver;
try {
  sender.postMessage({
    get data() {
      sender.close();
      receiver = new BroadcastChannel('getter-reopen');
      return 2;
    },
  });
  assert.deepEqual(receiveMessageOnPort(receiver), { message: { data: 2 } });
  assert.equal(receiveMessageOnPort(receiver), undefined);
} finally {
  sender.close();
  receiver?.close();
}
console.log('NODE_BROADCAST_GETTER_PASS');
