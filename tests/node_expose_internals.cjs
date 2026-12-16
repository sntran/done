"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const Module = require("node:module");
const os = require("node:os");
const path = require("node:path");
const process = require("node:process");

const bare = "internal/test/binding";
const prefixed = `node:${bare}`;
const flag = "--expose-internals";
const mode = process.argv[2];
assert.ok(["hidden", "exposed", "deno-legacy"].includes(mode));

assert.equal(Object.hasOwn(globalThis, "internalBinding"), false);
assert.equal(Object.hasOwn(globalThis, "primordials"), false);
assert.equal(require("node:fs"), fs);

if (mode !== "exposed") {
  assert.equal(process.execArgv.includes(flag), false);
  assert.throws(() => require(prefixed), {
    code: "ERR_UNKNOWN_BUILTIN_MODULE",
  });
  assert.equal(Module.isBuiltin(bare), false);
  assert.equal(Module.isBuiltin(prefixed), false);
  assert.equal(Module.builtinModules.includes(bare), false);
  assert.equal(process.getBuiltinModule(bare), undefined);
  if (mode === "hidden") {
    assert.throws(() => require(bare), { code: "MODULE_NOT_FOUND" });
    assert.throws(() => require.resolve(bare), { code: "MODULE_NOT_FOUND" });
    assert.throws(() => require.resolve(prefixed), { code: "MODULE_NOT_FOUND" });
  } else {
    assert.equal(require(bare).internalBinding("uv"), process.binding("uv"));
  }
} else {
  assert.equal(process.execArgv.includes(flag), true);
  assert.equal((process.env.NODE_OPTIONS ?? "").includes(flag), false);
  const binding = require(bare);
  assert.equal(binding, require(prefixed));
  assert.equal(require.resolve(bare), bare);
  assert.equal(require.resolve(prefixed), prefixed);
  assert.equal(Module.isBuiltin(bare), true);
  assert.equal(Module.isBuiltin(prefixed), true);
  assert.equal(Module.builtinModules.includes(bare), true);
  assert.equal(process.getBuiltinModule(bare), binding);
  assert.equal(process.getBuiltinModule(prefixed), binding);

  assert.equal(binding.primordials.ArrayIsArray([]), true);
  for (const id of ["not_a_binding", "toString", "internal_only_test"]) {
    assert.throws(() => binding.internalBinding(id), {
      code: "ERR_INVALID_MODULE",
      message: `No such binding: ${id}`,
    });
  }

  const uv = binding.internalBinding("uv");
  assert.equal(uv, process.binding("uv"));
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "node-internals-"));
  try {
    const missing = path.join(directory, "missing");
    assert.throws(() => fs.accessSync(missing), {
      code: "ENOENT",
      errno: uv.UV_ENOENT,
      path: missing,
      syscall: "access",
    });
    assert.deepEqual(Object.getOwnPropertyDescriptor(uv, "UV_ENOENT"), {
      value: uv.UV_ENOENT,
      writable: false,
      enumerable: true,
      configurable: false,
    });
  } finally {
    fs.rmdirSync(directory);
  }
}
console.log(`node-expose-internals:${mode}`);
