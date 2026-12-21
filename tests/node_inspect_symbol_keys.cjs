'use strict';
const assert = require('node:assert/strict');
const { inspect } = require('node:util');
const same = Symbol('entry');
const other = Symbol('entry');
class Parent {}
class Child extends Parent {}
Object.defineProperty(Parent.prototype, same, { value: 'shadowed' });
Object.defineProperty(Parent.prototype, other, { value: 'retained' });
Object.defineProperty(Child.prototype, same, { value: 'visible' });
const text = inspect(new Child(), { showHidden: true });
assert.match(text, /visible/);
assert.match(text, /retained/);
assert.doesNotMatch(text, /shadowed/);
assert.equal(inspect('"\'${a}'), "'\"\\'${a}'");
console.log('NODE_INSPECT_SYMBOL_KEYS_PASS');
