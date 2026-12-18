'use strict';
const assert = require('node:assert/strict');
const { callbackify } = require('node:util');

function sites(error) {
  const previous = Error.prepareStackTrace;
  try {
    Error.prepareStackTrace = (_, frames) => frames;
    return error.stack;
  } finally { Error.prepareStackTrace = previous; }
}

function verifyTick() {
  const tick = sites(new Error())[2];
  assert.equal(tick.getFunctionName(), 'processTicksAndRejections');
  assert.equal(tick.getTypeName(), 'process');
  assert.equal(tick.getMethodName(), null);
  assert.equal(tick.getThis(), undefined);
  assert.equal(tick.isToplevel(), false);
}

class Queue {}
function inspectReceiver() { return sites(new Error())[0]; }
const receiver = new Queue();
assert.equal(inspectReceiver.call(receiver).getTypeName(), 'Queue');
assert.equal(inspectReceiver.call(receiver).getFunction(), undefined);
function QueueTask() { return new Error().stack.split('\n')[1]; }
assert.match(QueueTask.call(receiver), /at Queue\.QueueTask\b/);
Object.defineProperty(QueueTask, 'name', { value: 'Queue.run' });
assert.match(QueueTask.call(receiver), /at Queue\.run\b/);
assert.equal(inspectReceiver().getTypeName(), null);
let count = 0;
process.nextTick(() => {
  verifyTick();
  count++;
});
callbackify(async () => { throw false; })(error => {
  assert.equal(error.code, 'ERR_FALSY_VALUE_REJECTION');
  assert.equal(error.reason, false);
  assert.match(error.stack.split('\n')[1], /at process\.processTicksAndRejections\b/);
  count++;
});
setImmediate(() => {
  process.nextTick(() => {
    verifyTick();
    assert.equal(count, 2);
    console.log('NODE_TICK_RECEIVER_PASS');
  });
});
