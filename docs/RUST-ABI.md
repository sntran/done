# Rust ABI bridge

Rust's Linux-musl structures cannot be passed directly to Cosmopolitan.
The [initial bridge](../c_src/rust_abi.c) translates signal actions and masks,
and boxes native pthread attributes so their 64 bytes do not overflow
Rust's 56-byte allocation. It preserves Rust's generated entry point and
normal standard-library initialization.

The [link integration](../scripts/rust_bridge.py) copies Rust objects and
rewrites a specific list of libc symbols to `done_rs_` names. Within mixed
archives, it rewrites only `.rcgu.o` members, preserving native C objects and
Rust metadata. It does not modify Cargo's archives or the Rust sysroot.
The cache key includes source bytes, the symbol list and adapter code.
The build records source and translated object hashes. Archives with no
relevant Rust calls remain unchanged; native calls alone do not trigger a
rewrite. Symbols are inspected one archive at a time without buffering the
whole dependency graph's symbol output.

Signal actions and callbacks currently support Linux x86_64 only. The
signal entry points return `ENOSYS` on other operating systems; the bridge
does not claim portable signal handling. The remaining libc structures,
errno/constants, raw syscall users and runtime platform APIs still need
work. ARM64 requires a separate layout and reserved-register implementation.

The [Linux bring-up backend](../c_src/linux_runtime.c) supplies the thirteen
previously missing public APIs through Rust-specific entry points calling
the real Linux kernel. It also routes Rust std's raw syscalls, including
contended futex waits. The backend checks `IsLinux()` before issuing any
kernel call and returns `ENOSYS` elsewhere, except for random generation,
which routes through Cosmopolitan's portable RNG on other OSes. It establishes Linux runtime
bring-up, not portable epoll, inotify or process support.

## Verification

```sh
make test
make probe-rust
python3 scripts/probe_rust.py --unbridged
```

Seventeen bridged checks pass on Linux x86_64 with the patched toolchain:

| Check | Bridged | Direct ABI control |
| --- | --- | --- |
| Normal Rust entry returns 42 | Pass | Pass |
| Guarded random fills through libc and syscall paths, plus HashMap seeding | Pass | Direct control is historical |
| Executable discovery identifies the loaded APE, with readlink truncation guards | Pass | Fail |
| APE self-spawn through both spawn paths, argv and execute-permission checks | Pass | Not linked in control |
| Thread spawn/join returns 42 | Pass | Pass |
| Local and worker panic unwinding | Pass | Pass |
| `SA_RESTART` survives set/query | Pass | Fail |
| Actual `SIGUSR1` handler runs | Pass | Pass |
| Full 128-byte signal mask is initialized; block/query/restore works | Pass | Fail |
| Pthread attributes preserve adjacent buffer guards | Pass | Fail |

Seven further Linux-only cases exercise real eventfd/epoll wake, token and
edge-drain behavior; inotify create/removal; batched UDP reception and
interface lookup; extended-attribute create/replace/read; child `waitid()`
status and signal-range lookup; and eight contending Rust threads performing
40,000 mutex-protected increments and a condition-variable deadline; and
subprocess output, environment, working directory and exit status. These
cases and self-spawn are omitted from the direct
control because that link has no definitions for the missing platform APIs.

The direct control deliberately exits unsuccessfully. The archive regression
test constructs a mixed archive containing Rust-named and native C objects,
then checks that only the Rust object's undefined `sigaction` reference is
redirected and that the input archive remains byte-for-byte unchanged.

The diagnostic's target directory includes a fingerprint of its linker
configuration and bridge sources. This prevents Cargo from reusing an older
binary when external linker inputs change. The Deno integration must also
invalidate its final Rust link when bridge sources change; the integration
driver now does so using a fingerprint passed to the final `cargo rustc`.

## Executable format and spawning

Cosmocc's cross compiler emits ELF for an extensionless output name. The
adapter requests a temporary `.com` output and validates its `MZqFpD` magic
before returning it under the filename Rust expects. Both the probe and
runtime driver reject an ELF masquerading as an APE.

Rust's Linux executable lookup normally reads `/proc/self/exe`, which points
to the external APE loader. The readlink adapters use Cosmopolitan's actual
program discovery for that path, while retaining truncation/no-NUL semantics
and normal symlink behavior elsewhere.

On WSL, attempting the APE directly can dispatch its child to Windows.
The [process adapters](../c_src/ape_exec.c) preserve the current ELF APE
interpreter for explicit APE paths, retaining the original argv and checking
effective execute permission. Exec paths use bounded stack storage rather
than allocating after fork. Relative spawn/PATH resolution stays native;
that wider APE-launching behavior is not established by the self-spawn check.

These diagnostics alone do not establish complete signal or Deno conformance.
The separate Deno APE passes its Linux smoke suite. Concurrent handler replacement,
context inspection/modification and cross-OS callbacks are not established.
