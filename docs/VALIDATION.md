# Validation: QuickJS-first port

Verified on 2026-12-02, on Linux x86_64 under WSL2. Results apply to the
specific artifacts below. There is no working portable Deno executable.

| Check | Result |
| --- | --- |
| Build orchestration and mixed-archive contracts | 21/21 pass |
| Native Deno 2.9.8 with QuickJS | 17/17 smoke checks pass |
| Copied native Deno with its source hidden | Same 17/17 pass |
| Focused upstream module and snapshot cases | 4 passed individually |
| QuickJS C engine APE on Linux | Evaluation, exceptions and cyclic GC pass |
| Same engine APE on Windows | Two final strict checks pass; earlier Device Guard blocks |
| Compiler-generated Rust entry APE on Linux | Entry and thread checks pass |
| Bridged Rust ABI diagnostics on Linux x86_64 | 6/6 pass: entry, thread, flags, delivery, masks and pthread guards |
| Direct Rust ABI control | Signal flags, full mask initialization and pthread buffer guards fail |
| Direct Rust-musl/Cosmopolitan layout compatibility | Fails for signals/pthread attributes |
| Patched AWS-LC entropy backend | Buffer fill and failure-path checks pass |
| Full Deno/Cosmopolitan target build | Compiles to final link; fails on 13 platform symbols |

## Native Deno

```sh
make native
make verify-native
make verify-native-relocated
```

Artifact: `build/native-quickjs/deno` (unoptimized, host-native Linux ELF).

SHA-256:

```text
8ba25e42c9cd5aa76b03dc1c7817d7afc360999324c67edbe864bc6a1058195c
```

The verifier checks this against `build.json` before running and verifies
that it remains unchanged afterward. Its source-isolation mode copies the
binary and mounts an empty tmpfs over the source in a private child mount
namespace. It checks that the directory is empty before running the suite.
The host's source remains visible and unchanged.

The smoke suite checks TypeScript execution and relative ES modules,
arguments, promises/timers, allowed and denied file/environment/network
capabilities, HTTP serving/fetch, allowed and denied subprocesses, Node
Buffer/crypto/path, a WebAssembly export returning 42, exceptions and exit
status. The unmodified native build failed its Node crypto case; the tracked
import-edge retention patch makes that exact regression pass.

The resolved graph selects `deno_v8` QuickJS and v8x's `engine_quickjs` and
`link_quickjs`, with no rusty_v8 crate. The binary also defines `JS_Eval`,
`JS_NewRuntime`, `JS_RunGC` and the v8x facade's module-instantiation symbol.
Its version output's `v8 14.9.207.2-rusty` is a compatibility string.

The focused upstream test was run from `build/native-quickjs/source`:

```sh
cargo +1.95.0 test --locked -p deno_core --lib --no-default-features \
  --features quickjs,reactor-tokio,v8_use_custom_libcxx --jobs 1 \
  --target-dir ../../../target/native-quickjs \
  --config profile.dev.debug=0 --config profile.dev.incremental=false \
  test_lazy_load_esm_evaluates_pre_instantiated_sibling -- --nocapture
```

The same compiled test harness also passed `test_mods`,
`dynamic_imports_snapshot` and `import_meta_snapshot` under `modules::tests`.
The import-retention test expectation is backend-specific: QuickJS retains
its edge, V8 drops it, and the cloned accessor returns the original edge for
both. Four focused cases pass; the entire 482-test suite was not run.

## QuickJS engine APE

```sh
make probe
make verify-probe
make verify-probe-windows
```

Artifact: `build/engine-probe/quickjs-engine-probe.com`.

Rebuilt with Cosmocc 4.0.2-patched.6 from sntran/cosmopolitan. SHA-256:

```text
61e579f976b289b7bbd075e21f7836c9a765d156a4c0120852bfe41c57568010
```

This artifact passes strict Linux and Windows checks with unchanged bytes.
The earlier stock-4.0.2 artifact had SHA-256
`22e8a8f790684aa1d4847d98c22ca41fb354daea9f6e42d5c301528563660a68`.

Linux returned:

```json
{"kind":"engine-probe","engine":"quickjs-ng","evaluation":42,"exceptions":true,"gc":true,"os":"linux"}
```

The unavailable Rust-integration callback self-test exits 70 as intended.
This C-only probe does not validate Deno APIs, the full v8x facade or WAMR.
Earlier Windows attempts returned 199 with Device Guard's policy-block
message and no probe JSON. The final two checks returned zero and:

```json
{"kind":"engine-probe","engine":"quickjs-ng","evaluation":42,"exceptions":true,"gc":true,"os":"windows"}
```

The SHA-256 remained identical to Linux. The final passes validate this
specific engine probe on Windows; the earlier policy gate was intermittent.
They do not establish a working Deno runtime on Windows.

## Rust entry and libc boundary

```sh
rustup target add --toolchain 1.95.0 x86_64-unknown-linux-musl
make audit-abi
make probe-rust
```

The Rust-entry probe uses a normal `main`, including the compiler-generated
entry and standard-library initialization. It links through the same adapter
as the Deno experiment. Entry and thread checks return 42 on Linux.

Its signal case installs a handler with `SA_RESTART`, then queries the action
without raising a signal. Both libc calls return success, but the requested
flag is lost because the layouts differ:

```json
{"kind":"rust-entry-probe","signal":false,"set":0,"get":0,"expected_flag":268435456,"actual_flags":0}
```

This remains the result of the `--unbridged` control. `make probe-rust` now
uses the initial bridge and passes all six Linux x86_64 checks, including
real signal delivery and a pthread attribute buffer-overflow guard. The
bridged artifact SHA-256 is
`f1442bca9922178cbb7a9e66965e1eb2b650209fe5baa8ae48c49bad04d09dfa`.
See [bridge scope and verification](RUST-ABI.md).

The structure measurements independently report 152 versus
32 bytes for `sigaction`, 128 versus 8 bytes for `sigset_t`, and 56 versus
64 bytes for `pthread_attr_t`. See [porting details](PORTING.md).

## Scope and local records

The actual patched AWS-LC target archive was linked into a C probe. It filled
512 requested bytes without changing buffer guards. A separate build that
forces `getentropy` to fail printed the upstream error and terminated with
SIGABRT, without returning data. This checks the selected backend's interface
and failure behavior, not statistical randomness quality. The integration
driver records these checks in its result when the library is available.

`make ape-attempt` compiled the real target CLI and attempted one final link.
It exited 101 because Cosmopolitan lacks thirteen required symbols covering
epoll/eventfd, inotify, network helpers, extended attributes, `waitid` and
the real-time signal limit. [The exact list](PORTING.md#observed-final-link-failure)
and full local linker argument records identify the remaining platform work.
No executable was published, so no Deno APE runtime tests are claimed.

Build orchestration tests check locked QuickJS-only selection, rejected
backends, verified source derivation, patch application, failure cleanup,
environment overrides, archive extraction and link-argument preservation.
They are separate from execution tests.

Generated logs and provenance remain outside version control under `build/`:

- `native-quickjs/build.json`, `native-validation.json`, `relocated-validation.json`
- `core-module-test.log`
- `core-module-test-mods.log`, `core-module-additional.json`
- `engine-probe/probe.json`, `linux-verification.json`, `windows-verification.json`
- `abi-probe/result.json`, `rust-entry-probe/result.json`
- `ape-quickjs/inputs.json`, `build.log`, `result.json`, and link argument records

No native Deno APE, release package, cross-platform runtime support, npm/JSR
resolution, TLS validation, complete upstream conformance or deployment is
claimed. The engine probe and Rust-entry probe cannot substitute for those
acceptance gates.
