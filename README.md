# done.com — dOne

**dOne**, read as **The One**, packages Deno with official
[QuickJS](https://bellard.org/quickjs/) in an
[Actually Portable Executable](https://justine.lol/ape.html), using
[sntran's patched Cosmopolitan](https://github.com/sntran/cosmopolitan). It
follows [BEAM.com](https://github.com/sntran/BEAM.com) and
[tailwind.com](https://github.com/sntran/tailwind.com).

The backend uses Bellard QuickJS 2026-06-04 with tracked embedder and
correctness patches. **QuickJS-ng is retired.** The runtime carries Deno 2.9.8
and TypeScript 6.0.3. V8 is a later backend.

## Current scope

Node.js compatibility is the primary acceptance target. The
[Node compatibility guide](docs/NODE-COMPAT.md) describes the pinned upstream
Node test comparison and unchanged npm application checks. Deno-specific APIs
are secondary. Use `done.com node app.cjs` for Node-style execution; Deno's
CLI commands are also retained.

The verified APE is **55.58 MiB**, down **33.3%** from the previous 83.38 MiB
export. It passes 17 runtime checks, 13 practical workloads and two intentional
CLI-omission checks with upstream sources hidden. [Size measurements and build
profiles](docs/SIZE.md) explain the reduction and remaining opportunities.

Linux x86_64 is the supported development target. The runtime provides
TypeScript and JavaScript scripts, Deno APIs and permissions, Node builtins,
npm/JSR resolution, HTTP/TLS, WebAssembly, tests and type checking. The default
runtime CLI omits developer tools such as formatting, linting, documentation,
LSP and desktop packaging; `--full-cli` retains their implementations.
[Validation](docs/VALIDATION.md) records exact artifact identities and tested
behavior; [capabilities](docs/CAPABILITIES.md) gives runnable examples and
limits. This is a development port, not complete V8 or Deno conformance.

## Get the executable

In a successful [Portable runtime run on `main`](https://github.com/sntran/done/actions/workflows/runtime.yml),
download the `done-x86_64` artifact when listed. It contains `done.com`, its
SHA-256 checksum and a manifest reporting which checks passed on Linux and
Windows for those exact bytes. Earlier runs may contain only diagnostic bundles.
After extraction on Linux, run `sha256sum -c SHA256SUMS` and `chmod +x done.com`.
On Windows PowerShell, use `Get-FileHash .\done.com -Algorithm SHA256` to compare
with `SHA256SUMS`, then run `.\done.com node -e "console.log(process.version)"`.

## Build

The exercised host is Debian x86_64 under WSL2. Install Python 3.12+, Rustup,
Git with SHA-256 repository support, a host C/C++ compiler, Make, CMake,
pkg-config, GNU patch and dpkg-deb. The verifier requires Linux user/mount
namespaces. Cosmocc and libclang are extracted locally from checked archives;
the scripts do not install system packages or change security settings.

```sh
rustup toolchain install 1.95.0 --profile minimal
rustup target add --toolchain 1.95.0 x86_64-unknown-linux-musl
rustup component add --toolchain 1.95.0 llvm-tools-preview
make build
```

`make` defaults to `build`. It optimizes Rust and the C engine for size, runs
runtime, entropy and crypto-vector checks, and verifies a relocated executable with all three
upstream source trees hidden and the bytecode cache disabled. Only a passing
candidate is exported as `dist/done.com`, with its pins, byte count and SHA-256
in `dist/manifest.json`.

Build inputs are pinned in [upstream.json](upstream.json). Port changes live in
[tracked patches](patches/README.md) and [adapters](c_src/), while generated
sources and logs stay under `build/`, Cargo outputs under `target/`, and
verified outputs under `dist/`.

## Run

From the checkout root:

```sh
python3 scripts/run.py run examples/hello.ts reader
python3 scripts/run.py node examples/node-crypto.ts
python3 scripts/run.py run --allow-net=127.0.0.1:8000 examples/server.ts
python3 scripts/run.py test examples/hello_test.ts
python3 scripts/run.py check --no-remote examples/hello.ts
```

The launcher selects the pinned Linux APE interpreter, including under WSL,
and forwards arguments. Node mode uses unrestricted permissions; Deno `run`
keeps its explicit permission flags. The HTTP example responds at
`http://127.0.0.1:8000/hello`. Commands and the `Deno`
namespace retain upstream names; `--version` identifies the actual Bellard
engine.

## Verify

```sh
make test test-adapter-asan test-buffer-ownership
make verify-ape-relocated
make capabilities-source-hidden   # fresh HTTPS/npm/JSR downloads included
make node-compat-baseline node-features node-apps
make size
```

For a host-native diagnostic build:

```sh
make native verify-native verify-native-relocated
make capabilities-native-source-hidden
```

The separate `make probe verify-probe` checks an unmodified official engine
without Deno. It is useful for compiler/OS diagnosis, not a substitute for the
full runtime. See [backend architecture](docs/OFFICIAL-QUICKJS.md),
[Rust ABI details](docs/RUST-ABI.md), and the
[Cosmopolitan fork audit](docs/COSMOPOLITAN-FORK.md).

## Limits

Windows x86_64 passes 20 basic runtime checks from native storage and the WSL
share using the same bytes verified on Linux. These cover startup, TypeScript,
timers, Node filesystem/HTTP, concurrent crypto, WebAssembly, collection and
environment cloning, resource disposal, Node CLI and sync/async filesystem
work. The C reactor/socket boundary has a separate earlier 144-check
Linux/Windows baseline;
the current Rust socket ABI diagnostic also passes on both systems. Wider Windows
syscall, signal, network and process ABI coverage remains incomplete. macOS, BSD
and ARM64 are unverified. Inspector, coverage,
interactive REPL parity, native npm addons, FFI, WebGPU, complete worker/WebSocket
coverage and `deno compile` are outside the verified scope. V8-specific
error/stack behavior
differs. The Node baseline has 56 passes, one failure and one skip; the public
semantic matrix passes 33 runs. Long-running stability is not established.
[Windows findings](docs/WINDOWS.md) distinguish launch policy from runtime
support.

`make clean` prunes obsolete generated files while retaining current inputs and
caches; `python3 scripts/clean.py` previews the changes. Development stays
directly on `main`, as documented in [AGENTS.md](AGENTS.md).

## License

This project's code is [Apache-2.0](LICENSE). Dependencies retain their
respective licenses; a complete distributable license bundle remains release
work.
