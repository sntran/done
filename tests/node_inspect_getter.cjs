'use strict';
const assert = require('node:assert/strict');
const { inspect } = require('node:util');
function Container() {}
Container.prototype = Object.create(null);
assert.equal(inspect(new Container()), 'Container <[Object: null prototype] {}> {}');
const array = Object.setPrototypeOf([42], Object.create(null));
assert.equal(inspect(array), "Array <[Object: null prototype] {}> { '0': 42 }");
const error = new Error('broken');
error.stack = 'Error: broken\n    at location (demo.js:1:3)';
const object = { get failed() { throw error; } };
assert.equal(inspect(object), '{ failed: [Getter] }');
assert.equal(inspect(object, { getters: true }),
  '{\n  failed: [Getter: <Inspection threw (Error: broken\n      at location (demo.js:1:3))>]\n}');
assert.equal(inspect({ get x() { throw 'bad'; } }, { getters: true }),
  "{ x: [Getter: <Inspection threw ('bad')>] }");
console.log('NODE_INSPECT_GETTER_PASS');
