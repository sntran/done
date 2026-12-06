# Windows launch and runtime status

## Current verified full artifact

Verified on 2026-12-06. The exported dOne executable is **58,251,900 bytes
(55.55 MiB)**, SHA-256:

```text
a309605347baf21a1e1627548f9aa8ee5e0da2624952858dd5d58240d950af64
```

This local image passes **20/20 runtime checks** from native Windows temporary
storage and the WSL share, using the exact bytes verified on Linux. The cases
cover startup/evaluation, TypeScript, timers, Node filesystem/HTTP, Node/Web
Crypto, concurrent PBKDF2, WebAssembly, Node CLI, statfs, collection/environment
cloning and resource disposal. Linux separately passes 17 smoke checks,
source-hidden workloads, the bounded Node suite, 33 public semantic runs and
the unchanged Express application. Windows does not run that full Node suite.

[Independent CI](https://github.com/sntran/done/actions/runs/47710585866) is green
on Linux and Windows. Its separate 58,251,900-byte image has SHA-256
`41fea7a1dc4cfbd83e8fc62d2fdd5cf8f253592c144c95ea59b115928540d995`
and passes all 20 Windows cases and six ABI/crypto diagnostics. Within each
qualification, the Linux and Windows runtime copies are byte-identical. All
three CI artifact ZIPs were checked against GitHub's recorded digests.

The two linked AWS-LC libraries each have 24 crypto-vector/authentication
checks passing on Linux and Windows with matching C probe bytes. The six CI
diagnostics also cover the 36-check musl/Cosmopolitan statfs buffer boundary,
socket constants/errors/IPv4/IPv6, Rust error strings and thread contention.
These are component checks, separate from the full runtime's 20 cases.

During development, local images
`7bd8806a4f9d53a60ef1975836f842a2e4f491afebd3554ad8a0b2adc260648f`
and `4c128d430c2437be5305711bcf2e35e47a2bf876722b103fe76a88a5dc88f6c9`
were rejected before process creation with “An Application Control policy has
blocked this file.” Those attempts ran no runtime code. Their exact policy
rationale was not established. The current hash contains real buffer ownership
and detachment corrections and launches from both tested locations. That pass
does not explain the earlier policy decisions or qualify future hashes.
No Windows policy, trust store, Defender setting or executable handler changed.

To check the export from WSL:

```sh
python3 scripts/verify_windows.py --export
python3 scripts/verify_windows.py --export --wsl-share
```

Without `--export`, the verifier checks the local build candidate. Each report
records its artifact hash and launch location.

```powershell
.\done.com --version
.\done.com node -e 'console.log(6 * 7)'
```

## Official-engine crash correction

Verified on 2026-12-04/05. The earlier full artifact
`f3ff97baa21cac854fb389ab3986bb86648f0cf2256e671da39925db3383fb8b`
started on Windows but exited with SIGSEGV before version output. An actual
`--strace --version` run located the fault at `0x113e061`:
`cmpb $1,%gs:0x18(%rcx)`. Windows GS addresses its native TEB; the direct
access bypassed Cosmopolitan's thread pointer in a TEB TLS slot.

The [TLS outliner](../scripts/rust_tls_outline.py) replaces direct Rust TLS
operations with canonical indirect accesses that Cosmopolitan can morph for
each platform. It preserves flags, registers, TLS relocations and the red zone;
unsupported encodings fail the build. The small libsui crate uses unoptimized
code generation to avoid four-byte operations that cannot hold the jump.
Eleven executed instruction fixtures and an independent COMDAT link check
validate the transformation. The brief stubs lack asynchronous unwind metadata.

The first corrected full artifact,
`1955b388cb514ab81a2096e511c5e1e83544c22b27e7bfeb8fb31574fc0a78d2`,
ran past the TLS fault and reached Tokio, where Windows socketpair rejected the
nonblocking creation flag. The Rust adapter now applies that flag with fcntl
after creation. The [portable reactor](../c_src/portable_poll.c) supplies the
Linux-target Mio epoll/eventfd boundary on Windows through poll and pipes.
Its event-counter generations handle Mio's undrained waker, and event delivery
rotates to prevent starvation when the result buffer is small. Tokio also
clones Mio's registry through fcntl: poll aliases now share one reference-counted
instance, including when the original descriptor closes during a wait.

The actual C reactor/socket boundary passes **144 checks on Windows and Linux
using identical bytes**, including counter overflow, thread wakeups, close
races, nonblocking socket pairs and fair delivery. The portable reactor alone
passes 127 checks under host AddressSanitizer, UBSan and leak detection. These
checks do not establish complete Deno runtime support.

## Reproduction and evidence

The previous hash
`cbbe318a3b29a066603f28cd054a141c569f82836accf400b755b6db3872838b`
was blocked before process creation on both local paths. Code Integrity event
3033 recorded `RequestedPolicy=2`, `ValidatedPolicy=1` and status
`0xC0E90002`; event 3089 reported zero signatures. At that checkpoint, the successful hash differed because the required Mio
alias support changed its code.
Launch-policy rejection and runtime failure are distinct measurements.

The [cross-platform workflow](../.github/workflows/runtime.yml) builds and
qualifies the full artifact on Linux, uploads those exact bytes, and runs
Windows version/evaluation, TypeScript, short/long timers, Node filesystem and
HTTP, Node/Web Crypto, WebAssembly, sync/async filesystem/crypto, concurrent
PBKDF2, statfs, Node CLI, cloning and resource disposal. It verifies the SHA-256
before and after
execution and records each process result. Linux smoke failures remain visible
even when a diagnostic Windows candidate is tested independently. The native PowerShell
verifier is [verify_windows.ps1](../scripts/verify_windows.ps1); local WSL checks
use [verify_windows.py](../scripts/verify_windows.py).

```sh
make verify-ape-windows
python3 scripts/verify_windows.py --export --wsl-share
make test-portable-poll-windows test-portable-poll-asan
```

Current export records are `build/ape-quickjs/windows-export-validation.json`
and `windows-export-share-validation.json`. Records without `export` refer to
the separate local build candidate. Boundary records are
`build/portable-poll-test/result.json` and `asan-result.json`. Diagnostic
startup traces and current Code Integrity records are under
`build/windows-tls-audit/`.

The unmodified official C engine-only probe remains
`9dfad83e0501af3885eb1d380a63ef4ea0719099c591d26916c41c430be3e64b`;
its evaluation, exception and cyclic-GC checks pass on Windows and Linux with
engine assertions enabled. It contains no Deno runtime.

## Remaining platform scope

The reactor fallback can report extra level readiness for ordinary descriptors.
Counter aliases, arbitrary watched-file alias semantics, exclusive registrations,
wake locks and async-signal-safe virtual-counter writes are unsupported. Unix signal callbacks, remaining raw
Linux syscalls (including futex operations beyond private wait/wake), inotify/process paths,
platform constants, errno translation and Linux-target OS/path reporting still
need separate Windows work. The fork already provides many portable C
facilities; their Rust ABI translation is a separate layer. See
[Rust ABI details](RUST-ABI.md). macOS, BSD, ARM64 and V8 remain unverified.

## Earlier prototype findings (historical)

The details below describe the retired NG prototype and its earlier hashes,
including an observed Application Control rejection and a later artifact that
reached Tokio initialization. They are not proof for the current binary.

### What was measured

The earlier host audit reported Smart App Control `On`. Code Integrity event
3077 names the `VerifiedAndReputableDesktop` policy and the APE's exact SHA-256
for an attempt through `\\wsl.localhost\Debian\...`. The correlated event 3089
reports `TotalSignatureCount = 0`. Policy enumeration with CiTool returned
access denied, so these findings come from the accessible enforcement log, not
an assumption about every installed policy.

A byte-identical copy in a temporary folder on the Windows filesystem starts
successfully. Its Authenticode status is `NotSigned`, and its only stream is the
data stream: there is no `Zone.Identifier` to remove. No security policy,
Defender setting, certificate store or WSL executable handler was changed. This
establishes a location-dependent result on this host, not a universal exception
for unsigned apps. After rebuilding as dOne with the entropy fix, the current
artifact also starts through the WSL share. Both latest checks reach Tokio
initialization. The cause of the changed reputation decision is unconfirmed; the
earlier log remains evidence for the original artifact, not proof that every
later build must be blocked.

Microsoft documents
[3077 and 3089](https://learn.microsoft.com/en-us/windows/security/application-security/application-control/app-control-for-business/operations/event-id-explanations)
as the enforcement and correlated signature events. Its
[Smart App Control guidance](https://learn.microsoft.com/en-us/windows/apps/develop/smart-app-control/overview)
explains the trust/reputation decision.

### Reproduce

```sh
make verify-ape-windows
python3 scripts/verify_windows.py --wsl-share
```

The default verifier creates a temporary native Windows copy, checks its version
and evaluation, verifies its hash and removes the copy. The second command
exercises the WSL share instead. It currently starts successfully and reaches
the same runtime failure. Each process has a bounded timeout; the JSON report
distinguishes a failure to start from a runtime failure.

Records are under `build/ape-quickjs/windows-validation.json` and
`windows-share-validation.json`. The diagnostic policy/signature records are
under `build/windows-audit/`.

### Runtime progress after launch

The first native-folder attempt reached Rust but panicked while obtaining random
data. The Linux-target std library was using a Linux syscall number on Windows.
The bridge now routes Rust's random calls through Cosmopolitan's portable RNG
outside Linux, preserving actual Linux syscall behavior on Linux. A Rust probe
fills guarded buffers through both call paths and initializes a randomized
HashMap successfully on Windows.

That earlier application advanced to Tokio runtime construction, where it
failed. The current build still selects Linux reactor/waker paths; those entry
points intentionally fail outside Linux. Windows also needs the wider errno,
constant, platform-discovery, TLS and callback ABI audit. The panic's error-kind
label is affected by the missing errno translation. Moving the file does not
implement these adapters.

### Distribution work

For a trusted release, investigate Authenticode signing and verify the signed
artifact on every intended platform. Microsoft requires a certificate from a
[trusted provider](https://learn.microsoft.com/en-us/windows/apps/develop/smart-app-control/code-signing-for-smart-app-control)
for Smart App Control's signing trust. No code-signing certificate was found in
the current user's certificate store during this audit.

Cosmopolitan also documents
[native-format assimilation for signing](https://github.com/jart/cosmopolitan/blob/4.0.2/tool/cosmocc/README.md).
A Windows-specific derivative would be a separate artifact; it would not prove
that the same APE bytes work across operating systems. Signing and APE packaging
therefore need their own validation before release.
