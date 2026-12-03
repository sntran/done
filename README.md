# done.com — dOne

**Engine migration:** Official Bellard QuickJS is required. `make probe
verify-probe` builds and tests the unmodified, pinned official engine. The
full Deno results below describe the earlier QuickJS-ng experiment; migrating
the Deno facade and snapshots to official QuickJS is still in progress.

**dOne**, read as **The One**, packages upstream Deno with QuickJS in an
[Actually Portable Executable](https://justine.lol/ape.html), using
[sntran's patched Cosmopolitan](https://github.com/sntran/cosmopolitan). It
follows [BEAM.com](https://github.com/sntran/BEAM.com) and
[tailwind.com](https://github.com/sntran/tailwind.com).

The development build works on **Linux x86_64**, including WSL2. It retains
Deno's CLI, TypeScript support, APIs and permission model. Its upstream CLI
still identifies itself as Deno 2.9.8. V8 is a later backend.

## Run something

After building, the executable and its provenance are in `dist/`:

```sh
python3 scripts/run.py run examples/hello.ts reader
python3 scripts/run.py run examples/node-crypto.ts
python3 scripts/run.py run --allow-net=127.0.0.1:8000 examples/server.ts
python3 scripts/run.py test examples/hello_test.ts
```

The launcher selects the Linux APE interpreter under WSL and forwards your
arguments without granting permissions. You can also use
`make run ARGS="eval 'console.log(6 * 7)'"`.

The [examples](examples/README.md) demonstrate TypeScript, a loopback HTTP
server, Node crypto and tests. [Current capabilities](docs/CAPABILITIES.md)
records the actual checks for formatting, linting, type checking, tests, tasks,
HTTPS, npm and JSR imports. These pass on Linux; they are not a full Deno or
package-ecosystem compatibility claim.

## Build

The exercised host is Debian x86_64 under WSL2. It needs Python 3.12+, Rustup, a
C/C++ compiler, CMake, Git, `dpkg-deb`, and a host LLVM 19 shared library
(`libLLVM.so.19.1`). Allow tens of GiB for Cargo caches. The build downloads
checked inputs and extracts host tools locally without installing packages.

```sh
rustup toolchain install 1.95.0 --profile minimal
rustup target add --toolchain 1.95.0 x86_64-unknown-linux-musl
make ape-attempt
make verify-ape
make verify-ape-relocated
```

The last command verifies a copied APE with its Deno source directory hidden
inside a private Linux mount namespace. It requires `unshare` and `mount`.
`dist/done.com` is exported only after runtime and hash checks;
`dist/manifest.json` identifies the inputs and verified platform.

Additional checks:

```sh
make test                    # build and archive-boundary contracts
make probe-rust              # Rust ABI/platform diagnostics
make audit-abi               # reports differences; not an ABI pass
make probe verify-probe      # unmodified official QuickJS engine probe
make native verify-native    # host-native QuickJS Deno baseline
```

Inputs are pinned in [upstream.json](upstream.json). Build source is derived
from checked archives and [tracked patches](patches/README.md). Make porting
changes in the repository, not only in generated source. The default engine is
QuickJS; `ENGINE=v8` is reserved and fails explicitly.

## Windows status

Earlier builds were rejected by Smart App Control on the WSL share. The current
rebuilt artifact launches from both a native Windows folder and the share
without policy changes. Its entropy adapter works, but the full runtime stops
during Tokio creation because its reactor/ABI backend is still Linux-specific.

`make verify-ape-windows` tests a temporary native Windows copy;
`python3 scripts/verify_windows.py --wsl-share` reproduces the share-path case.
[Windows findings](docs/WINDOWS.md) distinguish the policy issue from remaining
runtime work. No Windows security setting is changed.

## Project layout

- `c_src/`: Cosmopolitan/Rust adapters and independent probes.
- `scripts/`: fetching, building, checking, launching and cleanup.
- `patches/`: narrow changes to pinned upstream inputs.
- `tests/`: orchestration contracts and executable ABI probes.
- `examples/`: runnable programs.
- `docs/`: architecture, validation and porting evidence; historical plans live
  in `docs/plans/`.
- `dist/`: verified local deliverables; ignored by Git.
- `build/`: checked inputs, generated source, diagnostics and build records;
  ignored.
- `target/`: reusable Cargo compilation cache; ignored.

`make clean` removes known obsolete scratch trees, unused toolchains and
unreferenced bridge cache generations. It preserves current builds, verified
inputs, active bridge objects and deliverables. Preview it with
`python3 scripts/clean.py`.

See [validation](docs/VALIDATION.md), [porting details](docs/PORTING.md),
[the ABI bridge](docs/RUST-ABI.md), and
[the fork audit](docs/COSMOPOLITAN-FORK.md). This is a development artifact. The
upstream updater is unsupported, and native addons, WebGPU, cross-OS support and
`deno compile` need further work.

## License

Original code uses [Apache-2.0](LICENSE). Dependencies retain their own
licenses. A release must collect all dependency notices and disable upstream
self-upgrade behavior that could replace this port with an OS-specific Deno.
