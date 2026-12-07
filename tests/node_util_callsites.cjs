'use strict';
const assert = require('node:assert/strict');
const util = require('node:util');
for (const port of [undefined, null, 0, 80]) {
  const err = util._exceptionWithHostPort(-1, 'connect', '127.0.0.1', port);
  assert.equal(err.code, 'EPERM');
  assert.equal(err.errno, -1);
  assert.equal(err.syscall, 'connect');
  assert.equal(err.address, '127.0.0.1');
  assert.equal(err.port, port || undefined);
  assert.ok(!err.stack.includes('at Object._exceptionWithHostPort'));
}
const err = util._errnoException(-2, 'open');
assert.equal(err.code, 'ENOENT');
assert.equal(err.syscall, 'open');
assert.equal(err.errno, -2);
assert.ok(!err.stack.includes('at Object._errnoException'));
function capture(options) { return util.getCallSites(options); }
const prepare = Error.prepareStackTrace;
const limit = Error.stackTraceLimit;
for (const options of [{}, { sourceMap: false }, { sourceMap: true }]) {
  const sites = capture(options);
  assert.ok(Array.isArray(sites));
  assert.equal(sites[0].functionName, 'capture');
  assert.equal(typeof sites[0].lineNumber, 'number');
  assert.equal(Error.prepareStackTrace, prepare);
  assert.equal(Error.stackTraceLimit, limit);
}
assert.equal(util.getCallSites(1).length, 1);
for (const value of [0, -1, 201, 1.5]) {
  assert.throws(() => util.getCallSites(value), { code: 'ERR_OUT_OF_RANGE' });
}
for (const value of ['1', true]) {
  assert.throws(() => util.getCallSites(value), { code: 'ERR_INVALID_ARG_TYPE' });
}
for (const options of [null, [], { sourceMap: 1 }]) {
  assert.throws(() => util.getCallSites(options), { code: 'ERR_INVALID_ARG_TYPE' });
}
console.log('NODE_UTIL_CALLSITES_PASS');
