'use strict';
const assert = require('node:assert/strict');
const { format, inspect } = require('node:util');
function detach(value) { return Object.setPrototypeOf(value, null); }
class Parcel { toString() { return 'attached'; } }
const p = new Parcel();
assert.equal(format('%s', p), 'attached');
assert.equal(format('%s', detach(p)), '[Parcel: null prototype] {}');
Object.defineProperty(Parcel, 'name', { value: 'Delivery', configurable: true });
assert.equal(inspect(p), '[Delivery: null prototype] {}');
Object.defineProperty(Parcel, 'name', { get() { throw Error('name getter'); } });
assert.equal(inspect(p), '[Parcel: null prototype] {}');
assert.equal(inspect(detach(Object.create(Parcel.prototype))), '[Object: null prototype] {}');
class Derived extends Parcel {}
assert.equal(inspect(detach(new Derived())), '[Object: null prototype] {}');
for (const Type of [ArrayBuffer, SharedArrayBuffer]) {
  const buffer = new Type(3);
  assert.equal(format(buffer), Type.name + ' { [Uint8Contents]: <00 00 00>, [byteLength]: 3 }');
  Object.defineProperty(buffer, 'byteLength', { value: 1, enumerable: true });
  assert.match(inspect(buffer), /\[byteLength\]: 1,\s+byteLength: 1/);
}
const view = new DataView(new ArrayBuffer(8), 2, 4);
assert.match(inspect(view), /\[byteLength\]: 4,\s+\[byteOffset\]: 2,\s+\[buffer\]: ArrayBuffer/);
let reads = 0;
Object.defineProperty(view, 'byteOffset', {
  get() { reads++; throw new Error('unavailable'); },
});
assert.match(inspect(view), /\[byteOffset\]: undefined/);
assert.equal(reads, 1);
assert.match(inspect(new Uint8Array(2), { showHidden: true }),
  /\[buffer\]: ArrayBuffer \{ \[byteLength\]: 2 \}/);
const ab = new ArrayBuffer(4);
const detached = new DataView(ab);
ab.transfer();
assert.match(inspect(detached), /\[byteLength\]: 0,\s+\[byteOffset\]: undefined/);
console.log('NODE_FORMAT_OWNER_PASS');
