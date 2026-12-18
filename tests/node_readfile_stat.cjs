'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const binding = require('internal/test/binding').internalBinding('fs');

async function main() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'done-stat-'));
  const name = path.join(dir, 'data');
  const data = Buffer.alloc(1024 * 1024 + 19);
  for (let i = 0; i < data.length; i++) data[i] = i % 251;
  const original = binding.fstat;
  let file;
  try {
    fs.writeFileSync(name, data);
    file = await fs.promises.open(name);
    const before = await file.stat();
    const fields = await binding.fstat(file.fd, false, binding.kUsePromises);
    assert.ok(fields instanceof Float64Array);
    assert.equal(fields[1], before.mode);
    assert.equal(fields[8], before.size);
    assert.equal(binding.fstat(file.fd, true)[8], BigInt(before.size));
    const prefix = await file.read(Buffer.alloc(17), 0, 17, null);
    assert.deepEqual(prefix.buffer, data.subarray(0, 17));
    let calls = 0;
    binding.fstat = async (fd, bigint, req) => {
      assert.equal(fd, file.fd);
      assert.equal(req, binding.kUsePromises);
      calls++;
      const fields = await original(fd, bigint, req);
      fields[8] = 0;
      return fields;
    };
    assert.deepEqual(await fs.promises.readFile(file), data.subarray(17));
    assert.equal(calls, 1);
    // Unknown length must distinguish a full destination from truncation.
    for (const delta of [0, -1]) {
      const other = await fs.promises.open(name);
      try {
        binding.fstat = async (fd, bigint, req) => {
          const fields = await original(fd, bigint, req);
          fields[8] = 0;
          return fields;
        };
        const buffer = Buffer.alloc(data.length + delta);
        const pending = other.readFile({ buffer });
        if (delta === 0) assert.deepEqual(await pending, data);
        else await assert.rejects(pending, { code: 'ERR_INVALID_ARG_VALUE' });
      } finally { await other.close(); }
    }
    binding.fstat = original;
    assert.equal((await file.stat()).size, data.length);
    assert.deepEqual(await fs.promises.readFile(name), data);
    assert.equal((await file.readFile()).length, 0);
  } finally {
    binding.fstat = original;
    if (file) await file.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
  console.log('NODE_READFILE_STAT_PASS');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
