'use strict';
const assert = require('node:assert/strict');
const { inspect, types } = require('node:util');
const { internalBinding } = require('internal/test/binding');
const { JSStream } = internalBinding('js_stream');
const { streamBaseState, kReadBytesOrError, kArrayBufferOffset } = internalBinding('stream_wrap');

const handle = new JSStream();
const other = new JSStream();
const token = handle._externalStream;
assert.equal(handle.fd, -1);
assert.equal(handle.isStreamBase, true);
assert.notEqual(handle.getAsyncId(), other.getAsyncId());
assert.equal(Object.getPrototypeOf(token), null);
assert.equal(types.isExternal(token), true);
assert.equal(require('node:util/types').isExternal(Object.create(null)), false);
assert.equal(types.isExternal(new Proxy(token, {})), false);
assert.equal(types.isExternal(handle), false);
assert.notEqual(token, handle._externalStream);
assert.match(inspect(token), /^\[External: [0-9a-f]+\]$/);
assert.equal(inspect(token, { customInspect: false }), inspect(handle._externalStream));
assert.notEqual(inspect(token), inspect(other._externalStream));
handle.onreadstart = () => 7;
handle.onreadstop = () => 9;
assert.equal(handle.readStart(), 7);
assert.equal(handle.readStop(), 9);

const chunks = [];
handle.onread = function (data) {
  assert.equal(this, handle);
  const n = streamBaseState[kReadBytesOrError];
  if (data === undefined) {
    assert.ok(n < 0);
    chunks.push('end');
  } else {
    chunks.push(Buffer.from(data, streamBaseState[kArrayBufferOffset], n).toString());
  }
};
handle.readBuffer(Buffer.from('!abc!').subarray(1, 4));
handle.readBuffer(Buffer.from('xyz'));
handle.emitEOF();
assert.deepEqual(chunks, ['abc', 'xyz', 'end']);
assert.equal(handle.bytesRead, 6);
const { WriteWrap } = internalBinding('stream_wrap');
const request = new WriteWrap();
let completed = 0;
request.oncomplete = status => {
  assert.equal(status, 0);
  completed++;
};
handle.onwrite = function (req, buffers) {
  assert.equal(this, handle);
  assert.equal(req, request);
  assert.deepEqual(buffers, [Buffer.from('world')]);
  return 0;
};
assert.equal(handle.writeUtf8String(request, 'world'), 0);
assert.equal(handle.bytesWritten, 5);
handle.finishWrite(request, 0);
assert.equal(completed, 1);
console.log('NODE_JS_STREAM_PASS');
