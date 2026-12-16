'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');

async function missingAccess(filename) {
  await assert.rejects(fs.access(filename), error => {
    assert.equal(error.code, 'ENOENT');
    assert.equal(error.path, filename);
    assert.equal(error.syscall, 'access');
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
  console.log('NODE_FS_ACCESS_ANCESTRY_PASS');
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
