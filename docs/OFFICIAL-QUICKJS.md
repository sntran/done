# Official QuickJS migration and binary size

On 2026-12-02 the engine requirement changed to **official Bellard QuickJS
only**. QuickJS-ng is not an acceptable substitute. The earlier full Deno
prototype is historical evidence, not a current official-engine runtime.

## Implemented and verified

[upstream.json](../upstream.json) pins official QuickJS 2026-06-04 from
<https://bellard.org/quickjs/quickjs-2026-06-04.tar.xz>, SHA-256
`b376e839b322978313d929fd20663b11ba58b75df5a46c126dd19ea2fa70ad2a`.
[The source preparation](../scripts/quickjs.py) verifies the archive, derives
an unmodified working copy and restores changed or added files before use.
It does not compile the QuickJS-ng sources vendored by v8x.

`make probe verify-probe` builds the official engine with Cosmocc, `-Os`,
function/data sections and section garbage collection. The C probe tests:

- Evaluation of `6 * 7`.
- An exception's actual message value.
- Collection of 1,000 self-referencing objects, measured before and after GC.
- The unsupported closure-snapshot boundary using a real `JS_WriteObject`
  call on a function capturing a local variable.

The regular checks pass on Linux x86_64 and Windows x86_64 with the same
APE bytes. Windows execution detects `windows`; verification compares the
artifact hash before and after. No security policy is changed.

The probe is approximately 0.95 MiB. It includes no Deno CLI or APIs, qjs
REPL or std/os shell modules. It is not a smaller equivalent of the earlier
Deno runtime, nor a replacement for the official multiarchitecture qjs.
Exact bytes, hash, commands and results are in `build/engine-probe/probe.json`.

The old runtime has been moved locally from `dist/` to
`build/history/quickjs-ng-development/`. Its original code and evidence remain
in Git history. Runtime builds, exports and the normal launcher explicitly
reject that backend; `make` now defaults to the official engine probe.

## Why Deno does not build with this engine yet

The locked Deno 2.9.8 depends on v8x 149.4.0-rc.4. Its published crate embeds
patched QuickJS-ng, and its Rust FFI is written for that engine. Selecting
Deno's Cargo feature named `quickjs` therefore does **not** select official
QuickJS.

Run `make audit-engine` to reproduce the checks. It downloads the locked
v8x crate using the checksum from the verified Deno lockfile, never trusts
an existing Cargo source directory, and compares the official header with
all 140 indented Rust FFI function declarations. **45 declaration names are
absent.** This count includes a declaration outside the first extern block.

Three C compiler checks independently demonstrate incompatible signatures:

| Symbol | v8x declaration | Official QuickJS declaration |
| --- | --- | --- |
| `JS_NewClassID` | Runtime pointer and class-ID pointer | Class-ID pointer only |
| `JS_IsArray` | Value only, returning bool | Context and value, returning int |
| `JS_SetOpaque` | Returns int | Returns void |

These are sampled mismatches, not an exhaustive ABI audit. Shared structures,
boolean argument/return conventions, ownership and module callbacks also need
checking. A matching symbol name is insufficient.

The missing declarations include dynamic-import and import-meta hooks,
promise hooks/helpers, module state, weak-reference helpers, stack/error
hooks and v8x-specific global/heap inspection. The actual diagnostics and
complete list are in `build/official-quickjs/integration-audit.json`. The audit
intentionally exits nonzero while its checks fail.

v8x also changes the engine's bytecode serializer to retain closure cells,
native function state and host objects for Deno snapshots. Official QuickJS
rejects the probe's captured function with `unsupported object class`.
Writing a module's bytecode is not sufficient to serialize a bootstrapped
Deno runtime.

A scratch experiment applying the 92 v8x engine patches to official QuickJS
rejected 363 hunks with `git apply --reject`; allowing GNU patch fuzz still
left 138 failed hunks and did not produce compilable C. Those generated trees
are not engine inputs. A semantic port with tests is necessary.

## Size measurements and next work

The historical unoptimized runtime was **253,106,812 bytes** (241.38 MiB).
Its SHA-256 is
`d8143f0cb38bbbda37462c2ba38d58bf744d5b273a2838b7c7687cfa4b4fc381`.
Running the pinned Cosmopolitan strip tool on a copy produced 253,051,392
bytes, saving only **55,420 bytes**. Section measurements on that copy were:

| Section | Bytes | MiB |
| --- | ---: | ---: |
| `.text` | 176,148,480 | 167.99 |
| `.rdata` | 42,254,336 | 40.30 |
| `.data` | 34,648,064 | 33.04 |

The CLI snapshot input was 3,929,860 bytes (3.75 MiB). The executable's size
cannot be attributed primarily to the QuickJS engine or the snapshot.
The official multiarchitecture qjs executable in Bellard's linked release
is 3,320,398 bytes, but it does not carry the Deno runtime and toolchain.

The remaining sequence is:

1. Port the facade's FFI and required embedder hooks to official QuickJS.
   Keep a separate, checked engine adapter; do not copy the NG engine wholesale,
   provide fake successful hooks or relabel an NG binary.
2. Port and test snapshot generation/restoration, including closures and host
   objects. The host snapshot generator and target must use compatible official
   engine builds; existing NG snapshots must not be reused.
3. Build the real Deno CLI and repeat the historical runtime, source-hidden,
   permissions, npm/JSR, HTTP/TLS and developer-tool checks before enabling export.
4. Measure a size-optimized release with LTO, dead-section elimination and no
   debug information. Upstream already defines a size-oriented release profile;
   the 241 MiB result came from the development profile.
5. Attribute the remaining size to specific libraries/data before changing
   feature scope. Preserve functionality in the primary comparison and document
   any deliberately smaller runtime separately.

The full official Deno port and its optimized size are **not completed or
verified**. The small engine probe is the new baseline, not proof that the
full runtime's size problem has been solved.
