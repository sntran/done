'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { execFileSync } = require('node:child_process');
const Module = require('node:module');
const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'done-module-paths-'));
const previous = process.env.NODE_PATH;
try {
  const first = path.join(directory, 'first');
  const second = path.join(directory, 'second');
  fs.mkdirSync(first); fs.mkdirSync(second);
  fs.writeFileSync(path.join(second, 'done-global-fixture.cjs'), 'module.exports=42;');
  process.env.NODE_PATH = [first, '', second, ''].join(path.delimiter);
  Module._initPaths();
  assert.deepEqual(Module.globalPaths.slice(0, 2), [first, second]);
  assert.equal(Module.globalPaths.includes(''), false);
  assert.equal(require('done-global-fixture.cjs'), 42);
  assert.equal(require.resolve.paths('done-global-fixture.cjs').includes(second), true);
  // A retained module can still resolve outside a parent directory after
  // that directory is deleted. The normalized target remains on disk.
  const parent = path.join(directory, 'removed-parent');
  fs.mkdirSync(parent);
  const sibling = path.join(directory, 'sibling.cjs');
  fs.writeFileSync(sibling, 'module.exports={answer:42};');
  fs.writeFileSync(path.join(parent, 'entry.cjs'), "module.exports=request=>require(request);");
  const siblingExports = require(sibling);
  const retainedRequire = require(path.join(parent, 'entry.cjs'));
  fs.rmSync(parent, {recursive:true});
  assert.equal(retainedRequire('../sibling.cjs'), siblingExports);
  assert.equal(retainedRequire('./../sibling.cjs'), siblingExports);
  const copy = path.join(directory, process.platform === 'win32' ? 'renamed.exe' : 'renamed');
  fs.copyFileSync(process.execPath, copy);
  fs.chmodSync(copy, 0o755);
  const script = path.join(directory, 'entry.cjs');
  fs.writeFileSync(script, "process.stdout.write(String(require('done-global-fixture.cjs')));");
  assert.equal(execFileSync(copy, [script], { encoding: 'utf8', timeout: 15000 }), '42');
  assert.equal(execFileSync(copy, ['-p', '6*7'], { encoding: 'utf8', timeout: 15000 }), '42\n');
} finally {
  if (previous === undefined) delete process.env.NODE_PATH; else process.env.NODE_PATH = previous;
  Module._initPaths();
  fs.rmSync(directory, { recursive: true, force: true });
}
console.log('NODE_MODULE_PATHS_PASS');
