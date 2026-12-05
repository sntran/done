# Windows launch and runtime status

## Current official-engine artifacts

Verified on 2026-12-04. The full dOne APE is
`f3ff97baa21cac854fb389ab3986bb86648f0cf2256e671da39925db3383fb8b`.
Byte-identical copies **start successfully** from both a native Windows
temporary folder and the WSL network share. Application Control does not block
these two measured launches. Both then terminate with SIGSEGV (exit 11) before
`--version` produces output. Full Windows runtime support is **not
implemented**.

The unmodified official QuickJS engine-only probe is
`9dfad83e0501af3885eb1d380a63ef4ea0719099c591d26916c41c430be3e64b`. Its
evaluation, exception and cyclic-GC checks pass on Windows and Linux using
identical bytes, with engine assertions enabled. This validates the C engine
bring-up; it does not validate Deno's Rust ABI, TLS or I/O backends.

No security policy, certificate store, Defender setting or executable handler
was changed. Earlier generated binaries were blocked even from native temporary
folders; launch decisions vary by artifact and must be measured again. The
current successful start is not a general exception for unsigned software.

```sh
make verify-ape-windows
python3 scripts/verify_windows.py --wsl-share
make verify-probe-windows
```

The full-runtime records are `build/ape-quickjs/windows-validation.json` and
`windows-share-validation.json`; each records started/timed-out/exit status,
output, location and hashes before/after. The engine-only result is recorded
under `build/engine-probe/windows-verification.json`.

The precise current Windows fault location remains unresolved. The optimized
Rust TLS transformation is verified on Linux; Windows startup/TLS/ABI behavior
needs separate diagnosis. The earlier prototype also demonstrated the next
platform gate: Linux-target Tokio reactor/waker paths are unavailable outside
Linux. Wider errno, constants, platform discovery and callback ABI translation
remain required. A successful launch alone would not establish runtime support.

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
