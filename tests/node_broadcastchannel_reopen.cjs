"use strict";
const assert = require("node:assert/strict");
const { BroadcastChannel, Worker } = require("node:worker_threads");
new BroadcastChannel("closed-before-reopen").close();
const channel = new BroadcastChannel("reopened");
const worker = new Worker(`
  const assert = require("node:assert/strict");
  const { BroadcastChannel, parentPort } = require("node:worker_threads");
  const c = new BroadcastChannel("reopened");
  c.onmessage = (event) => {
    assert.deepEqual(event.data, { reply: 123 });
    c.close();
    parentPort.postMessage("reply-received");
  };
  parentPort.postMessage("worker-subscribed");
  c.postMessage(321);
`, { eval: true });
const diagnostics = [];
const deadline = setTimeout(() => {
  console.error(JSON.stringify({ diagnostics }));
  process.exitCode = 1;
  channel.close();
  worker.terminate();
}, 7000);
worker.on("message", (message) => {
  diagnostics.push(message);
});
worker.on("error", (error) => {
  clearTimeout(deadline);
  channel.close();
  console.error(error);
  process.exitCode = 1;
});
worker.on("exit", (code) => {
  clearTimeout(deadline);
  channel.close();
  if (process.exitCode === 1) return;
  assert.equal(code, 0);
  assert(diagnostics.includes("first-broadcast"));
  assert(diagnostics.includes("reply-received"));
  console.log("NODE_BROADCAST_REOPEN_PASS");
});
channel.onmessage = (event) => {
  assert.equal(event.data, 321);
  diagnostics.push("first-broadcast");
  // Serialize after the worker has subscribed. The getter closes the last
  // local channel, but the in-flight reply still belongs to the worker.
  channel.postMessage({
    get reply() {
      channel.close();
      return 123;
    },
  });
};
