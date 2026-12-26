'use strict';
const assert = require('node:assert/strict');
const { inspect } = require('node:util');
const { pathToFileURL } = require('node:url');

const error = new Error();
const throwing = { enumerable: true, configurable: true, get() { throw error; } };
Object.defineProperties(error, { name: throwing, stack: throwing, cause: throwing });
assert.match(inspect(error), /cause: \[Getter\]/);
const nested = inspect({ get x() { throw error; } }, { getters: true, depth: Infinity });
assert.match(nested, /cause: \[Getter: <Inspection threw \(\[Circular \*1\]\)>\]/);
assert.equal((nested.match(/cause:/g) || []).length, 1);

const cwd = process.cwd;
try {
  process.cwd = () => '/tmp/project with spaces%here';
  const fake = new Error('example');
  fake.stack = [
    'Error: example',
    '    at loader (node:internal/modules/cjs/loader:2:3)',
    '    at user (node:internal/modules/cjs/not-a-builtin:2:3)',
    '    at ' + process.cwd() + '/script.cjs:1:2',
    '    at ' + pathToFileURL(process.cwd()) + '/script.mjs:1:2',
    '    at /tmp/node_modules/file.js:1:2',
  ].join('\n');
  const lines = inspect(fake, { colors: true }).split('\n');
  assert.match(lines[1], /^\x1b\[90m/);
  assert.equal(lines[2], '    at user (node:internal/modules/cjs/not-a-builtin:2:3)');
  assert.equal(lines[3], '    at \x1b[90m' + process.cwd() + '/\x1b[39mscript.cjs:1:2');
  assert.equal(lines[4], '    at \x1b[90m' + pathToFileURL(process.cwd()) + '/\x1b[39mscript.mjs:1:2');
  assert.equal(lines[5], '    at /tmp/node_modules/\x1b[4mfile.js:1:2\x1b[24m');
} finally { process.cwd = cwd; }

const trace = require('node:trace_events').createTracing({ categories: ['a', 'b'] });
assert.equal(inspect({ trace }, { depth: 0 }), '{ trace: Tracing {} }');
assert.equal(inspect({ trace }, { depth: 1 }), "{ trace: Tracing { enabled: false, categories: 'a,b' } }");
const expectedTrace = "Tracing { enabled: false, categories: 'a,b' }";
assert.equal(inspect(trace, { colors: true, compact: false, sorted: true }), expectedTrace);
assert.equal(trace[inspect.custom](1, {}), expectedTrace);
assert.equal(trace[inspect.custom](-1, {}), trace);
assert.equal(inspect(trace, { customInspect: false }), 'Tracing {}');
function named() {}
Object.defineProperty(named, 'name', { value: Symbol('named') });
assert.equal(inspect(named), '[Function: Symbol(named)]');
class Item { get [Symbol.toStringTag]() { return 'Space.Item'; } }
class Derived extends Item {}
assert.equal(inspect(new Item()), 'Space.Item {}');
assert.equal(inspect(new Derived()), 'Derived [Space.Item] {}');
console.log('NODE_INSPECT_ERRORS_PASS');
