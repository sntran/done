'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

function checkResult(result, buffer, bytesRead) {
  assert.equal(Object.getPrototypeOf(result), null);
  assert.deepEqual(Object.keys(result), ['bytesRead', 'buffer']);
  assert.equal(result.buffer, buffer);
  assert.equal(result.bytesRead, bytesRead);
}

async function main() {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'done-filehandle-read-'));
  try {
    const file = path.join(directory, 'input');
    fs.writeFileSync(file, 'abcdef');
    const handle = await fs.promises.open(file, 'r');
    try {
      await assert.rejects(handle.stat.call({}), {
        code: 'ERR_INTERNAL_ASSERTION',
        message: /handle must be an instance of FileHandle/,
      });
      assert.ok((await handle.stat()).isFile());
      const untouched = Buffer.alloc(4);
      Object.defineProperty(untouched, 'byteLength', {
        get() { assert.fail('invalid positional offset read buffer.byteLength'); },
      });
      for (const offset of [Symbol('offset'), 1n]) {
        for (const length of [undefined, null, 1]) {
          await assert.rejects(handle.read(untouched, offset, length, 0), {
            code: 'ERR_INVALID_ARG_TYPE',
            name: 'TypeError',
          });
        }
      }

      const buffer = Buffer.alloc(4);
      checkResult(await handle.read(buffer, 0, 1, 0), buffer, 1);
      checkResult(await handle.read(buffer, 0, 0, 0), buffer, 0);
      checkResult(await handle.read(buffer, 0, 1, 6), buffer, 0);

      for (const read of [
        (view) => handle.read({ buffer: view, offset: 1, position: 2 }),
        (view) => handle.read(view, { offset: 1, position: 2 }),
        (view) => handle.read(view, 1, undefined, 2),
      ]) {
        const bytes = new Uint8Array(4);
        const view = new DataView(bytes.buffer);
        Object.defineProperty(view, 'byteLength', { value: 2 });
        checkResult(await read(view), view, 1);
        assert.deepEqual([...bytes], [0, 99, 0, 0]);
        await assert.rejects(handle.read(view, { offset: 1, length: 2 }), {
          code: 'ERR_OUT_OF_RANGE',
          name: 'RangeError',
        });
      }

      // Node's native read asserts on an inflated view. Check the safer
      // dOne rejection independently, never as a comparative reference pass.
      if (process.argv[2] === '--check-intrinsic-bounds') {
        const short = new Uint8Array(1);
        Object.defineProperty(short, 'byteLength', { value: 4 });
        await assert.rejects(handle.read(short, 0, 3, 0), { code: 'ERR_OUT_OF_RANGE' });
        assert.equal(short[0], 0);
      }

      const rejected = Buffer.alloc(4);
      const error = new Error('byteLength getter failed');
      Object.defineProperty(rejected, 'byteLength', { get() { throw error; } });
      await assert.rejects(handle.read(rejected, {}), (received) => received === error);
    } finally {
      await handle.close();
    }
    console.log('NODE_FILEHANDLE_READ_EDGES_PASS');
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
