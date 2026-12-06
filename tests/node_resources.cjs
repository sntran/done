'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

async function main() {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'done-disposal-'));
  const file = path.join(directory, 'fixture.txt');
  fs.writeFileSync(file, 'disposed file');
  try {
    let handle;
    {
      await using resource = await fs.promises.open(file, 'r');
      handle = resource;
      assert.equal(await resource.readFile('utf8'), 'disposed file');
    }
    assert.equal(handle.fd, -1);
    let calls = 0;
    const sentinel = new Error('body failed');
    await assert.rejects(async () => {
      await using resource = {
        async [Symbol.asyncDispose]() { await Promise.resolve(); calls++; },
      };
      throw sentinel;
    }, error => error === sentinel);
    assert.equal(calls, 1);
    assert.equal(typeof Symbol.dispose, 'symbol');
    assert.equal(typeof Symbol.asyncDispose, 'symbol');
    const descriptor = Object.getOwnPropertyDescriptor(Symbol, 'asyncDispose');
    assert.equal(descriptor.writable, false);
    assert.equal(descriptor.configurable, false);
    console.log('COMMONJS_RESOURCE_PASS');
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
