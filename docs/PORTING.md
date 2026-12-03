# Porting Deno to Cosmopolitan

> **Historical QuickJS-ng results:** On 2026-12-02 the project switched to
> official Bellard QuickJS only. The full Deno runtime described below
> is retired pending the facade/snapshot port; its build, export and run
> commands are gated. The current engine-only probe uses official QuickJS.
> See [current migration status](OFFICIAL-QUICKJS.md).

## Current result

The upstream Deno 2.9.8 CLI and runtime build and run with QuickJS on Linux
x86_64. Both the native build and the actual Cosmopolitan-linked APE pass
seventeen smoke checks, including from relocated copies with their source
directories hidden. The same engine-only APE also passes on Windows. The
Deno APE now launches from both the WSL share and a native Windows folder,
then reaches a Tokio runtime-construction failure; non-Linux adapters remain
incomplete. See [Windows findings](WINDOWS.md) and [validation](VALIDATION.md).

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
release. The [Rust bridge](RUST-ABI.md) repairs the measured signal and pthread
boundaries and supplies Linux bring-up implementations of the missing APIs.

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

The adapter redirects only Rust objects' selected libc references, preserving
native C archive members. Only 24 of the recorded 742 Rust inputs needed
translation in the successful runtime link. Cargo's final rustc invocation
contains a fingerprint of the external linker inputs, and the adapter rejects
source changes made after preflight. Target CMake configuration starts fresh
to avoid losing options when switching compiler paths.

The cross compiler emits APE only for output filenames ending in `.com` or
`.exe`. The adapter therefore links to a temporary `.com`, checks its APE
magic and returns those bytes under Rust's requested output name. Earlier
extensionless links were Cosmopolitan-linked ELF files; their Linux results
did not establish APE packaging.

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
never promotes an experimental candidate to a distributable `done.com`.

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

This was the initial integration blocker. The Linux bring-up backend now
supplies these operations through real kernel calls behind Rust-specific
entry points. It checks the runtime OS and returns `ENOSYS` elsewhere; it
does not implement portable epoll, inotify or process waiting. `result.json`
now records a successful APE link, version output, passing entropy checks
and all seventeen passing Deno checks. Full original and translated linker
arguments remain under `build/ape-quickjs/links/`.

The source-independent verification exports `dist/done.com` and its manifest
after checking the candidate hash and rerunning the actual suite. The APE
interpreter is selected explicitly on WSL. Rust executable discovery uses
Cosmopolitan's program path rather than the external loader's `/proc/self/exe`.
Rust exec/spawn adapters preserve the current Linux interpreter for explicit
APE paths, argv and execute-permission checks. This repairs the self-spawn
failure caused by WSL's Windows MZ handler without changing global settings.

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
Its seventeen diagnostic cases and the Deno smoke suite establish the exercised
Linux boundary, not complete libc conformance.

Tokio/Mio compile their Linux reactor for this Rust target. Cosmopolitan
4.0.2 removed its public epoll API. The Linux bring-up backend currently uses
the real Linux epoll/eventfd operations. A portable event-loop backend is
still required for other OSes.
Forcing rustix's libc backend removes that crate's inline Linux syscall path;
it does not translate direct `libc::syscall` uses in Rust std or native
libraries. The current Linux syscall adapter services Rust's direct syscall
path only on Linux, except that random generation uses Cosmopolitan's portable
API on other OSes. The sibling tailwind.com bridge supports a smaller surface
and intentionally rejects most syscalls, which cannot satisfy Deno's I/O,
workers, signals and process behavior.

## Remaining acceptance

A link is not a supported runtime. Any candidate must run the actual smoke
suite, then upstream tests for each affected subsystem. No permission check
may be weakened to obtain a passing result.

Additional capability checks now establish fresh npm/JSR imports, a basic
trusted HTTPS request, type checking, tests, formatting, linting and task
self-execution on Linux; see [current capabilities](CAPABILITIES.md).
The baseline does not establish full registry compatibility, certificate-policy
conformance, workers, WebSocket, full filesystem-watcher semantics, FFI, N-API, WebGPU,
type checking or `deno compile` behavior. Two additional Deno-level Linux
checks pass for a delivered/removed `SIGUSR1` listener and a `watchFs` create
event. They do not establish every signal or watcher operation.
Native addon loading and non-Linux executable
discovery need explicit platform handling. The optional upstream updater is still present
in the native baseline; a distribution must prevent it from replacing an APE
with an OS-specific upstream release.

After x86_64 runtime integration, build aarch64 with Cosmopolitan's reserved
registers respected in Rust std, dependencies and the engine. Record the
same artifact's SHA-256 and actual execution on each supported OS/CPU. BSD
versions and APE-loader requirements must be specified. V8 remains a later
engine port after the shared runtime boundary works.

No release, publishing, cross-platform support or complete dependency-license
bundle is claimed by this development milestone.
