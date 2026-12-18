const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { internalBinding } = require("internal/test/binding");
const binding = internalBinding("fs");

async function main() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "done-dirents-"));
  const file = path.join(root, "plain");
  const missing = path.join(root, "missing");
  const original = binding.readdir;
  const options = { withFileTypes: true };
  try {
    fs.writeFileSync(file, "");
    fs.mkdirSync(path.join(root, "directory"));
    fs.symlinkSync("plain", path.join(root, "link"));

    const [names, types] = original(root, "utf8", true);
    assert.deepEqual(names, ["directory", "link", "plain"]);
    assert.deepEqual(types, [
      fs.constants.UV_DIRENT_DIR,
      fs.constants.UV_DIRENT_LINK,
      fs.constants.UV_DIRENT_FILE,
    ]);
    assert.deepEqual(original(root, "utf8", false), names);

    await new Promise((resolve, reject) => {
      fs.readdir(root, function (error, result) {
        "use strict";
        if (error) return reject(error);
        assert.equal(this, undefined);
        assert.deepEqual(result, names);
        resolve();
      });
    });

    let calls = 0;
    let removeName = false;
    function unknown(result) {
      if (removeName) result[0][0] = "missing";
      result[1].fill(fs.constants.UV_DIRENT_UNKNOWN);
      return result;
    }
    binding.readdir = (directory, encoding, withFileTypes, req) => {
      calls++;
      if (!req) return unknown(original(directory, encoding, withFileTypes));
      const complete = req.oncomplete;
      req.oncomplete = (error, result) => {
        if (error) complete(error);
        else complete(null, unknown(result));
      };
      original(directory, encoding, withFileTypes, req);
    };

    function assertTypes(entries) {
      assert.deepEqual(entries.map((entry) => String(entry.name)), names);
      assert(entries.every((entry) => entry instanceof fs.Dirent));
      assert(entries[0].isDirectory());
      assert(entries[1].isSymbolicLink());
      assert(entries[2].isFile());
    }

    assertTypes(fs.readdirSync(root, options));
    const pending = new Promise((resolve, reject) => {
      fs.readdir(root, options, (error, entries) => {
        if (error) reject(error);
        else resolve(entries);
      });
    });
    options.withFileTypes = false;
    assertTypes(await pending);
    assert.equal(calls, 2);

    removeName = true;
    assert.throws(() => fs.readdirSync(root, { withFileTypes: true }), {
      code: "ENOENT",
      path: missing,
      syscall: "lstat",
    });
    await new Promise((resolve, reject) => {
      fs.readdir(root, { withFileTypes: true }, (error) => {
        try {
          assert.equal(error.code, "ENOENT");
          assert.equal(error.path, missing);
          assert.equal(error.syscall, "lstat");
          resolve();
        } catch (error) {
          reject(error);
        }
      });
    });

    assert.throws(() => fs.readdirSync(file, { withFileTypes: true }), {
      code: "ENOTDIR",
      syscall: "scandir",
      path: file,
    });
    binding.readdir = original;
    await assert.rejects(fs.promises.readdir(file, { withFileTypes: true }), {
      code: "ENOTDIR",
      syscall: "scandir",
      path: file,
    });
  } finally {
    binding.readdir = original;
    fs.rmSync(root, { recursive: true, force: true });
  }
}
main().then(() => console.log("NODE_FS_DIRENTS_PASS"), (error) => {
  console.error(error);
  process.exitCode = 1;
});
