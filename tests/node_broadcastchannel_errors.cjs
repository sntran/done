'use strict';

const assert = require('node:assert/strict');
const webBroadcastChannel = globalThis.BroadcastChannel;
const { BroadcastChannel, MessageChannel } = require('node:worker_threads');
assert.equal(globalThis.BroadcastChannel, webBroadcastChannel,
  'loading worker_threads must not replace the global constructor');

function missing(argument) {
  return { name: 'TypeError', code: 'ERR_MISSING_ARGS',
    message: `The "${argument}" argument must be specified` };
}

assert.throws(() => new BroadcastChannel(), missing('name'));
assert.throws(() => new BroadcastChannel(Symbol('name')), TypeError);
const channel = new BroadcastChannel(undefined);
try {
  assert.equal(channel.name, 'undefined');
  assert.throws(() => channel.postMessage(), missing('message'));
  channel.postMessage(undefined);
  assert.throws(() => channel.postMessage(Symbol('message')),
    { name: 'DataCloneError', code: 25, message: 'Symbol(message) could not be cloned.' });
  const pair = new MessageChannel();
  try {
    for (const value of [pair, { nested: pair.port1 }]) {
      assert.throws(() => channel.postMessage(value), {
        name: 'DataCloneError', code: 25,
        message: 'Object that needs transfer was found in message but not listed in transferList',
      });
    }
  } finally {
    pair.port1.close();
    pair.port2.close();
  }
  const fake = new Error('Unsupported object type');
  assert.throws(() => channel.postMessage({ get field() { throw fake; } }),
    error => error === fake);
  assert.throws(() => BroadcastChannel.prototype.postMessage.call({}, null), TypeError);
  assert.throws(() => BroadcastChannel.prototype.postMessage.call({}), TypeError);

  // A serializer can invoke user code. Its exception must retain its identity,
  // even if it resembles the error that Node's closed-state guard produces.
  const sentinel = new DOMException('Already closed', 'InvalidStateError');
  const message = { get value() { throw sentinel; } };
  let caught;
  try { channel.postMessage(message); } catch (error) { caught = error; }
  assert.equal(caught, sentinel);

  channel.close();
  channel.close();
  assert.throws(() => channel.postMessage(), missing('message'));
  const closed = { name: 'InvalidStateError', code: 11,
    message: 'BroadcastChannel is closed.' };
  const originalDOMException = globalThis.DOMException;
  try {
    globalThis.DOMException = function replacedDOMException() {
      throw new Error('mutable global DOMException must not be used');
    };
    assert.throws(() => channel.postMessage(undefined), closed);
  } finally {
    globalThis.DOMException = originalDOMException;
  }
  assert.throws(() => channel.postMessage(Symbol('message')), closed);
  let accessed = false;
  assert.throws(() => channel.postMessage({ get value() { accessed = true; } }), closed);
  assert.equal(accessed, false, 'closed channels must not serialize the message');
} finally {
  channel.close();
}

// Deno's separate Web API keeps its WebIDL argument errors and closed wording.
// Node exposes its Node constructor globally, so this control is candidate-only.
if (typeof Deno !== 'undefined' && webBroadcastChannel !== BroadcastChannel) {
  assert.throws(() => new webBroadcastChannel(), {
    name: 'TypeError',
    message: "Failed to construct 'BroadcastChannel': 1 argument required, but only 0 present",
  });
  const web = new webBroadcastChannel('web-control');
  try {
    assert.throws(() => web.postMessage(), {
      name: 'TypeError',
      message: "Failed to execute 'postMessage' on 'BroadcastChannel': 1 argument required, but only 0 present",
    });
    assert.throws(() => webBroadcastChannel.prototype.postMessage.call({}, null), TypeError);
    web.close();
    assert.throws(() => web.postMessage(null), {
      name: 'InvalidStateError', code: 11, message: 'Already closed',
    });
  } finally {
    web.close();
  }
}
console.log('BroadcastChannel argument and closed-state errors: pass');
