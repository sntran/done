# Validation: official QuickJS dOne

Verified on 2026-12-05. Results are bound to executable hashes. The runtime
uses official Bellard QuickJS with [tracked patches](OFFICIAL-QUICKJS.md);
QuickJS-ng is retired.

## Current Node milestone

| Check | Result |
| --- | --- |
| Python build, source, launcher, harness and proof contracts | 58 pass |
| Official C adapter, AddressSanitizer and leak detection | 54 pass |
| Optimized Rust ABI/TLS diagnostics on Linux | 19 pass |
| Rust socket ABI, real IPv4/IPv6 TCP | 87 checks on Linux; passing Windows CI diagnostic |
| Reactor sanitizer diagnostic | 127 pass |
| Linux APE runtime | 17/17 pass |
| Relocated/source-hidden Linux APE | 17/17 pass |
| Source-hidden practical workloads | 15/15 pass |
| Pinned Node 26.5.1 upstream comparison | Node 58 pass; dOne 52 pass, 5 fail, 1 skip |
| Node regression gate | Pass; explicit gaps remain failures/skips in counts |
| Unchanged CommonJS/ESM Express application | Five HTTP checks pass under each runtime |
| Windows full-runtime basics | 13/13 pass on native storage, WSL share and CI |
| Separate Windows ABI diagnostics | Socket constants/errors/IPv4/IPv6, Rust errors and thread contention pass |

The [Node guide](NODE-COMPAT.md) explains the bounded selection and five known
gaps. This is not full Node compatibility or an ecosystem-wide pass percentage.
The ordinary FileHandle app check is separate from the upstream file requiring
unsupported `await using` syntax. Windows does not yet run the upstream Node
suite; its basic runtime checks and C/Rust diagnostics are separate evidence.

## Exported APE

`dist/done.com`: **87,427,708 bytes (83.38 MiB)**.

```text
1ca9d0fa8cc81cff9aa9ef87ea0171241f8cb05a00f3c9a614c1bbe416a61b50
```

The selected export comes from [passing CI](https://github.com/sntran/done/actions/runs/47547877083), source commit
`1c79a37f09663b4ea7a7e862310f2b12d23ecd81d3aec75a537259c34d58e273`.
Downloaded artifact ZIP hashes were checked against GitHub's Actions API digests.
The manifest records the CI origin and archive digests. These exact bytes were
also rechecked locally with source-hidden Linux smoke, practical workloads and
native/WSL-share Windows execution. No security settings changed.

The local compilation also passes Linux acceptance, with a different hash:
`f83959f500608c4234646879cf68cff61e1883cb40bf70170f6ae27af93f89fc`.
Windows Application Control blocks that local hash here. Its build receipt
remains intact under `build/ape-quickjs`; it is not relabeled as the CI export.
The [Windows findings](WINDOWS.md) distinguish policy blocking from a crash.

The export is a development APE with `MZqFpD` magic: Deno 2.9.8, Bellard QuickJS
2026-06-04, Rust 1.95.0, Cosmocc 4.0.2-patched.6 and TypeScript 6.0.3. It is
65.46% smaller than the retired 241.38 MiB NG development artifact. No speed
comparison is claimed. The V8 field retained in `Deno.version` is compatibility
metadata, not the actual engine.

```sh
make node-compat-baseline
make node-apps
python3 scripts/verify_windows.py --export --wsl-share
```

`make build` still builds and qualifies a local candidate, replacing the export
with those locally built bytes. It does not establish Windows trust or reuse
CI validation for a different hash. Requalify the resulting artifact separately.

Earlier 2026-12-04 host-native results (17 smoke, 17 relocated, 15 practical and
18 Rust lifetime/ownership cases), the unoptimized 18-case Rust ABI baseline,
engine-only probes and zero-link rebuild measurements are historical checks on
their recorded artifacts; they are not new native-build claims for this export.

## Source independence and provenance

Relocation copies the executable, checks its hash, and mounts empty tmpfs
filesystems over the Deno source, v8x facade and QuickJS source directories in a
private user/mount namespace. The bytecode cache is disabled. The host's source
trees remain visible after the child exits. Practical workload checks also hide
all three source trees and use a fresh Deno cache, including actual registry
downloads. They validate the embedded typechecker and lazy modules.

`dist/manifest.json` binds the export to its engine/source pins and digest.
For the selected CI export, `build/node-ci-latest/` retains checked CI evidence
and the additional local source-hidden smoke record. `build/node-compat/` and
`build/node-apps/` retain local Node measurements. Local-build records below
refer to the separate local candidate when their hash differs from the export.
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
Thirteen basic full-runtime cases pass from both native storage and the WSL share,
using this exact Linux-verified artifact. They cover startup/evaluation,
TypeScript, short/long timers, Node filesystem/HTTP, Node/Web Crypto,
WebAssembly and sync/async filesystem operations. Independent Windows CI also passes these cases on its separately
built artifact. This is bounded Windows acceptance: wider network/process
APIs, Unix signal callbacks, raw syscalls, constants/errno translation and
Linux-target OS/path reporting remain incomplete. No security policy was
changed. macOS, BSD and ARM64 are unverified; V8 is deferred. See
[Windows findings](WINDOWS.md).

The [earlier NG validation](VALIDATION-QUICKJS-NG.md) is historical evidence and
must not be used to qualify current binaries.
