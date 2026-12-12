# Validation: official QuickJS dOne

Results are bound to executable hashes. The runtime uses
official Bellard QuickJS with [tracked patches](OFFICIAL-QUICKJS.md); QuickJS-ng
is retired. QuickJS assertions remain enabled.

## Current compact runtime

The December 12 local export is 58,280,572 bytes (55.58 MiB), SHA-256
`50b0a00314c7361ac3f8836abef1d0b92e09189895e6531212233e2a69f74890`.
It passed 17 relocated smoke checks, 13 source-hidden workloads, two CLI
omission checks, 87 public Node semantic runs, ten offline npm checks and 31
Windows native runtime checks. Express passed five HTTP checks per runtime.
The fixed 360-file comparison recorded 336 dOne passes, 16 failures and eight
skips; 335 files passed under both runtimes and there were no native crashes.
See [Node compatibility](NODE-COMPAT.md) for the selection and remaining gaps.

## December 6 compact runtime (historical)

This export was **58,251,900 bytes (55.55 MiB)**, 33.4% smaller than the
preceding 83.38 MiB export. SHA-256:

```text
a309605347baf21a1e1627548f9aa8ee5e0da2624952858dd5d58240d950af64
```

This local image passes on Linux x86_64 and Windows x86_64 with identical bytes.
It retains Deno 2.9.8, Bellard QuickJS 2026-06-04, TypeScript 6.0.3, Rust 1.95.0
and Cosmocc 4.0.2-patched.6. The runtime CLI uses compressed embedded sources,
abort-on-panic Rust and optimized small AWS-LC assembly. V8 remains deferred.
[Size measurements](SIZE.md) explain the profile and remaining opportunities.

| Check | Result |
| --- | --- |
| Python build/source/launcher/harness/proof contracts | 69 pass locally; WSL-only inventory test skips on Linux-only CI |
| C engine adapter with AddressSanitizer/leak detection | 74 pass |
| Rust buffer ownership code with recording FFI stubs | 8 pass, including foreign-thread release, teardown/drop races and runtime-scoped detachment |
| Extension Deflate decoder | 3 pass |
| Native file-loader parser probes | 4 pass |
| Linux APE smoke | 17/17 pass |
| Relocated/source-hidden Linux APE | 17/17 pass |
| Source-hidden practical workloads | 13/13 pass |
| Intentional formatter/linter omission contracts | 2/2 pass; omitted commands are not counted as working tools |
| Pinned Node 26.5.1 upstream baseline | Node 58 pass; dOne 56 pass, 1 fail, 1 skip |
| Node regression gate | Pass; known gaps remain visible failures/skips |
| Public Node semantic matrix | 33/33 runs pass across Node and both dOne entry points |
| Unchanged CommonJS/ESM Express application | Five HTTP checks pass under each runtime |
| Windows full-runtime basics | 20/20 pass from native storage and WSL share |
| Native crypto vectors/authentication failures | 24 checks per provider on Linux and Windows, two providers |
| Native entropy normal/injected-failure checks | Both active providers pass on Linux |

The fixed 360-file local comparison measures **310 passes, 41 failures, seven
skips and two timeouts** under dOne; Node has 356 passes and four skips.
**309 files pass under both runtimes.** No native crash is recorded in this run.
The remaining failures/timeouts remain visible; they are not accepted baseline
gaps. The local comparison uses an explicit 30-second per-file allowance.
The measured artifact is the local hash above; evidence is in
`build/node-expansion/phase9/extended.json`.

The [Node guide](NODE-COMPAT.md) explains the unchanged selections, helper
settings and remaining gaps. These counts are not an ecosystem-wide Node
compatibility percentage. Windows does not run the full upstream Node suite or
Express application; its 20 runtime cases and six CI ABI/crypto diagnostics are
separate evidence. macOS, BSD and ARM64 remain unverified.

## Reproduced failures fixed in this iteration

The broader suite exposed a native PBKDF2 crash. A debugger captured a Rust
crypto thread freeing a QuickJS-owned backing-store reference while the runtime
thread accessed the same engine. The facade now queues such releases for the
owning runtime, serializes teardown and last drops, and retains immediate
owner-thread release. The public crypto regression aborts the prior image and
passes this one. The final image also passes the unchanged upstream PBKDF2 file;
the preceding owner-thread-fix image passed five isolated repetitions.

Empty external buffers can legitimately have null storage. Treating null as
proof of detachment prevented a worker from transferring such a buffer back.
The facade now checks the engine's exception state, excludes null pointers from
alias lookup and scopes detachment to its owning runtime. The worker fixture
transfers an empty buffer in both directions and checks preserved graph aliases.
C API checks independently establish the null-storage/detachment distinction.

Other changes close the baseline's former source-expression, typed-array error,
environment snapshot and resource-declaration gaps. ESM/CommonJS loaders lower
`using`/`await using` through SWC; native JavaScript `eval` and `Function` strings
still use QuickJS's parser. Graph serialization uses a private `QJS3` format,
not V8 wire compatibility. Full asynchronous ancestor stacks remain incomplete.

## Independent CI

[Run 47710585866](https://github.com/sntran/done/actions/runs/47710585866)
is green on Linux and Windows at source commit `c9def29`. Its separate image is
also **58,251,900 bytes**, SHA-256:

```text
41fea7a1dc4cfbd83e8fc62d2fdd5cf8f253592c144c95ea59b115928540d995
```

It passes the same 56/58 baseline at the default time limits, all 33 public
feature runs, Express, the 64 MiB budget, source-hidden Linux checks, all 20
Windows runtime cases and six ABI/crypto diagnostics. The native C adapter has
74 sanitizer checks and the ownership code has eight checks. All three artifact
ZIPs were verified against SHA-256 digests from GitHub's Actions API. Evidence
is retained under `build/ci/47710585866/`. Within that run, Linux and Windows
execute identical runtime bytes. This CI hash is distinct from the local export.

## Source independence and provenance

Source-hidden verification copies the executable, checks its digest, mounts
empty filesystems over the Deno, facade and QuickJS source trees in a private
Linux mount namespace, and disables the bytecode cache. The host trees remain
visible after the child exits. Workloads use a fresh cache and actual registry
downloads, including the embedded typechecker and lazy modules.

`dist/manifest.json` binds the export to its pins, build profile, hash and
separately scoped Node, Linux, Windows and crypto proofs. Generated evidence:

- `build/node-expansion/phase9/`: immutable local candidate, inputs, size, public
  feature matrix, PBKDF2, baseline, broad comparison and qualification logs.
- `build/ape-quickjs/inputs.json`, `result.json`, `link-config.json`: checked
  sources, patches, dependencies, compiler flags and linked crypto archives.
- `build/ape-quickjs/extension-sources.json`: lossless embedded asset hashes.
- `build/ape-quickjs/ape-relocated-validation.json`: exported image's 17 smoke
  checks with sources hidden.
- `build/source-hidden-capabilities.json`: exported image's 13 workloads and
  two explicit omission checks; candidate checks use the `candidate-` prefix.
- `build/node-compat/results.json`, `build/node-features/results.json` and
  `build/node-apps/results.json`: exported image checks.
- `build/ape-quickjs/windows-export-validation.json` and
  `windows-export-share-validation.json`: Windows launch-location checks.
- `build/buffer-ownership-test/result.json` and
  `build/official-adapter-test/asan-result.json`: component checks, separately
  scoped from the full APE runtime.

Candidate and export reports are separate. CI-built images have their own
hashes; passing results are never borrowed for a different executable.

## Timing and remaining scope

Local upstream comparisons use the explicitly recorded 30-second allowance;
CI passes the default bounded baseline without that override. Earlier WSL
repetitions included genuine deadline failures and observed ext4 journal waits.
Those reports remain under `build/node-expansion/` and `build/size-baseline/`;
a timeout is never silently converted to a pass.

The default runtime profile excludes developer CLI commands such as formatting,
linting, documentation, LSP and desktop packaging. Type checking, tests, tasks,
package resolution and execution remain. `--full-cli` selects the developer
implementations separately from this compact image's qualification.

V8-specific stack/error behavior, REPL lexical redeclarations and heap
accounting still differ. Inspector/coverage, native npm addons, FFI, GPU APIs,
complete worker/WebSocket coverage, long-running stability and a distributable
dependency license bundle remain outside acceptance. Standalone compilation is
excluded from the runtime CLI. Wider Windows network/process APIs, Unix signal
callbacks, raw syscalls, constants/errno translation and Linux-target OS/path
reporting remain incomplete. See [Windows findings](WINDOWS.md).

## Historical checkpoints

The prior compact export was 58,145,404 bytes, hash
`daf2bd5b0620fa992e9c9c303141f49c7eb4e27f61fbf2c41079611128cc9afc`.
Its 52/58 baseline and 13 Windows checks remain historical measurements. The
preceding 83.38 MiB export was CI image
`1ca9d0fa8cc81cff9aa9ef87ea0171241f8cb05a00f3c9a614c1bbe416a61b50`.
Earlier engine-only, native Rust and C boundary executables have their own
hashes and do not extend this export's cross-platform scope.
