'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { promisify } = require('node:util');

async function main() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'done-read-'));
  const file = path.join(dir, 'file');
  try {
    fs.writeFileSync(file, 'abcde');
    const missing = file + '-missing';
    const bad = { buffer: null };
    assert.throws(() => fs.readFileSync(missing, bad), { code: 'ERR_INVALID_ARG_TYPE' });
    assert.throws(() => fs.readFile(missing, bad, () => {}), { code: 'ERR_INVALID_ARG_TYPE' });
    await assert.rejects(fs.promises.readFile(missing, bad), { code: 'ERR_INVALID_ARG_TYPE' });
    await assert.rejects(fs.promises.readFile(file, {
      ...bad, signal: AbortSignal.abort(),
    }), { code: 'ERR_INVALID_ARG_TYPE' });
    const primitive = { buffer() { throw false; } };
    await assert.rejects(fs.promises.readFile(file, primitive), {
      name: 'TypeError', message: 'invalid_argument',
    });
    const limit = Error.stackTraceLimit;
    try {
      Error.stackTraceLimit = 0;
      let rejected = false;
      try { await fs.promises.readFile(file, primitive); }
      catch (reason) { rejected = true; assert.equal(reason, false); }
      assert.ok(rejected);
    } finally { Error.stackTraceLimit = limit; }
    const marker = new Error('factory failed (os error 2)');
    for (const read of [fs.readFileSync, promisify(fs.readFile), fs.promises.readFile]) {
      await assert.rejects(async () => read(file, { buffer() { throw marker; } }),
        error => error === marker);
      const bytes = Buffer.alloc(12, 0x21);
      const target = new DataView(bytes.buffer, bytes.byteOffset + 3, 7);
      const result = await read(file, { buffer: target });
      assert.equal(result.toString(), 'abcde');
      assert.equal(bytes.toString(), '!!!abcde!!!!');
      result[0] = 65;
      assert.equal(bytes[3], 65);
      const text = await read(file, {
        encoding: 'utf8',
        buffer(size) { assert.equal(size, 5); return bytes.subarray(3, 8); },
      });
      assert.equal(text, 'abcde');
      assert.equal(bytes.toString(), '!!!abcde!!!!');
      await assert.rejects(async () => read(file, { buffer: Buffer.alloc(4) }),
        { code: 'ERR_INVALID_ARG_VALUE' });
      await assert.rejects(async () => read(file, { buffer: () => null }),
        { code: 'ERR_INVALID_ARG_TYPE' });
    }
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
  console.log('NODE_READFILE_BUFFER_PASS');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
