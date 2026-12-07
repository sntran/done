'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'done-json-loader-'));
try {
  for (const [name, value] of [['metadata.json', { using: 'using JSON as data', value: 42 }], ['package.json', { name: 'fixture', description: 'using modules', version: '1.0.0' }], ['primitive.json', 'using'], ['bom.json', { using: ['text', 42] }]]) {
    const file = path.join(root, name);
    fs.writeFileSync(file, (name === 'bom.json' ? '\uFEFF' : '') + JSON.stringify(value));
    assert.deepEqual(require(file), value);
    assert.equal(require(file), require(file));
  }
  const bad = path.join(root, 'bad.json');fs.writeFileSync(bad, '{"using":');
  assert.throws(() => require(bad), SyntaxError);
} finally { fs.rmSync(root, { recursive: true, force: true }); }
console.log('NODE_JSON_REQUIRE_PASS');
