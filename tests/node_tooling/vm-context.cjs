const assert = require('node:assert/strict');
const vm = require('node:vm');

const a = vm.createContext({ seed: 20 });
const b = vm.createContext({ seed: 18 });
assert.ok(vm.isContext(a) && vm.isContext(b));
const script = new vm.Script('globalThis.c5VmCounter = (globalThis.c5VmCounter ?? seed) + 2; [c5VmCounter, []]', {
  filename: 'c5-vm-context.js',
});
const first = script.runInContext(a);
const second = script.runInContext(a);
const separate = script.runInContext(b);
console.error(JSON.stringify({
  first: first[0], second: second[0], separate: separate[0],
  aVisibleAfterRuns: a.c5VmCounter, bVisibleAfterRun: b.c5VmCounter,
  hostPrototypeReused: Object.getPrototypeOf(first[1]) === Array.prototype,
  contextPrototypesShared: Object.getPrototypeOf(first[1]) === Object.getPrototypeOf(separate[1]),
}));
assert.equal(first[0], 22);
assert.equal(second[0], 24);
assert.equal(separate[0], 20);
assert.equal(a.c5VmCounter, 24);
assert.equal(b.c5VmCounter, 20);
assert.equal(globalThis.c5VmCounter, undefined);
assert.notEqual(Object.getPrototypeOf(first[1]), Array.prototype, 'sandbox reused host Array.prototype');
assert.notEqual(Object.getPrototypeOf(first[1]), Object.getPrototypeOf(separate[1]), 'contexts share Array.prototype');
assert.equal(Object.getPrototypeOf(first[1]), Object.getPrototypeOf(second[1]));
console.log(JSON.stringify({ first: first[0], second: second[0], separate: separate[0], distinctPrototypes: true }));
