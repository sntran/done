'use strict';
const assert = require('node:assert/strict');
const { types, isDeepStrictEqual } = require('node:util');
const cases = [
  ['isBooleanObject', new Boolean(true), 'String'],
  ['isNumberObject', new Number(1), 'Boolean'],
  ['isStringObject', new String('x'), 'Number'],
  ['isBigIntObject', Object(2n), 'Symbol'],
  ['isSymbolObject', Object(Symbol()), 'BigInt'],
  ['isDate', new Date(), 'RegExp'], ['isRegExp', /x/g, 'Date'],
  ['isMap', new Map(), 'Set'], ['isSet', new Set(), 'Map'],
  ['isMapIterator', new Map().entries(), 'Set Iterator'],
  ['isSetIterator', new Set().entries(), 'Map Iterator'],
  ['isWeakMap', new WeakMap(), 'WeakSet'], ['isWeakSet', new WeakSet(), 'WeakMap'],
  ['isArrayBuffer', new ArrayBuffer(0), 'SharedArrayBuffer'],
  ['isSharedArrayBuffer', new SharedArrayBuffer(0), 'ArrayBuffer'],
  ['isDataView', new DataView(new ArrayBuffer(1)), 'Map'],
  ['isArgumentsObject', (function () { return arguments; })(1), 'Object'],
];
for (const [predicate, value, spoof] of cases) {
  Object.defineProperty(value, Symbol.toStringTag, {
    get() { throw Error('type predicate executed a getter'); }, configurable: true,
  });
  assert.equal(types[predicate](value), true, predicate);
  assert.equal(types[predicate](new Proxy(value, {})), false, predicate + ' proxy');
  assert.equal(types[predicate]({ [Symbol.toStringTag]: spoof }), false, predicate + ' fake');
  Object.setPrototypeOf(value, null);
  assert.equal(types[predicate](value), true, predicate + ' prototype');
}
const boxed = new Boolean(true);
Object.setPrototypeOf(boxed, String.prototype);
Object.defineProperty(boxed, Symbol.toStringTag, { value: 'String' });
assert.equal(isDeepStrictEqual(boxed, new String('true')), false);
const toString = Object.prototype.toString;
try {
  Object.prototype.toString = () => { throw Error('mutable toString called'); };
  assert.equal(types.isMap(new Map()), true);
  assert.equal(types.isMap({}), false);
} finally { Object.prototype.toString = toString; }
console.log('NODE_TYPE_BRANDS_PASS');
