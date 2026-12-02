# Cosmopolitan fork audit

Audited on 2026-12-02 against
[sntran/cosmopolitan](https://github.com/sntran/cosmopolitan), comparing
upstream 4.0.2 (`59073040`) with fork `main` at
`5f740ae969245e300ede9a51e12d4dfe0f0b898b`.

The fork is a useful replacement baseline for our stock 4.0.2 toolchain.
It fixes real platform faults that Deno would otherwise inherit. It does
not remove the current thirteen unresolved public APIs or the measured
Rust-musl ABI mismatch. Adopting it alone cannot produce a working Deno APE.

## Reusable release

The latest release found during this audit was
[4.0.2-patched.6](https://github.com/sntran/cosmopolitan/releases/tag/4.0.2-patched.6),
at the same commit as `main`. Its archive is
`cosmocc-4.0.2-patched.6.zip` (448,880,516 bytes), with SHA-256:

```text
f1cd25177bcd56e2669b57bdb58fb166a54e13055e61908257e53e3928fb7e03
```

The downloaded archive matched this digest. The release rebuilds libc,
headers, tools and loaders around the official 4.0.2 compilers. Prefer
pinning the complete release over selectively copying libraries from it;
the loader, TLS and ARM64 changes span multiple components. The fork's
`master` branch follows upstream; its patches are on `main`.

Our [build pins](../upstream.json) now select this complete patched release.
The rebuilt engine probe passes on Linux and Windows with SHA-256
`61e579f976b289b7bbd075e21f7836c9a765d156a4c0120852bfe41c57568010`.
This does not imply a complete Deno rebuild with the fork.

## Useful patches

The C-numbers below are the fork's identifiers. The
[pinned patch inventory](https://github.com/sntran/cosmopolitan/blob/5f740ae969245e300ede9a51e12d4dfe0f0b898b/PATCHES.md)
and the corresponding implementation diffs were inspected.

| Patches | What we can reuse | Relevance to Deno |
| --- | --- | --- |
| C61-C63 | Windows `poll()` accepts larger socket sets, corrects a deadline clock mismatch, and `select()` supports more than 128 selected descriptors and reports error readiness in the requested sets. | A useful foundation for a Cosmopolitan Mio selector. It does not implement epoll; Windows waits on files and pipes still have separate batching limits. |
| C64, C68 | Windows file close avoids an implicit disk flush; removing a nonempty directory fails promptly. | File operations and cache workloads avoid unnecessary stalls. Explicit `fsync()` remains the durability operation. |
| C69 | An already-expired futex deadline returns on macOS instead of waiting indefinitely. | Needed for correct timed waits once Rust's synchronization calls reach the Cosmopolitan backend. |
| C71 | NetBSD nsync semaphore waits retry `EINTR` while preserving the deadline and cancellation handling. | Improves libc synchronization under signal delivery. |
| C49, C51, C57 | The x86_64 loader has readable executable segments for Linux under Rosetta; the macOS ARM64 loader checks fixed-address mappings and retries conflicts. | Better loading and safe interaction with macOS libraries. Cached older macOS APE loaders need explicit replacement during validation, as documented by the fork. |
| C58 | A Windows ARM64 libc layer and native `ape-arm64.exe` loader. | A later ARM64 distribution can use this directly. Normal Windows APE startup chooses the x86_64 half; native ARM64 needs loader packaging and launch integration. |
| C72, C73 | ARM64 `sigsetjmp()` preserves the caller's x19 separately from the signal mask; signal entry recovers the Cosmopolitan thread pointer when interrupted code uses x28. The latest release restricts `tpidr_el0` writes to Linux. | Important for native dependencies and signal delivery on ARM64. These fixes do not translate Rust's signal structures or permit arbitrary Rust code to overwrite reserved registers when calling libc. |
| C47, C50 | Linux pledge permits relevant socket options; unveil's create permission controls removal. | Useful if we add OS sandboxing. These are separate from Deno's existing JavaScript permission checks. |

The fork also supplies libc regression programs and a workflow covering
Linux x86_64/ARM64, macOS ARM64, Windows x64/ARM64, and a focused NetBSD
check. These are reusable test infrastructure, not evidence that Deno has
passed on those systems. This audit inspected the workflow; it did not
rerun that matrix or independently verify its provenance attestation.

## Checks against the actual release

The checks below used the downloaded, checksum-verified fork toolchain in
an isolated directory under ignored `build/fork-audit/`. Only compiler
executables were converted to Linux ELF with the existing bootstrap helper,
as in our stock-toolchain setup. Programs under test remained APEs.

1. Compiled and ran our [C layout probe](../c_src/abi_probe.c) with the fork.
2. Built our [Rust entry probe](../tests/abi/rust_entry.rs), using Rust
   1.95.0, locked libc 0.2.186, the musl target and our existing link adapter.
3. Inspected defined symbols in all four x86_64 `libcosmo.a` variants:
   default, `dbg`, `tiny` and `optlinux`.
4. Compared the public signal and pthread layout headers with upstream
   4.0.2. Their Git blob identities are unchanged.

The fork's measured layouts remain:

| Boundary | Rust musl x86_64 | Fork x86_64 |
| --- | ---: | ---: |
| `struct sigaction` | 152 bytes | 32 bytes |
| `sigset_t` | 128 bytes | 8 bytes |
| `pthread_attr_t` | 56 bytes | 64 bytes |
| `sa_mask` offset | 8 | 24 |
| `sa_flags` offset | 136 | 8 |
| `sa_restorer` offset | 144 | 16 |
| `struct stat` size | 144 bytes | 144 bytes |
| `epoll_event` | 12 bytes | No public header |

Equal `stat` sizes are not proof of complete field compatibility.

Normal Rust main and a thread spawn/join both returned 42. The signal
round-trip returned exit 1, reproducing the stock-toolchain failure:

```json
{"kind":"rust-entry-probe","signal":false,"set":0,"get":0,"expected_flag":268435456,"actual_flags":0}
```

All thirteen public symbols from our recorded Deno final-link failure were
absent from every inspected archive variant. A complete Deno compile/link
was not repeated with the fork; the symbol inventory establishes that a
toolchain-only switch does not supply those missing definitions.

## Remaining implementation

| Missing symbols or boundary | Work still needed |
| --- | --- |
| `epoll_create1`, `epoll_ctl`, `epoll_wait`, `eventfd` | A Cosmopolitan selector and wake mechanism for Mio/Tokio, or a real compatibility implementation preserving registration, readiness, close and wake semantics. The fork's improved `poll()` is a starting point, not a drop-in epoll alias. |
| `inotify_init1`, `inotify_add_watch`, `inotify_rm_watch` | A portable watcher backend. A polling watcher is a possible initial implementation, with its event semantics and limitations tested explicitly. |
| `waitid` | Process waiting compatible with Rust std's Linux/pidfd path, including status/siginfo translation, or a std/backend change that uses Cosmopolitan's process APIs. |
| `if_nametoindex`, `recvmmsg` | Interface lookup and batched receive adapters that preserve observable socket behavior on each OS. |
| `setxattr`, `lsetxattr` | Extended-attribute handling with correct follow-symlink behavior, flags and OS capability errors. |
| `__libc_current_sigrtmax` | Signal-range handling consistent with the actual OS and the runtime's signal backend. A hard-coded success value would not establish support. |
| Rust/libc ABI | Translation for signal structures and callbacks, masks, pthread attributes, errno, constants and any other incompatible structures; routing or replacing Linux-specific syscall paths in std and dependencies. Apply Rust-specific adaptation only to Rust objects, preserving calls in C code already built with Cosmopolitan headers. |

Some raw syscall entry points already exist: for example
[`sys_epoll_create1`](https://github.com/sntran/cosmopolitan/blob/5f740ae969245e300ede9a51e12d4dfe0f0b898b/libc/sysv/calls/sys_epoll_create1.S),
[`sys_eventfd2`](https://github.com/sntran/cosmopolitan/blob/5f740ae969245e300ede9a51e12d4dfe0f0b898b/libc/sysv/calls/sys_eventfd2.S)
and
[`sys_waitid`](https://github.com/sntran/cosmopolitan/blob/5f740ae969245e300ede9a51e12d4dfe0f0b898b/libc/sysv/calls/sys_waitid.S).
The fork archive contains these symbols, but they were also present in
stock 4.0.2. They are not public portable wrappers; aliases would neither
provide unavailable OS facilities nor translate Rust's layouts and
constants. They may help implement a Linux path behind a proper adapter.

The fork itself lists unresolved libc faults: Windows nonblocking `send()`
can block (C60), closing a socket with linger can leak its connection (C65),
1 ms timers can take about 15 ms on Windows (C67), ARM64 `seccomp()` has the
wrong syscall mapping (C48), and short Unix socket paths can be rejected
(C53). These matter to network backpressure, resource cleanup, timers and
Unix socket compatibility. The list describes the audited fork release,
not a fresh determination of upstream master's current behavior.

## Recommended order

1. Pin the complete patched release and rerun the existing engine, ABI and
   Rust entry probes before changing runtime adapters. Preserve the native
   QuickJS baseline.
2. Implement and test the Rust ABI boundary, beginning with signals and
   pthread attributes. The smaller sibling tailwind.com Rust bridge offers
   patterns, but it is not a complete Deno bridge and lives outside this fork.
3. Add the reactor/waker and remaining filesystem, network and process
   adapters. Keep general libc fixes in the fork and Deno/Mio/notify-specific
   changes in this repository.
4. Link and execute the actual Deno smoke suite, then the affected upstream
   tests and real cross-OS runs. Retain the separate gates for TLS, workers,
   FFI/N-API, executable discovery and the updater described in
   [the porting notes](PORTING.md).
5. Build and validate ARM64 with reserved registers respected throughout
   Rust std and dependencies, package its loaders, then return to V8 after
   the shared runtime boundary works.
