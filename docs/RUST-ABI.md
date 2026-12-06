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

The musl `statfs` result occupies 120 bytes. Cosmopolitan appends owner and
filesystem-name fields, so a native call cannot write directly into Rust's
buffer. The four `statfs`/`fstatfs` aliases now use a full native temporary and
copy only the asserted musl prefix after success. Failures preserve the output;
null outputs return `EFAULT`. The [boundary probe](../tests/statfs_abi.c) checks
all aliases, surrounding canaries and error paths on Linux and Windows using
the same probe bytes. Native C calls retain Cosmopolitan's full structure.

Signal actions and callbacks currently support Linux x86_64 only. The
signal entry points return `ENOSYS` on other operating systems; the bridge
does not claim portable signal handling. The remaining libc structures,
errno/constants, raw syscall users and runtime platform APIs still need
work. ARM64 requires a separate layout and reserved-register implementation.

The [Linux bring-up backend](../c_src/linux_runtime.c) retains real kernel
calls for Linux and rejects remaining raw syscall paths elsewhere. Randomness
uses Cosmopolitan on other operating systems. The
[portable reactor](../c_src/portable_poll.c) supplies epoll-style registrations
and event counters through Cosmopolitan poll and pipes outside Linux. Rust's
read/write/close calls use the virtual-descriptor adapters; native C calls
retain the native ABI. Registrations rotate fairly when the output buffer is
small. Event-counter generations handle Mio's waker, which intentionally does
not drain its epoll eventfd.

Ordinary descriptors use level readiness even when edge notifications are
requested, allowing extra readiness reports. This is a bounded reactor
fallback, not complete Linux epoll emulation. Poll-descriptor fcntl aliases
share the same reference-counted instance, as required by Mio registry clones.
Closing one alias leaves the others usable, including during an active wait.
Counter aliases, arbitrary watched-file alias semantics, exclusive
registrations, wake locks and async-signal-safe virtual-counter writes are
unsupported. The fork's Windows poll backend supports dynamic socket sets
and batches file/pipe sets larger than 63; its larger-set polling costs and
long-running server behavior are not qualified here. Linux retains native
epoll and eventfd behavior.

The pinned Windows socketpair implementation rejects a nonblocking creation
flag. The Rust-specific adapter creates the pair and applies nonblocking mode
to both descriptors through fcntl, retaining close-on-exec and cleanup on
failure. Linux continues using its normal socketpair implementation.

## Verification

```sh
make test
make probe-rust
make test-portable-poll-windows test-portable-poll-asan
python3 scripts/probe_rust.py --unbridged
```

Eighteen bridged checks pass on Linux x86_64 with the patched toolchain:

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

## Node compatibility boundaries

Rust's Linux standard library declares `__xpg_strerror_r` with an integer POSIX
result, while Cosmopolitan exports a pointer-returning variant under that name.
The Rust-only adapter calls Cosmopolitan's integer-returning `strerror_r` to avoid
interpreting stack addresses as errors and panicking while formatting errors.

The socket bridge translates Windows socket errors, IPv6 families, common
socket options and send/receive flags at Rust call sites. Linux passes through;
native C libraries keep their original ABI. Unsupported Windows socket options
fail explicitly. DNS address-info structures, ancillary messages and the wider
socket API are not established by this bounded TCP bridge.

Rust's private futex waits/wakes on Windows use Cosmopolitan's futex backend.
Supported operations are WAIT, WAKE and full-mask WAIT_BITSET, with relative
WAIT deadlines converted to absolute monotonic time and errors translated back
to Linux numbers. Other operations and shared futexes remain unsupported.
The Rust diagnostic includes actual contention and a condition-variable timeout.

QuickJS builds no longer install the delayed SIGUSR1 inspector listener: the
V8 inspector is outside their supported scope, and the automatic listener
previously panicked on Windows after 500 milliseconds. Explicit signal APIs
retain the separate limitations above.
