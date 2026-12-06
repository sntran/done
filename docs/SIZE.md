# Executable size

The selected executable is **58,251,900 bytes (55.55 MiB)**, SHA-256
`a309605347baf21a1e1627548f9aa8ee5e0da2624952858dd5d58240d950af64`.
That is **27.83 MiB (33.4%) smaller** than the preceding 83.38 MiB export.

| Measured build | MiB |
| --- | ---: |
| Previous size-optimized full CLI, portable crypto | 83.38 |
| Full CLI with abort-on-panic, portable crypto | 72.56 |
| Initial compact runtime CLI | 55.45 |
| Current runtime with expanded Node compatibility | 55.55 |

| Installed section | Previous MiB | Compact MiB |
| --- | ---: | ---: |
| Machine code | 43.54 | 30.03 |
| Read-only data | 21.14 | 12.58 |
| Data, including unwind metadata | 18.65 | 12.89 |

The installed executable is the size target. A smaller download archive does
not make the installed program smaller. `make size` prints the byte count,
SHA-256 and PE section sizes without modifying the executable.

## Build profiles

The default `make build` selects the runtime CLI with size-optimized Rust,
`panic = "abort"`, compressed extension sources and optimized AWS-LC assembly.
JavaScript exceptions keep their normal behavior. A Rust panic terminates the
process; it is not a recoverable JavaScript exception. QuickJS assertions remain
enabled. Linker section garbage collection and removal of debug information
were already enabled before these changes.

The runtime profile retains implementations for execution, the REPL, tasks,
tests, type checking, package installation and npm/JSR resolution. Developer commands excluded from the runtime profile
are `bench`, `bundle`, `deploy`/`sandbox`, `doc`, `compile`, `desktop`, `coverage`,
`fmt`, `lint`, `init`/`create`, `jupyter`, `lsp`, `bump-version`, `publish`, `pack`
and self-upgrade. Help and completions omit them, and invoking one produces an
explicit error. `run fmt` still runs a script named `fmt`.

To include the developer command implementations, build explicitly with:

```sh
python3 scripts/ape.py --optimize --full-cli
```

The full CLI option does not enable Deno's separate self-upgrade feature.

The portable no-assembly crypto implementation remains an explicit diagnostic
option. Its upstream build requires optimization level zero:

```sh
python3 scripts/ape.py --optimize --crypto-backend portable
```

## Lossless source compression

The [preparer](../scripts/compressed_sources.py) derives raw Deflate assets from
the checksum-verified, patched Deno tree. Each asset records its original byte
length. Loading bounds decompression, requires the exact length and checks the
extension-source ASCII contract. Source text, comments and line numbers are
preserved. User scripts follow their existing loader path.

Sources decompress when the runtime loads the extension. This trades
decompression work and owned buffers for fewer installed bytes. They are embedded in
the executable; no source checkout or sidecar is needed at runtime. A separate
manifest binds both original and compressed bytes to their hashes. Cached asset
timestamps survive source preparation to avoid unnecessary recompilation.

## Crypto backend

Both pinned AWS-LC versions use their supported assembly backend and
`OPENSSL_SMALL` configuration. This keeps the algorithms while selecting smaller
implementations and removing precomputed tables. It trades some elliptic-curve
performance against a fully optimized build with large tables; the previous
runtime used unoptimized C implementations.

Cosmocc requires an ELF symbol table even for an intentionally empty assembly
translation unit. The tracked dependency patches add a local absolute symbol
that emits no executable code and cannot satisfy a missing crypto function.
They preserve the normal platform guards and do not define Linux as the runtime
OS. The existing entropy backend still calls Cosmopolitan's OS-dispatched
`getentropy` and fails closed on an entropy error.

Each successful runtime build checks both actually selected crypto archives:
normal and injected-failure entropy probes, SHA-256, HMAC, AES encryption and
decryption, AES-GCM including tag rejection, P-256 key agreement and ECDSA
including rejection of a changed digest. The vector program has 24 checks per
archive. CI runs the same vector executables on Windows.

The two SDK versions remain pinned independently. Deno's raw crypto consumers
use 0.40.0; `aws-lc-rs` uses 0.46.0. Consolidation requires a dependency port and
its own compatibility verification.

## LTO boundary

`--lto thin` and `--lto fat` expose experiments. LTO is off by default. The
measured ThinLTO attempt optimized Rust's standard library into four-byte direct
TLS operations such as `64 48 8b 0a`. The portability adapter needs five bytes
for its jump and rejects those instructions. The failure was reproduced in
standard-library startup, stdout and thread-local paths. The adapter's check
remains in place. Fat LTO has not been qualified.

The matching linker companion still contains 12.76 MiB of unwind metadata.
Removing more unwind tables also needs a supported stack-tracing strategy;
metadata was not discarded by editing the executable. GPU/canvas/KV runtime
registrations and the retained typechecker remain possible future size work.

## Qualification before replacing an export

Candidate checks leave the existing export untouched:

```sh
python3 scripts/ape.py --optimize --jobs 2
python3 scripts/verify_native.py --ape --hide-source --no-export
python3 scripts/capabilities.py --candidate --hide-source
python3 scripts/node_compat.py --candidate --check-baseline
python3 scripts/node_apps.py --candidate
python3 scripts/verify_windows.py
```

After acceptance, `verify_native.py --ape --hide-source` copies the verified
bytes into the export. Windows verification is a separate platform gate; a
Linux build alone does not establish Windows support. The Node baseline keeps
its explicit failures and skip visible. See [validation](VALIDATION.md) for the
selected artifact and [Node compatibility](NODE-COMPAT.md) for suite scope.
