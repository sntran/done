# Porting Deno to Cosmopolitan

## Source baseline

[Deno 2.9.8](https://github.com/denoland/deno/tree/fe7ed012d92c642fd8e5607ac5a45d517538b5c5)
is pinned in [upstream.json](../upstream.json). Its Rust toolchain is 1.95.0.
The initial environment has Rust 1.94.0 and Deno 2.6.10. No native source
build, Cosmopolitan build or cross-platform execution has been completed.

The pinned upstream CLI exposes mutually exclusive `v8` and `quickjs`
features. Its `deno_v8` facade selects rusty_v8 150.4.0 or v8x
149.4.0-rc.4. QuickJS would use Deno's own runtime and CLI through that
facade; it would not require implementing the Deno APIs from scratch.
Feature availability alone does not establish equivalent behavior.

## Build sequence

1. Choose the engine and build the pinned Deno on the host. Run the
   behavior checks against that exact binary. Keep this native baseline
   distinct from the portable artifact.
2. Prove the engine in a small Cosmopolitan program. Exercise script
   execution, exceptions, allocation/GC, threading and module loading.
   For V8, additionally exercise executable memory and JIT behavior.
3. Connect the upstream Rust runtime and CLI through a C entry point.
   Build and test x86_64 first. Use narrowly scoped source patches with
   recorded upstream context.
4. Make asynchronous I/O and permissions work on each operating system.
   Test denied operations as well as allowed ones.
5. Build aarch64 with Cosmopolitan's reserved registers respected in all
   linked code, including Rust std and the chosen engine. Assemble a
   single APE and run that exact file on each platform.
6. Add application packaging for `deno compile`, self-contained assets,
   distribution, dependency notices and signed releases after the runtime
   is validated.

## Porting boundaries

These are areas requiring investigation and changes, not implemented fixes:

- **Rust ABI:** tailwind.com builds Rust as a static library and translates
  selected libc calls for Cosmopolitan. Deno has a much larger surface.
  Linux constants, errno, struct layouts, TLS, pthreads and raw syscalls
  cannot be assumed portable simply because an archive links.
- **Engine:** V8 needs a Cosmopolitan-compatible platform layer and C++
  runtime, executable memory, signal handling, TLS and CPU-specific code.
  Its normal platform archives are not proof of APE compatibility. QuickJS
  reduces the JIT work but still needs validation of v8x, its C dependencies
  and Deno's engine assumptions.
- **Event loop:** Tokio/Mio and other dependencies select operating-system
  behavior at compile time. A Linux Rust target does not automatically
  turn that behavior into Cosmopolitan's runtime OS dispatch.
- **Snapshots:** upstream `cli/build.rs` rejects different host and target
  triples unless `DENO_SKIP_CROSS_BUILD_CHECK=1`. Skipping that check does
  not make a snapshot valid. The upstream `hmr` feature disables snapshots
  but can read extension sources from disk; it is not by itself a
  self-contained shipping solution.
- **Native libraries:** the dependency graph contains TLS/crypto, SQLite,
  FFI, N-API, WebGPU and more. Each must either work or have an explicit
  unsupported result. Native addons cannot be silently advertised as
  portable.
- **Packaging:** `deno compile`, executable discovery, dynamic libraries,
  process spawning, signals and update mechanisms must understand APE.
  The upstream updater must not replace the port with an OS-specific Deno.

## Acceptance

The initial smoke suite is a starting point, not a conformance suite.
It does not yet cover registry resolution, TLS certificates, workers,
WebSocket, filesystem watching, FFI, N-API, WebGPU, or compiled applications.

Before claiming support, run upstream tests relevant to each changed
subsystem and the same portable binary on every named OS and CPU. Record
the artifact SHA-256, platform, command and result. BSD versions and APE
loader requirements must be specified. Keep native baseline results,
Linux-only APE results and cross-platform results separate.
