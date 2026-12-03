# deno.com

Deno as one [Actually Portable Executable](https://justine.lol/ape.html),
built with [Cosmopolitan Libc](https://github.com/jart/cosmopolitan), following
[BEAM.com](https://github.com/sntran/BEAM.com) and
[tailwind.com](https://github.com/sntran/tailwind.com).

**QuickJS-first port in progress. The Cosmopolitan-linked Deno APE works on
Linux x86_64; cross-OS runtime support remains incomplete.**

The upstream Deno 2.9.8 CLI and runtime build with their optional QuickJS
backend. The native Linux x86_64 binary passes seventeen behavior checks,
including with its source directory hidden. The actual Deno APE also passes
those seventeen checks on Linux, including from a relocated copy with the
source hidden. A separate QuickJS engine-only APE passes on Linux and Windows.
Windows currently blocks the Deno APE before startup through Application
Control; other OSes and aarch64 still need runtime adapters and validation.
V8 is reserved for a later backend.

## Build and test native Deno

The exercised build host is Debian on Linux x86_64 (WSL2). It needs Python
3.12 or later, Rustup, a C/C++ compiler, CMake, Git, `dpkg-deb`, and a host
LLVM 19 shared library (`libLLVM.so.19.1`). Allow tens of GiB for Cargo caches
and build outputs. The build downloads pinned libclang and its resource
headers into the project; it does not install system packages.

```sh
rustup toolchain install 1.95.0 --profile minimal
make native
make verify-native
make verify-native-relocated
```

`verify-native-relocated` copies the built binary, then uses Linux user and
mount namespaces to hide its source directory while running the same suite.
It needs `unshare` and `mount`; the mounts exist only in the child namespace.
`make smoke-native` runs the suite without provenance or namespace checks.

`make native` produces `build/native-quickjs/deno` and records its source pin,
patches, dependency selection, compiler, build environment and SHA-256 in
`build/native-quickjs/build.json`. This is an unoptimized host-native binary,
not an APE. The default is `--no-default-features --features quickjs` with a
locked dependency graph; `ENGINE=v8` fails explicitly.

The build derives source from a verified archive and tracked patches. It
preserves an existing build tree's mtimes only after comparing every file,
symlink, directory and permission with that freshly derived source. Modified
or additional build-source files cause replacement. Make porting changes in
[patches/](patches/), not only in the ignored build tree.

Use `HOST_TOOLS=system` if you supply your own libclang and resource headers.
The checked-in bootstrap targets Linux x86_64 and relies on the host's LLVM
shared-library dependency; it is not a complete hermetic build toolchain.

## Test the portable engine

```sh
make probe
make verify-probe
```

This builds `build/engine-probe/quickjs-engine-probe.com` from the exact
QuickJS-ng 0.15.1 sources in Deno's locked v8x crate, using checked Cosmocc
4.0.2-patched.6 from [sntran/cosmopolitan](https://github.com/sntran/cosmopolitan).
The probe checks evaluation, exceptions and cyclic garbage collection,
and reports the operating system it actually runs on. It is not the Deno
CLI, the Rust engine facade or the WebAssembly runtime.

The patched QuickJS sources reference Rust integration callbacks. The
C-only probe supplies boundaries that terminate with exit 70 if those
callbacks are reached; it implements no fake snapshots, debugger or locale
behavior. Those boundaries are never linked into the Deno build.

Under WSL, compiler tools are locally converted to Linux ELF with Cosmocc's
bundled `assimilate`, and probes run through its explicit APE loader. No
system binfmt or WSL interoperability setting is changed.

`make verify-probe-windows` runs the same bytes through Windows from WSL.
The final two checks passed with detected OS `windows` and the same SHA-256
as Linux. Earlier attempts were blocked by Device Guard; that execution gate
was intermittent. A zero exit code alone is never accepted: the verifier
also requires the expected JSON, detected OS and unchanged artifact hash.

## Runtime integration

```sh
rustup target add --toolchain 1.95.0 x86_64-unknown-linux-musl
make audit-abi
make probe-rust
make ape-attempt
make verify-ape
make verify-ape-relocated
```

Run `make probe` first to prepare the checked Cosmopolitan tools. `audit-abi`
compiles Rust-musl object data and a separate Cosmopolitan program, then
compares their actual structure layouts. It currently reports incompatible
signal and pthread layouts and no Cosmopolitan epoll header. A successful
audit command means measurements completed, not that the ABIs match.

`probe-rust` links an ordinary Rust main through the integration adapter.
Its Linux x86_64 bridge passes sixteen checks covering entry, executable
discovery, APE self-spawning, threading, unwinding, signal flags/delivery/masks,
pthread buffer guards, reactor/wake, watching, UDP, xattrs, child waiting,
lock contention and subprocess environment/output.
`python3 scripts/probe_rust.py --unbridged` retains the failing
direct-ABI control. Signal callbacks on other OSes and the wider runtime ABI
remain unimplemented. See [the bridge notes](docs/RUST-ABI.md).

`ape-attempt` builds the real upstream CLI for the Rust musl target, compiling
its C dependencies with Cosmopolitan and preserving Rust's generated entry
point. It writes commands, logs and its result under `build/ape-quickjs/`.
It links an APE and runs the actual seventeen-case suite. `verify-ape` checks
its recorded identity and exports the verified local Linux bring-up artifact
to `build/ape-quickjs/deno.com`. `verify-ape-relocated` reruns the suite from
a copy with the source hidden. No release is published.

On the exercised WSL host, run the artifact with its explicit Linux loader:

```sh
build/toolchains/cosmocc-4.0.2-patched.6/bin/ape-x86_64.elf \
  build/ape-quickjs/deno.com eval 'console.log(6 * 7)'
```

The process bridge preserves that interpreter for explicit APE child paths,
so self-spawning works without changing WSL's global executable handlers.
This is a development build: Linux-specific kernel adapters remain, and the
upstream updater is not supported for this artifact. `make verify-ape-windows`
records Windows startup/evaluation checks; the current host blocks startup
through Application Control. It does not establish Windows runtime support.

See [porting details](docs/PORTING.md), [validation evidence](docs/VALIDATION.md)
and the [implementation plan](docs/superpowers/plans/2026-12-01-quickjs-port.md).

## Behavioral coverage

The seventeen checks cover TypeScript, relative ES modules, arguments,
promises, timers, denied and granted filesystem/environment/network access,
loopback HTTP, denied and granted subprocesses, Node Buffer/crypto/path,
execution of an exported WebAssembly function, exceptions and exit status.
They use a fresh cache, a temporary directory and no remote imports. This
is a baseline, not a full Deno conformance suite.

```sh
make test                    # build orchestration contracts
python3 scripts/smoke.py -- deno
```

`deno --version` still labels its engine version as V8: v8x deliberately
exposes the compatibility version. The resolved dependency graph and linked
QuickJS symbols establish the actual backend.

## License

Original code in this repository uses [Apache-2.0](LICENSE). Deno, QuickJS,
Cosmopolitan and other dependencies retain their own licenses in the checked
source inputs. Distribution is not prepared: a release must collect the
notices and license texts for every linked dependency and disable upstream
self-upgrade behavior that could replace this port with an OS-specific Deno.
