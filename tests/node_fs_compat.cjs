'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

async function main() {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'done-fs-'));
  const file = path.join(directory, 'fixture.txt');
  try {
    fs.writeFileSync(file, 'fixture');
    const info = fs.statfsSync(directory);
    const big = fs.statfsSync(directory, { bigint: true });
    const asynchronous = await fs.promises.statfs(directory);
    assert.ok(info.bsize > 0);
    assert.ok(info.blocks > 0);
    assert.equal(typeof info.blocks, 'number');
    assert.equal(typeof big.blocks, 'bigint');
    assert.equal(BigInt(info.bsize), big.bsize);
    assert.equal(asynchronous.bsize, info.bsize);
    for (const entries of [fs.readdirSync(directory, { withFileTypes: true }),
                           await fs.promises.readdir(directory, { withFileTypes: true })]) {
      assert.equal(entries.length, 1);
      assert.ok(entries[0] instanceof fs.Dirent);
      assert.equal(entries[0].name, 'fixture.txt');
      assert.ok(entries[0].isFile());
    }
    const dir = await fs.promises.opendir(directory);
    try { assert.ok(await dir.read() instanceof fs.Dirent); }
    finally { await dir.close(); }
    const reader = await fs.promises.open(file, 'r');
    try {
      for (const bad of [0, false, '', [], () => {}, { buffer: null, length: 0 }, { buffer: 1 }]) {
        // Validation must reject the returned promise, not throw to the caller.
        await assert.rejects(reader.read(bad, 0, 0, 0), { code: 'ERR_INVALID_ARG_TYPE' });
      }
      assert.equal((await reader.read(null)).buffer.length, 16384);
      for (const view of [new DataView(new ArrayBuffer(4)), new Uint16Array(2)]) {
        const result = await reader.read(view, { position: 1, length: 3 });
        assert.equal(result.buffer, view);
        assert.equal(result.bytesRead, 3);
        assert.equal(Buffer.from(view.buffer, 0, 3).toString(), 'ixt');
      }
    } finally { await reader.close(); }
    await assert.rejects(reader.read(0), { code: "EBADF" });
    const fd = fs.openSync(file, 'r');
    try {
      assert.equal(fs.readFileSync(fd, 'utf8'), 'fixture');
      assert.ok(fs.fstatSync(fd).isFile());
      const remaining = await new Promise((resolve, reject) => {
        fs.readFile(fd, (error, value) => error ? reject(error) : resolve(value));
      });
      assert.equal(remaining.length, 0);
      assert.ok(fs.fstatSync(fd).isFile());
    } finally { fs.closeSync(fd); }
    assert.throws(() => fs.readFile(file, { signal: 'invalid' }, () => {}), { code: 'ERR_INVALID_ARG_TYPE' });
    const controller = new AbortController();
    controller.abort('sentinel');
    await assert.rejects(fs.promises.readFile(file, { signal: controller.signal }), { name: 'AbortError', cause: 'sentinel' });
    await assert.rejects(fs.promises.writeFile(file, 'other', { signal: controller.signal }), { name: 'AbortError', cause: 'sentinel' });
    assert.equal(fs.readFileSync(file, 'utf8'), 'fixture');
    for (const schedule of [process.nextTick, setImmediate]) {
      for (let repeat = 0; repeat < 3; repeat++) {
        const handle = await fs.promises.open(file, 'r');
        try {
          const duringRead = new AbortController();
          schedule(() => duringRead.abort('during-read'));
          await assert.rejects(handle.readFile({ signal: duringRead.signal }), {
            name: 'AbortError', code: 'ABORT_ERR', cause: 'during-read',
          });
          assert.ok((await handle.stat()).isFile());
        } finally { await handle.close(); }
      }
    }
    console.log('NODE_FS_COMPAT_PASS');
  } finally { fs.rmSync(directory, { recursive: true, force: true }); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
