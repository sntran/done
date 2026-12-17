'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

async function main() {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'file-times-'));
  try {
    const file = path.join(directory, 'original');
    const moved = path.join(directory, 'renamed');
    fs.writeFileSync(file, 'first');
    const handle = await fs.promises.open(file, 'r+');
    try {
      fs.renameSync(file, moved);
      fs.writeFileSync(file, 'replacement');
      fs.utimesSync(file, 1700000000, 1700000001);
      fs.futimesSync(handle.fd, 1700000002, 1700000003);
      assert.equal(fs.statSync(moved).mtimeMs, 1700000003000);
      await handle.utimes(1700000004, 1700000005);
      const current = await handle.stat();
      assert.equal(current.atimeMs, 1700000004000);
      assert.equal(current.mtimeMs, 1700000005000);
      assert.equal(fs.statSync(file).mtimeMs, 1700000001000);
    } finally { await handle.close(); }
  } finally { fs.rmSync(directory, { recursive: true, force: true }); }
  console.log('NODE_FILE_TIMES_PASS');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
