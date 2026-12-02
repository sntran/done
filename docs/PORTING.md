# Porting Deno to Cosmopolitan

## Current result

The upstream Deno 2.9.8 CLI and runtime build and run with QuickJS on Linux
x86_64. Seventeen smoke checks pass from the built artifact and from a copy
whose source directory is hidden. The engine-only APE also runs on Linux.
The same engine-only artifact also passes on Windows. A working Deno APE
has not been produced. See [validation](VALIDATION.md).

[upstream.json](../upstream.json) pins Deno commit
`fe7ed012d92c642fd8e5607ac5a45d517538b5c5`, Rust 1.95.0 and Cosmocc
4.0.2-patched.6 from sntran/cosmopolitan.
Deno's locked `deno_v8` facade selects v8x 149.4.0-rc.4, including its patched
QuickJS-ng 0.15.1 and WAMR. The backend graph excludes rusty_v8. v8x's V8
compatibility version string is not evidence of which engine runs.

An [audit of the owner's Cosmopolitan fork](COSMOPOLITAN-FORK.md) identifies
reusable platform fixes in 4.0.2-patched.6. Release-level probes confirm
that it still lacks the thirteen public APIs below and reproduces the Rust
direct signal ABI failure. The build pins now select that complete patched
release. An [initial Rust bridge](RUST-ABI.md) repairs the measured signal
and pthread boundaries for Linux x86_64 diagnostic programs.

## Native baseline

The host build preserves Deno's own CLI, APIs, permissions, module loader and
snapshot machinery. It disables default Cargo features and enables `quickjs`.
It does not use `hmr`, which can load extension sources from disk.

An upstream V8-specific module graph optimization caused the Node crypto
smoke case to panic: Deno discarded linked modules' import requests, but
QuickJS revisits those dependencies when instantiating subsequent graphs.
The [tracked patch](../patches/quickjs/0001-retain-quickjs-import-edges.patch)
retains requests for QuickJS, including in the snapshot. V8's behavior is
unchanged. This trades some module graph memory for correct resolution.
The same regression passes after rebuilding; [patch notes](../patches/README.md)
explain the source-level cause.

## Engine-only APE

The C probe compiles the exact locked QuickJS sources with Cosmopolitan.
It exercises evaluation, exception values and collection of reference cycles.
Rust facade callbacks that the C-only probe cannot implement terminate with
exit 70 if reached; the probe verifies that boundary. None of those probe
callbacks is linked into the actual Deno runtime build.

Compiler executables from the checked toolchain are locally converted to
Linux ELF using its bundled `assimilate`. Programs under test remain APEs
and are loaded explicitly with `ape-x86_64.elf`, avoiding WSL's automatic
Windows executable selection without changing global binfmt settings.
Windows verification requires matching JSON, an OS value of `windows` and an
unchanged artifact hash. Earlier attempts were blocked by Device Guard;
the final two strict checks succeeded with detected OS `windows` and the
same bytes tested on Linux. The earlier execution gate was intermittent.

## Full runtime integration attempt

`make ape-attempt` targets `x86_64-unknown-linux-musl` with the actual upstream
Deno CLI. It keeps Rust's generated main and standard-library initialization.
A [link adapter](../scripts/ape_link.py) records the final rustc arguments and
replaces the musl CRT/libc selection with Cosmopolitan's CRT and libraries.
It retains unknown libraries so missing dependencies fail visibly. There is
no private Rust initialization call or unstable compiler bootstrap bypass.

C compiler and archive overrides are target-specific: host build scripts and
snapshot generators stay native. The target Rust flags select rustix's libc
backend and preserve `tokio_unstable`. The snapshot cross-build check is
explicitly bypassed for this same-CPU experiment; that flag is not proof of
snapshot validity on another operating system or architecture.

v8x's WAMR build calls CMake directly and ignores cc-rs target compiler
variables. A scoped CMake wrapper handles that target build with Cosmocc and
static compile checks. WAMR's unused `sys/timeb.h` include is satisfied by a
[narrow header](../c_src/compat/include/sys/timeb.h) forwarding to
`sys/time.h`; no `ftime` implementation is invented.

AWS-LC's Linux-only assembly can preprocess to empty objects under
Cosmopolitan, which its object fixup rejects. The diagnostic build selects
AWS-LC's CMake builder and supported no-assembly mode, retaining real C
cryptographic implementations. This is the tested debug configuration;
release builds and performance remain unverified. Zstd similarly uses its
supported `no_asm` feature.

AWS-LC 0.40.0 also needs a target-only patch selecting its existing
`getentropy` backend on Cosmopolitan. The old generic urandom path references
Linux's unavailable `RNDGETENTCNT`. The build redirects CMake to a checked,
patched copy of that exact crate, leaving the Cargo cache untouched. The
actual library passes direct tests for a 512-byte fill and termination when
`getentropy` fails. Cosmopolitan's pinned [getentropy implementation](https://github.com/jart/cosmopolitan/blob/4.0.2/libc/stdio/getentropy.c)
uses its runtime OS dispatch rather than a fixed Linux syscall number.

Libffi uses its supported dynamic-trampoline configuration for the musl
target; its Linux static-trampoline source assumes a fixed Linux compiler.
The optional glibc `malloc_trim` optimizations are guarded by `target_env =
"gnu"` so the real runtime compiles against musl's libc declarations.

The driver records its input pins, compatibility-header hashes, environment,
dependency graph, compiler logs and result under `build/ape-quickjs/`. Logs
from previous attempts are preserved with timestamped filenames. The driver
never promotes an experimental candidate to a distributable `deno.com`.

### Observed final link failure

The target compiled through the upstream Deno CLI and reached its final
Cosmopolitan link. That link exited unsuccessfully on these thirteen missing
symbols:

```text
__libc_current_sigrtmax
epoll_create1
epoll_ctl
epoll_wait
eventfd
if_nametoindex
inotify_add_watch
inotify_init1
inotify_rm_watch
lsetxattr
recvmmsg
setxattr
waitid
```

This is the current runtime-integration blocker. The complete original and
translated linker arguments are preserved in `build/ape-quickjs/links/`;
`result.json` records build exit 101, one final link attempt, no published
artifact and both passing entropy checks. Deno APE smoke tests could not run
because no Deno APE was produced. The next implementation needs real reactor,
waker, watcher and libc/platform adapters, alongside the proven signal-layout
translation requirement. Empty success functions cannot satisfy these APIs.

## ABI and event-loop gates

`make audit-abi` measures the actual Rust musl layout from compiled object
data, independently of a C program compiled against Cosmopolitan. For
x86_64, the current results are:

| Boundary | Rust musl | Cosmopolitan |
| --- | ---: | ---: |
| `struct sigaction` | 152 bytes | 32 bytes |
| `sigset_t` | 128 bytes | 8 bytes |
| `pthread_attr_t` | 56 bytes | 64 bytes |
| `sa_mask` offset | 8 | 24 |
| `sa_flags` offset | 136 | 8 |
| `sa_restorer` offset | 144 | 16 |
| `struct stat` size | 144 bytes | 144 bytes |
| `epoll_event` | 12 bytes | API/header absent |

Matching `stat` sizes alone do not verify every field's ABI. Direct aliases
for signals or pthread attributes are demonstrably invalid. A Rust-to-libc
bridge must translate structures, constants and errno without changing
already-correct calls in C objects built against Cosmopolitan. Blanket
symbol renaming across mixed Rust/C archives would corrupt that distinction.

The direct Rust-entry control demonstrates an actual ABI failure: setting
and querying `SA_RESTART` both return success, but the Rust caller reads back
zero flags. The initial bridge passes that case, actual signal delivery,
full-width signal masks and pthread attribute buffer guards on Linux x86_64.
Its six diagnostic checks do not certify the wider runtime libc boundary.

Tokio/Mio compile their Linux reactor for this Rust target. Cosmopolitan
4.0.2 removed its epoll API, so a compatible event-loop backend is required.
Forcing rustix's libc backend removes that crate's inline Linux syscall path;
it does not translate direct `libc::syscall` uses in Rust std or native
libraries. The sibling tailwind.com bridge supports a much smaller surface
and intentionally rejects most syscalls, which cannot satisfy Deno's I/O,
workers, signals and process behavior.

## Remaining acceptance

A link is not a supported runtime. Any candidate must run the actual smoke
suite, then upstream tests for each affected subsystem. No permission check
may be weakened to obtain a passing result.

The baseline does not establish registry resolution, TLS certificates,
workers, WebSocket, filesystem watching, FFI, N-API, WebGPU, type checking or
`deno compile` behavior. Native addon loading and executable discovery need
explicit platform handling. The optional upstream updater is still present
in the native baseline; a distribution must prevent it from replacing an APE
with an OS-specific upstream release.

After x86_64 runtime integration, build aarch64 with Cosmopolitan's reserved
registers respected in Rust std, dependencies and the engine. Record the
same artifact's SHA-256 and actual execution on each supported OS/CPU. BSD
versions and APE-loader requirements must be specified. V8 remains a later
engine port after the shared runtime boundary works.

No release, publishing, cross-platform support or complete dependency-license
bundle is claimed by this development milestone.
