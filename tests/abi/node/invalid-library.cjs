'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

if (process.argv[2] === '--denied') {
  const filename = process.argv[3];
  assert.throws(() => process.dlopen({ exports: {} }, filename), error => {
    assert.equal(error.name, 'NotCapable');
    assert.match(error.message, /Requires ffi access/);
    assert.notEqual(error.code, 'ERR_DLOPEN_FAILED');
    return true;
  });
  console.log('NODE_NATIVE_ADDON_FFI_DENIED_PASS');
} else {
  assert.equal(process.platform, 'linux');
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'node-native-addon-'));
  try {
    const truncated = path.join(directory, 'truncated.node');
    const invalid = path.join(directory, 'invalid.node');
    fs.writeFileSync(truncated, Buffer.from([0x7f, 0x45, 0x4c, 0x46]));
    fs.writeFileSync(invalid, Buffer.alloc(128, 0x41));
    for (const [filename, reason] of [
      [truncated, /file too short|Exec format error/],
      [invalid, /invalid ELF header|Exec format error/],
    ]) {
      for (const load of [
        () => require(filename),
        () => process.dlopen({ exports: {} }, filename),
      ]) {
        assert.throws(load, error => {
          assert.equal(Object.getPrototypeOf(error), Error.prototype);
          assert.equal(error.code, 'ERR_DLOPEN_FAILED');
          assert.ok(error.message.includes(filename));
          assert.match(error.message, reason);
          return true;
        });
      }
      assert.equal(require.cache[filename], undefined);
    }
    assert.throws(() => require(path.join(directory, 'missing.node')), {
      code: 'MODULE_NOT_FOUND',
    });
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
  console.log('NODE_NATIVE_ADDON_BAD_HEADER_PASS');
}
