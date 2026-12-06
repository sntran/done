# Validation: official QuickJS dOne

Verified on 2026-12-05. Results are bound to executable hashes. The runtime
uses official Bellard QuickJS with [tracked patches](OFFICIAL-QUICKJS.md);
QuickJS-ng is retired.

## Current compact runtime

`dist/done.com` is **58,145,404 bytes (55.45 MiB)**, 33.5% smaller than the
preceding 83.38 MiB export. SHA-256:

```text
daf2bd5b0620fa992e9c9c303141f49c7eb4e27f61fbf2c41079611128cc9afc
```

This locally built image passes on Linux x86_64 and Windows x86_64 with identical
bytes. It uses the runtime CLI, lossless extension-source compression,
abort-on-panic Rust and optimized small AWS-LC assembly. It retains Deno 2.9.8,
Bellard QuickJS 2026-06-04, Rust 1.95.0, Cosmocc 4.0.2-patched.6 and TypeScript
6.0.3. QuickJS assertions remain enabled; V8 is deferred. See
[size measurements and profiles](SIZE.md) for tradeoffs and remaining work.

| Check | Result |
| --- | --- |
| Python build, source, launcher, harness and proof contracts | 65 pass locally; the WSL-only inventory test skips on Linux-only CI |
| Rust extension decoder, including Python Deflate interoperability | 3 pass |
| Compact/full parser profile probes | Both pass |
| Linux APE runtime | 17/17 pass |
| Relocated/source-hidden Linux APE | 17/17 pass |
| Source-hidden practical workloads | 13/13 pass |
| Intentional formatter/linter omission contracts | 2/2 pass; omitted tools are not counted as working tools |
| Pinned Node 26.5.1 upstream comparison | Node 58 pass; dOne 52 pass, 5 fail, 1 skip |
| Node regression gate | Pass; explicit gaps remain failures/skips in counts |
| Unchanged CommonJS/ESM Express application | Five HTTP checks pass under each runtime |
| Windows full-runtime basics | 13/13 pass from native storage and WSL share |
| Native crypto known vectors/authentication failures | 24 checks per provider on Linux and Windows, two providers |
| Native entropy normal/injected-failure checks | Both active providers pass on Linux |

The [Node guide](NODE-COMPAT.md) explains the bounded selection and five known
gaps. This is not full Node compatibility or an ecosystem-wide pass percentage.
The ordinary FileHandle app check is separate from the upstream file requiring
unsupported `await using` syntax. Windows does not run the upstream Node suite
or Express application; its basic runtime and native crypto checks are separate
evidence.

The default profile excludes developer CLI commands, including formatting,
linting, documentation, LSP and desktop packaging. Type checking, tests, tasks,
package resolution and execution remain. The full command implementations can
be selected with `--full-cli`; that alternative is separate from this compact
artifact's qualification.

```sh
make size
make node-compat-baseline
make node-apps
python3 scripts/verify_windows.py --export
python3 scripts/verify_windows.py --export --wsl-share
```

`make build` creates and exports a locally qualified Linux candidate. It does
not establish Windows acceptance for new bytes. CI checks the Node candidate
before export and tests byte-identical copies on Linux and Windows, including
the crypto-vector executables. CI-built images have their own hashes; local
acceptance does not silently qualify a different CI image.

## Independent compact-runtime CI

[Run 47585104359](https://github.com/sntran/done/actions/runs/47585104359)
is green on Linux and Windows. It built an independent image of the same
**58,145,404-byte** size, SHA-256:

```text
1a013e52e08766697bd0fd527f077c7bde79a65737be1ec0388bef442727f640
```

That image passes the 52/58 Node baseline at the default time limits, the
Express application, the 64 MiB budget, source-hidden Linux checks, Windows's
13 runtime checks and all five ABI/crypto diagnostics. The two artifact ZIPs
were verified against the digests from GitHub's Actions API. Evidence is retained
under `build/size-ci-final/`. This CI hash is distinct from the local export's
hash above; each image has its own platform measurements.

## Source independence and provenance

Relocation copies the executable, checks its hash, and mounts empty tmpfs
filesystems over the Deno source, facade and QuickJS source directories in a
private user/mount namespace. The bytecode cache is disabled. The host's source
trees remain visible after the child exits. Practical workload checks also hide
all three source trees and use a fresh Deno cache, including actual registry
downloads. They exercise the embedded typechecker and lazy modules.

`dist/manifest.json` binds the export to its engine/source pins, build profile,
digest and separately scoped Node, Linux workload, Windows and crypto proofs.
Generated records include:

- `build/ape-quickjs/inputs.json`, `result.json` and `link-config.json`: checked
  sources/dependencies/toolchains, flags, linked crypto archives and TLS decoder.
- `build/ape-quickjs/extension-sources.json`: original and compressed asset hashes.
- `build/ape-quickjs/size.json`: installed section sizes and a 64 MiB budget.
- `build/ape-quickjs/ape-relocated-validation.json`: copied artifact, source
  isolation and all 17 smoke checks.
- `build/source-hidden-capabilities.json`: 13 workloads and two explicit
  omission checks; candidate checks use the `candidate-` filename prefix.
- `build/node-compat/results.json` and `build/node-apps/results.json`: exported
  runtime measurements; `candidate-results.json` records pre-export acceptance.
- `build/ape-quickjs/windows-export-validation.json` and
  `windows-export-share-validation.json`: current export's two launch locations.
- `build/ape-quickjs/windows-crypto-validation.json`: each linked provider's
  matching crypto-vector executable tested on Windows.

## Timing observations

Post-export repetitions on this WSL host sometimes exceeded the default
10-second deadline in otherwise passing Buffer/path cases; the affected
processes exited zero. Original reports and logs are preserved under
`build/size-baseline/`. Buffer JSON passed three isolated repetitions in
0.97-1.14 seconds. A kernel-notification watchdog experiment did not eliminate
the stalls and was not adopted. The default limits and upstream assertions
remain unchanged. Candidate acceptance and the independent CI Linux baseline
passed with the default limits; an explicit longer-budget export measurement
is recorded separately rather than treating a timeout as a pass. The final
exported-runtime rerun with `--timeout 30` passes the same 52/58 baseline;
the report records that explicit allowance.

## Earlier and separate evidence

The preceding 83.38 MiB export was verified CI image
`1ca9d0fa8cc81cff9aa9ef87ea0171241f8cb05a00f3c9a614c1bbe416a61b50`, from
[run 47547877083](https://github.com/sntran/done/actions/runs/47547877083).
A separate local image,
`f83959f500608c4234646879cf68cff61e1883cb40bf70170f6ae27af93f89fc`, was blocked
by Application Control. These historical outcomes do not describe the current
compact hash, which launches on both tested Windows paths. No security settings
changed. [Windows findings](WINDOWS.md) retain the crash and policy history.

Previously recorded, separate boundary executables include 54 C adapter checks
with AddressSanitizer/leak detection, 19 optimized Rust ABI/TLS cases, 87 socket
ABI checks and 127 reactor sanitizer checks. They are component evidence rather
than additional full-runtime tests of the current image. The current workflow
also runs the non-sanitizer socket/reactor and optimized Rust diagnostics.

Earlier host-native and engine-only results remain diagnostic history on their
own hashes. They are not new native-build or cross-platform claims for this
export. Historical archives and comparison measurements remain under `build/`.

## Limits

V8-specific stack/error behavior, REPL lexical redeclarations and heap accounting
still differ. Inspector/coverage, native npm addons, FFI, GPU APIs, workers and
WebSocket remain outside acceptance; standalone compilation is excluded from the
runtime CLI. WAMR's native handles retain their existing thread lifetime while
JS-owning payloads release before runtime destruction. Long-running stability
and a complete dependency license bundle remain release work.

The Windows direct-TLS crash and subsequent startup failures are fixed. Its
13 basic cases cover startup/evaluation, TypeScript, short/long timers, Node
filesystem/HTTP, Node/Web Crypto, WebAssembly and sync/async filesystem work.
Wider Windows network/process APIs, Unix signal callbacks, raw syscalls,
constants/errno translation and Linux-target OS/path reporting remain incomplete.
macOS, BSD and ARM64 are unverified. See [Windows findings](WINDOWS.md).

The [earlier NG validation](VALIDATION-QUICKJS-NG.md) is historical evidence and
must not be used to qualify current binaries.
