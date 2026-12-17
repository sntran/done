'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');

async function missingAccess(filename) {
  await assert.rejects(fs.access(filename), error => {
    assert.equal(error.code, 'ENOENT');
    assert.equal(error.path, filename);
    assert.equal(error.syscall, 'access');
    assert.match(error.stack, /at async Object\.access\b/);
    assert.match(error.stack, /at async (?:[\w.]+\.)?rejects\b/);
    assert.match(error.stack, /at async missingAccess\b/);
    assert.doesNotMatch(error.stack, /unrelatedAccess/);
    return true;
  });
}

async function unrelatedAccess() {
  await fs.access(__filename);
}

async function main() {
  const absent = path.join(__dirname, 'missing-access-target');
  await Promise.all([missingAccess(absent), unrelatedAccess()]);
  await assert.rejects(fs.access(__filename, 8), { code: 'ERR_OUT_OF_RANGE' });
  await assert.rejects(fs.access(__filename, () => {}), { code: 'ERR_INVALID_ARG_TYPE' });
  if (typeof Deno !== 'undefined') {
    // The adapter converts Buffer paths to strings. A user conversion error
    // must not be inspected or replaced during system-error stack capture.
    const original = new Error('conversion');
    Object.defineProperty(original, 'syscall', { get() { throw new Error('unexpected getter'); } });
    const file = Buffer.from(__filename);
    file.toString = () => { throw original; };
    await assert.rejects(fs.access(file), error => error === original);
  }
  console.log('NODE_FS_ACCESS_ANCESTRY_PASS');
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
