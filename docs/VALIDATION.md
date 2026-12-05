# Validation: official QuickJS dOne

Verified on 2026-12-04 on Debian Linux x86_64 under WSL2. These results apply to
the exact artifacts below. The runtime uses official Bellard QuickJS with
[tracked embedder/correctness patches](OFFICIAL-QUICKJS.md); QuickJS-ng is
retired.

## Results

| Check                                                           | Result                                                                   |
| --------------------------------------------------------------- | ------------------------------------------------------------------------ |
| Build, source restoration, launcher and mixed-archive contracts | 49 pass                                                                  |
| Official C adapter, AddressSanitizer with leak detection        | 46 pass                                                                  |
| Focused Rust lifetime/ownership cases                           | 18 pass: 7 isolate, 2 context, 9 WASM                                    |
| Rust ABI/TLS diagnostics on Linux                               | 18 optimized and 18 unoptimized pass                                     |
| Native Deno CLI                                                 | 17/17 runtime checks pass                                                |
| Relocated native CLI, all upstream sources hidden               | 17/17 pass                                                               |
| Native practical workloads, sources hidden and fresh cache      | 15/15 pass                                                               |
| Optimized Cosmopolitan APE                                      | 17/17 runtime checks pass                                                |
| Relocated APE, all upstream sources hidden                      | 17/17 pass                                                               |
| APE practical workloads, sources hidden and fresh cache         | 15/15 pass                                                               |
| Actual linked AWS-LC 0.40.0 and 0.46.0 archives                 | Four entropy success/failure checks pass                                 |
| Repeated default build                                          | Zero new links; identical SHA-256; entropy and 17+17 checks pass         |
| Official engine-only probe                                      | Evaluation, exceptions and cyclic GC pass on Linux and Windows           |
| Portable reactor/socket boundary                               | 144 checks pass on Windows and Linux; 127 reactor checks under sanitizers |
| Full local APE on Windows                                       | 10/10 pass on native storage and WSL share, identical Linux/Windows bytes         |

The runtime suite checks scripts, relative modules and arguments, promises and
timers, permitted/denied file, environment, network and process access, HTTP,
self-spawning, Node Buffer/crypto/path, WebAssembly, exceptions and exit status.
The practical suite also checks real TypeScript diagnostics (including TS2322),
CLI tools/tests, task executable identity, HTTPS certificate validation, fresh
npm/JSR imports, signals, filesystem watching and a separate HTTP client.

## Exported APE

`dist/done.com`: **87,439,996 bytes (83.39 MiB)**.

```text
2b6063b08ca926fa73bb79c99228772cd3f556361323a4e8979597669a4a6c0f
```

The retired unoptimized NG artifact was 253,106,812 bytes (241.38 MiB). This
build is **65.45% smaller**, while carrying the Deno CLI, compiler and runtime.
Bellard's standalone qjs executable is 3,320,398 bytes; it carries different
facilities and broader verified OS/architecture support. No speed comparison is
claimed.

The export is a development APE with `MZqFpD` magic, built from Deno 2.9.8,
Bellard QuickJS 2026-06-04, Rust 1.95.0 and Cosmocc 4.0.2-patched.6. TypeScript
is 6.0.3. `--version` reports the actual Bellard engine. The V8 compatibility
field in `Deno.version` remains part of the facade.

```sh
make build
make capabilities-source-hidden
python3 scripts/run.py run examples/hello.ts reader
```

`make build` gates export on successful link, version, entropy and runtime
checks, then runs the relocated/source-hidden suite. Link fingerprints include
the TLS decoder/outliner and portable C source/header inputs. Changed prepared
sources are restored; unchanged files retain their timestamps/inodes so Cargo
can reuse its outputs. A repeated default build performed zero new links,
retested the actual crypto libraries and reproduced this exact artifact hash.
A behavioral failure no longer discards a valid binary/library identity; a
cached retry still reruns all entropy and runtime checks.

## Source independence and provenance

Relocation copies the executable, checks its hash, and mounts empty tmpfs
filesystems over the Deno source, v8x facade and QuickJS source directories in a
private user/mount namespace. The bytecode cache is disabled. The host's source
trees remain visible after the child exits. Practical workload checks also hide
all three source trees and use a fresh Deno cache, including actual registry
downloads. They validate the embedded typechecker and lazy modules.

`dist/manifest.json` binds the export to its engine/source pins and digest.
Detailed records are generated locally:

- `build/ape-quickjs/inputs.json`, `result.json` and `link-config.json` record
  source/dependency/tool pins, patched inputs, flags and the LLVM TLS decoder.
- `build/ape-quickjs/ape-relocated-validation.json` records the copied artifact,
  hidden source directories and all 17 checks.
- `build/source-hidden-capabilities.json` records all 15 APE workloads and the
  exact executable hash; the native counterpart is
  `build/native-source-hidden-capabilities.json`.
- `build/official-adapter-test/asan-result.json` records the 46 C checks.
- `build/rust-entry-probe/result.json` and `bridge-optimized-result.json` record
  the 18-case ABI/TLS runs in each profile.

The native diagnostic ELF is 407,756,376 bytes, with unoptimized Rust code. It
is not the distribution artifact:

```text
de18e1d1529acb61a67e4ae35dfa9e086596ebf96d1805d04741ef70f2792e98
```

## Limits

These are bounded behavioral cases, not complete Deno/V8 or ecosystem
conformance. V8-specific stack/error behavior, REPL lexical redeclarations and
heap inspection/accounting still differ. Inspector/coverage, native npm addons,
FFI, WebGPU, workers, WebSocket and `deno compile` remain outside acceptance.
WAMR native store/module/instance handles retain their existing thread lifetime;
their JS-owning payloads now release before runtime destruction. Long-running
memory/stability behavior and a full dependency license bundle remain release
work. Assertions were not disabled to make teardown pass.

The Windows direct-TLS crash and subsequent Tokio startup failures are fixed.
Ten basic full-runtime cases pass from both native storage and the WSL share,
using this exact Linux-verified artifact. They cover startup/evaluation,
TypeScript, timers, Node/Web Crypto, WebAssembly and sync/async filesystem
operations. Independent Windows CI also passes these cases on its separately
built artifact. This is bounded Windows acceptance: wider network/process
APIs, Unix signal callbacks, raw syscalls, constants/errno translation and
Linux-target OS/path reporting remain incomplete. No security policy was
changed. macOS, BSD and ARM64 are unverified; V8 is deferred. See
[Windows findings](WINDOWS.md).

The [earlier NG validation](VALIDATION-QUICKJS-NG.md) is historical evidence and
must not be used to qualify current binaries.
