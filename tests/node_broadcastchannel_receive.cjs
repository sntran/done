"use strict";

const assert = require("node:assert/strict");
const { inspect } = require("node:util");
const { once } = require("node:events");
const { setImmediate } = require("node:timers/promises");
const { BroadcastChannel, receiveMessageOnPort } = require("node:worker_threads");

async function main() {
  const sender = new BroadcastChannel("sync-broadcast");
  const receiver = new BroadcastChannel(sender.name);
  const observer = new BroadcastChannel(sender.name);
  const closed = new BroadcastChannel(sender.name);
  const channels = [sender, receiver, observer, closed];
  let timeout;
  try {
    const prototype = BroadcastChannel.prototype;
    assert.throws(() => Reflect.get(prototype, "name", {}), { code: "ERR_INVALID_THIS" });
    for (const method of ["ref", "unref", "close", "postMessage"]) {
      assert.throws(() => Reflect.apply(prototype[method], {}, []), { code: "ERR_INVALID_THIS" });
    }
    assert.equal(inspect(closed.ref()), "BroadcastChannel { name: 'sync-broadcast', active: true }");
    const events = [];
    receiver.onmessage = (event) => events.push(event.data);
    closed.onmessage = () => assert.fail("closed recipient got an event");
    const observed = once(observer, "message");

    assert.equal(receiveMessageOnPort(receiver), undefined);
    const payload = { value: 1 };
    sender.postMessage(payload);
    sender.postMessage(undefined);
    sender.postMessage("deferred");
    payload.value = 2;

    assert.equal(receiveMessageOnPort(sender), undefined);
    // Synchronous consumption also works after a microtask, before deferred
    // event delivery, and does not take the other recipient's copy.
    await Promise.resolve();
    const first = receiveMessageOnPort(receiver);
    assert.deepEqual(first, { message: { value: 1 } });
    first.message.value = 3;
    assert.deepEqual(receiveMessageOnPort(receiver), { message: undefined });
    closed.close();
    closed.close();
    assert.equal(inspect(closed.ref()), "BroadcastChannel { name: 'sync-broadcast', active: false }");
    assert.throws(() => receiveMessageOnPort(closed), { code: "ERR_INVALID_ARG_TYPE" });

    timeout = setTimeout(() => assert.fail("broadcast events did not arrive"), 5000);
    const [observedEvent] = await observed;
    assert.deepEqual(observedEvent.data, { value: 1 });
    while (events.length === 0) await setImmediate();
    assert.deepEqual(events, ["deferred"]);
    assert.equal(receiveMessageOnPort(receiver), undefined);
  } finally {
    clearTimeout(timeout);
    for (const channel of channels) channel.close();
  }
}

main().then(() => console.log("BroadcastChannel receive queue passed"), (error) => {
  process.exitCode = 1;
  console.error(error);
});
