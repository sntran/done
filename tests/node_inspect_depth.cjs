'use strict';
const assert = require('node:assert/strict');
const { inspect } = require('node:util');

function chain(length) {
  const root = {};
  let node = root;
  for (let i = 0; i < length; i++) node = node.link = {};
  return { root, node };
}
const { root, node } = chain(100000);
assert.equal(inspect(root), '{ link: { link: { link: [Object] } } }');
const text = inspect(root, { depth: Infinity });
const count = text.match(/link:/g).length;
assert.ok(count > 500 && count < 10000, String(count));
assert.ok(text.includes('[Object: Inspection interrupted prematurely. Maximum call stack size exceeded.]'));
assert.equal((text.match(/{/g) || []).length, (text.match(/}/g) || []).length);
const long = chain(550);
long.node.link = 42;
assert.ok(inspect(long.root, { depth: null }).includes('link: 42'));
let middle = long.root;
for (let i = 0; i < 420; i++) middle = middle.link;
long.node.link = middle;
const repeated = inspect(long.root, { depth: Infinity });
assert.ok(repeated.includes('<ref *1>'));
assert.ok(repeated.includes('[Circular *1]'));
let reads = 0;
Object.defineProperty(long.node, 'link', { get() { reads++; throw new Error('getter'); } });
inspect(long.root, { depth: null });
assert.equal(reads, 0);
const short = chain(80);
short.node.link = short.root;
const cycle = inspect(short.root, { depth: null });
assert.ok(cycle.startsWith('<ref *1>'));
assert.ok(cycle.includes('[Circular *1]'));
assert.equal(inspect({ link: 42 }), '{ link: 42 }');
console.log('NODE_INSPECT_DEPTH_PASS');
