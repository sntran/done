'use strict';
const assert = require('node:assert/strict');
const { types } = require('node:util');
const original = process.env;
const variable = 'DONE_NODE_ENVIRONMENT_CLONE_TEST';
const saved = process.env[variable];
const edge = variable + '_NUL';
const savedEdge = process.env[edge];
const savedToString = Object.getOwnPropertyDescriptor(original, 'toString')?.value;
try {
  let coerced = 0;
  process.env[''] = { toString() { coerced++; return 'ignored'; } };
  assert.equal(coerced, 1);
  assert.equal(process.env[''], undefined);
  assert.ok(delete process.env['']);
  process.env[variable + '=INVALID'] = 'ignored';
  assert.equal(process.env[variable + '=INVALID'], undefined);
  assert.ok(delete process.env[variable + '=INVALID']);
  process.env[edge + '\0ignored'] = 'prefix\0ignored';
  assert.equal(process.env[edge], 'prefix');
  assert.equal(process.env[edge + '\0ignored'], 'prefix');
  assert.ok(delete process.env[edge + '\0ignored']);
  assert.equal(process.env[edge], undefined);
  assert.throws(() => Object.defineProperty(process.env, variable, {
    value: Symbol('value'), enumerable: true, configurable: true, writable: true,
  }), TypeError);
  process.env[variable] = 'snapshot';
  process.env.toString = '';
  assert.equal(process.env.toString, '');
  assert.equal(types.isProxy(original), false);
  const value = structuredClone({ environment: original, map: new Map([[original, original]]) });
  assert.equal(value.environment[variable], 'snapshot');
  assert.equal(value.environment.toString, '');
  assert.equal(Object.getPrototypeOf(value.environment), Object.prototype);
  assert.equal(value.map.get(value.environment), value.environment);
  value.environment[variable] = 'changed copy';
  assert.equal(original[variable], 'snapshot');
  assert.throws(() => structuredClone(new Proxy(original, {})), { name: 'DataCloneError' });
  process.env = new Proxy({}, {});
  assert.ok(types.isProxy(process.env));
  assert.throws(() => structuredClone(process.env), { name: 'DataCloneError' });
  process.env = original;
  assert.equal(structuredClone(original)[variable], 'snapshot');
  console.log('NODE_ENVIRONMENT_CLONE_PASS');
} finally {
  process.env = original;
  if (savedToString === undefined) delete original.toString;
  else original.toString = savedToString;
  if (savedEdge === undefined) delete original[edge];
  else original[edge] = savedEdge;
  if (saved === undefined) delete original[variable];
  else original[variable] = saved;
}
