'use strict';
const assert = require('node:assert/strict');
const { inspect, format } = require('node:util');
const target = { answer: 42 };
const proxy = new Proxy(target, {});
assert.equal(inspect(proxy), 'Proxy({ answer: 42 })');
assert.equal(inspect(new Proxy(proxy, {})), 'Proxy(Proxy({ answer: 42 }))');
assert.equal(inspect(proxy, { showProxy: true }), 'Proxy [ { answer: 42 }, {} ]');
assert.equal(inspect(proxy, { showProxy: true, depth: -1 }), 'Proxy [Array]');
const revoked = Proxy.revocable({}, {}); revoked.revoke();
assert.equal(inspect(revoked.proxy), '<Revoked Proxy>');
assert.equal(inspect(revoked.proxy, { showProxy: true }), '<Revoked Proxy>');
assert.equal(format('%s', revoked.proxy), '<Revoked Proxy>');
assert.equal(inspect(new Proxy(revoked.proxy, {})), 'Proxy(<Revoked Proxy>)');
const handler = {};
for (const name of ['getPrototypeOf', 'setPrototypeOf', 'isExtensible', 'preventExtensions', 'getOwnPropertyDescriptor', 'defineProperty', 'has', 'get', 'set', 'deleteProperty', 'ownKeys', 'apply', 'construct']) {
  handler[name] = () => { throw Error('inspection triggered ' + name); };
}
const trapped = new Proxy(target, handler);
assert.equal(inspect(trapped), 'Proxy({ answer: 42 })');
format('%s%o%O%c', trapped, trapped, trapped, trapped);
let customProxy;
const customTarget = { [inspect.custom](depth, options) {
  if (!options.showProxy) assert.equal(this, customProxy);
  return 'custom output';
} };
customProxy = new Proxy(customTarget, handler);
assert.equal(inspect(customProxy), 'custom output');
assert.match(inspect(customProxy, { showProxy: true }), /^Proxy \[/);
console.log('NODE_PROXY_INSPECTION_PASS');
