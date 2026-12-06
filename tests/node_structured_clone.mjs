import assert from 'node:assert/strict';
import { MessageChannel } from 'node:worker_threads';

// Every occurrence of an object must resolve to the same cloned object,
// including references through Map keys, Sets, sparse arrays and view buffers.
const buffer = new ArrayBuffer(32);
const view = new Uint16Array(buffer, 4, 3);
view[0] = 0x1234;
const data = new DataView(buffer, 3, 7);
const array = new Array(4);
const input = { buffer, view, data, array };
input.map = new Map([[view, input], ['buffer', buffer]]);
input.set = new Set([input, input.map]);
array[2] = array;
array.label = input.map;
const output = structuredClone(input);
assert.notEqual(output.buffer, buffer);
assert.equal(output.view.buffer, output.buffer);
assert.equal(output.data.buffer, output.buffer);
assert.equal(output.view.byteOffset, 4);
assert.equal(output.view.length, 3);
assert.equal(output.view[0], 0x1234);
assert.equal(output.data.byteOffset, 3);
assert.equal(output.data.byteLength, 7);
assert.equal(output.map.get(output.view), output);
assert.equal(output.map.get('buffer'), output.buffer);
assert.ok(output.set.has(output));
assert.ok(output.set.has(output.map));
assert.equal(output.array.length, 4);
assert.equal(0 in output.array, false);
assert.equal(output.array[2], output.array);
assert.equal(output.array.label, output.map);

const calls = [];
const getters = {
  get a() { calls.push('a'); return { get b() { calls.push('b'); return 1; } }; },
  get c() { calls.push('c'); delete this.last; return 2; },
  last: 3,
};
assert.deepEqual(structuredClone(getters), { a: { b: 1 }, c: 2 });
assert.deepEqual(calls, ['a', 'b', 'c']);
const sentinel = new Error('getter sentinel');
assert.throws(() => structuredClone({ get x() { throw sentinel; } }), error => error === sentinel);
assert.deepEqual(structuredClone({ [Symbol('ignored')]: () => {}, value: 42 }), { value: 42 });
const proto = {};
Object.defineProperty(proto, '__proto__', { value: { polluted: true }, enumerable: true });
const safe = structuredClone(proto);
assert.equal(Object.getPrototypeOf(safe), Object.prototype);
assert.ok(Object.hasOwn(safe, '__proto__'));
assert.equal(safe.polluted, undefined);
for (const value of [() => {}, new Proxy({}, {}), new WeakMap(), new WeakSet()]) {
  assert.throws(() => structuredClone(new Map([['value', value]])), { name: 'DataCloneError' });
}

const shared = new SharedArrayBuffer(8);
const sharedCopy = structuredClone(new Map([['shared', shared], ['view', new Uint8Array(shared)]]));
assert.equal(sharedCopy.get('view').buffer, sharedCopy.get('shared'));
sharedCopy.get('view')[0] = 42;
assert.equal(new Uint8Array(shared)[0], 42);

const { port1, port2 } = new MessageChannel();
let transferred;
const timeout = setTimeout(() => { throw new Error('Transferred port did not deliver a message'); }, 10000);
try {
  const payload = new Map();
  payload.set('port', port1);
  payload.set('self', payload);
  transferred = structuredClone(payload, { transfer: [port1] });
  assert.equal(transferred.get('self'), transferred);
  assert.equal(typeof transferred.get('port').postMessage, 'function');
  const message = new Promise(resolve => { port2.onmessage = event => resolve(event.data); });
  transferred.get('port').postMessage('through Map');
  assert.equal(await message, 'through Map');
} finally {
  clearTimeout(timeout);
  transferred?.get('port')?.close();
  port1.close();
  port2.close();
}
console.log('STRUCTURED_CLONE_PASS');
