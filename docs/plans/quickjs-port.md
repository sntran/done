# QuickJS-first done.com implementation plan

> **Historical QuickJS-ng results:** On 2026-12-02 the project switched to
> official Bellard QuickJS only. The full Deno runtime described below
> is retired pending the facade/snapshot port; its build, export and run
> commands are gated. The current engine-only probe uses official QuickJS.
> See [current migration status](../OFFICIAL-QUICKJS.md).

> **Execution:** The user superseded SDD on 2026-12-02: execute directly through the plan, committing verified slices as work progresses. Keep evidence for each completed step.

**Goal:** Build upstream Deno with its QuickJS backend and establish a reproducible path to a Cosmopolitan executable, keeping V8 available as a later backend.

**Architecture:** Retain upstream Deno's CLI, runtime and engine facade. Select QuickJS through upstream Cargo features. Separate a host-native baseline from the Cosmopolitan target; neither a stock Deno binary nor a standalone QuickJS shell counts as done.com.

**Tech stack:** Pinned Deno 2.9.8, Rust, v8x/QuickJS, Cosmopolitan, Python build/test scripts.

**Execution result (2026-12-02):** The native, engine and Linux APE runtime
milestones are verified. The owner's patched Cosmopolitan release is pinned.
The full Deno APE passes all seventeen checks on Linux, also from a relocated
copy with its source hidden. Seventeen Rust ABI/platform diagnostics pass.
The larger goal of a cross-OS Deno runtime remains incomplete: Windows
Earlier Application Control blocks no longer reproduce for the current
artifact on either tested path; both reach a Tokio backend failure.
Non-Linux adapters still need work.
The same QuickJS engine-probe bytes pass on Linux and in two final Windows
checks; earlier Windows attempts encountered an intermittent Device Guard gate.

The user selected QuickJS and initially requested an Executor and Auditor;
the latest instruction replaces that review cycle with direct execution.
The existing porting design supplies the larger roadmap. Work in the current
new repository on `feat/quickjs-port`, preserving existing bootstrap files.
Do not publish, push, or change another repository.

## Task 1: Reproducible host QuickJS baseline

Files: `scripts/build.py` (or a focused shell equivalent), `upstream.json`,
`Makefile`, tests for build orchestration, and narrow upstream patches under
`patches/` if required.

- [x] Verify pinned source, engine features, toolchain and native prerequisites.
- [x] Write focused failing tests for build-command selection: QuickJS must
  disable default V8 features, unsupported engines must fail explicitly,
  and a failed build must never leave a claimed successful output.
- [x] Implement the native build driver using the pinned toolchain and lockfile:
  `cargo +1.95.0 build --locked -p deno --no-default-features --features quickjs`.
  Inspect upstream build rules before choosing debug/release or adding features.

  Driver slice committed as `960475d` after separate specification and quality
  reviews and ten passing orchestration tests. This does not complete the
  native executable acceptance gate below.
- [x] Run the build. Diagnose failures from their first causal error; preserve
  changes as reproducible patches, never only edits under ignored `build/`.
- [x] Run `python3 scripts/smoke.py -- /absolute/path/to/built/deno` and verify
  the engine from build metadata and runtime behavior. Record exact results.
- [x] Review the actual code and test evidence; resolve findings and commit
  the coherent verified change after staged diff checks.

Native Deno 2.9.8/QuickJS passes 17/17 behavior checks, and the same 17/17
from a copied binary with the source directory hidden in a private mount
namespace. SHA-256: `8ba25e42c9cd5aa76b03dc1c7817d7afc360999324c67edbe864bc6a1058195c`.
The Node crypto case first failed on unpatched upstream; the tracked patch
retains import edges QuickJS revisits, including those in the snapshot.

## Task 2: Cosmopolitan engine and runtime integration

Files: toolchain pin/bootstrap, target build script, scoped C/Rust integration
and patches, and focused executable probes under `tests/`.

The standalone engine probe can proceed while the host-native Deno build
compiles: its inputs are the locked v8x source and verified Cosmopolitan
toolchain. It has its own review gate and cannot satisfy Task 1's Deno tests.

- [x] Inspect the sibling projects' Rust static-library bridge and verify the
  Cosmopolitan toolchain checksum before executing downloaded tools.
- [x] Build a minimal QuickJS engine probe with Cosmopolitan to isolate engine
  ABI issues from Deno's runtime. Exercise evaluation, exceptions and GC.
  Label this artifact as a probe, never as a working Deno runtime.
- [x] Attempt the upstream Deno runtime/CLI link with the smallest required
  source changes. Audit Rust libc layouts, raw syscalls, Tokio/Mio dispatch,
  snapshots and native dependencies as failures are encountered.
- [x] Pass the actual Deno APE smoke gate on Linux: all seventeen checks pass,
  including from a relocated copy with the source directory hidden. Keep
  native, engine, ABI diagnostics and cross-OS acceptance separate.
- [x] Record exact blockers with reproducible commands if runtime integration
  is prevented by an unresolved dependency or platform incompatibility.
- [x] Review specification compliance and code quality; repair findings before commit.

The initial final link was missing `epoll_create1`, `epoll_ctl`, `epoll_wait`, `eventfd`,
three inotify functions, `if_nametoindex`, `recvmmsg`, `setxattr`, `lsetxattr`,
`waitid` and `__libc_current_sigrtmax`. A separate real Rust `sigaction` test
loses `SA_RESTART` despite successful direct calls. The Rust-only bridge and
real Linux backend repair those boundaries. The adapter now emits a real
APE and preserves the current Linux loader for APE children under WSL.
[Validation](../VALIDATION.md) and [porting details](../PORTING.md)
record commands and evidence. The
patched AWS-LC library passes both normal and injected-failure entropy tests.

## Task 3: Evidence and handoff

Files: `README.md`, `docs/PORTING.md`, concise build instructions and evidence.

- [x] Replace the open engine choice with the selected QuickJS-first design.
- [x] Document only commands that have been exercised, exact artifacts and
  hashes, engine selection, source availability requirements and known limits.
- [x] Separate host-native Deno, a QuickJS APE probe, a Deno APE, and execution
  on other operating systems/CPUs. Mark untested scopes explicitly.
- [x] Independently rerun meaningful checks, inspect all diffs, resolve review
  findings, and commit coherent changes locally. Report incomplete goals plainly.

## Review gates

No success claim based solely on an agent report. Inspect the actual code
and independently exercise relevant commands. Portability requires the
same artifact to execute on each claimed target. A missing network dependency
or compiler is a concrete blocker to resolve or report, not permission to
replace upstream Deno with an unrelated runtime.
