# done.com — dOne

**dOne**, read as **The One**, aims to package upstream Deno with official
[QuickJS](https://bellard.org/quickjs/) in an
[Actually Portable Executable](https://justine.lol/ape.html), using
[sntran's patched Cosmopolitan](https://github.com/sntran/cosmopolitan).
V8 is a later backend. It follows [BEAM.com](https://github.com/sntran/BEAM.com)
and [tailwind.com](https://github.com/sntran/tailwind.com).

## Current status

**Official Bellard QuickJS is required. QuickJS-ng is retired.**

The unmodified, pinned official QuickJS 2026-06-04 engine builds as a
size-optimized x86_64 APE. Evaluation, exceptions and cycle collection pass
on Linux and Windows with identical executable bytes. This is an engine
probe, **not a Deno runtime or a replacement for the official qjs shell**.

The earlier Deno experiment used v8x's patched QuickJS-ng backend. Its Linux
TypeScript, web API, package and CLI results are retained as historical
[capability evidence](docs/CAPABILITIES.md). They do not establish official
QuickJS support. The old binary is not exported or launched as done.com.

The full Deno build and export commands currently stop explicitly: the
locked v8x facade and its custom snapshots still require a port to official
QuickJS. See the [migration and size findings](docs/OFFICIAL-QUICKJS.md).

## Build and verify the official engine

The exercised build host is Debian x86_64 under WSL2. Python 3.12+ and Git
are required. The build downloads SHA-256-checked official QuickJS and
Cosmocc archives and extracts the compiler locally; no system packages or
security settings are changed.

```sh
make probe verify-probe
make verify-probe-windows     # optional, from WSL with cmd.exe and wslpath
make test
```

`make` defaults to the official engine probe. The executable and provenance
are written under `build/engine-probe/`. The Linux launcher is recorded in
its provenance; loading explicitly avoids WSL's automatic Windows executable
selection. Windows verification requires the same hash and OS detection.

To reproduce the Deno integration audit, also install a host C compiler:

```sh
make audit-engine
```

That audit intentionally exits nonzero while missing APIs or incompatible
signatures remain. Its checked inputs and diagnostics are recorded under
`build/official-quickjs/`. A matching symbol name alone is not ABI proof.

Inputs are pinned in [upstream.json](upstream.json). Source is freshly derived
from checked archives, including restoring modified files. Keep port changes
in [tracked patches](patches/README.md), not only in generated sources.

## Remaining work

Port v8x's FFI, runtime hooks and snapshot handling to official QuickJS;
then rebuild both the native snapshot generator and the Cosmopolitan target.
Repeat the runtime, source-hidden, permission, registry and tool suites before
restoring a done.com export. Full Deno support on Windows additionally needs
a portable Tokio reactor and ABI work. macOS, BSD, ARM64 and V8 remain
unverified. [Windows findings](docs/WINDOWS.md) retain the earlier diagnosis.

The previous 241 MiB artifact was an unoptimized development runtime. Simply
stripping it saved about 54 KiB. A small engine probe is not evidence that a
complete Deno runtime will fit in 1–3 MiB. Optimization and feature selection
must be measured against the same runtime capabilities after the engine port.

## Project files

- [Porting details](docs/PORTING.md), [validation](docs/VALIDATION.md) and the
  [implementation plan](docs/plans/quickjs-port.md) retain earlier milestones.
- [Rust ABI bridge](docs/RUST-ABI.md) and
  [Cosmopolitan fork audit](docs/COSMOPOLITAN-FORK.md) describe reusable work.
- [Examples](examples/README.md) are regression inputs for restoring the runtime.
- `make clean` prunes obsolete generated files while retaining active caches;
  `python3 scripts/clean.py` previews the changes.

## License

This project's code is licensed under [Apache-2.0](LICENSE). Dependency
licenses remain their respective owners' licenses; a complete distributable
license bundle is still release work.
